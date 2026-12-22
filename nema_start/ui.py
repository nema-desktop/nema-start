"""The Nema Start window and application (GTK 3)."""
import ctypes
import os
import shutil
import socket
import subprocess
import sys
import tempfile

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import APP_ID, find_asset, ipc, power  # noqa: E402
from .core import (CATEGORY_ORDER, IndexItem, State, calculate, match_score,  # noqa: E402
                   resolve_default_favorites, tokenize)
from .i18n import is_arabic, make_tr  # noqa: E402
from .log import log  # noqa: E402

AR = is_arabic()
tr = make_tr(AR)
_FALLBACK_ICON = Gio.ThemedIcon.new("application-x-executable")

CSS = b"""
window.nema-start { background-color: #1d2a39; color: #F4F7FA;
  border: 1px solid rgba(88,194,178,0.55); }
window.nema-start.rounded { border-radius: 12px; }
.nema-start .title { font-weight: bold; font-size: 14px; color: #F4F7FA; }
.nema-start .user { color: #9FB0BF; }
.nema-start entry { background-color: #233448; color: #F4F7FA; caret-color: #58C2B2;
  border: 1px solid #2f465f; border-radius: 8px; padding: 8px 10px; min-height: 22px; }
.nema-start entry:focus { border-color: #58C2B2; }
.nema-start list, .nema-start scrolledwindow, .nema-start viewport { background-color: transparent; }
.nema-start treeview, .nema-start treeview.view { background-color: transparent; color: #F4F7FA; }
.nema-start treeview:selected, .nema-start treeview.view:selected {
  background-color: #58C2B2; color: #0F1B27; }
.nema-start .sidebar row { padding: 8px 12px; border-radius: 8px; color: #F4F7FA; }
.nema-start .sidebar row:hover { background-color: #2a3f56; }
.nema-start .sidebar row:selected { background-color: #58C2B2; color: #0F1B27; }
.nema-start .sidebar row:selected label { color: #0F1B27; }
.nema-start separator { background-color: #2f465f; min-width: 1px; min-height: 1px; }
.nema-start button.power { background: transparent; border: none; box-shadow: none;
  border-radius: 8px; padding: 6px 10px; color: #F4F7FA; }
.nema-start button.power:hover { background-color: #2a3f56; }
.nema-start button.danger:hover { background-color: #6a2f3b; }
"""

def notify(title, body):
    log("%s: %s" % (title, body))
    try:
        subprocess.Popen(["notify-send", "-a", "Nema", title, body])
    except OSError:
        sys.stderr.write("%s: %s\n" % (title, body))


class Row:
    """One line of the list. A plain object: no widget is created per application."""
    __slots__ = ("kind", "item", "app", "title", "subtitle", "gicon", "result", "command")

    def __init__(self, kind, item=None, app=None, title="", subtitle="", gicon=None):
        self.kind = kind          # app | calc | run | hint
        self.item = item
        self.app = app
        self.title = title
        self.subtitle = subtitle
        self.gicon = gicon
        self.result = self.command = ""


def make_item(app):
    keywords = []
    generic = categories = ""
    if isinstance(app, Gio.DesktopAppInfo):
        keywords = app.get_keywords() or []
        generic = app.get_generic_name() or ""
        categories = app.get_categories() or ""
    return IndexItem(app.get_id(), app.get_display_name(), generic,
                     app.get_description() or "", keywords,
                     app.get_executable() or "", categories)


class PowerJob:
    """Runs the commands of a power action in turn, until one succeeds.

    A command that is still running after two seconds counts as success (a screen
    locker or "systemctl suspend" only returns much later). Nothing blocks the UI.
    """
    GRACE_MS = 2000

    def __init__(self, app, action, commands, on_fail):
        self.app, self.action, self.commands, self.on_fail = app, action, list(commands), on_fail
        self.errors = []
        self.proc = None
        self.waited = 0

    def start(self):
        self.app.job_started()
        self._next()

    def _next(self):
        if not self.commands:
            self.on_fail(self.action, power.explain(self.action, self.errors))
            self.app.job_finished()           # after the error dialog was closed
            return
        command = self.commands.pop(0)
        log("power %s: %s" % (self.action, " ".join(command)))
        # stderr goes to a file, not a pipe: a long-running command (a screen locker)
        # must never get SIGPIPE when nobody reads it any more.
        self.err = tempfile.TemporaryFile("w+")
        try:
            self.proc = subprocess.Popen(command, start_new_session=True,
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=self.err)
        except OSError as exc:
            self.err.close()
            self.errors.append(str(exc))
            self._next()
            return
        self.waited = 0
        GLib.timeout_add(50, self._poll)

    def _poll(self):
        code = self.proc.poll()
        if code is None:
            self.waited += 50
            if self.waited >= self.GRACE_MS:
                self.app.job_finished()           # it is running: that is success
                return False
            return True
        if code == 0:
            self.err.close()
            self.app.job_finished()
            return False
        try:
            self.err.seek(0)
            self.errors.append(self.err.read() or ("exit status %d" % code))
        except (OSError, ValueError):
            self.errors.append("exit status %d" % code)
        self.err.close()
        log("power %s failed (%d): %s" % (self.action, code, self.errors[-1].strip()[:200]))
        self._next()
        return False


class StartWindow(Gtk.ApplicationWindow):
    WIDTH, HEIGHT = 560, 640

    def __init__(self, app):
        super().__init__(application=app, title=tr("title"))
        self.app = app
        self.state = State()
        self.query = ""
        self.cat = "fav"
        self.apps = []            # Row objects of all installed applications
        self.by_id = {}
        self.menu_open = False
        self._reload_id = 0
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_role("nema-start")
        self.get_style_context().add_class("nema-start")
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            self.set_visual(visual)
            self.get_style_context().add_class("rounded")

        self.calc_row = Row("calc", title="", subtitle=tr("copy"),
                            gicon=Gio.ThemedIcon.new("accessories-calculator"))
        self.run_row = Row("run", gicon=Gio.ThemedIcon.new("system-run"))
        self.hint_row = Row("hint")
        self._build_ui()
        self._populate()
        self._resolve_favorites()
        self._build_sidebar()
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("button-press-event", self._on_button)
        self.connect("key-press-event", self._on_key)
        self.connect("notify::is-active", self._on_active)
        self.connect("delete-event", lambda *_: self.hide_menu() or True)
        # Applications can be installed or removed while Nema Start stays in memory.
        self.monitor = Gio.AppInfoMonitor.get()
        self.monitor.connect("changed", self._on_apps_changed)

    # ------------------------------------------------------------ layout
    def _build_ui(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_border_width(14)
        self.add(root)

        header = Gtk.Box(spacing=10)
        logo = find_asset("nema-56.png")
        if logo:
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_size(logo, 28, 28)
                header.pack_start(Gtk.Image.new_from_pixbuf(pix), False, False, 0)
            except GLib.Error:
                pass
        title = Gtk.Label(label=tr("title"), xalign=0)
        title.get_style_context().add_class("title")
        header.pack_start(title, True, True, 0)
        name = GLib.get_real_name()
        user = Gtk.Label(label=GLib.get_user_name() if name in ("", "Unknown") else name)
        user.get_style_context().add_class("user")
        header.pack_end(user, False, False, 0)
        root.pack_start(header, False, False, 0)

        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text(tr("search"))
        self.search.connect("changed", lambda *_: self.refresh())
        self.search.connect("activate", lambda *_: self._activate_selected())
        root.pack_start(self.search, False, False, 0)

        body = Gtk.Box(spacing=8)
        self.sidebar = Gtk.ListBox()
        self.sidebar.get_style_context().add_class("sidebar")
        self.sidebar.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.sidebar.set_size_request(150, -1)
        self.sidebar.connect("row-selected", self._on_category)
        body.pack_start(self.sidebar, False, False, 0)
        body.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)

        # A virtual list: only the rows on screen are drawn, so hundreds of
        # applications cost no more than a few.
        self.store = Gtk.ListStore(object)
        self.view = Gtk.TreeView(model=self.store)
        self.view.set_headers_visible(False)
        self.view.set_enable_search(False)
        self.view.set_activate_on_single_click(True)
        self.view.set_fixed_height_mode(True)
        self.view.set_show_expanders(False)
        column = Gtk.TreeViewColumn()
        column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        column.set_expand(True)
        icon = Gtk.CellRendererPixbuf()
        icon.set_property("stock-size", Gtk.IconSize.DND)
        icon.set_padding(6, 6)
        column.pack_start(icon, False)
        column.set_cell_data_func(icon, self._icon_data)
        text = Gtk.CellRendererText()
        text.set_property("ellipsize", Pango.EllipsizeMode.END)
        column.pack_start(text, True)
        column.set_cell_data_func(text, self._text_data)
        star = Gtk.CellRendererText()
        star.set_padding(8, 0)
        column.pack_start(star, False)
        column.set_cell_data_func(star, self._star_data)
        self.view.append_column(column)
        self.selection = self.view.get_selection()
        self.selection.set_mode(Gtk.SelectionMode.SINGLE)
        self.selection.set_select_function(lambda _s, model, path, _cur: model[path][0].kind != "hint")
        self.view.connect("row-activated", lambda _v, path, _c: self._activate(self.store[path][0]))
        self.view.connect("button-press-event", self._on_list_click)

        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroller.add(self.view)
        body.pack_start(self.scroller, True, True, 0)
        root.pack_start(body, True, True, 0)

        bar = Gtk.Box(spacing=2)
        theme = Gtk.IconTheme.get_default()
        for action, icon_name, danger in (("lock", "system-lock-screen-symbolic", False),
                                          ("suspend", "system-suspend-symbolic", False),
                                          ("logout", "system-log-out-symbolic", False),
                                          ("reboot", "system-reboot-symbolic", True),
                                          ("poweroff", "system-shutdown-symbolic", True)):
            if theme.has_icon(icon_name):
                button = Gtk.Button.new_from_icon_name(icon_name, Gtk.IconSize.LARGE_TOOLBAR)
            else:
                button = Gtk.Button(label=tr(action))
            button.set_tooltip_text(tr(action))
            button.set_relief(Gtk.ReliefStyle.NONE)
            ctx = button.get_style_context()
            ctx.add_class("power")
            if danger:
                ctx.add_class("danger")
            button.connect("clicked", lambda _b, a=action: self._power(a))
            bar.pack_start(button, False, False, 0)
        root.pack_start(Gtk.Separator(), False, False, 0)
        root.pack_start(bar, False, False, 0)

    # Cell renderers read the Row object stored in the model.
    def _icon_data(self, _col, cell, model, it, _data):
        row = model[it][0]
        cell.set_property("gicon", row.gicon or _FALLBACK_ICON)
        cell.set_property("visible", row.kind != "hint")

    def _text_data(self, _col, cell, model, it, _data):
        row = model[it][0]
        title = GLib.markup_escape_text(row.title)
        if row.subtitle:
            markup = '%s\n<span size="small" alpha="65%%">%s</span>' % (
                title, GLib.markup_escape_text(row.subtitle))
        else:
            markup = title
        cell.set_property("markup", markup)

    def _star_data(self, _col, cell, model, it, _data):
        row = model[it][0]
        favorite = row.kind == "app" and row.item.id in self._fav_set
        cell.set_property("text", "★" if favorite else "")

    def _populate(self):
        """(Re)read the installed applications from the .desktop files."""
        items = []
        for app in Gio.AppInfo.get_all():
            try:
                if app.should_show() and app.get_display_name():
                    items.append((make_item(app), app))
            except Exception as exc:
                log("skipping an application entry: %r" % (exc,))
        items.sort(key=lambda pair: pair[0].name_n)
        self.apps = [Row("app", item, app, item.name, app.get_description() or "",
                         app.get_icon()) for item, app in items]
        self.by_id = {row.item.id: row for row in self.apps}

    def _resolve_favorites(self):
        if self.state.favorites is None:
            self.state.favorites = resolve_default_favorites(list(self.by_id))
            self.state.save()
        self._fav_set = set(self.state.favorite_ids())

    def _build_sidebar(self, keep=None):
        for child in self.sidebar.get_children():
            self.sidebar.remove(child)
        present = {row.item.category for row in self.apps}
        keys = ["fav", "recent", "all"] + [c for c in CATEGORY_ORDER if c in present]
        if "Other" in present:
            keys.append("Other")
        self.sidebar_rows = {}
        for key in keys:
            row = Gtk.ListBoxRow()
            row.key = key
            row.add(Gtk.Label(label=tr(key), xalign=0))
            row.show_all()
            self.sidebar.add(row)
            self.sidebar_rows[key] = row
        self.cat = keep if keep in self.sidebar_rows else ("fav" if self._fav_set else "all")
        self.sidebar.select_row(self.sidebar_rows[self.cat])

    # --------------------------------------------------------- filtering
    def refresh(self):
        q = self.search.get_text().strip()
        self.query = q
        top, bottom = [], []
        if q:
            tokens = tokenize(q)
            scored = []
            for row in self.apps:
                s = match_score(row.item, tokens)
                if s:
                    scored.append((s + min(self.state.count(row.item.id), 20) * 3, row))
            scored.sort(key=lambda t: (-t[0], t[1].item.name_n))
            rows = [r for _, r in scored][:100]
            result = calculate(q)
            if result is not None:
                self.calc_row.title = "= " + result
                self.calc_row.result = result
                top.append(self.calc_row)
            self.run_row.title = tr("run") + q
            self.run_row.command = q
            bottom.append(self.run_row)
        else:
            cat = self.cat
            if cat == "fav":
                rows = [self.by_id[i] for i in self.state.favorite_ids() if i in self.by_id]
            elif cat == "recent":
                rows = [self.by_id[i] for i in self.state.recent_ids(self.by_id)]
            elif cat == "all":
                rows = self.apps
            else:
                rows = [r for r in self.apps if r.item.category == cat]
            if not rows and cat in ("fav", "recent"):
                self.hint_row.title, _, self.hint_row.subtitle = \
                    tr("no_fav" if cat == "fav" else "no_recent").partition("\n")
                bottom.append(self.hint_row)

        self.store.clear()
        for row in top + rows + bottom:
            self.store.append([row])
        self.scroller.get_vadjustment().set_value(0)
        self._select_index(0)

    def _select_index(self, index):
        count = len(self.store)
        if not count:
            return
        index = max(0, min(count - 1, index))
        path = Gtk.TreePath.new_from_indices([index])
        if self.store[path][0].kind == "hint":
            return
        self.selection.select_path(path)
        self.view.scroll_to_cell(path, None, False, 0, 0)

    def _selected_index(self):
        model, it = self.selection.get_selected()
        return model.get_path(it).get_indices()[0] if it else -1

    def _on_category(self, _box, row):
        if row is None:
            return
        self.cat = row.key
        if self.query:
            self.search.set_text("")     # this refreshes the list
        else:
            self.refresh()

    def _on_apps_changed(self, *_):
        if not self._reload_id:           # debounce bursts of changes
            self._reload_id = GLib.timeout_add(1500, self._reload_apps)

    def _reload_apps(self):
        self._reload_id = 0
        try:
            self._populate()
            self._resolve_favorites()
            self._build_sidebar(keep=self.cat)
            if self.get_visible():
                self.refresh()
        except Exception as exc:
            log("reloading applications failed: %r" % (exc,))
        return False

    # ----------------------------------------------------------- actions
    def _launch(self, row):
        ctx = Gdk.Display.get_default().get_app_launch_context()
        try:
            row.app.launch([], ctx)
        except GLib.Error as exc:
            notify("Nema Start", "%s: %s" % (row.item.name, exc.message))
            return
        self.state.record_launch(row.item.id)
        self.hide_menu()

    def _launch_admin(self, filename):
        """Run with administrator rights (nema-admin asks polkit for the password)."""
        self.hide_menu()
        try:
            subprocess.Popen(["nema-admin", "app", filename], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError as exc:
            notify("Nema Start", str(exc))

    def _activate(self, row):
        if row is None:
            return
        if row.kind == "app":
            self._launch(row)
        elif row.kind == "calc":
            clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clip.set_text(row.result, -1)
            clip.store()
            self.hide_menu()
        elif row.kind == "run":
            try:
                subprocess.Popen(["sh", "-c", row.command], start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            except OSError as exc:
                notify("Nema Start", str(exc))
            self.hide_menu()

    def _activate_selected(self):
        index = self._selected_index()
        if index >= 0:
            self._activate(self.store[index][0])

    def _power(self, action):
        commands = power.plan(action)
        if not commands:
            self._power_error(action, power.missing_message(action))
            return
        if power.needs_confirm(action) and not self._confirm(action):
            return
        self.hide_menu()
        PowerJob(self.app, action, commands, self._power_error).start()

    def _confirm(self, action):
        self._release_input()
        self.menu_open = True
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, destroy_with_parent=True,
                                   message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.NONE, text=tr(action) + "?")
        dialog.set_title(tr("title"))
        dialog.set_keep_above(True)
        dialog.add_button(tr("cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr(action), Gtk.ResponseType.YES)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        answer = dialog.run()
        dialog.destroy()
        self.menu_open = False
        if answer != Gtk.ResponseType.YES:
            self._grab_input()
            return False
        return True

    def _power_error(self, action, message):
        log("power action %s failed: %s" % (action, message.replace("\n", " ")))
        self.hide_menu()
        dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR,
                                   buttons=Gtk.ButtonsType.CLOSE,
                                   text=tr("power_failed") % tr(action),
                                   secondary_text=message)
        dialog.set_title(tr("title"))
        dialog.set_keep_above(True)
        dialog.set_position(Gtk.WindowPosition.CENTER)
        self.app.job_started()
        dialog.run()
        dialog.destroy()
        self.app.job_finished()

    # ------------------------------------------------------------ events
    def _on_list_click(self, view, event):
        if event.button != 3:
            return False
        info = view.get_path_at_pos(int(event.x), int(event.y))
        if info is None:
            return False
        row = self.store[info[0]][0]
        if row.kind != "app":
            return False
        self.selection.select_path(info[0])
        menu = Gtk.Menu()
        is_fav = row.item.id in self._fav_set
        entry = Gtk.MenuItem(label=tr("del_fav" if is_fav else "add_fav"))
        entry.connect("activate", lambda *_: self._toggle_favorite(row))
        menu.append(entry)
        filename = getattr(row.app, "get_filename", lambda: None)()
        if filename and shutil.which("nema-admin"):
            admin = Gtk.MenuItem(label=tr("admin"))
            admin.connect("activate", lambda *_: self._launch_admin(filename))
            menu.append(admin)
        menu.show_all()
        self.menu_open = True
        self._release_input()          # the context menu needs the input for itself
        menu.connect("hide", lambda *_: GLib.timeout_add(200, self._menu_closed))
        menu.popup_at_pointer(event)
        return True

    def _toggle_favorite(self, row):
        self.state.toggle_favorite(row.item.id)
        self._fav_set = set(self.state.favorite_ids())
        if self.cat == "fav" and not self.query:
            self.refresh()
        else:
            self.view.queue_draw()

    def _menu_closed(self):
        self.menu_open = False
        if self.get_visible():
            self._grab_input()
        return False

    def _on_key(self, _win, event):
        key = event.keyval
        state = event.state & Gtk.accelerator_get_default_mod_mask()
        # The same shortcuts that open Nema Start close it again.
        if ((key == Gdk.KEY_F1 and state == Gdk.ModifierType.MOD1_MASK)
                or (key == Gdk.KEY_Escape and state == Gdk.ModifierType.CONTROL_MASK)):
            self.hide_menu()
            return True
        if key == Gdk.KEY_Escape:
            if self.search.get_text():
                self.search.set_text("")
            else:
                self.hide_menu()
            return True
        if key in (Gdk.KEY_Down, Gdk.KEY_Up):
            self._select_index(self._selected_index() + (1 if key == Gdk.KEY_Down else -1))
            return True
        if key in (Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            self._select_index(self._selected_index() + (8 if key == Gdk.KEY_Page_Down else -8))
            return True
        return False

    def _grab_input(self):
        """Catch clicks outside the window (IceWM does not move focus on a desktop click)
        and make sure that the keyboard reaches the search box."""
        gdk_window = self.get_window()
        if gdk_window is None or not self.get_visible():
            return False
        seat = Gdk.Display.get_default().get_default_seat()
        status = seat.grab(gdk_window, Gdk.SeatCapabilities.ALL, True, None, None, None)
        if status != Gdk.GrabStatus.SUCCESS:
            log("input grab failed: %s" % status)
        return False

    def _release_input(self):
        try:
            Gdk.Display.get_default().get_default_seat().ungrab()
        except Exception:
            pass

    def _on_button(self, _win, event):
        if self.menu_open:
            return False
        x, y = self.get_position()
        width, height = self.get_size()
        if not (x <= event.x_root < x + width and y <= event.y_root < y + height):
            self.hide_menu()
            return True
        return False

    def _on_active(self, *_):
        if not self.is_active() and self.get_visible() and not self.menu_open:
            GLib.timeout_add(150, self._hide_if_inactive)

    def _hide_if_inactive(self):
        if self.get_visible() and not self.is_active() and not self.menu_open:
            self.hide_menu()
        return False

    # ------------------------------------------------------ show / hide
    def _monitor(self):
        display = Gdk.Display.get_default()
        try:
            _screen, x, y = display.get_default_seat().get_pointer().get_position()
            mon = display.get_monitor_at_point(x, y)
        except Exception:
            mon = None
        return mon or display.get_primary_monitor() or display.get_monitor(0)

    def _place(self):
        mon = self._monitor()
        area, geo = mon.get_workarea(), mon.get_geometry()
        width = max(320, min(self.WIDTH, area.width - 16))
        height = max(320, min(self.HEIGHT, area.height - 16))
        self.set_size_request(width, height)
        self.resize(width, height)
        x = area.x + 8
        if area.y > geo.y:      # taskbar at the top
            y = area.y + 8
        else:                   # taskbar at the bottom (default)
            y = area.y + area.height - height - 8
        self.move(x, y)

    def show_menu(self):
        self.search.set_text("")
        self.cat = "fav" if self._fav_set else "all"
        row = self.sidebar_rows.get(self.cat)
        if row is not None:
            self.sidebar.select_row(row)
        self.refresh()
        try:
            self._place()
        except Exception as exc:
            log("could not place the window: %r" % (exc,))
        self.show_all()
        self.present()
        gdk_window = self.get_window()
        if gdk_window is not None:
            gdk_window.focus(Gdk.CURRENT_TIME)
        self.search.grab_focus()
        GLib.timeout_add(60, self._grab_input)

    def hide_menu(self):
        self._release_input()
        self.hide()
        self.app.window_hidden()


class NemaStart(Gtk.Application):
    def __init__(self, cmd, lock_fd):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.cmd = cmd
        self.lock_fd = lock_fd          # held for the whole life of the process
        self.win = None
        self.resident = False
        self.server = None
        self.jobs = 0                   # running power actions or dialogs

    def job_started(self):
        self.jobs += 1

    def job_finished(self):
        self.jobs = max(0, self.jobs - 1)
        if not self.jobs and not self.resident and self.win is not None \
                and not self.win.get_visible():
            self.fast_exit()

    def do_startup(self):
        Gtk.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._listen()
        ipc.write_pid()

    def _listen(self):
        path = ipc.sock_path()
        try:
            os.unlink(path)                      # we hold the lock: it is stale
        except OSError:
            pass
        try:
            self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.server.bind(path)
            os.chmod(path, 0o600)
            self.server.listen(8)
            self.server.setblocking(False)
            GLib.io_add_watch(self.server.fileno(), GLib.IO_IN, self._on_connection)
        except OSError as exc:
            log("no control socket: %s" % exc)
            self.server = None

    def _on_connection(self, _fd, _cond):
        try:
            conn, _ = self.server.accept()
        except OSError:
            return True
        try:
            conn.settimeout(0.5)
            cmd = conn.recv(64).decode(errors="replace").strip()
            conn.sendall(b"ok\n")
        except OSError:
            cmd = ""
        finally:
            conn.close()
        if cmd:
            self.dispatch(cmd)
        return True

    def do_activate(self):
        self.dispatch(self.cmd)

    def fast_exit(self):
        """Leave at once; GTK's own shutdown can take over a second."""
        ipc.remove_runtime_files()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)

    def dispatch(self, cmd):
        try:
            self._dispatch(cmd)
        except Exception as exc:                 # a bug must never take the menu down
            log("error while handling %s: %r" % (cmd, exc))

    def _dispatch(self, cmd):
        if cmd == "--quit":
            self.fast_exit()
        if cmd == "--daemon" and not self.resident:
            self.resident = True
            self.hold()
        if self.win is None and cmd != "--hide":
            self.win = StartWindow(self)
        if self.win is None:
            if not self.resident:
                self.fast_exit()
            return
        if cmd == "--daemon":
            return
        visible = self.win.get_visible()
        if cmd == "--show" or (cmd == "--toggle" and not visible):
            self.win.show_menu()
        elif visible:
            self.win.hide_menu()

    def window_hidden(self):
        if not self.resident and not self.jobs:
            self.fast_exit()


def run(cmd, lock_fd):
    def excepthook(kind, value, trace):
        log("uncaught %s: %s" % (kind.__name__, value))
        sys.__excepthook__(kind, value, trace)
    sys.excepthook = excepthook
    try:  # name the process "nema-start" so that pgrep/killall find it
        ctypes.CDLL(None).prctl(15, b"nema-start", 0, 0, 0)
    except Exception:
        pass
    if AR:  # do not depend on GTK's translation files to get right-to-left layout
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
    GLib.set_prgname("nema-start")
    GLib.set_application_name("Nema Start")
    return NemaStart(cmd, lock_fd).run([sys.argv[0]])
