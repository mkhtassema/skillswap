#!/usr/bin/env bash
# One-command start (Linux / macOS):  ./run.sh
set -e
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
python3 manage.py migrate
python3 manage.py seed_demo
echo "Open http://127.0.0.1:8000  (admin / admin12345)"
python3 manage.py runserver 127.0.0.1:8000
