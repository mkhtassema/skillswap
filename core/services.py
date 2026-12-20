"""Business logic: lessons and the time wallet.

Every function runs inside a database transaction and re-checks the lesson
status under a row lock, so double clicks / double submits never move hours twice.
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import (
    Complaint, Lesson, Notification, Progress, Skill, User, UserSkill, Wallet, WalletTransaction,
)


class ServiceError(Exception):
    """Carries a translation key (see core/i18n.py) and its parameters."""

    def __init__(self, key, **params):
        super().__init__(key)
        self.key = key
        self.params = params


# ---------------------------------------------------------------- helpers
def notify(user, kind, url="", **payload):
    Notification.objects.create(user=user, kind=kind, url=url, payload=payload)


def _tx(wallet, kind, hours, lesson=None, note=""):
    return WalletTransaction.objects.create(
        wallet=wallet, lesson=lesson, kind=kind, hours=hours,
        balance_after=wallet.available, reserved_after=wallet.reserved, note=note,
    )


def _lock_wallets(*users):
    ids = sorted({u.pk if hasattr(u, "pk") else u for u in users})
    wallets = {w.user_id: w for w in Wallet.objects.select_for_update().filter(user_id__in=ids).order_by("user_id")}
    return wallets


def _lock_lesson(lesson_id):
    try:
        return Lesson.objects.select_for_update().select_related("learner", "mentor", "skill").get(pk=lesson_id)
    except Lesson.DoesNotExist:
        raise ServiceError("err_not_found")


def _skill_name(lesson, user):
    return lesson.skill.name(user.language)


def _url(lesson):
    return f"/lessons/{lesson.pk}/"


# ---------------------------------------------------------------- registration / wallet
@transaction.atomic
def create_wallet_with_bonus(user):
    wallet, created = Wallet.objects.get_or_create(user=user)
    if created and settings.STARTING_HOURS and not user.is_panel_user:  # staff do not trade hours
        wallet.available = settings.STARTING_HOURS
        wallet.save()
        _tx(wallet, WalletTransaction.BONUS, settings.STARTING_HOURS, note="welcome")
        notify(user, "welcome", url="/wallet/", hours=settings.STARTING_HOURS)
    return wallet


@transaction.atomic
def adjust_wallet(user, hours, admin_user, note=""):
    """Administrator adds (+) or removes (-) hours."""
    if user.is_panel_user:
        raise ServiceError("err_staff_no_wallet")
    wallets = _lock_wallets(user)
    wallet = wallets[user.pk]
    if hours == 0:
        raise ServiceError("err_zero_hours")
    if wallet.available + hours < 0:
        raise ServiceError("err_negative_balance")
    wallet.available += hours
    wallet.save()
    _tx(wallet, WalletTransaction.ADJUST, hours, note=note or f"admin:{admin_user.username}")
    notify(user, "wallet_adjusted", url="/wallet/", hours=hours)


# ---------------------------------------------------------------- booking
@transaction.atomic
def book_lesson(learner, mentor, skill, hours, scheduled_at, location=None, note=""):
    if learner.pk == mentor.pk:
        raise ServiceError("err_self_booking")
    if learner.is_panel_user or mentor.is_panel_user:
        raise ServiceError("err_staff_cannot_book")
    if not 1 <= hours <= settings.MAX_LESSON_HOURS:
        raise ServiceError("err_hours_range", max=settings.MAX_LESSON_HOURS)
    if scheduled_at <= timezone.now():
        raise ServiceError("err_past_time")
    if not mentor.is_active:
        raise ServiceError("err_not_found")
    if not UserSkill.objects.filter(user=mentor, skill=skill).exists():
        raise ServiceError("err_mentor_no_skill")

    wallets = _lock_wallets(learner, mentor)
    wallet = wallets[learner.pk]
    if wallet.available < hours:
        raise ServiceError("err_not_enough_hours", have=wallet.available, need=hours)

    # the mentor cannot teach two lessons at the same time
    end = scheduled_at + timedelta(hours=hours)
    window = Lesson.objects.filter(
        mentor=mentor, status__in=Lesson.ACTIVE,
        scheduled_at__gte=scheduled_at - timedelta(hours=settings.MAX_LESSON_HOURS),
        scheduled_at__lt=end,
    )
    for other in window:
        if other.scheduled_at < end and scheduled_at < other.scheduled_at + timedelta(hours=other.hours):
            raise ServiceError("err_mentor_busy")

    lesson = Lesson.objects.create(
        learner=learner, mentor=mentor, skill=skill, location=location,
        scheduled_at=scheduled_at, hours=hours, note=note,
    )
    wallet.available -= hours
    wallet.reserved += hours
    wallet.save()
    _tx(wallet, WalletTransaction.RESERVE, hours, lesson)
    notify(mentor, "lesson_booked", url=_url(lesson), who=learner.display_name,
           skill_id=skill.pk, hours=hours)
    return lesson


def _refund(lesson, wallets=None):
    wallets = wallets or _lock_wallets(lesson.learner)
    wallet = wallets[lesson.learner_id]
    if wallet.reserved < lesson.hours:  # should never happen
        raise ServiceError("err_inconsistent")
    wallet.reserved -= lesson.hours
    wallet.available += lesson.hours
    wallet.save()
    _tx(wallet, WalletTransaction.REFUND, lesson.hours, lesson)


def _pay_mentor(lesson):
    wallets = _lock_wallets(lesson.learner, lesson.mentor)
    lw, mw = wallets[lesson.learner_id], wallets[lesson.mentor_id]
    if lw.reserved < lesson.hours:
        raise ServiceError("err_inconsistent")
    lw.reserved -= lesson.hours
    lw.save()
    _tx(lw, WalletTransaction.SPEND, lesson.hours, lesson)
    mw.available += lesson.hours
    mw.save()
    _tx(mw, WalletTransaction.EARN, lesson.hours, lesson)
    progress, _ = Progress.objects.select_for_update().get_or_create(user=lesson.learner, skill=lesson.skill)
    progress.hours_learned += lesson.hours
    progress.lessons_completed += 1
    progress.save()


def _participant(lesson, user):
    if user.pk not in (lesson.learner_id, lesson.mentor_id):
        raise ServiceError("err_forbidden")


# ---------------------------------------------------------------- lesson lifecycle
@transaction.atomic
def accept_lesson(lesson_id, user):
    lesson = _lock_lesson(lesson_id)
    if user.pk != lesson.mentor_id:
        raise ServiceError("err_forbidden")
    if lesson.status != Lesson.BOOKED:
        raise ServiceError("err_wrong_status")
    lesson.status = Lesson.ACCEPTED
    lesson.accepted_at = timezone.now()
    lesson.save()
    notify(lesson.learner, "lesson_accepted", url=_url(lesson), who=user.display_name, skill_id=lesson.skill_id)
    return lesson


@transaction.atomic
def set_meeting_link(lesson_id, user, link):
    """The mentor adds (or clears) the online-meeting link while the lesson is still to come."""
    lesson = _lock_lesson(lesson_id)
    if user.pk != lesson.mentor_id:
        raise ServiceError("err_forbidden")
    if lesson.status not in (Lesson.BOOKED, Lesson.ACCEPTED):
        raise ServiceError("err_wrong_status")
    changed = lesson.meeting_link != link
    lesson.meeting_link = link
    lesson.save(update_fields=["meeting_link"])
    if link and changed:
        notify(lesson.learner, "lesson_link", url=_url(lesson), who=user.display_name, skill_id=lesson.skill_id)
    return lesson


@transaction.atomic
def decline_lesson(lesson_id, user):
    lesson = _lock_lesson(lesson_id)
    if user.pk != lesson.mentor_id:
        raise ServiceError("err_forbidden")
    if lesson.status != Lesson.BOOKED:
        raise ServiceError("err_wrong_status")
    _refund(lesson)
    lesson.status = Lesson.DECLINED
    lesson.save()
    notify(lesson.learner, "lesson_declined", url=_url(lesson), who=user.display_name, skill_id=lesson.skill_id)
    return lesson


@transaction.atomic
def cancel_lesson(lesson_id, user):
    lesson = _lock_lesson(lesson_id)
    _participant(lesson, user)
    allowed = (Lesson.BOOKED, Lesson.ACCEPTED) if user.pk == lesson.learner_id else (Lesson.ACCEPTED,)
    if lesson.status not in allowed:
        raise ServiceError("err_wrong_status")
    _refund(lesson)
    lesson.status = Lesson.CANCELLED
    lesson.save()
    notify(lesson.other_party(user), "lesson_cancelled", url=_url(lesson), who=user.display_name,
           skill_id=lesson.skill_id)
    return lesson


@transaction.atomic
def mark_taught(lesson_id, user):
    lesson = _lock_lesson(lesson_id)
    if user.pk != lesson.mentor_id:
        raise ServiceError("err_forbidden")
    if lesson.status != Lesson.ACCEPTED:
        raise ServiceError("err_wrong_status")
    if not settings.DEMO_MODE and lesson.scheduled_at > timezone.now():
        raise ServiceError("err_too_early")
    lesson.status = Lesson.TAUGHT
    lesson.taught_at = timezone.now()
    lesson.save()
    notify(lesson.learner, "lesson_taught", url=_url(lesson), who=user.display_name, skill_id=lesson.skill_id)
    return lesson


@transaction.atomic
def confirm_lesson(lesson_id, user):
    """Learner confirms -> reserved hours move to the mentor. Idempotent."""
    lesson = _lock_lesson(lesson_id)
    if user.pk != lesson.learner_id:
        raise ServiceError("err_forbidden")
    if lesson.status != Lesson.TAUGHT:
        raise ServiceError("err_wrong_status")
    _pay_mentor(lesson)
    lesson.status = Lesson.COMPLETED
    lesson.completed_at = timezone.now()
    lesson.save()
    notify(lesson.mentor, "lesson_completed", url=_url(lesson), who=user.display_name,
           skill_id=lesson.skill_id, hours=lesson.hours)
    return lesson


@transaction.atomic
def open_dispute(lesson_id, user, reason):
    lesson = _lock_lesson(lesson_id)
    _participant(lesson, user)
    if lesson.status not in (Lesson.ACCEPTED, Lesson.TAUGHT):
        raise ServiceError("err_wrong_status")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ServiceError("err_reason_short")
    lesson.status = Lesson.DISPUTED
    lesson.save()
    complaint = Complaint.objects.create(lesson=lesson, reporter=user, reason=reason)
    notify(lesson.other_party(user), "lesson_disputed", url=_url(lesson), who=user.display_name,
           skill_id=lesson.skill_id)
    for staff in User.objects.filter(is_active=True, role__in=(User.ROLE_ADMIN, User.ROLE_MODERATOR)):
        notify(staff, "complaint_new", url=f"/panel/complaints/{complaint.pk}/", id=complaint.pk,
               who=user.display_name, skill_id=lesson.skill_id)
    return lesson


@transaction.atomic
def resolve_complaint(complaint_id, admin_user, resolution, note=""):
    try:
        complaint = Complaint.objects.select_for_update().get(pk=complaint_id)
    except Complaint.DoesNotExist:
        raise ServiceError("err_not_found")
    if complaint.status != Complaint.OPEN:
        raise ServiceError("err_wrong_status")
    if resolution not in (Complaint.PAY_MENTOR, Complaint.REFUND_LEARNER):
        raise ServiceError("err_wrong_status")
    lesson = _lock_lesson(complaint.lesson_id)
    if lesson.status != Lesson.DISPUTED:
        raise ServiceError("err_wrong_status")
    if resolution == Complaint.PAY_MENTOR:
        _pay_mentor(lesson)
        lesson.status = Lesson.COMPLETED
        lesson.completed_at = timezone.now()
    else:
        _refund(lesson)
        lesson.status = Lesson.CANCELLED
    lesson.save()
    complaint.status = Complaint.RESOLVED
    complaint.resolution = resolution
    complaint.admin_note = note
    complaint.resolved_by = admin_user
    complaint.resolved_at = timezone.now()
    complaint.save()
    for person in (lesson.learner, lesson.mentor):
        notify(person, "complaint_resolved", url=_url(lesson), skill_id=lesson.skill_id, resolution=resolution)
    return complaint
