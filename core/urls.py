from django.contrib.auth import views as auth_views
from django.urls import path, reverse
from django.views.decorators.http import require_POST

from . import panel, views
from .forms import LangFormMixin  # noqa: F401
from django.contrib.auth.forms import AuthenticationForm


class LoginForm(LangFormMixin, AuthenticationForm):
    """Sign in with username OR e-mail, case-insensitive, with translated errors."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .i18n import tr
        self.error_messages = {"invalid_login": tr(self.lang, "err_login_invalid"), "inactive": tr(self.lang, "err_login_inactive")}
        self.fields["username"].label = tr(self.lang, "f_login")
        self.fields["username"].widget.attrs.update(autocomplete="username", autocapitalize="none", spellcheck="false", maxlength=120)
        self.fields["password"].widget.attrs.update(autocomplete="current-password", maxlength=128, **{"data-rule": "password-login"})

    def clean(self):
        from .models import User
        raw = (self.cleaned_data.get("username") or "").strip()
        if raw:
            u = (User.objects.filter(email__iexact=raw).first() if "@" in raw
                 else User.objects.filter(username__iexact=raw).first())
            self.cleaned_data["username"] = u.get_username() if u else raw
        return super().clean()


class LangLoginView(auth_views.LoginView):
    template_name = "login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_form_kwargs(self):
        kw = super().get_form_kwargs()
        kw["lang"] = self.request.lang
        return kw

    def get_default_redirect_url(self):
        # administrators and moderators work in the panel, students in their dashboard
        return reverse("panel_home" if self.request.user.is_panel_user else "dashboard")


urlpatterns = [
    path("", views.home, name="home"),
    path("lang/<str:code>/", views.set_language, name="set_language"),
    path("register/", views.register, name="register"),
    path("login/", LangLoginView.as_view(), name="login"),
    path("logout/", require_POST(auth_views.LogoutView.as_view()), name="logout"),
    path("dashboard/", views.dashboard, name="dashboard"),

    path("profile/", views.profile, name="profile"),
    path("profile/edit/", views.profile_edit, name="profile_edit"),
    path("profile/skills/add/", views.skill_add, name="skill_add"),
    path("profile/skills/<int:pk>/remove/", views.skill_remove, name="skill_remove"),
    path("u/<str:username>/", views.public_profile, name="public_profile"),
    path("skills/", views.skills, name="skills"),
    path("skills/<int:pk>/", views.skill_detail, name="skill_detail"),

    path("lessons/", views.lessons, name="lessons"),
    path("lessons/<int:pk>/", views.lesson_detail, name="lesson_detail"),
    path("lessons/<int:pk>/do/<str:action>/", views.lesson_action, name="lesson_action"),
    path("lessons/<int:pk>/dispute/", views.lesson_dispute, name="lesson_dispute"),
    path("lessons/<int:pk>/material/", views.lesson_material, name="lesson_material"),
    path("lessons/<int:pk>/link/", views.lesson_link, name="lesson_link"),
    path("lessons/<int:pk>/review/", views.lesson_review, name="lesson_review"),
    path("materials/<int:pk>/download/", views.material_download, name="material_download"),

    path("wallet/", views.wallet, name="wallet"),
    path("progress/", views.progress, name="progress"),

    path("chat/", views.chat_inbox, name="chat_inbox"),
    path("chat/<str:username>/", views.chat_thread, name="chat_thread"),
    path("chat/<str:username>/send/", views.chat_send, name="chat_send"),
    path("chat/<str:username>/poll/", views.chat_poll, name="chat_poll"),

    path("notifications/", views.notifications, name="notifications"),
    path("notifications/read/", views.notifications_read, name="notifications_read"),
    path("notifications/<int:pk>/go/", views.notification_go, name="notification_go"),

    path("map/", views.map_view, name="map"),
    path("api/locations/", views.locations_api, name="locations_api"),
    path("search/", views.search, name="search"),

    path("panel/", panel.panel_home, name="panel_home"),
    path("panel/complaints/<int:pk>/", panel.panel_complaint, name="panel_complaint"),
    path("panel/users/<int:pk>/wallet/", panel.panel_wallet_adjust, name="panel_wallet_adjust"),
    path("panel/<str:entity>/", panel.panel_list, name="panel_list"),
    path("panel/<str:entity>/add/", panel.panel_edit, name="panel_add"),
    path("panel/<str:entity>/<int:pk>/edit/", panel.panel_edit, name="panel_edit"),
    path("panel/<str:entity>/<int:pk>/delete/", panel.panel_delete, name="panel_delete"),
]
