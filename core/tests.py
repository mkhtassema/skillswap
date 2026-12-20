import glob
import re
from datetime import timedelta

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import services
from .i18n import LANGS, T, tr
from .models import Category, Complaint, Lesson, Location, Message, Notification, Progress, Skill, User, UserSkill, Wallet
from .search import run_search


def make_user(username, role="student", **kw):
    u = User(username=username, email=f"{username}@t.test", first_name=username.title(), role=role, **kw)
    u.set_password("pass12345!")
    u.save()
    services.create_wallet_with_bonus(u)
    return u


class Base(TestCase):
    def setUp(self):
        cat = Category.objects.create(name_en="Programming", name_ru="Программирование", name_kk="Бағдарламалау")
        self.py = Skill.objects.create(category=cat, name_en="Python", name_ru="Питон", name_kk="Питон")
        self.guitar = Skill.objects.create(category=cat, name_en="Guitar", name_ru="Гитара", name_kk="Гитара")
        self.learner = make_user("aruzhan")
        self.mentor = make_user("damir")
        UserSkill.objects.create(user=self.mentor, skill=self.py)
        self.when = timezone.now() + timedelta(days=1)

    def book(self, hours=1, when=None):
        return services.book_lesson(self.learner, self.mentor, self.py, hours, when or self.when)

    def w(self, user):
        return Wallet.objects.get(user=user)

    def total_hours(self):
        return sum(w.available + w.reserved for w in Wallet.objects.all())


class WalletTests(Base):
    def test_new_user_gets_two_hours_and_ledger_entry(self):
        w = self.w(self.learner)
        self.assertEqual((w.available, w.reserved), (2, 0))
        self.assertEqual(w.transactions.filter(kind="bonus").count(), 1)

    def test_booking_reserves_hours(self):
        lesson = self.book(1)
        w = self.w(self.learner)
        self.assertEqual((w.available, w.reserved), (1, 1))
        self.assertEqual(lesson.status, Lesson.BOOKED)
        self.assertTrue(Notification.objects.filter(user=self.mentor, kind="lesson_booked").exists())

    def test_cannot_book_more_than_available(self):
        with self.assertRaises(services.ServiceError) as cm:
            self.book(3)
        self.assertEqual(cm.exception.key, "err_not_enough_hours")
        self.assertEqual(self.w(self.learner).available, 2)

    def test_cannot_book_twice_with_same_hours(self):
        self.book(2)
        with self.assertRaises(services.ServiceError):
            self.book(1, self.when + timedelta(days=1))

    def test_full_flow_moves_hours_and_updates_progress(self):
        total = self.total_hours()
        lesson = self.book(1)
        services.accept_lesson(lesson.pk, self.mentor)
        services.mark_taught(lesson.pk, self.mentor)
        services.confirm_lesson(lesson.pk, self.learner)
        self.assertEqual((self.w(self.learner).available, self.w(self.learner).reserved), (1, 0))
        self.assertEqual((self.w(self.mentor).available, self.w(self.mentor).reserved), (3, 0))
        p = Progress.objects.get(user=self.learner, skill=self.py)
        self.assertEqual((p.hours_learned, p.lessons_completed), (1, 1))
        self.assertEqual(self.total_hours(), total, "hours are never created or destroyed by a lesson")

    def test_double_confirm_pays_only_once(self):
        lesson = self.book(1)
        services.accept_lesson(lesson.pk, self.mentor)
        services.mark_taught(lesson.pk, self.mentor)
        services.confirm_lesson(lesson.pk, self.learner)
        with self.assertRaises(services.ServiceError):
            services.confirm_lesson(lesson.pk, self.learner)
        self.assertEqual(self.w(self.mentor).available, 3)

    def test_mentor_cannot_confirm_own_lesson(self):
        lesson = self.book(1)
        services.accept_lesson(lesson.pk, self.mentor)
        services.mark_taught(lesson.pk, self.mentor)
        with self.assertRaises(services.ServiceError) as cm:
            services.confirm_lesson(lesson.pk, self.mentor)
        self.assertEqual(cm.exception.key, "err_forbidden")
        self.assertEqual(self.w(self.mentor).available, 2)

    def test_cannot_confirm_before_taught(self):
        lesson = self.book(1)
        services.accept_lesson(lesson.pk, self.mentor)
        with self.assertRaises(services.ServiceError):
            services.confirm_lesson(lesson.pk, self.learner)

    def test_cancel_and_decline_refund(self):
        l1 = self.book(1)
        services.cancel_lesson(l1.pk, self.learner)
        self.assertEqual((self.w(self.learner).available, self.w(self.learner).reserved), (2, 0))
        l2 = self.book(2, self.when + timedelta(days=2))
        services.decline_lesson(l2.pk, self.mentor)
        self.assertEqual((self.w(self.learner).available, self.w(self.learner).reserved), (2, 0))
        with self.assertRaises(services.ServiceError):  # a refunded lesson cannot be refunded again
            services.cancel_lesson(l2.pk, self.learner)
        self.assertEqual(self.w(self.learner).available, 2)

    def test_cannot_book_self_or_past_or_unknown_skill(self):
        with self.assertRaises(services.ServiceError):
            services.book_lesson(self.mentor, self.mentor, self.py, 1, self.when)
        with self.assertRaises(services.ServiceError):
            self.book(1, timezone.now() - timedelta(hours=1))
        with self.assertRaises(services.ServiceError) as cm:
            services.book_lesson(self.learner, self.mentor, self.guitar, 1, self.when)
        self.assertEqual(cm.exception.key, "err_mentor_no_skill")

    def test_mentor_cannot_be_double_booked(self):
        other = make_user("third")
        self.book(2, self.when)
        with self.assertRaises(services.ServiceError) as cm:
            services.book_lesson(other, self.mentor, self.py, 1, self.when + timedelta(minutes=30))
        self.assertEqual(cm.exception.key, "err_mentor_busy")

    @override_settings(DEMO_MODE=False)
    def test_real_mode_blocks_marking_future_lesson_as_taught(self):
        lesson = self.book(1)
        services.accept_lesson(lesson.pk, self.mentor)
        with self.assertRaises(services.ServiceError) as cm:
            services.mark_taught(lesson.pk, self.mentor)
        self.assertEqual(cm.exception.key, "err_too_early")

    def test_dispute_keeps_hours_reserved_then_admin_decides(self):
        admin = make_user("boss", role="admin")
        for resolution, learner_av, mentor_av in (("refund_learner", 2, 2), ("pay_mentor", 1, 3)):
            Wallet.objects.filter(user=self.learner).update(available=2, reserved=0)
            Wallet.objects.filter(user=self.mentor).update(available=2, reserved=0)
            lesson = self.book(1, self.when + timedelta(days=3 if resolution == "pay_mentor" else 1))
            services.accept_lesson(lesson.pk, self.mentor)
            services.mark_taught(lesson.pk, self.mentor)
            services.open_dispute(lesson.pk, self.learner, "mentor never showed up")
            self.assertEqual(self.w(self.learner).reserved, 1)
            c = Complaint.objects.get(lesson=lesson)
            services.resolve_complaint(c.pk, admin, resolution, "decided")
            self.assertEqual((self.w(self.learner).available, self.w(self.mentor).available), (learner_av, mentor_av))
            self.assertEqual(self.w(self.learner).reserved, 0)
            with self.assertRaises(services.ServiceError):
                services.resolve_complaint(c.pk, admin, resolution)

    def test_admin_adjust_cannot_go_negative(self):
        admin = make_user("boss", role="admin")
        services.adjust_wallet(self.learner, 3, admin)
        self.assertEqual(self.w(self.learner).available, 5)
        with self.assertRaises(services.ServiceError):
            services.adjust_wallet(self.learner, -99, admin)

    def test_ledger_is_consistent_with_balances(self):
        lesson = self.book(1)
        services.accept_lesson(lesson.pk, self.mentor)
        services.mark_taught(lesson.pk, self.mentor)
        services.confirm_lesson(lesson.pk, self.learner)
        for user in (self.learner, self.mentor):
            last = self.w(user).transactions.first()
            self.assertEqual((last.balance_after, last.reserved_after), (self.w(user).available, self.w(user).reserved))


class ViewTests(Base):
    def login(self, user):
        c = Client()
        c.force_login(user)
        return c

    def test_registration_creates_wallet_and_logs_in(self):
        c = Client()
        r = c.post(reverse("register"), {
            "username": "newbie", "first_name": "New", "last_name": "Bie", "email": "newbie@t.test",
            "university": "KBTU", "password1": "Str0ng-pass-77", "password2": "Str0ng-pass-77"})
        self.assertRedirects(r, reverse("dashboard"))
        u = User.objects.get(username="newbie")
        self.assertEqual(u.wallet.available, settings.STARTING_HOURS)

    def test_duplicate_email_rejected(self):
        r = Client().post(reverse("register"), {
            "username": "x1", "first_name": "A", "last_name": "B", "email": "ARUZHAN@t.test",
            "password1": "Str0ng-pass-77", "password2": "Str0ng-pass-77"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="x1").exists())

    def test_login_required_pages_redirect_anonymous(self):
        for name in ("dashboard", "wallet", "lessons", "chat_inbox", "progress", "profile", "notifications"):
            r = Client().get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/login/", r["Location"])

    def test_booking_through_the_form(self):
        c = self.login(self.learner)
        when = timezone.localtime(self.when).strftime("%Y-%m-%dT%H:%M")
        r = c.post(reverse("public_profile", args=["damir"]),
                   {"skill": self.py.pk, "hours": 1, "scheduled_at": when, "note": "hi"})
        lesson = Lesson.objects.get()
        self.assertRedirects(r, reverse("lesson_detail", args=[lesson.pk]))
        self.assertEqual(self.w(self.learner).reserved, 1)

    def test_lesson_pages_are_private(self):
        lesson = self.book(1)
        stranger = make_user("stranger")
        c = self.login(stranger)
        self.assertEqual(c.get(reverse("lesson_detail", args=[lesson.pk])).status_code, 403)
        self.assertEqual(c.post(reverse("lesson_action", args=[lesson.pk, "cancel"])).status_code, 302)
        lesson.refresh_from_db()
        self.assertEqual(lesson.status, Lesson.BOOKED)
        self.assertEqual(self.login(self.learner).get(reverse("lesson_detail", args=[lesson.pk])).status_code, 200)

    def test_actions_require_post(self):
        lesson = self.book(1)
        r = self.login(self.mentor).get(reverse("lesson_action", args=[lesson.pk, "accept"]))
        self.assertEqual(r.status_code, 405)

    def test_chat_stores_messages_and_polling(self):
        a, d = self.login(self.learner), self.login(self.mentor)
        r = a.post(reverse("chat_send", args=["damir"]), {"body": "Hi Damir!"}, headers={"X-Requested-With": "fetch"})
        self.assertEqual(r.json()["ok"], True)
        self.assertEqual(Message.objects.get().body, "Hi Damir!")
        self.assertTrue(Notification.objects.filter(user=self.mentor, kind="new_message").exists())
        poll = d.get(reverse("chat_poll", args=["aruzhan"]) + "?after=0").json()
        self.assertEqual([m["body"] for m in poll["messages"]], ["Hi Damir!"])
        self.assertTrue(Message.objects.get().is_read)
        self.assertEqual(a.post(reverse("chat_send", args=["aruzhan"]), {"body": "me"}).status_code, 404)

    def test_chat_is_private_between_two_users(self):
        Message.objects.create(sender=self.learner, recipient=self.mentor, body="secret")
        spy = self.login(make_user("spy"))
        self.assertNotContains(spy.get(reverse("chat_thread", args=["aruzhan"])), "secret")
        self.assertEqual(spy.get(reverse("chat_poll", args=["aruzhan"]) + "?after=0").json()["messages"], [])

    def test_material_upload_validation_and_private_download(self):
        lesson = self.book(1)
        m = self.login(self.mentor)
        good = SimpleUploadedFile("notes.pdf", b"%PDF-1.4 test", content_type="application/pdf")
        m.post(reverse("lesson_material", args=[lesson.pk]), {"title": "Week 1", "file": good})
        self.assertEqual(lesson.materials.count(), 1)
        bad = SimpleUploadedFile("virus.exe", b"MZ", content_type="application/octet-stream")
        m.post(reverse("lesson_material", args=[lesson.pk]), {"title": "bad", "file": bad})
        self.assertEqual(lesson.materials.count(), 1)
        mat = lesson.materials.get()
        self.assertEqual(self.login(self.learner).get(reverse("material_download", args=[mat.pk])).status_code, 200)
        self.assertEqual(self.login(make_user("spy")).get(reverse("material_download", args=[mat.pk])).status_code, 403)
        mat.file.delete()

    def test_language_switch_translates_ui_and_content(self):
        c = Client()
        self.assertContains(c.get(reverse("skills")), "Python")
        c.get(reverse("set_language", args=["ru"]))
        html = c.get(reverse("skills")).content.decode()
        self.assertIn("Чему хочешь научиться?", html)
        self.assertIn("Питон", html)
        c.get(reverse("set_language", args=["kk"]))
        html = c.get(reverse("skills")).content.decode()
        self.assertIn("Не үйренгің келеді?", html)
        self.assertNotIn("What do you want to learn?", html)
        c.get(reverse("set_language", args=["xx"]))  # unknown code is ignored
        self.assertIn("Не үйренгің келеді?", c.get(reverse("skills")).content.decode())

    def test_language_is_remembered_in_profile_and_used_in_notifications(self):
        c = self.login(self.mentor)
        c.get(reverse("set_language", args=["ru"]))
        self.mentor.refresh_from_db()
        self.assertEqual(self.mentor.language, "ru")
        self.book(1)
        html = c.get(reverse("notifications")).content.decode()
        self.assertIn("записался", html)
        self.assertIn("Питон", html)

    def test_error_messages_are_translated(self):
        c = self.login(self.learner)
        c.get(reverse("set_language", args=["kk"]))
        when = timezone.localtime(self.when).strftime("%Y-%m-%dT%H:%M")
        r = c.post(reverse("public_profile", args=["damir"]), {"skill": self.py.pk, "hours": 3, "scheduled_at": when}, follow=True)
        self.assertContains(r, "Сағат жеткіліксіз")


class SearchTests(Base):
    def setUp(self):
        super().setUp()
        self.park = Location.objects.create(name_en="Panfilov Park", name_ru="Парк 28 панфиловцев", name_kk="28 панфиловшылар саябағы",
                                            address_en="Almaty", latitude=43.25, longitude=76.95, description_en="benches")
        self.mentor.university = "KBTU"
        self.mentor.save()

    def test_three_entity_types(self):
        res = run_search("python", "all", "en")
        self.assertEqual(len(res["skills"]), 1)
        self.assertEqual(len(res["mentors"]), 1)  # damir teaches python
        self.assertEqual(len(run_search("panfilov", "all", "en")["places"]), 1)

    def test_case_insensitive_cyrillic_and_cross_language(self):
        self.assertEqual(len(run_search("ПИТОН", "skills", "en")["skills"]), 1)
        self.assertEqual(len(run_search("питон", "skills", "kk")["skills"]), 1)
        self.assertEqual(len(run_search("Бағдарлама", "skills", "ru")["skills"]), 2)  # matches the category of both skills

    def test_all_words_must_match_and_nothing_found(self):
        self.assertEqual(run_search("python kbtu", "mentors", "en")["total"], 1)
        self.assertEqual(run_search("python zzz", "all", "en")["total"], 0)
        self.assertEqual(run_search("   ", "all", "en")["total"], 0)

    def test_places_are_translated(self):
        self.assertEqual(self.park.name("ru"), "Парк 28 панфиловцев")
        self.assertEqual(self.park.address("ru"), "Almaty")  # empty translation falls back to English
        self.assertEqual(len(run_search("панфиловцев", "places", "en")["places"]), 1)  # found in any language
        c = Client()
        c.get(reverse("set_language", args=["kk"]))
        self.assertEqual(c.get(reverse("locations_api")).json()["locations"][0]["name"], "28 панфиловшылар саябағы")
        self.assertContains(c.get(reverse("map")), "28 панфиловшылар саябағы")

    def test_type_filter(self):
        res = run_search("python", "skills", "en")
        self.assertEqual(len(res["mentors"]), 0)

    def test_search_page_renders(self):
        r = Client().get(reverse("search"), {"q": "damir"})
        self.assertContains(r, "Damir")
        self.assertContains(Client().get(reverse("search"), {"q": "qqqq"}), "Nothing found")

    def test_category_filter(self):
        music = Category.objects.create(name_en="Music", name_ru="Музыка", name_kk="Музыка")
        self.guitar.category = music
        self.guitar.save()
        UserSkill.objects.create(user=self.learner, skill=self.guitar, level="beginner")
        res = run_search("", "all", "en", category=music.pk)  # browse by filter, no text
        self.assertEqual([s.pk for _, s, _ in res["skills"]], [self.guitar.pk])
        self.assertEqual([u.pk for _, u, _ in res["mentors"]], [self.learner.pk])
        self.assertEqual(run_search("python", "all", "en", category=music.pk)["total"], 0)

    def test_level_filter_and_places_hidden(self):
        UserSkill.objects.filter(user=self.mentor).update(level="advanced")
        self.assertEqual(len(run_search("python", "all", "en", level="advanced")["mentors"]), 1)
        res = run_search("python", "all", "en", level="beginner")
        self.assertEqual((len(res["mentors"]), len(res["skills"])), (0, 0))
        self.assertEqual(run_search("panfilov", "all", "en", level="advanced")["places"], [])

    def test_bad_filter_values_are_ignored(self):
        r = Client().get(reverse("search"), {"q": "python", "category": "abc", "level": "god", "type": "zzz"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Damir")

    def test_search_tabs_show_counts(self):
        r = Client().get(reverse("search"), {"q": "python", "type": "mentors"})
        self.assertContains(r, 'class="active"')
        self.assertEqual(r.context["counts"], {"all": 2, "mentors": 1, "skills": 1, "places": 0})
        self.assertEqual(r.context["results"]["skills"], [])


class PanelTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = make_user("boss", role="admin")
        self.mod = make_user("mod", role="moderator")

    def as_user(self, user):
        c = Client()
        c.force_login(user)
        return c

    def test_students_and_anonymous_cannot_enter_panel(self):
        for ent in ("", "users/", "skills/", "complaints/"):
            self.assertEqual(self.as_user(self.learner).get("/panel/" + ent).status_code, 403, ent)
            r = Client().get("/panel/" + ent)
            self.assertEqual(r.status_code, 302, ent)
        self.assertEqual(self.as_user(self.learner).post("/panel/skills/1/delete/").status_code, 403)

    def test_moderator_limited_to_catalogue(self):
        c = self.as_user(self.mod)
        self.assertEqual(c.get("/panel/").status_code, 200)
        for ent in ("skills", "categories", "locations", "lessons", "complaints"):
            self.assertEqual(c.get(f"/panel/{ent}/").status_code, 200, ent)
        for ent in ("users", "transactions"):
            self.assertEqual(c.get(f"/panel/{ent}/").status_code, 403, ent)
        self.assertEqual(c.post(f"/panel/users/{self.learner.pk}/wallet/", {"hours": 5}).status_code, 403)

    def test_admin_can_open_everything(self):
        c = self.as_user(self.admin)
        for ent in ("users", "categories", "skills", "locations", "lessons", "transactions", "complaints"):
            self.assertEqual(c.get(f"/panel/{ent}/").status_code, 200, ent)

    def test_crud_skill(self):
        c = self.as_user(self.mod)
        cat = Category.objects.first()
        r = c.post("/panel/skills/add/", {"category": cat.pk, "icon": "piano", "name_en": "Piano", "name_ru": "Пианино", "name_kk": "Пианино", "description": ""})
        self.assertEqual(r.status_code, 302)
        s = Skill.objects.get(name_en="Piano")
        c.post(f"/panel/skills/{s.pk}/edit/", {"category": cat.pk, "icon": "piano", "name_en": "Piano 2", "name_ru": "Пианино", "name_kk": "Пианино", "description": "x"})
        s.refresh_from_db()
        self.assertEqual(s.name_en, "Piano 2")
        c.post(f"/panel/skills/{s.pk}/delete/")
        self.assertFalse(Skill.objects.filter(pk=s.pk).exists())

    def test_cannot_delete_skill_used_by_lessons(self):
        self.book(1)
        c = self.as_user(self.admin)
        c.post(f"/panel/skills/{self.py.pk}/delete/")
        self.assertTrue(Skill.objects.filter(pk=self.py.pk).exists())

    def test_location_validation(self):
        c = self.as_user(self.mod)
        r = c.post("/panel/locations/add/", {"name_en": "X", "latitude": "95", "longitude": "10"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Location.objects.filter(name_en="X").exists())
        c.post("/panel/locations/add/", {"name_en": "Library", "name_ru": "Библиотека", "name_kk": "Кітапхана",
                                         "latitude": "43.2", "longitude": "76.9", "is_active": "on"})
        self.assertEqual(Location.objects.get(name_en="Library").name("kk"), "Кітапхана")

    def test_admin_changes_role_and_cannot_lock_self_out(self):
        c = self.as_user(self.admin)
        data = lambda u, **kw: {"username": u.username, "first_name": u.first_name or "", "last_name": "Sadykova" if u.role == "student" else "", "email": u.email,
                                "university": "", "role": "moderator", "is_active": "on", **kw}
        c.post(f"/panel/users/{self.learner.pk}/edit/", data(self.learner))
        self.learner.refresh_from_db()
        self.assertEqual(self.learner.role, "moderator")
        self.assertTrue(self.learner.is_panel_user)
        c.post(f"/panel/users/{self.admin.pk}/edit/", data(self.admin))
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, "admin")
        self.assertEqual(c.post(f"/panel/users/{self.admin.pk}/delete/").status_code, 302)
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_block_user_prevents_login(self):
        c = self.as_user(self.admin)
        c.post(f"/panel/users/{self.learner.pk}/edit/", {"username": "aruzhan", "first_name": "Aruzhan", "last_name": "Sadykova", "email": "aruzhan@t.test", "university": "", "role": "student"})
        self.learner.refresh_from_db()
        self.assertFalse(self.learner.is_active)
        self.assertFalse(Client().login(username="aruzhan", password="pass12345!"))

    def test_admin_wallet_adjust_and_ledger(self):
        c = self.as_user(self.admin)
        c.post(f"/panel/users/{self.learner.pk}/wallet/", {"hours": 4, "note": "prize"})
        self.assertEqual(self.w(self.learner).available, 6)
        self.assertTrue(self.w(self.learner).transactions.filter(kind="adjust", hours=4).exists())
        self.assertContains(c.get("/panel/transactions/"), "aruzhan")

    def test_resolve_complaint_in_panel(self):
        lesson = self.book(1)
        services.accept_lesson(lesson.pk, self.mentor)
        services.open_dispute(lesson.pk, self.learner, "mentor did not come")
        c = self.as_user(self.mod)
        cid = Complaint.objects.get().pk
        self.assertContains(c.get(f"/panel/complaints/{cid}/"), "mentor did not come")
        c.post(f"/panel/complaints/{cid}/", {"resolution": "refund_learner", "admin_note": "ok"})
        lesson.refresh_from_db()
        self.assertEqual(lesson.status, Lesson.CANCELLED)
        self.assertEqual(self.w(self.learner).available, 2)

    def test_panel_search_and_pagination(self):
        for i in range(30):
            make_user(f"bulk{i}")
        c = self.as_user(self.admin)
        self.assertContains(c.get("/panel/users/?page=2"), "bulk")
        r = c.get("/panel/users/?q=bulk7")
        self.assertContains(r, "bulk7")
        self.assertNotContains(r, "bulk8")


class TranslationTests(TestCase):
    def test_every_key_has_all_three_languages(self):
        for key, vals in T.items():
            self.assertEqual(len(vals), 3, key)
            for lang, v in zip(LANGS, vals):
                self.assertTrue(v.strip(), f"{key} [{lang}] is empty")

    def test_placeholders_match_between_languages(self):
        for key, vals in T.items():
            sets = [set(re.findall(r"\{(\w+)\}", v)) for v in vals]
            self.assertEqual(sets[0], sets[1], key)
            self.assertEqual(sets[0], sets[2], key)

    def test_all_template_and_code_keys_exist(self):
        keys = set()
        for f in glob.glob(str(settings.BASE_DIR / "templates/**/*.html"), recursive=True):
            s = open(f, encoding="utf-8").read()
            keys |= set(re.findall(r"\{% t ['\"]([a-zA-Z0-9_]+)['\"]", s))
        for f in glob.glob(str(settings.BASE_DIR / "core/*.py")):
            if f.endswith(("tests.py", "i18n.py")):
                continue
            s = open(f, encoding="utf-8").read()
            keys |= set(re.findall(r'ServiceError\(\s*"([a-z_0-9]+)"', s))
            keys |= set(re.findall(r'flash\(request, "([a-z_0-9]+)"', s))
            keys |= set(re.findall(r'\btr\([\w.]+,\s*"([a-zA-Z0-9_]+)"', s))
        missing = sorted(k for k in keys if k not in T)
        self.assertEqual(missing, [])

    def test_dynamic_keys_exist(self):
        groups = {
            "status_": [s for s, _ in Lesson.STATUSES], "level_": ["beginner", "intermediate", "advanced", "expert"],
            "role_": ["student", "moderator", "admin", "learner", "mentor"], "lang_": list(LANGS),
            "panel_role_d_": ["admin", "moderator"],
            "tx_": ["bonus", "reserve", "refund", "spend", "earn", "adjust"], "complaint_": ["open", "resolved"],
            "resolution_": ["pay_mentor", "refund_learner"], "how_h": "1234", "how_p": "1234",
            "ent_": ["users", "categories", "skills", "locations", "lessons", "transactions", "complaints"],
            "ent1_": ["users", "categories", "skills", "locations"], "stat_p_": ["users", "lessons", "active", "hours", "open_complaints", "skills", "locations"],
            "todo_": ["accept", "teach", "confirm"],
            "notif_": ["welcome", "wallet_adjusted", "lesson_booked", "lesson_accepted", "lesson_declined", "lesson_cancelled",
                       "lesson_taught", "lesson_completed", "lesson_disputed", "complaint_resolved", "material_uploaded",
                       "review_received", "new_message", "complaint_new"],
        }
        for prefix, items in groups.items():
            for item in items:
                self.assertIn(f"{prefix}{item}", T)

    def test_form_labels_exist_for_all_form_fields(self):
        from . import forms
        for name in dir(forms):
            cls = getattr(forms, name)
            if isinstance(cls, type) and issubclass(cls, forms.LangFormMixin) and cls is not forms.LangFormMixin:
                try:
                    form = cls(lang="en") if name not in ("BookingForm",) else cls(lang="en", mentor=None)
                except TypeError:
                    continue
                for field in form.fields:
                    if field in ("password1", "password2", "username", "password"):
                        pass
                    self.assertIn(f"f_{field}", T, f"{name}.{field}")

    def test_pages_render_in_every_language(self):
        student, admin = Client(), Client()
        student.force_login(make_user("tester"))
        admin.force_login(make_user("boss", role="admin"))
        for lang in LANGS:
            student.get(reverse("set_language", args=[lang]))
            admin.get(reverse("set_language", args=[lang]))
            for name in ("home", "skills", "map", "search", "dashboard", "profile", "profile_edit", "wallet", "lessons",
                         "progress", "notifications", "chat_inbox", "register", "login", "panel_home", "panel_home@admin",
                         "home@admin", "skills@admin", "notifications@admin", "profile_edit@admin"):
                name, _, who = name.partition("@")
                if name in ("register", "login"):
                    c2 = Client(); c2.get(reverse("set_language", args=[lang])); r = c2.get(reverse(name))
                elif name == "panel_home" and not who:
                    continue
                else:
                    r = (admin if who else student).get(reverse(name))
                self.assertEqual(r.status_code, 200, f"{name} [{lang}]")
                self.assertNotIn(b"%}", r.content, f"{name} [{lang}] has an unrendered tag")


class StaffInterfaceTests(Base):
    """Administrators and moderators have their own interface and no learner / mentor features."""

    def setUp(self):
        super().setUp()
        self.admin = make_user("boss", role="admin")
        self.mod = make_user("mod", role="moderator")

    def client_for(self, user):
        c = Client()
        c.force_login(user)
        return c

    def test_staff_login_lands_in_panel_students_in_dashboard(self):
        for user, target in ((self.admin, "/panel/"), (self.mod, "/panel/"), (self.learner, "/dashboard/")):
            r = Client().post(reverse("login"), {"username": user.username, "password": "pass12345!"})
            self.assertRedirects(r, target, fetch_redirect_response=False)

    def test_student_pages_send_staff_to_panel(self):
        c = self.client_for(self.admin)
        for name in ("dashboard", "profile", "wallet", "lessons", "progress", "chat_inbox"):
            self.assertRedirects(c.get(reverse(name)), "/panel/", fetch_redirect_response=False)
        lesson = self.book(1)
        self.assertRedirects(c.get(reverse("lesson_detail", args=[lesson.pk])), "/panel/", fetch_redirect_response=False)

    def test_staff_header_has_no_student_tabs(self):
        html = self.client_for(self.admin).get(reverse("panel_home")).content.decode()
        self.assertIn("navbar-staff", html)
        for url in ("/dashboard/", "/lessons/", "/chat/", "/progress/", "/wallet/"):
            self.assertNotIn(f'href="{url}"', html)
        student = self.client_for(self.learner).get(reverse("dashboard")).content.decode()
        self.assertNotIn("navbar-staff", student)
        self.assertNotIn('href="/panel/"', student)

    def test_staff_get_no_hours_and_cannot_book_or_be_booked(self):
        self.assertEqual(self.admin.wallet.available, 0)
        with self.assertRaises(services.ServiceError):
            services.book_lesson(self.admin, self.mentor, self.py, 1, self.when)
        with self.assertRaises(services.ServiceError):
            services.adjust_wallet(self.mod, 5, self.admin)
        r = self.client_for(self.admin).post(reverse("public_profile", args=["damir"]), {"skill": self.py.pk, "hours": 1})
        self.assertEqual(r.status_code, 403)

    def test_staff_notified_about_new_complaint(self):
        lesson = self.book(1)
        services.accept_lesson(lesson.pk, self.mentor)
        services.open_dispute(lesson.pk, self.learner, "mentor did not come")
        for staff in (self.admin, self.mod):
            n = Notification.objects.get(user=staff, kind="complaint_new")
            self.assertTrue(n.url.startswith("/panel/complaints/"))
        self.assertFalse(Notification.objects.filter(user=self.learner, kind="complaint_new").exists())

    def test_admin_role_is_translated(self):
        self.admin.first_name = ""
        self.admin.save()
        c = self.client_for(self.admin)
        c.get(reverse("set_language", args=["kk"]))
        self.assertContains(c.get(reverse("panel_home")), "Жүйелік администратор")

    def test_staff_profile_has_no_student_fields(self):
        html = self.client_for(self.admin).get(reverse("profile_edit")).content.decode()
        self.assertNotIn('name="university"', html)
        self.assertNotIn('name="bio"', html)


class ValidationTests(TestCase):
    """Registration, profile, booking and panel rules (server side)."""

    def setUp(self):
        self.taken = make_user("aruzhan")

    def reg(self, **kw):
        from .forms import RegisterForm
        d = dict(username="newuser1", first_name="Aigul", last_name="Test", email="n1@mail.kz", university="KBTU",
                 password1="Str0ng-pass-77", password2="Str0ng-pass-77")
        d.update(kw)
        f = RegisterForm(d, lang="en")
        return f, f.is_valid()

    def test_valid_registration(self):
        self.assertTrue(self.reg()[1])

    def test_username_rules(self):
        for bad in ("a", "ab", "my user", "ab#$%", "Аружан", "x" * 31, "-abc", "ARUZHAN"):
            f, ok = self.reg(username=bad)
            self.assertFalse(ok, bad)
            self.assertIn("username", f.errors)

    def test_name_rules(self):
        for bad in ("A", "12345", "Ai9gul", "   ", "x" * 51, "<b>"):
            self.assertFalse(self.reg(first_name=bad)[1], bad)
        for good in ("Aigul", "Айгүл", "Мария-Анна", "O'Neil", "  Aigul   Nur  "):
            self.assertTrue(self.reg(first_name=good)[1], good)

    def test_email_rules(self):
        for bad in ("abc", "a@b", "a@b.", "a b@c.kz", "@c.kz", "a@@c.kz", "a@c..kz", "x" * 120 + "@c.kz", "ARUZHAN@t.test"):
            self.assertFalse(self.reg(email=bad)[1], bad)
        f, ok = self.reg(email="  New.Mail@Uni.KZ ")
        self.assertTrue(ok)
        self.assertEqual(f.cleaned_data["email"], "new.mail@uni.kz")

    def test_password_rules(self):
        for bad in ("abc1", "12345678", "password", "abcdefghij", "newuser1", "has space 1a", "a1" * 40):
            self.assertFalse(self.reg(password1=bad, password2=bad)[1], bad)
        self.assertFalse(self.reg(password2="different-77")[1])
        self.assertTrue(self.reg(password1="Zebra-91-Lamp", password2="Zebra-91-Lamp")[1])

    def test_login_by_email_and_case(self):
        self.taken.set_password("pass12345!")
        self.taken.save()
        for who in ("aruzhan", "ARUZHAN", "aruzhan@t.test", "Aruzhan@T.test"):
            r = Client().post(reverse("login"), {"username": who, "password": "pass12345!"})
            self.assertEqual(r.status_code, 302, who)
        r = Client().post(reverse("login"), {"username": "aruzhan", "password": "wrong"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Wrong username/e-mail or password")

    def test_booking_time_window(self):
        from .forms import BookingForm
        mentor = make_user("mentorx")
        cat = Category.objects.create(name_en="C", name_ru="C", name_kk="C")
        sk = Skill.objects.create(category=cat, name_en="S", name_ru="S", name_kk="S", icon="code-xml")
        UserSkill.objects.create(user=mentor, skill=sk)
        def ok(delta):
            t = (timezone.localtime() + delta).strftime("%Y-%m-%dT%H:%M")
            return BookingForm({"skill": sk.pk, "hours": 1, "scheduled_at": t}, mentor=mentor, lang="en").is_valid()
        self.assertFalse(ok(timedelta(hours=-1)))
        self.assertFalse(ok(timedelta(minutes=5)))
        self.assertFalse(ok(timedelta(days=120)))
        self.assertTrue(ok(timedelta(days=2)))

    def test_panel_forms(self):
        from .forms import LocationForm, SkillForm, WalletAdjustForm
        cat = Category.objects.create(name_en="C", name_ru="C", name_kk="C")
        base = {"category": cat.pk, "icon": "piano", "name_en": "Piano", "name_ru": "Пианино", "name_kk": "Пианино", "description": ""}
        self.assertTrue(SkillForm(base, lang="en").is_valid())
        self.assertFalse(SkillForm({**base, "icon": "no-such-icon"}, lang="en").is_valid())
        self.assertFalse(SkillForm({**base, "name_en": "P"}, lang="en").is_valid())
        self.assertFalse(WalletAdjustForm({"hours": 0}, lang="en").is_valid())
        self.assertFalse(LocationForm({"name_en": "X", "latitude": 43, "longitude": 76}, lang="en").is_valid())
        self.assertFalse(LocationForm({"name": "Library", "latitude": 95, "longitude": 76}, lang="en").is_valid())

    def test_material_and_message_rules(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .forms import MaterialForm, MessageForm
        good = SimpleUploadedFile("notes.pdf", b"%PDF-1.4 test")
        self.assertTrue(MaterialForm({"title": "Notes"}, {"file": good}, lang="en").is_valid())
        self.assertFalse(MaterialForm({"title": "N"}, {"file": SimpleUploadedFile("a.pdf", b"x")}, lang="en").is_valid())
        self.assertFalse(MaterialForm({"title": "Notes"}, {"file": SimpleUploadedFile("a.pdf", b"")}, lang="en").is_valid())
        self.assertFalse(MaterialForm({"title": "Notes"}, {"file": SimpleUploadedFile("a.exe", b"x")}, lang="en").is_valid())
        self.assertFalse(MessageForm({"body": "   "}).is_valid())
        self.assertFalse(MessageForm({"body": "x" * 1001}).is_valid())


class SearchSortFilterTests(Base):
    def setUp(self):
        super().setUp()
        self.expert = make_user("zed")
        UserSkill.objects.create(user=self.expert, skill=self.py, level="advanced")
        UserSkill.objects.filter(user=self.mentor).update(level="beginner")
        self.expert.last_name = "Zed"; self.expert.save()

    def names(self, **kw):
        from .search import run_search
        return [u.username for _, u, _ in run_search("python", "mentors", "en", **kw)["mentors"]]

    def test_sort_by_level_and_az(self):
        self.assertEqual(self.names(sort="level"), ["zed", "damir"])
        self.assertEqual(self.names(sort="az"), ["damir", "zed"])

    def test_sort_alone_lists_everything_and_rating_filter_drops_unrated(self):
        from .search import run_search
        self.assertGreaterEqual(len(run_search("", "all", "en", sort="az")["mentors"]), 2)
        self.assertEqual(self.names(min_rating=4), [])
        self.assertEqual(run_search("", "all", "en")["total"], 0)

    def test_search_page_has_sort_and_rating_controls(self):
        html = self.client.get("/search/?q=python&sort=level&rating=0").content.decode()
        self.assertIn('name="sort"', html)
        self.assertIn('name="rating"', html)


class MeetingLinkTests(Base):
    def test_only_known_https_services_are_accepted(self):
        from django.core.exceptions import ValidationError
        from .validators import validate_meeting_link
        for good in ("https://meet.google.com/abc-defg-hij", "https://us02web.zoom.us/j/123", "https://t.me/+AbCd", ""):
            validate_meeting_link(good, "en")
        for bad in ("http://zoom.us/j/1", "https://evil.example.com/zoom.us", "javascript:alert(1)", "https://user:pw@zoom.us/j/1",
                    "https://zoom.us/j/1 and more", "ftp://zoom.us/x", "https://zoom.us.evil.com/j/1"):
            with self.assertRaises(ValidationError, msg=bad):
                validate_meeting_link(bad, "en")

    def test_mentor_sets_link_learner_sees_it_and_is_notified(self):
        lesson = self.book()
        c = Client(); c.force_login(self.mentor)
        r = c.post(f"/lessons/{lesson.pk}/link/", {"meeting_link": "https://meet.google.com/abc-defg-hij"})
        self.assertEqual(r.status_code, 302)
        lesson.refresh_from_db()
        self.assertEqual(lesson.meeting_link, "https://meet.google.com/abc-defg-hij")
        self.assertTrue(self.learner.notifications.filter(kind="lesson_link").exists())
        l = Client(); l.force_login(self.learner)
        self.assertContains(l.get(f"/lessons/{lesson.pk}/"), "https://meet.google.com/abc-defg-hij")

    def test_learner_cannot_set_link_and_bad_link_is_rejected(self):
        lesson = self.book()
        l = Client(); l.force_login(self.learner)
        l.post(f"/lessons/{lesson.pk}/link/", {"meeting_link": "https://zoom.us/j/1"})
        lesson.refresh_from_db(); self.assertEqual(lesson.meeting_link, "")
        c = Client(); c.force_login(self.mentor)
        c.post(f"/lessons/{lesson.pk}/link/", {"meeting_link": "https://evil.example.com/x"})
        lesson.refresh_from_db(); self.assertEqual(lesson.meeting_link, "")
        c.post(f"/lessons/{lesson.pk}/link/", {"meeting_link": "https://zoom.us/j/1"})
        c.post(f"/lessons/{lesson.pk}/link/", {"meeting_link": ""})  # empty clears it
        lesson.refresh_from_db(); self.assertEqual(lesson.meeting_link, "")


class LessonHistoryTests(Base):
    def steps(self, lesson):
        from .views import lesson_history
        lesson.refresh_from_db()
        return [(h["status"], h["when"] is not None) for h in lesson_history(lesson, "en")]

    def test_every_step_gets_its_own_date(self):
        lesson = self.book()
        self.assertEqual(self.steps(lesson), [("booked", True), ("accepted", False), ("taught", False), ("completed", False)])
        services.accept_lesson(lesson.pk, self.mentor)
        with override_settings(DEMO_MODE=True):
            services.mark_taught(lesson.pk, self.mentor)
        services.confirm_lesson(lesson.pk, self.learner)
        self.assertEqual(self.steps(lesson), [("booked", True), ("accepted", True), ("taught", True), ("completed", True)])
        lesson.refresh_from_db()
        self.assertTrue(lesson.created_at <= lesson.accepted_at <= lesson.taught_at <= lesson.completed_at)
        self.assertGreaterEqual(lesson.updated_at, lesson.completed_at)

    def test_declined_and_disputed_lessons(self):
        lesson = self.book()
        services.decline_lesson(lesson.pk, self.mentor)
        self.assertEqual(self.steps(lesson), [("booked", True), ("declined", True)])
        lesson2 = self.book()
        services.accept_lesson(lesson2.pk, self.mentor)
        services.open_dispute(lesson2.pk, self.learner, "He did not come")
        self.assertIn(("disputed", True), self.steps(lesson2))

    def test_history_is_shown_on_lesson_page_in_three_languages(self):
        lesson = self.book()
        c = Client(); c.force_login(self.learner)
        for code, word in (("en", "Lesson history"), ("ru", "История урока"), ("kk", "Сабақ тарихы")):
            c.get(f"/lang/{code}/")
            self.assertContains(c.get(f"/lessons/{lesson.pk}/"), word)
