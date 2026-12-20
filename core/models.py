from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import F, Q


class User(AbstractUser):
    """Platform user. Every user can be a Learner and a Mentor at the same time.
    `role` only controls access to the admin panel."""

    ROLE_STUDENT = "student"
    ROLE_MODERATOR = "moderator"
    ROLE_ADMIN = "admin"
    ROLE_CHOICES = [
        (ROLE_STUDENT, "Student"),
        (ROLE_MODERATOR, "Moderator"),
        (ROLE_ADMIN, "Administrator"),
    ]

    email = models.EmailField(unique=True)
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default=ROLE_STUDENT)
    bio = models.TextField(blank=True, max_length=600)
    university = models.CharField(max_length=120, blank=True)
    language = models.CharField(max_length=2, default="en")

    def save(self, *args, **kwargs):
        if self.is_superuser and self.role != self.ROLE_ADMIN:
            self.role = self.ROLE_ADMIN  # createsuperuser -> administrator
        self.is_staff = self.is_superuser = self.role == self.ROLE_ADMIN
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    def label(self, lang="en"):
        """Name to show in the interface; staff accounts without a personal name show their role."""
        from .i18n import tr
        return self.get_full_name() or (tr(lang, f"role_{self.role}") if self.is_panel_user else self.username)

    @property
    def is_panel_user(self):
        return self.role in (self.ROLE_MODERATOR, self.ROLE_ADMIN)

    @property
    def is_admin_role(self):
        return self.role == self.ROLE_ADMIN

    def __str__(self):
        return self.display_name


class Wallet(models.Model):
    """Time wallet: `available` hours can be spent, `reserved` hours are locked by booked lessons."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet")
    available = models.PositiveIntegerField(default=0)
    reserved = models.PositiveIntegerField(default=0)

    @property
    def total(self):
        return self.available + self.reserved

    def __str__(self):
        return f"{self.user} {self.available}h (+{self.reserved}h reserved)"


class Category(models.Model):
    name_en = models.CharField(max_length=80)
    name_ru = models.CharField(max_length=80)
    name_kk = models.CharField(max_length=80)

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["name_en"]

    def name(self, lang="en"):
        return getattr(self, f"name_{lang}", "") or self.name_en

    def __str__(self):
        return self.name_en


class Skill(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="skills")
    name_en = models.CharField(max_length=80)
    name_ru = models.CharField(max_length=80)
    name_kk = models.CharField(max_length=80)
    description = models.CharField(max_length=240, blank=True)
    icon = models.CharField(max_length=40, blank=True, default="graduation-cap", help_text="Lucide icon name, e.g. code-xml")

    class Meta:
        ordering = ["name_en"]

    def name(self, lang="en"):
        return getattr(self, f"name_{lang}", "") or self.name_en

    def __str__(self):
        return self.name_en


class UserSkill(models.Model):
    """A skill a user is ready to teach. Resolves the many-to-many User <-> Skill."""

    LEVELS = [("beginner", "Beginner"), ("intermediate", "Intermediate"), ("advanced", "Advanced")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="offered_skills")
    skill = models.ForeignKey(Skill, on_delete=models.CASCADE, related_name="offers")
    level = models.CharField(max_length=12, choices=LEVELS, default="intermediate")
    description = models.CharField(max_length=240, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "skill"], name="unique_user_skill")]

    def __str__(self):
        return f"{self.user} - {self.skill}"


class Location(models.Model):
    """Meeting place. Name, address and description are stored in three languages
    (empty RU / KK fall back to English)."""

    name_en = models.CharField(max_length=120)
    name_ru = models.CharField(max_length=120, blank=True)
    name_kk = models.CharField(max_length=120, blank=True)
    address_en = models.CharField(max_length=200, blank=True)
    address_ru = models.CharField(max_length=200, blank=True)
    address_kk = models.CharField(max_length=200, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    description_en = models.CharField(max_length=240, blank=True)
    description_ru = models.CharField(max_length=240, blank=True)
    description_kk = models.CharField(max_length=240, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name_en"]

    def _tr(self, field, lang):
        return getattr(self, f"{field}_{lang}", "") or getattr(self, f"{field}_en")

    def name(self, lang="en"):
        return self._tr("name", lang)

    def address(self, lang="en"):
        return self._tr("address", lang)

    def description(self, lang="en"):
        return self._tr("description", lang)

    def all_texts(self):
        return [getattr(self, f"{f}_{l}") for f in ("name", "address", "description") for l in ("en", "ru", "kk")]

    def __str__(self):
        return self.name_en


class Lesson(models.Model):
    BOOKED, ACCEPTED, TAUGHT, COMPLETED = "booked", "accepted", "taught", "completed"
    CANCELLED, DECLINED, DISPUTED = "cancelled", "declined", "disputed"
    STATUSES = [(s, s) for s in (BOOKED, ACCEPTED, TAUGHT, COMPLETED, CANCELLED, DECLINED, DISPUTED)]
    ACTIVE = (BOOKED, ACCEPTED, TAUGHT, DISPUTED)

    learner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lessons_learned")
    mentor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lessons_taught")
    skill = models.ForeignKey(Skill, on_delete=models.PROTECT, related_name="lessons")
    location = models.ForeignKey(Location, on_delete=models.SET_NULL, null=True, blank=True, related_name="lessons")
    scheduled_at = models.DateTimeField()
    hours = models.PositiveSmallIntegerField(default=1)
    note = models.CharField(max_length=300, blank=True)
    meeting_link = models.URLField(max_length=300, blank=True)  # online lessons: Zoom / Meet / Teams ...
    status = models.CharField(max_length=10, choices=STATUSES, default=BOOKED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)  # last status change (shown in the admin panel)
    accepted_at = models.DateTimeField(null=True, blank=True)
    taught_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-scheduled_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(learner=F("mentor")), name="lesson_learner_not_mentor"),
            models.CheckConstraint(condition=Q(hours__gte=1), name="lesson_min_one_hour"),
        ]

    def other_party(self, user):
        return self.mentor if user.pk == self.learner_id else self.learner

    def __str__(self):
        return f"#{self.pk} {self.skill} {self.learner}->{self.mentor} [{self.status}]"


class WalletTransaction(models.Model):
    """Immutable ledger: every change of a wallet is written here."""

    BONUS, RESERVE, REFUND, SPEND, EARN, ADJUST = "bonus", "reserve", "refund", "spend", "earn", "adjust"
    KINDS = [(k, k) for k in (BONUS, RESERVE, REFUND, SPEND, EARN, ADJUST)]
    # +1 -> increases available hours, -1 -> decreases, 0 -> only moves reserved hours
    EFFECT = {BONUS: 1, RESERVE: -1, REFUND: 1, SPEND: 0, EARN: 1, ADJUST: 0}

    wallet = models.ForeignKey(Wallet, on_delete=models.CASCADE, related_name="transactions")
    lesson = models.ForeignKey(Lesson, on_delete=models.SET_NULL, null=True, blank=True, related_name="transactions")
    kind = models.CharField(max_length=10, choices=KINDS)
    hours = models.IntegerField()
    balance_after = models.PositiveIntegerField()
    reserved_after = models.PositiveIntegerField()
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    @property
    def sign(self):
        if self.kind == self.ADJUST:
            return "+" if self.hours >= 0 else "-"
        return {1: "+", -1: "-", 0: "-"}[self.EFFECT[self.kind]]

    def __str__(self):
        return f"{self.kind} {self.hours}h"


class Review(models.Model):
    lesson = models.OneToOneField(Lesson, on_delete=models.CASCADE, related_name="review")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews_written")
    rating = models.PositiveSmallIntegerField()
    comment = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="review_rating_1_5")]


def material_path(instance, filename):
    return f"materials/lesson_{instance.lesson_id}/{filename}"


class Material(models.Model):
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="materials")
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="uploads")
    title = models.CharField(max_length=120)
    file = models.FileField(upload_to=material_path)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    @property
    def filename(self):
        return self.file.name.rsplit("/", 1)[-1]


class Message(models.Model):
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_messages")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="received_messages")
    body = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at", "id"]


class Notification(models.Model):
    """`kind` + `payload` are rendered in the reader's own language."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=40)
    payload = models.JSONField(default=dict, blank=True)
    url = models.CharField(max_length=200, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class Progress(models.Model):
    """Learning progress of a learner in one skill (updated when a lesson is completed)."""

    GOAL_HOURS = 10

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="progress")
    skill = models.ForeignKey(Skill, on_delete=models.CASCADE, related_name="progress_records")
    hours_learned = models.PositiveIntegerField(default=0)
    lessons_completed = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "skill"], name="unique_progress")]
        ordering = ["-hours_learned"]

    @property
    def level(self):
        h = self.hours_learned
        return "beginner" if h < 3 else "intermediate" if h < 6 else "advanced" if h < self.GOAL_HOURS else "expert"

    @property
    def percent(self):
        return min(100, round(self.hours_learned * 100 / self.GOAL_HOURS))


class Complaint(models.Model):
    OPEN, RESOLVED = "open", "resolved"
    PAY_MENTOR, REFUND_LEARNER = "pay_mentor", "refund_learner"

    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="complaints")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="complaints_filed")
    reason = models.TextField(max_length=600)
    status = models.CharField(max_length=10, default=OPEN)
    resolution = models.CharField(max_length=20, blank=True)
    admin_note = models.CharField(max_length=300, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="complaints_resolved"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "-created_at"]
