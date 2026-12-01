#!/bin/bash
# Double-click to start the Campus Timetable app (macOS).
# Keep the window that opens; close it to stop the app.
cd "$(dirname "$0")" || exit 1

if [ ! -x .venv/bin/python ] || ! ./.venv/bin/python -c "import streamlit, pandas, plotly" 2>/dev/null; then
  echo "First-time setup: installing libraries (about 1 minute)..."
  python3 -m venv .venv || { echo "Python 3 is not installed. Get it from python.org, then try again."; read -r; exit 1; }
  ./.venv/bin/python -m pip install -q -r requirements.txt || { echo "Install failed - check your internet and try again."; read -r; exit 1; }
fi

# use the first free port from 8501 (an older copy of the app may still be running)
PORT=8501
while lsof -iTCP:$PORT -sTCP:LISTEN >/dev/null 2>&1; do PORT=$((PORT + 1)); done

echo "Starting the app... your browser will open at http://localhost:$PORT"
./.venv/bin/python -m streamlit run dashboard/app.py --server.headless true --server.port $PORT &
APP=$!
for i in $(seq 1 30); do
  sleep 1
  curl -s -o /dev/null "http://localhost:$PORT" && break
done
open "http://localhost:$PORT"
echo "App is running. Close this window to stop it."
wait $APP
echo "The app stopped. Press Enter to close."; read -r
