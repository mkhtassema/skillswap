"""Fill the database with demo data:  python manage.py seed_demo  [--reset]"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core import services
from core.models import (
    Category, Complaint, Lesson, Location, Message, Review, Skill, User, UserSkill, WalletTransaction,
)

CATALOGUE = [
    (("Programming", "Программирование", "Бағдарламалау"), [
        ("Python", "Python", "Python", "code-xml", "Basics of Python, scripts, small projects"),
        ("Web development", "Веб-разработка", "Веб-әзірлеу", "globe", "HTML, CSS, JavaScript, Django"),
        ("Databases & SQL", "Базы данных и SQL", "Деректер қоры және SQL", "database", "ER diagrams, SQL queries"),
    ]),
    (("Languages", "Языки", "Тілдер"), [
        ("English", "Английский язык", "Ағылшын тілі", "languages", "Speaking practice, IELTS basics"),
        ("Kazakh language", "Казахский язык", "Қазақ тілі", "languages", "Conversation and grammar"),
        ("Russian language", "Русский язык", "Орыс тілі", "languages", "Conversation and writing"),
    ]),
    (("Creative", "Творчество", "Шығармашылық"), [
        ("Guitar", "Гитара", "Гитара", "guitar", "Chords and first songs"),
        ("Dombra", "Домбыра", "Домбыра", "music", "Traditional kuys for beginners"),
        ("Graphic design", "Графический дизайн", "Графикалық дизайн", "palette", "Figma, posters, branding"),
        ("Photography", "Фотография", "Фотография", "camera", "Light, composition, editing"),
    ]),
    (("Academic", "Учёба", "Оқу"), [
        ("Calculus", "Математический анализ", "Математикалық талдау", "ruler", "Limits, derivatives, integrals"),
        ("Public speaking", "Публичные выступления", "Көпшілік алдында сөйлеу", "mic", "Presentations and pitching"),
        ("Excel", "Excel", "Excel", "sheet", "Formulas and pivot tables"),
    ]),
]

from core.places import DEMO_PLACES as PLACES  # (name, address, description) x (en, ru, kk) + coordinates

USERS = [
    # username, first, last, email, university, bio, role, skills [(skill_en, level, text)]
    ("admin", "", "", "admin@skillswap.test", "", "", "admin", []),  # shown as "System administrator" in every language
    ("moderator", "Mira", "Moderova", "moderator@skillswap.test", "", "", "moderator", []),
    ("aruzhan", "Aruzhan", "Sadykova", "aruzhan@skillswap.test", "KBTU", "Wants to learn Python, can teach Kazakh and Excel.", "student",
     [("Kazakh language", "advanced", "Native speaker, patient with beginners"), ("Excel", "intermediate", "Formulas and tables for coursework")]),
    ("damir", "Damir", "Omarov", "damir@skillswap.test", "KBTU", "Third-year CS student. I love explaining code.", "student",
     [("Python", "advanced", "From zero to your first project"), ("Databases & SQL", "intermediate", "ER diagrams and SQL queries"),
      ("Guitar", "beginner", "Basic chords")]),
    ("aigerim", "Aigerim", "Nurlanova", "aigerim@skillswap.test", "Al-Farabi KazNU", "English teacher in training.", "student",
     [("English", "advanced", "Speaking club style lessons"), ("Public speaking", "intermediate", "Pitching and presentations")]),
    ("nurlan", "Nurlan", "Bekov", "nurlan@skillswap.test", "KBTU", "Musician and designer.", "student",
     [("Dombra", "intermediate", "Kuys for beginners"), ("Graphic design", "advanced", "Figma and posters")]),
    ("madina", "Madina", "Karimova", "madina@skillswap.test", "Al-Farabi KazNU", "Math tutor.", "student",
     [("Calculus", "advanced", "Limits and derivatives"), ("Russian language", "advanced", "Writing and speaking")]),
]


class Command(BaseCommand):
    help = "Create demo users, skills, places and a few lessons"

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="delete all data first")

    @transaction.atomic
    def handle(self, *args, **opts):
        if opts["reset"]:
            for m in (Complaint, Review, Message, Lesson, UserSkill, Skill, Category, Location):
                m.objects.all().delete()
            User.objects.all().delete()
        elif User.objects.exists():
            self.stdout.write("Database already has users. Use --reset to rebuild the demo data.")
            return

        skills = {}
        for (cn, cr, ck), items in CATALOGUE:
            cat = Category.objects.create(name_en=cn, name_ru=cr, name_kk=ck)
            for en, ru, kk, icon, desc in items:
                skills[en] = Skill.objects.create(category=cat, name_en=en, name_ru=ru, name_kk=kk, icon=icon, description=desc)

        locs = [Location.objects.create(**{f"{f}_{l}": v for f, vals in p["text"].items() for l, v in zip(("en", "ru", "kk"), vals)},
                                        latitude=p["lat"], longitude=p["lng"]) for p in PLACES]

        users = {}
        for username, first, last, email, uni, bio, role, offered in USERS:
            pwd = "admin12345" if role == "admin" else "demo12345"
            u = User(username=username, first_name=first, last_name=last, email=email, university=uni, bio=bio, role=role)
            u.set_password(pwd)
            u.save()
            services.create_wallet_with_bonus(u)
            for skill_en, level, text in offered:
                UserSkill.objects.create(user=u, skill=skills[skill_en], level=level, description=text)
            users[username] = u

        # a little history so that ratings / progress / ledger are not empty.
        # Aruzhan keeps her 2 starting hours for the live demo.
        old_demo = settings.DEMO_MODE
        settings.DEMO_MODE = True
        try:
            history = [
                ("nurlan", "aigerim", "English", 1, 5, "Great speaking practice, very friendly!"),
                ("madina", "damir", "Python", 1, 5, "Clear explanations, now I understand loops."),
                ("nurlan", "damir", "Databases & SQL", 1, 4, "Helpful, would like more exercises."),
                ("damir", "nurlan", "Graphic design", 1, 5, "Learned Figma basics in an hour."),
                ("aigerim", "madina", "Calculus", 1, 5, "Derivatives finally make sense."),
            ]
            for i, (learner, mentor, skill, hours, rating, comment) in enumerate(history):
                # learner needs hours: top up through the ledger, like an administrator would
                lw = users[learner].wallet
                lw.refresh_from_db()
                if lw.available < hours:
                    services.adjust_wallet(users[learner], hours, users["admin"], "seed top-up")
                lesson = services.book_lesson(
                    users[learner], users[mentor], skills[skill], hours,
                    timezone.now() + timedelta(days=1, hours=i * 3), locs[i % len(locs)], "")
                services.accept_lesson(lesson.pk, users[mentor])
                services.mark_taught(lesson.pk, users[mentor])
                services.confirm_lesson(lesson.pk, users[learner])
                # move the whole history into the past so that every date looks real
                when = timezone.now() - timedelta(days=7 - i)
                booked, done = when - timedelta(days=2), when + timedelta(hours=2)
                Lesson.objects.filter(pk=lesson.pk).update(
                    scheduled_at=when, created_at=booked, accepted_at=booked + timedelta(hours=3),
                    taught_at=when + timedelta(hours=1), completed_at=done, updated_at=done)
                lesson.transactions.filter(kind=WalletTransaction.RESERVE).update(created_at=booked)
                lesson.transactions.exclude(kind=WalletTransaction.RESERVE).update(created_at=done)
                Review.objects.create(lesson=lesson, author=users[learner], rating=rating, comment=comment)
        finally:
            settings.DEMO_MODE = old_demo
        # welcome bonuses and top-ups happened before the history above
        WalletTransaction.objects.filter(lesson__isnull=True).update(created_at=timezone.now() - timedelta(days=10))

        self.stdout.write(self.style.SUCCESS("Demo data created."))
        self.stdout.write("  admin / admin12345   (administrator)")
        self.stdout.write("  moderator / demo12345")
        self.stdout.write("  aruzhan, damir, aigerim, nurlan, madina / demo12345")
