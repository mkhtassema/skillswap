"""Shared validation rules (server side is the authority; the browser only gives instant hints)."""
import re

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import get_language

from .i18n import tr

USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")
NAME_RE = re.compile(r"^[^\W\d_][^\W\d_ '\-]*(?:[ '\-][^\W\d_]+)*$", re.UNICODE)
EMAIL_RE = re.compile(r"^[^\s@]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")


def _lang():
    return (get_language() or "en")[:2]


def clean_username(value, lang, exclude_pk=None):
    from .models import User
    v = (value or "").strip()
    if len(v) < 3 or len(v) > 30:
        raise ValidationError(tr(lang, "err_username_len"))
    if not USERNAME_RE.match(v):
        raise ValidationError(tr(lang, "err_username_chars"))
    qs = User.objects.filter(username__iexact=v)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    if qs.exists():
        raise ValidationError(tr(lang, "err_username_taken"))
    return v


def clean_person_name(value, lang):
    v = " ".join((value or "").split())
    if len(v) < 2 or len(v) > 50:
        raise ValidationError(tr(lang, "err_name_len"))
    if not NAME_RE.match(v):
        raise ValidationError(tr(lang, "err_name_chars"))
    return v[:1].upper() + v[1:]


def clean_email_address(value, lang, exclude_pk=None):
    from .models import User
    v = (value or "").strip().lower()
    if len(v) > 120:
        raise ValidationError(tr(lang, "err_email_len"))
    if not EMAIL_RE.match(v):
        raise ValidationError(tr(lang, "err_email_format"))
    qs = User.objects.filter(email__iexact=v)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    if qs.exists():
        raise ValidationError(tr(lang, "err_email_taken"))
    return v


class LetterAndDigitValidator:
    """Password must mix letters and digits, has no spaces and is at most 64 characters."""

    def validate(self, password, user=None):
        lang = _lang()
        if len(password) > 64:
            raise ValidationError(tr(lang, "err_pw_long"))
        if " " in password:
            raise ValidationError(tr(lang, "err_pw_spaces"))
        if not (re.search(r"[^\W\d_]", password) and re.search(r"\d", password)):
            raise ValidationError(tr(lang, "err_pw_mix"))

    def get_help_text(self):
        return tr(_lang(), "hint_password")


def validate_icon_name(value, lang):
    from .templatetags.skillswap_tags import _ICON_DIR, _NAME
    v = (value or "").strip()
    if not _NAME.match(v) or not (_ICON_DIR / f"{v}.svg").exists():
        raise ValidationError(tr(lang, "err_icon_unknown"))
    return v


# Online lessons happen outside the site, so only links to well-known meeting services are accepted.
MEETING_HOSTS = ("zoom.us", "zoom.com", "meet.google.com", "teams.microsoft.com", "teams.live.com", "t.me", "telegram.me",
                 "discord.gg", "discord.com", "whereby.com", "meet.jit.si", "join.skype.com", "webex.com", "meet.google.com")


def validate_meeting_link(value, lang):
    """Empty value removes the link. Otherwise: https only, no credentials, host must be a known service."""
    from urllib.parse import urlsplit
    v = (value or "").strip()
    if not v:
        return ""
    if len(v) > 300 or any(c.isspace() for c in v):
        raise ValidationError(tr(lang, "err_link_invalid"))
    parts = urlsplit(v)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValidationError(tr(lang, "err_link_invalid"))
    host = parts.hostname.lower()
    if not any(host == h or host.endswith("." + h) for h in MEETING_HOSTS):
        raise ValidationError(tr(lang, "err_link_host", hosts="Zoom, Google Meet, Teams, Telegram, Discord, Jitsi"))
    return v


# --- Django's own password validators with translated messages (Django ships no Kazakh texts) ---
from django.contrib.auth import password_validation as _pv  # noqa: E402


class _Translated:
    key = ""

    def _wrap(self, call):
        try:
            call()
        except ValidationError:
            raise ValidationError(tr(_lang(), self.key, **self._params()))

    def _params(self):
        return {}


class MinLength(_Translated, _pv.MinimumLengthValidator):
    key = "err_pw_short"

    def _params(self):
        return {"n": self.min_length}

    def validate(self, password, user=None):
        self._wrap(lambda: super(MinLength, self).validate(password, user))

    def get_help_text(self):
        return tr(_lang(), "err_pw_short", n=self.min_length)


class CommonPassword(_Translated, _pv.CommonPasswordValidator):
    key = "err_pw_common"

    def validate(self, password, user=None):
        self._wrap(lambda: super(CommonPassword, self).validate(password, user))

    def get_help_text(self):
        return tr(_lang(), self.key)


class NumericPassword(_Translated, _pv.NumericPasswordValidator):
    key = "err_pw_numeric"

    def validate(self, password, user=None):
        self._wrap(lambda: super(NumericPassword, self).validate(password, user))

    def get_help_text(self):
        return tr(_lang(), self.key)


class SimilarPassword(_Translated, _pv.UserAttributeSimilarityValidator):
    key = "err_pw_similar"

    def validate(self, password, user=None):
        self._wrap(lambda: super(SimilarPassword, self).validate(password, user))

    def get_help_text(self):
        return tr(_lang(), self.key)
