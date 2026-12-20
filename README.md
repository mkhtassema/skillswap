# SkillSwap — time-based skill exchange for students

## Run
Windows: double-click `run.bat`  |  Linux/macOS: `bash run.sh`
Open http://127.0.0.1:8000

## Logins
- admin / admin12345 (administrator, admin panel at /panel/)
- moderator / demo12345 (catalogue + complaints only)
- aruzhan, damir, aigerim, nurlan, madina / demo12345 (students)

## Demo story
Aruzhan (2 free hours) searches "Python" -> books Damir -> chat -> Damir accepts, uploads material, marks taught
-> Aruzhan confirms -> hour moves to Damir -> switch language EN/RU/KK -> admin panel (ledger, CRUD).
`DEMO_MODE=1` (default) lets the mentor mark a lesson taught before its start time.

## Notes
- Map tiles need internet; markers work offline. Demo places are approximate: replace via /panel/ with your campus.
- Tests: `python manage.py test` (79 tests).

## Features checklist (exam)
- Authentication with full validation (register / login by username or e-mail / logout), profile, mentors and skills.
- Hour wallet with ledger, lessons (book -> accept -> taught -> confirm), chat, materials, reviews, complaints, notifications, progress.
- Online lessons: the mentor adds a Zoom / Meet / Teams / Telegram / Discord / Jitsi link to the lesson (https only, known hosts).
- Search over mentors, skills and places with category, level and rating filters and 6 sort orders.
- Languages: English, Russian, Kazakh (switcher in the header).
- Admin panel `/panel/`: CRUD for users, categories, skills, places; role-based access (administrator / moderator).
