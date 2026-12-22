"""Pure logic of Nema Start. No GTK here, so it can be tested anywhere."""
import ast
import json
import operator
import os
import re
import tempfile
import time

from .log import log

# ------------------------------------------------------------ text ----
_DIGITS = {ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}
_DIGITS.update({ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")})
_ARABIC = {ord(c): "ا" for c in "أإآٱ"}
_ARABIC.update({ord("ى"): "ي", 0x640: None})          # alef maksura, tatweel
for _cp in range(0x64B, 0x660):                       # Arabic diacritics
    _ARABIC[_cp] = None


def norm(text):
    """Casefold, and make Arabic search tolerant (diacritics, alef forms)."""
    return (text or "").translate(_ARABIC).casefold()


def tokenize(query):
    """Split a search query into normalised tokens (Arabic digits become 0-9)."""
    return [t for t in norm((query or "").translate(_DIGITS)).split() if t]


# ------------------------------------------------------ calculator ----
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Mod: operator.mod,
        ast.FloorDiv: operator.floordiv, ast.Pow: operator.pow}
_UN = {ast.USub: operator.neg, ast.UAdd: operator.pos}
_CALC_RE = re.compile(r"^=?[\d\s().+\-*/%^]+$")
_OP_RE = re.compile(r"[\d)]\s*[-+*/%^]\s*[\d(.\-+]")
MAX_EXPRESSION = 200


def _ev(node, depth=0):
    if depth > 40:
        raise ValueError("too deep")
    if isinstance(node, ast.Expression):
        return _ev(node.body, depth + 1)
    if (isinstance(node, ast.Constant) and not isinstance(node.value, bool)
            and isinstance(node.value, (int, float))):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UN:
        return _UN[type(node.op)](_ev(node.operand, depth + 1))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left, right = _ev(node.left, depth + 1), _ev(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and (abs(right) > 1000 or abs(left) > 1e9):
            raise ValueError("power too large")
        return _BIN[type(node.op)](left, right)
    raise ValueError("unsupported")


def calculate(query):
    """Result of an arithmetic query as a string, or None if it is not a sum."""
    q = (query or "").translate(_DIGITS).strip()
    if not q or len(q) > MAX_EXPRESSION:
        return None
    if not _CALC_RE.match(q) or not (q.startswith("=") or _OP_RE.search(q)):
        return None
    try:
        value = _ev(ast.parse(q.lstrip("=").replace("^", "**"), mode="eval"))
        if isinstance(value, float):
            if value != value or value in (float("inf"), float("-inf")):
                return None
            return "%.10g" % value
        text = str(value)
        return text if len(text) <= 60 else None
    except Exception:
        return None


# ---------------------------------------------------- applications ----
CATEGORY_RULES = [  # first match wins, so "Settings" comes before "System"
    ("Settings", {"Settings", "DesktopSettings", "HardwareSettings"}),
    ("Multimedia", {"AudioVideo", "Audio", "Video", "Player", "Recorder"}),
    ("Development", {"Development"}),
    ("Education", {"Education"}),
    ("Games", {"Game"}),
    ("Graphics", {"Graphics"}),
    ("Internet", {"Network", "WebBrowser", "Email"}),
    ("Office", {"Office"}),
    ("Science", {"Science"}),
    ("System", {"System", "Monitor", "PackageManager"}),
    ("Utilities", {"Utility", "Accessories"}),
]
CATEGORY_ORDER = [name for name, _ in CATEGORY_RULES]
DEFAULT_FAVORITES = ["hel-terminal", "nema-files", "hel-compress", "hpi", "firefox",
                     "chromium", "org.mozilla.firefox", "code"]


def category_of(categories):
    """Map a desktop-file Categories string ("A;B;") to one Nema category."""
    cats = set((categories or "").split(";"))
    for name, members in CATEGORY_RULES:
        if cats & members:
            return name
    return "Other"


class IndexItem:
    """What the search needs to know about one application."""
    __slots__ = ("id", "name", "name_n", "words", "generic_n", "comment_n",
                 "keywords_n", "exec_n", "category")

    def __init__(self, app_id, name, generic="", comment="", keywords=(),
                 executable="", categories=""):
        self.id = app_id or ""
        self.name = name or self.id
        self.name_n = norm(self.name)
        self.words = self.name_n.replace("-", " ").replace("_", " ").split()
        self.generic_n = norm(generic)
        self.comment_n = norm(comment)
        self.keywords_n = [norm(k) for k in (keywords or ())]
        self.exec_n = norm(os.path.basename(executable or ""))
        self.category = category_of(categories)


def match_score(item, tokens):
    """0 means no match; higher is better. Every token has to match."""
    if not tokens:
        return 0
    total = 0
    for tok in tokens:
        if item.name_n == tok:
            s = 1000
        elif item.name_n.startswith(tok):
            s = 800
        elif any(w.startswith(tok) for w in item.words):
            s = 600
        elif tok in item.name_n:
            s = 400
        elif tok in item.generic_n:
            s = 300
        elif any(tok in k for k in item.keywords_n):
            s = 250
        elif tok in item.comment_n:
            s = 150
        elif tok in item.exec_n:
            s = 100
        else:
            return 0
        total += s
    return total // len(tokens)


def resolve_default_favorites(ids):
    """Pick the default favorites that are installed, in the default order."""
    found = []
    for wanted in DEFAULT_FAVORITES:
        for app_id in ids:
            base = app_id[:-8] if app_id.endswith(".desktop") else app_id
            if base.lower() == wanted and app_id not in found:
                found.append(app_id)
    return found


# ------------------------------------------------------------ state ----
MAX_FAVORITES = 200
MAX_USAGE = 1000


def default_state_path():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "nema", "start.json")


class State:
    """Favorites and usage counts. Tolerates a missing or corrupt file."""

    def __init__(self, path=None):
        self.path = path or default_state_path()
        self.favorites = None            # None = not chosen yet
        self.usage = {}
        self.load()

    def load(self):
        try:
            with open(self.path) as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            log("state file unreadable, starting fresh: %s" % exc)
            return
        if not isinstance(data, dict):
            return
        favs = data.get("favorites")
        if isinstance(favs, list):
            self.favorites = [f for f in favs if isinstance(f, str)][:MAX_FAVORITES]
        usage = data.get("usage")
        if isinstance(usage, dict):
            for key, value in usage.items():
                if (isinstance(key, str) and isinstance(value, dict)
                        and isinstance(value.get("count"), int)
                        and isinstance(value.get("last"), (int, float))):
                    self.usage[key] = {"count": max(0, value["count"]),
                                       "last": int(value["last"])}

    def save(self):
        directory = os.path.dirname(self.path)
        try:
            os.makedirs(directory, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=directory, prefix=".start-", suffix=".tmp")
            try:
                with os.fdopen(fd, "w") as handle:
                    json.dump({"favorites": self.favorites, "usage": self.usage}, handle)
                os.replace(tmp, self.path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except OSError as exc:
            log("could not save state: %s" % exc)

    def favorite_ids(self):
        return list(self.favorites or [])

    def toggle_favorite(self, app_id):
        """Add or remove a favorite; returns True if it is a favorite now."""
        favs = self.favorite_ids()
        if app_id in favs:
            favs.remove(app_id)
            now = False
        else:
            favs.append(app_id)
            del favs[:-MAX_FAVORITES]
            now = True
        self.favorites = favs
        self.save()
        return now

    def record_launch(self, app_id, now=None):
        entry = self.usage.setdefault(app_id, {"count": 0, "last": 0})
        entry["count"] += 1
        entry["last"] = int(time.time() if now is None else now)
        if len(self.usage) > MAX_USAGE:      # forget the least recently used
            for key in sorted(self.usage, key=lambda k: self.usage[k]["last"])[:len(self.usage) - MAX_USAGE]:
                del self.usage[key]
        self.save()

    def count(self, app_id):
        return self.usage.get(app_id, {}).get("count", 0)

    def recent_ids(self, valid_ids, limit=15):
        valid = set(valid_ids)
        ids = [i for i in self.usage if i in valid]
        ids.sort(key=lambda i: self.usage[i]["last"], reverse=True)
        return ids[:limit]
