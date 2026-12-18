#!/bin/bash
# Integration test of the real window, on a virtual X server, with 400 fake apps.
# Needs: Xvfb, xdotool, python3-gi + GTK 3. Skips itself when they are missing.
set -u
cd "$(dirname "$0")/.."

for tool in Xvfb xdotool; do
    command -v "$tool" >/dev/null || { echo "SKIP: $tool is not installed"; exit 0; }
done
python3 -c "import gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk" 2>/dev/null \
    || { echo "SKIP: GTK 3 for Python is not installed"; exit 0; }

T="$(mktemp -d)"
export HOME="$T/home" XDG_RUNTIME_DIR="$T/run" XDG_DATA_HOME="$T/data" XDG_CACHE_HOME="$T/cache" \
       XDG_STATE_HOME="$T/state" XDG_CONFIG_HOME="$T/config" LANG=C.UTF-8 DISPLAY=:98 NO_AT_BRIDGE=1
export XDG_DATA_DIRS="$T/data:/usr/share"
mkdir -p "$HOME" "$XDG_RUNTIME_DIR" "$XDG_DATA_HOME/applications" "$XDG_STATE_HOME/nema"
chmod 700 "$XDG_RUNTIME_DIR"
NS=./bin/nema-start
APPS="$XDG_DATA_HOME/applications"

PASS=0; FAIL=0
ok()    { PASS=$((PASS + 1)); echo "  ok   $1"; }
bad()   { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }
vis()   { xdotool search --onlyvisible --name '^Nema Start$' >/dev/null 2>&1; }
wait_vis()    { for _ in $(seq 1 200); do vis && return 0; sleep 0.02; done; return 1; }
wait_hidden() { for _ in $(seq 1 100); do vis || return 0; sleep 0.02; done; return 1; }
wait_file()   { for _ in $(seq 1 150); do [ -e "$1" ] && return 0; sleep 0.02; done; return 1; }
alive()  { [ -r "/proc/$1/status" ] && ! grep -q '^State:[[:space:]]*Z' "/proc/$1/status"; }
nema_pids() { pgrep -u "$(id -u)" -x nema-start | wc -l; }
ms()     { echo $(( ($(date +%s%N) - $1) / 1000000 )); }
rss()    { awk '/VmRSS/ {printf "%d", $2 / 1024}' "/proc/$1/status"; }
cleanup() {
    pkill -u "$(id -u)" -x nema-start 2>/dev/null
    pkill -f "Xvfb :98" 2>/dev/null
    rm -rf "$T"
}
trap cleanup EXIT

# 400 fake applications, a few Arabic ones, and one that leaves a marker file.
for i in $(seq 1 400); do
    printf '[Desktop Entry]\nType=Application\nName=Sample App %s\nComment=Fake application number %s\nCategories=Utility;\nExec=true\n' \
        "$i" "$i" > "$APPS/sample$i.desktop"
done
printf '[Desktop Entry]\nType=Application\nName=المتصفح\nCategories=Network;\nExec=true\n' > "$APPS/arabic.desktop"
printf '[Desktop Entry]\nType=Application\nName=Zebra Marker\nCategories=Utility;\nExec=touch %s/marker1\n' "$T" > "$APPS/zebra.desktop"

setsid nohup Xvfb :98 -screen 0 1280x720x24 >/dev/null 2>&1 &
for _ in $(seq 1 100); do xdotool getdisplaygeometry >/dev/null 2>&1 && break; sleep 0.05; done

echo "command line"
check "--version prints the version" "$NS --version | grep -q '^Nema Start '"
check "an unknown option exits with 2" "$NS --bogus 2>/dev/null; [ \$? -eq 2 ]"
check "--hide with nothing running is harmless" "$NS --hide; [ \$? -eq 0 ]"
check "--quit with nothing running is harmless" "$NS --quit; [ \$? -eq 0 ]"

echo "on demand (not kept in memory)"
start=$(date +%s%N); $NS --show & P=$!
if wait_vis; then ok "opens ($(ms "$start") ms from a cold start, 400 apps)"; else bad "does not open"; fi
sleep 0.4
xdotool type --delay 30 "zebra"; sleep 0.3; xdotool key Return
check "Enter launches the selected app" "wait_file '$T/marker1'"
check "the menu closes after launching" "wait_hidden"
wait "$P" 2>/dev/null
check "the process exits when it is closed" "! alive $P"
check "no socket or pid file is left behind" "[ -z \"\$(ls $XDG_RUNTIME_DIR | grep -v lock)\" ]"
check "the launch is remembered" "grep -q zebra '$XDG_STATE_HOME/nema/start.json'"

echo "kept in memory"
$NS --daemon & D=$!
for _ in $(seq 1 100); do [ -S "$XDG_RUNTIME_DIR/nema-start-$(id -u).sock" ] && break; sleep 0.05; done
sleep 1.5
echo "       resident memory: $(rss $D) MB RSS with 400 apps (mostly shared GTK libraries)"
start=$(date +%s%N); $NS; wait_vis && ok "opens ($(ms "$start") ms including the client start)" || bad "does not open"
sleep 0.3
$NS; check "a second call closes it (toggle)" "wait_hidden"
$NS --show; wait_vis; sleep 0.3
xdotool key Escape; check "Escape closes it" "wait_hidden"
$NS --show; wait_vis; sleep 0.3
xdotool type --delay 30 "xyz"; sleep 0.2; xdotool key Escape; sleep 0.2
check "the first Escape only clears the search" "vis"
xdotool key Escape; check "the second Escape closes it" "wait_hidden"
$NS --show; wait_vis; sleep 0.3
xdotool mousemove 1000 300 click 1; check "a click outside closes it" "wait_hidden"
$NS --show; wait_vis; sleep 0.3
xdotool mousemove 100 300 click 1; sleep 0.3
check "a click inside does not close it" "vis"
$NS --hide
check "--hide closes it" "wait_hidden"

echo "installing an app while it runs"
printf '[Desktop Entry]\nType=Application\nName=Newcomer Tool\nCategories=Utility;\nExec=touch %s/marker2\n' "$T" > "$APPS/newcomer.desktop"
sleep 3.5
$NS --show; wait_vis; sleep 0.3
xdotool type --delay 30 "newcomer"; sleep 0.3; xdotool key Return
check "the new app is found without a restart" "wait_file '$T/marker2'"
wait_hidden

echo "failures"
$NS --hide; wait_hidden
kill -STOP "$D"                      # the resident instance freezes
start=$(date +%s%N); $NS --show & N=$!
if wait_vis; then ok "a frozen instance is replaced ($(ms "$start") ms)"; else bad "a frozen instance blocks the menu"; fi
wait "$D" 2>/dev/null
check "the frozen instance is gone" "! alive $D"
check "exactly one instance runs" "[ \$(nema_pids) -eq 1 ] || { pgrep -u \$(id -u) -a nema-start >&2; false; }"
kill -9 "$N"; wait "$N" 2>/dev/null; sleep 0.3
$NS --show & N=$!
check "it recovers after a crash (stale socket)" "wait_vis"
kill -9 "$N"; wait "$N" 2>/dev/null; sleep 0.3

for _ in 1 2 3 4 5 6; do $NS --show & done
sleep 3
check "six simultaneous starts leave one instance" "[ \$(nema_pids) -eq 1 ]"
check "and it is open" "vis"
$NS --quit; sleep 0.5
check "--quit stops it" "[ \$(nema_pids) -eq 0 ]"

echo "damaged state"
printf '{ this is not json' > "$XDG_STATE_HOME/nema/start.json"
$NS --show & N=$!
check "a corrupt state file does not stop it" "wait_vis"
kill -9 "$N"; wait "$N" 2>/dev/null

echo
echo "passed: $PASS   failed: $FAIL"
if [ "$FAIL" -ne 0 ] && [ -r "$XDG_CACHE_HOME/nema/start.log" ]; then
    echo "--- start.log"; tail -n 15 "$XDG_CACHE_HOME/nema/start.log"
fi
[ "$FAIL" -eq 0 ]
