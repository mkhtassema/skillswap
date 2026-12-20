import re
from functools import lru_cache
from pathlib import Path

from django import template
from django.conf import settings
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from core.i18n import tr

register = template.Library()


@register.simple_tag(takes_context=True)
def t(context, key, **kwargs):
    """{% t 'key' %} or {% t 'key' name=value %} -> text in the current language."""
    return tr(context.get("lang", "en"), key, **kwargs)


@register.simple_tag(takes_context=True)
def tk(context, prefix, suffix):
    """Dynamic key: {% tk 'status_' lesson.status %}"""
    return tr(context.get("lang", "en"), f"{prefix}{suffix}")


@register.filter
def lname(obj, lang):
    """Localised name of a Skill / Category."""
    return obj.name(lang) if obj is not None else ""


@register.filter
def ulabel(user, lang):
    """User name; staff without a personal name show their translated role."""
    return user.label(lang)


@register.filter
def laddress(obj, lang):
    """Localised address of a Location."""
    return obj.address(lang) if obj is not None else ""


@register.filter
def ldesc(obj, lang):
    """Localised description of a Location."""
    return obj.description(lang) if obj is not None else ""


@register.simple_tag(takes_context=True)
def notif_text(context, n):
    from core.models import Skill

    lang = context.get("lang", "en")
    params = dict(n.payload or {})
    if "skill_id" in params:
        skill = Skill.objects.filter(pk=params["skill_id"]).first()
        params["skill"] = skill.name(lang) if skill else "?"
    if "resolution" in params:
        params["resolution"] = tr(lang, f"resolution_{params['resolution']}")
    if "hours" in params and n.kind == "wallet_adjusted":
        params["hours"] = f"{params['hours']:+d}"
    return tr(lang, f"notif_{n.kind}", **params)


@register.filter
def stars(value):
    value = int(round(value or 0))
    return "★" * value + "☆" * (5 - value)


@register.filter
def get_item(d, key):
    return d.get(key)


# ---- Lucide icons (static/vendor/lucide/<name>.svg), inlined so they take the text colour
_ICON_DIR = Path(settings.BASE_DIR) / "static" / "vendor" / "lucide"
_NAME = re.compile(r"^[a-z0-9-]{1,40}$")


@lru_cache(maxsize=None)
def _icon_inner(name):
    if not _NAME.match(name or "") or not (_ICON_DIR / f"{name}.svg").exists():
        name = "graduation-cap"
    raw = (_ICON_DIR / f"{name}.svg").read_text(encoding="utf8")
    return re.sub(r"</?svg[^>]*>|<!--.*?-->", "", raw, flags=re.S).strip()


@register.simple_tag
def icon(name, css=""):
    """{% icon 'hourglass' %} or {% icon skill.icon 'ic-lg' %}: inline SVG icon."""
    return format_html(
        '<svg class="ic {}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>',
        css, mark_safe(_icon_inner(name)))


@register.simple_tag
def icon_inner(name):
    """Only the shapes, for placing an icon inside another <svg>."""
    return mark_safe(_icon_inner(name))


ENT_ICONS = {"users": "users", "categories": "folder-kanban", "skills": "library", "locations": "map-pin",
             "lessons": "book-open", "transactions": "hourglass", "complaints": "triangle-alert", "reviews": "star"}


@register.simple_tag
def ent_icon(key):
    return icon(ENT_ICONS.get(key, "folder-kanban"))
