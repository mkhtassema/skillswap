"""Search over three entity types: mentors (users), skills and meeting places.

Mentors are matched by name, username, university and the skills they teach (not by free-text bio).
Matching is done in Python with casefold() so that Cyrillic / Kazakh letters are
case-insensitive on every database (SQLite LIKE is not). All words of the query
must be found (AND). Results are ranked: name match > other fields.

Filters (optional):
 * category - only skills of this category / mentors who teach a skill of this category
 * level    - only mentors who teach at this level (beginner / intermediate / advanced);
              skills are kept when at least one mentor teaches them at this level
  * rating   - only mentors whose average review rating is at least this many stars (unrated mentors are left out)
Places have no category, level or rating, so they are left out while a filter is active.
With a filter or a sort order chosen, an empty query lists everything that matches.

Sorting: relevance (default) | rating (best mentors first) | lessons (most completed lessons) |
level (most experienced first) | newest | az (alphabetical).
"""
from django.db.models import Avg, Count, Prefetch

from .models import Lesson, Location, Review, Skill, User, UserSkill

LEVELS = [v for v, _ in UserSkill.LEVELS]
LEVEL_RANK = {v: i + 1 for i, v in enumerate(LEVELS)}  # beginner < intermediate < advanced
SORTS = ("relevance", "rating", "lessons", "level", "newest", "az")


def _norm(s):
    return (s or "").casefold().replace("ё", "е")


def _tokens(q):
    return [t for t in _norm(q).split() if t]


def _score(tokens, primary, secondary):
    if not tokens:
        return 1  # browsing by filters only
    p, s = _norm(" ".join(primary)), _norm(" ".join(secondary))
    hay = p + " " + s
    if not all(t in hay for t in tokens):
        return 0
    score = 1
    for t in tokens:
        if t in p:
            score += 5
            if any(w.startswith(t) for w in p.split()):
                score += 3
    return score


_MENTOR_KEYS = {
    "rating": lambda r: (-(r[1].rating or 0), -r[1].reviews, -r[0]),
    "lessons": lambda r: (-r[1].lessons_done, -(r[1].rating or 0)),
    "level": lambda r: (-r[1].level_rank, -(r[1].rating or 0)),
    "newest": lambda r: -r[1].date_joined.timestamp(),
    "az": lambda r: _norm(r[1].get_full_name() or r[1].username),
}


def clean_filters(category, level):
    """Turn raw GET values into (category_id | None, level | None)."""
    try:
        category = int(category) if category else None
    except (TypeError, ValueError):
        category = None
    level = level if level in LEVELS else None
    return category, level


def clean_sort(sort):
    return sort if sort in SORTS else "relevance"


def clean_rating(value):
    try:
        return max(0, min(5, int(value or 0)))
    except (TypeError, ValueError):
        return 0


def run_search(q, kind, lang, category=None, level=None, sort="relevance", min_rating=0):
    category, level = clean_filters(category, level)
    sort, min_rating = clean_sort(sort), clean_rating(min_rating)
    filtered = bool(category or level or min_rating)
    tokens = _tokens(q)
    out = {"mentors": [], "skills": [], "places": []}
    if not tokens and not filtered and sort == "relevance":
        return {**out, "total": 0}

    offers_qs = UserSkill.objects.select_related("skill__category")
    if category:
        offers_qs = offers_qs.filter(skill__category_id=category)
    if level:
        offers_qs = offers_qs.filter(level=level)

    if kind in ("all", "skills"):
        skills = Skill.objects.select_related("category").prefetch_related(Prefetch("offers", queryset=offers_qs, to_attr="hits"))
        if category:
            skills = skills.filter(category_id=category)
        for sk in skills:
            if level and not sk.hits:
                continue
            names = [sk.name_en, sk.name_ru, sk.name_kk]
            cat = [sk.category.name_en, sk.category.name_ru, sk.category.name_kk]
            sc = _score(tokens, names, cat + [sk.description])
            if sc:
                out["skills"].append((sc, sk, len(sk.hits)))

    if kind in ("all", "mentors"):
        ratings = {r["lesson__mentor"]: r for r in
                   Review.objects.values("lesson__mentor").annotate(a=Avg("rating"), n=Count("id"))}
        lessons_done = dict(Lesson.objects.filter(status=Lesson.COMPLETED).values_list("mentor")
                            .annotate(n=Count("id")).values_list("mentor", "n"))
        users = (User.objects.filter(is_active=True, role=User.ROLE_STUDENT, offered_skills__in=offers_qs).distinct()
                 .prefetch_related(Prefetch("offered_skills", queryset=offers_qs, to_attr="hits")))
        for u in users:
            skill_names = [n for o in u.hits for n in (o.skill.name_en, o.skill.name_ru, o.skill.name_kk)]
            descriptions = [o.description for o in u.hits]
            sc = _score(tokens, [u.get_full_name(), u.username] + skill_names, [u.university] + descriptions)
            if sc:
                r = ratings.get(u.pk) or {}
                u.rating, u.reviews = r.get("a"), r.get("n", 0)
                if min_rating and (u.rating or 0) < min_rating:
                    continue
                u.lessons_done = lessons_done.get(u.pk, 0)
                u.level_rank = max((LEVEL_RANK.get(o.level, 0) for o in u.hits), default=0)
                out["mentors"].append((sc, u, u.hits))

    if kind in ("all", "places") and not filtered:
        for loc in Location.objects.filter(is_active=True):
            sc = _score(tokens, [loc.name_en, loc.name_ru, loc.name_kk], loc.all_texts()[3:])
            if sc:
                out["places"].append((sc, loc))

    out["mentors"].sort(key=_MENTOR_KEYS.get(sort, lambda r: -r[0]))
    if sort == "az":
        out["skills"].sort(key=lambda r: _norm(r[1].name(lang)))
        out["places"].sort(key=lambda r: _norm(r[1].name(lang)))
    elif sort == "newest":
        out["skills"].sort(key=lambda r: -r[1].pk)
        out["places"].sort(key=lambda r: -r[1].pk)
    elif sort in ("rating", "lessons", "level"):
        out["skills"].sort(key=lambda r: (-r[2], -r[0]))  # skills with most mentors first
        out["places"].sort(key=lambda r: -r[0])
    else:
        out["skills"].sort(key=lambda r: -r[0])
        out["places"].sort(key=lambda r: -r[0])
    out["total"] = sum(len(v) for v in out.values())
    return out
