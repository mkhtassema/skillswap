from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone

from .i18n import tr
from .validators import (
    clean_email_address, clean_person_name, clean_username, validate_icon_name, validate_meeting_link,
)
from .models import (
    Category, Location, Material, Skill, User, UserSkill,
)


class LangFormMixin:
    """Gives every field a translated label (key `f_<fieldname>`) and bootstrap classes."""

    def __init__(self, *args, lang="en", **kwargs):
        self.lang = lang
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            label = tr(lang, f"f_{name}")
            if label != f"f_{name}":
                field.label = label
            widget = field.widget
            css = "form-select" if isinstance(widget, forms.Select) else "form-control"
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            widget.attrs["class"] = (widget.attrs.get("class", "") + " " + css).strip()

    def localize_choices(self, field, prefix):
        f = self.fields[field]
        f.choices = [(v, tr(self.lang, f"{prefix}{v}")) for v, _ in f.choices if v != ""]


class RegisterForm(LangFormMixin, UserCreationForm):
    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "university", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for n in ("first_name", "last_name", "email"):
            self.fields[n].required = True
        L = self.lang
        f = self.fields
        self.error_messages = {**self.error_messages, "password_mismatch": tr(L, "v_mismatch")}
        f["email"].validators = []  # clean_email() applies the full, translated rule
        f["username"].widget.attrs.update(minlength=3, maxlength=30, autocomplete="username", autocapitalize="none",
                                          spellcheck="false", pattern=r"[A-Za-z0-9][A-Za-z0-9_.\-]{2,29}",
                                          **{"data-msg-pattern": tr(L, "err_username_chars")})
        f["username"].help_text = tr(L, "hint_username")
        for n in ("first_name", "last_name"):
            f[n].widget.attrs.update(minlength=2, maxlength=50, autocomplete="given-name" if n == "first_name" else "family-name",
                                     **{"data-rule": "name"})
            f[n].help_text = tr(L, "hint_name")
        f["email"].widget.attrs.update(maxlength=120, autocomplete="email", inputmode="email", autocapitalize="none",
                                       placeholder="name@university.kz", **{"data-rule": "email"})
        f["email"].help_text = tr(L, "hint_email")
        f["university"].widget.attrs.update(maxlength=120)
        f["university"].help_text = tr(L, "hint_university")
        f["password1"].widget.attrs.update(minlength=8, maxlength=64, autocomplete="new-password", **{"data-rule": "password"})
        f["password1"].help_text = tr(L, "hint_password")
        f["password2"].widget.attrs.update(minlength=8, maxlength=64, autocomplete="new-password", **{"data-match": "id_password1"})
        f["password2"].help_text = ""

    def clean_username(self):
        return clean_username(self.cleaned_data.get("username"), self.lang)

    def clean_first_name(self):
        return clean_person_name(self.cleaned_data.get("first_name"), self.lang)

    def clean_last_name(self):
        return clean_person_name(self.cleaned_data.get("last_name"), self.lang)

    def clean_email(self):
        return clean_email_address(self.cleaned_data.get("email"), self.lang)

    def clean_university(self):
        return " ".join((self.cleaned_data.get("university") or "").split())


class ProfileForm(LangFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "university", "bio", "language"]
        widgets = {"bio": forms.Textarea(attrs={"rows": 3, "maxlength": 600}), "language": forms.Select(choices=[
            ("en", "English"), ("ru", "Русский"), ("kk", "Қазақша")])}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.is_panel_user:  # staff: no university / bio
            del self.fields["university"], self.fields["bio"]
        staff = self.instance.is_panel_user
        for n in ("first_name", "last_name"):
            self.fields[n].required = not staff
        self.fields["email"].required = True
        for n in ("first_name", "last_name"):
            self.fields[n].widget.attrs.update(maxlength=50, **({} if staff else {"minlength": 2, "data-rule": "name"}))
        self.fields["email"].widget.attrs.update(maxlength=120, inputmode="email", **{"data-rule": "email"})
        if "university" in self.fields:
            self.fields["university"].widget.attrs.update(maxlength=120)
        self.fields["email"].validators = []  # clean_email() applies the full, translated rule

    def clean_first_name(self):
        raw = (self.cleaned_data.get("first_name") or "").strip()
        return "" if not raw and self.instance.is_panel_user else clean_person_name(raw, self.lang)

    def clean_last_name(self):
        raw = (self.cleaned_data.get("last_name") or "").strip()
        return "" if not raw and self.instance.is_panel_user else clean_person_name(raw, self.lang)

    def clean_email(self):
        return clean_email_address(self.cleaned_data.get("email"), self.lang, exclude_pk=self.instance.pk)

    def clean_university(self):
        return " ".join((self.cleaned_data.get("university") or "").split())

    def clean_bio(self):
        return (self.cleaned_data.get("bio") or "").strip()

    def clean_language(self):
        v = self.cleaned_data.get("language")
        if v not in ("en", "ru", "kk"):
            raise forms.ValidationError(tr(self.lang, "err_choice"))
        return v


class UserSkillForm(LangFormMixin, forms.ModelForm):
    class Meta:
        model = UserSkill
        fields = ["skill", "level", "description"]

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        taken = UserSkill.objects.filter(user=user).values_list("skill_id", flat=True) if user else []
        self.fields["skill"].queryset = Skill.objects.exclude(pk__in=taken).select_related("category")
        self.fields["skill"].label_from_instance = lambda o: o.name(self.lang)
        self.localize_choices("level", "level_")


class BookingForm(LangFormMixin, forms.Form):
    skill = forms.ModelChoiceField(queryset=Skill.objects.none())
    hours = forms.TypedChoiceField(coerce=int, choices=[(i, str(i)) for i in range(1, settings.MAX_LESSON_HOURS + 1)])
    scheduled_at = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        input_formats=["%Y-%m-%dT%H:%M"],
    )
    location = forms.ModelChoiceField(queryset=Location.objects.filter(is_active=True), required=False)
    note = forms.CharField(max_length=300, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def clean_scheduled_at(self):
        t = self.cleaned_data["scheduled_at"]
        now = timezone.now()
        if t <= now:
            raise forms.ValidationError(tr(self.lang, "err_past_time"))
        if t < now + timedelta(minutes=30):
            raise forms.ValidationError(tr(self.lang, "err_time_soon"))
        if t > now + timedelta(days=90):
            raise forms.ValidationError(tr(self.lang, "err_time_far"))
        return t

    def __init__(self, *args, mentor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["scheduled_at"].widget.attrs["min"] = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
        self.fields["scheduled_at"].widget.attrs["max"] = (timezone.localtime() + timedelta(days=90)).strftime("%Y-%m-%dT%H:%M")
        self.fields["scheduled_at"].widget.attrs["data-rule"] = "future"
        self.fields["skill"].queryset = Skill.objects.filter(offers__user=mentor)
        self.fields["skill"].label_from_instance = lambda o: o.name(self.lang)
        self.fields["location"].label_from_instance = lambda o: o.name(self.lang)
        self.fields["location"].empty_label = tr(self.lang, "online_or_tbd")
        self.fields["scheduled_at"].initial = (timezone.localtime() + timedelta(days=1)).replace(
            minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")


class MeetingLinkForm(LangFormMixin, forms.Form):
    meeting_link = forms.CharField(max_length=300, required=False,
                                   widget=forms.URLInput(attrs={"placeholder": "https://meet.google.com/abc-defg-hij", "maxlength": 300}))

    def clean_meeting_link(self):
        return validate_meeting_link(self.cleaned_data.get("meeting_link"), self.lang)


class MaterialForm(LangFormMixin, forms.ModelForm):
    class Meta:
        model = Material
        fields = ["title", "file"]

    def clean_title(self):
        t = " ".join((self.cleaned_data.get("title") or "").split())
        if not 2 <= len(t) <= 100:
            raise forms.ValidationError(tr(self.lang, "err_title_short"))
        return t

    def clean_file(self):
        f = self.cleaned_data["file"]
        if f.size == 0:
            raise forms.ValidationError(tr(self.lang, "err_file_empty"))
        if len(f.name) > 100:
            f.name = f.name[-100:]
        ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""
        if ext not in settings.ALLOWED_UPLOAD_EXT:
            raise forms.ValidationError(tr(self.lang, "err_file_type", types=", ".join(sorted(settings.ALLOWED_UPLOAD_EXT))))
        if f.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
            raise forms.ValidationError(tr(self.lang, "err_file_size", mb=settings.MAX_UPLOAD_MB))
        return f


class ReviewForm(LangFormMixin, forms.Form):
    rating = forms.TypedChoiceField(coerce=int, choices=[(i, "★" * i) for i in range(5, 0, -1)])
    comment = forms.CharField(max_length=300, required=False, widget=forms.Textarea(attrs={"rows": 2}))


class DisputeForm(LangFormMixin, forms.Form):
    reason = forms.CharField(min_length=5, max_length=600, widget=forms.Textarea(attrs={"rows": 3}))


class MessageForm(forms.Form):
    body = forms.CharField(max_length=1000, strip=True)


# ----------------------------------------------------------------- admin panel forms
def _name_min(form, field):
    v = " ".join((form.cleaned_data.get(field) or "").split())
    if len(v) < 2:
        raise forms.ValidationError(tr(form.lang, "err_title_short"))
    return v


class CategoryForm(LangFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name_en", "name_ru", "name_kk"]

    def clean_name_en(self): return _name_min(self, "name_en")
    def clean_name_ru(self): return _name_min(self, "name_ru")
    def clean_name_kk(self): return _name_min(self, "name_kk")


class SkillForm(LangFormMixin, forms.ModelForm):
    class Meta:
        model = Skill
        fields = ["category", "icon", "name_en", "name_ru", "name_kk", "description"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].label_from_instance = lambda o: o.name(self.lang)
        self.fields["icon"].required = True

    def clean_icon(self): return validate_icon_name(self.cleaned_data.get("icon"), self.lang)
    def clean_name_en(self): return _name_min(self, "name_en")
    def clean_name_ru(self): return _name_min(self, "name_ru")
    def clean_name_kk(self): return _name_min(self, "name_kk")


class LocationForm(LangFormMixin, forms.ModelForm):
    class Meta:
        model = Location
        fields = ["name_en", "name_ru", "name_kk", "address_en", "address_ru", "address_kk",
                  "latitude", "longitude", "description_en", "description_ru", "description_kk", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for n in ("name_ru", "name_kk"):
            self.fields[n].required = True

    def _place_name(self, field):
        v = " ".join((self.cleaned_data.get(field) or "").split())
        if not 2 <= len(v) <= 100:
            raise forms.ValidationError(tr(self.lang, "err_place_name"))
        return v

    def clean_name_en(self): return self._place_name("name_en")
    def clean_name_ru(self): return self._place_name("name_ru")
    def clean_name_kk(self): return self._place_name("name_kk")

    def clean_latitude(self):
        v = self.cleaned_data["latitude"]
        if not -90 <= v <= 90:
            raise forms.ValidationError(tr(self.lang, "err_latitude"))
        return v

    def clean_longitude(self):
        v = self.cleaned_data["longitude"]
        if not -180 <= v <= 180:
            raise forms.ValidationError(tr(self.lang, "err_longitude"))
        return v


class UserPanelForm(LangFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "university", "role", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.localize_choices("role", "role_")
        self.fields["email"].validators = []
        self.fields["email"].required = True
        for n in ("first_name", "last_name"):
            self.fields[n].required = False  # staff accounts (admin / moderator) may have no personal name

    def clean_username(self):
        return clean_username(self.cleaned_data.get("username"), self.lang, exclude_pk=self.instance.pk)

    def _name(self, field):
        raw = (self.cleaned_data.get(field) or "").strip()
        if not raw and self.data.get("role") != User.ROLE_STUDENT:
            return ""
        return clean_person_name(raw, self.lang)

    def clean_first_name(self):
        return self._name("first_name")

    def clean_last_name(self):
        return self._name("last_name")

    def clean_email(self):
        return clean_email_address(self.cleaned_data.get("email"), self.lang, exclude_pk=self.instance.pk)


class WalletAdjustForm(LangFormMixin, forms.Form):
    hours = forms.IntegerField(min_value=-50, max_value=50)
    note = forms.CharField(max_length=200, required=False)

    def clean_hours(self):
        v = self.cleaned_data["hours"]
        if v == 0:
            raise forms.ValidationError(tr(self.lang, "err_zero_hours"))
        return v


class ResolveForm(LangFormMixin, forms.Form):
    resolution = forms.ChoiceField(choices=[("pay_mentor", ""), ("refund_learner", "")], widget=forms.RadioSelect)
    admin_note = forms.CharField(max_length=300, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.localize_choices("resolution", "resolution_")
        self.fields["resolution"].widget.attrs["class"] = "form-check-input"
