#!/bin/bash
# Starts the backend and the dashboard.
#
#   bash start.sh
#
# The first run installs everything and takes a few minutes. Press Ctrl+C to stop it all.
# To run the serial bridge as well:  SERIAL_PORT=/dev/cu.usbserial-110 bash start.sh

cd "$(dirname "$0")" || exit 1
ROOT="$(pwd)"
VENV="$ROOT/backend/.venv"
PY="$VENV/bin/python"
PIDS=()

say()  { echo "[AirSensePro] $*"; }
fail() { echo; echo "[AirSensePro] $*" >&2; exit 1; }

cleanup() {
  trap - EXIT INT TERM
  echo
  say "Stopping..."
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null; done
  wait 2>/dev/null
}

# "localhost" can mean IPv4 or IPv6, and create_connection tries both
port_in_use() { "$PY" -c "import socket; socket.create_connection(('localhost', $1), 1)" 2>/dev/null; }

# 1. Python packages. The pinned scikit-learn and numpy versions need Python 3.10 to 3.12.
if [ ! -x "$PY" ]; then
  BASE=""
  for candidate in python3.12 python3.11 python3.10 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 &&
       "$candidate" -c 'import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 12))' 2>/dev/null; then
      BASE="$candidate"; break
    fi
  done
  [ -n "$BASE" ] || fail "Python 3.10, 3.11 or 3.12 is needed. On a Mac: brew install python@3.12"
  say "Creating a Python environment with $("$BASE" --version)"
  "$BASE" -m venv "$VENV" || fail "The Python environment could not be created."
fi
if ! cmp -s backend/requirements.txt "$VENV/installed.txt"; then
  say "Installing the backend packages (first run only)"
  "$PY" -m pip install -q --disable-pip-version-check -r backend/requirements.txt -r serial_bridge/requirements.txt ||
    fail "The backend packages could not be installed."
  cp backend/requirements.txt "$VENV/installed.txt"
fi

# 2. Dashboard packages
command -v npm >/dev/null 2>&1 || fail "Node.js 20.19 or newer is needed. On a Mac: brew install node"
if [ ! -d frontend/node_modules/vite ]; then
  say "Installing the dashboard packages (first run only)"
  (cd frontend && npm ci --no-fund --no-audit --loglevel=error) || fail "The dashboard packages could not be installed."
fi

# 3. Settings
[ -f frontend/.env ] || cp frontend/.env.example frontend/.env
[ -f backend/.env ] || say "No backend/.env found, so reports are created but not emailed. See the README."
if [ -f backend/.env ] && grep -qiE '^EMAIL_PROVIDER=smtp' backend/.env && grep -qE '^SMTP_PASSWORD=[[:space:]]*$' backend/.env; then
  say "SMTP_PASSWORD in backend/.env is empty, so reports are created but not emailed."
fi

for port in 8000 5173; do
  if port_in_use "$port"; then fail "Port $port is already in use. Close the other copy of the app first."; fi
done

# 4. Start everything
trap cleanup EXIT
trap 'exit 0' INT TERM

(cd backend && exec "$PY" -m uvicorn app.main:app --port 8000 --log-level warning) &
PIDS+=($!); BACKEND=$!
say "Starting the backend"
until port_in_use 8000; do
  kill -0 "$BACKEND" 2>/dev/null || fail "The backend stopped. The reason is in the lines above."
  sleep 1
done

(cd frontend && exec node node_modules/vite/bin/vite.js --port 5173 --strictPort --logLevel warn) &
PIDS+=($!); FRONTEND=$!
until port_in_use 5173; do
  kill -0 "$FRONTEND" 2>/dev/null || fail "The dashboard stopped. The reason is in the lines above."
  sleep 1
done

say "Dashboard: http://localhost:5173"
say "Press Ctrl+C to stop"
if [ -z "$NO_BROWSER" ]; then
  if command -v open >/dev/null 2>&1; then open http://localhost:5173
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open http://localhost:5173 >/dev/null 2>&1; fi
fi

# Boards are connected in the dashboard, with "Add a device". The serial bridge is for
# running without an open browser tab, and only one of the two can use the port.
if [ -z "$SERIAL_PORT" ]; then
  say 'To connect a board, choose "Add a device" in the dashboard'
fi
WAITING=""
while kill -0 "$BACKEND" 2>/dev/null && kill -0 "$FRONTEND" 2>/dev/null; do
  if [ -n "$SERIAL_PORT" ] && [ -e "$SERIAL_PORT" ]; then
    WAITING=""
    (cd serial_bridge && exec "$PY" serial_bridge.py --port "$SERIAL_PORT" --backend http://localhost:8000) &
    BRIDGE=$!; PIDS+=("$BRIDGE")
    # The bridge keeps retrying a port that is gone, so stop it when the board is unplugged.
    while kill -0 "$BRIDGE" 2>/dev/null && [ -e "$SERIAL_PORT" ] && kill -0 "$BACKEND" 2>/dev/null; do sleep 2; done
    kill "$BRIDGE" 2>/dev/null; wait "$BRIDGE" 2>/dev/null
  elif [ -n "$SERIAL_PORT" ] && [ -z "$WAITING" ]; then
    WAITING=1
    say "Nothing is plugged in at $SERIAL_PORT. The bridge will start when it is."
  fi
  sleep 3
done
fail "The app stopped. The reason is in the lines above."
