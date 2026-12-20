@echo off
REM One-click start (Windows): double-click run.bat
cd /d "%~dp0"
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
echo Open http://127.0.0.1:8000   (admin / admin12345)
python manage.py runserver 127.0.0.1:8000
