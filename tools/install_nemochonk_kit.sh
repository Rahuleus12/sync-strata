#!/usr/bin/env bash
# Put the NemoChonk (Mistral 5 Nano) engine kit (made by tools/build_nemochonk_kit.sh) into an installed Sync-Strata (Linux).
#
#   tools/install_nemochonk_kit.sh [--app <app dir>] [--kit <kit dir>]
#
#   --app   the installed app (default: ~/.local/share/SyncStrata/app; a staged bundle such as build/desktop-unified/app works too)
#   --kit   default: build/kit-linux-nemochonk in this checkout
#
# The kit goes to <app>/engine-nemochonk (the one there before is kept as engine-nemochonk.prev).  The launcher finds it there
# (sync_home.py's nemochonk_kit) and starts NemoChonk models on it (sync_launch.py's nemochonk_up).  Nothing else of the app is
# changed: its Qwen/Inkling engine, serve and launcher stay as they are.  The kit's serve runs under the app's python, which
# needs zstandard (upstream's .strata manifest reader): the script says so when it is missing and, with the app's pip, installs it.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="$HOME/.local/share/SyncStrata/app"
KIT="$HERE/build/kit-linux-nemochonk"
while [ $# -gt 0 ]; do
  case "$1" in
    --app) APP="$2"; shift ;;
    --kit) KIT="$2"; shift ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

[ -x "$KIT/bin/strata-nemochonk" ] && [ -x "$KIT/bin/ncx" ] && [ -f "$KIT/serve/serve/server.py" ] && [ -d "$KIT/serve/strata_control" ] \
  || { echo "no kit at $KIT (run tools/build_nemochonk_kit.sh)" >&2; exit 1; }
[ -d "$APP/launcher" ] || { echo "no Sync-Strata app at $APP (--app <dir>)" >&2; exit 1; }

DST="$APP/engine-nemochonk"
rm -rf "$DST.new"
cp -a "$KIT" "$DST.new"
if [ -d "$DST" ]; then rm -rf "$DST.prev"; mv "$DST" "$DST.prev"; fi
mv "$DST.new" "$DST"
echo "kit installed: $DST ($(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$DST/BUILD.json" 2>/dev/null || echo '?'))"

# the kit's serve reads the .strata manifest with zstandard: the app's python (SYNC_PYTHON) must have it
PY="${SYNC_PYTHON:-$APP/python/bin/python3}"
if [ -x "$PY" ]; then
  if ! "$PY" -c "import zstandard" >/dev/null 2>&1; then
    echo "installing zstandard into the app's python ($PY)..." >&2
    "$PY" -m pip install --no-deps --disable-pip-version-check "zstandard==0.25.0"
  fi
  "$PY" -c "import zstandard; print('zstandard', zstandard.__version__, 'ok')"
else
  echo "note: no bundled python at $PY; the serve needs zstandard in whatever python runs it" >&2
fi
