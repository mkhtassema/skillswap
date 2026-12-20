"""Levels and badges computed from real completed lessons (no extra tables)."""
from django.db.models import Avg, Count, Sum

from .i18n import tr
from .models import Lesson, Progress, Review

THRESHOLDS = [0, 100, 300, 600, 1000, 1500]  # points needed for level 0..5
XP_PER_LEARNED_HOUR = 100
XP_PER_TAUGHT_HOUR = 60


def summary(user, lang="en"):
    rows = Progress.objects.filter(user=user)
    learned = rows.aggregate(s=Sum("hours_learned"))["s"] or 0
    taught = Lesson.objects.filter(mentor=user, status=Lesson.COMPLETED).aggregate(s=Sum("hours"))["s"] or 0
    lessons = Lesson.objects.filter(learner=user, status=Lesson.COMPLETED).count()
    rating = Review.objects.filter(lesson__mentor=user).aggregate(a=Avg("rating"), n=Count("id"))
    xp = learned * XP_PER_LEARNED_HOUR + taught * XP_PER_TAUGHT_HOUR
    level = max(i for i, t in enumerate(THRESHOLDS) if xp >= t)
    top = level >= len(THRESHOLDS) - 1
    lo = THRESHOLDS[level]
    hi = THRESHOLDS[level + 1] if not top else lo
    pct = 100 if top else round((xp - lo) * 100 / (hi - lo))
    badges = [
        ("first_lesson", "rocket", lessons >= 1),
        ("first_teach", "presentation", taught >= 1),
        ("mastery", "trophy", rows.filter(hours_learned__gte=Progress.GOAL_HOURS).exists()),
        ("explorer", "map", rows.filter(hours_learned__gte=1).count() >= 3),
        ("top_rated", "star", bool(rating["n"]) and (rating["a"] or 0) >= 4.5),
    ]
    return {"xp": xp, "level": level, "pct": pct, "next_xp": None if top else hi, "left": 0 if top else hi - xp,
            "top": top, "next_level": min(level + 1, len(THRESHOLDS) - 1),
            "next_name": tr(lang, f"lvl_{min(level + 1, len(THRESHOLDS) - 1)}"),
            "badges": [{"key": k, "icon": i, "on": on, "name": tr(lang, f"badge_{k}"), "title": f"{tr(lang, f'badge_{k}')}: {tr(lang, f'badge_{k}_d')}"} for k, i, on in badges],
            "earned": sum(1 for *_, on in badges if on), "total": len(badges)}
