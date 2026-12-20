"""Custom administrator panel (/panel/) with role-based access.

 * administrator  - everything (users, wallets, catalogue, complaints, ledger)
 * moderator      - catalogue (categories, skills, places), complaints, read-only lessons
 * student        - no access (HTTP 403)
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Sum
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services
from .forms import CategoryForm, LocationForm, ResolveForm, SkillForm, UserPanelForm, WalletAdjustForm
from .i18n import tr
from .models import Category, Complaint, Lesson, Location, Skill, User, Wallet, WalletTransaction

ADMIN, MOD = "admin", "moderator"


def _dt(v):
    return timezone.localtime(v).strftime("%d.%m.%Y %H:%M") if v else "—"


ENTITIES = {
    "users": dict(
        model=User, form=UserPanelForm, roles={ADMIN}, add=False, edit=True, delete=True,
        qs=lambda: User.objects.select_related("wallet").order_by("id"),
        cols=[("col_id", lambda o, l: o.pk), ("f_username", lambda o, l: o.username),
              ("col_name", lambda o, l: o.get_full_name() or "—"), ("f_email", lambda o, l: o.email),
              ("col_role", lambda o, l: tr(l, f"role_{o.role}")),
              ("col_hours", lambda o, l: f"{o.wallet.available} + {o.wallet.reserved}" if hasattr(o, "wallet") and not o.is_panel_user else "—"),
              ("col_active", lambda o, l: "✓" if o.is_active else "✗")],
    ),
    "categories": dict(
        model=Category, form=CategoryForm, roles={ADMIN, MOD}, add=True, edit=True, delete=True,
        qs=lambda: Category.objects.annotate(n=Count("skills")).order_by("id"),
        cols=[("col_id", lambda o, l: o.pk), ("f_name_en", lambda o, l: o.name_en),
              ("f_name_ru", lambda o, l: o.name_ru), ("f_name_kk", lambda o, l: o.name_kk),
              ("col_skills", lambda o, l: o.n)],
    ),
    "skills": dict(
        model=Skill, form=SkillForm, roles={ADMIN, MOD}, add=True, edit=True, delete=True,
        qs=lambda: Skill.objects.select_related("category").annotate(n=Count("offers")).order_by("id"),
        cols=[("col_id", lambda o, l: o.pk), ("col_icon", lambda o, l: o.icon), ("f_name_en", lambda o, l: o.name_en),
              ("f_name_ru", lambda o, l: o.name_ru), ("f_name_kk", lambda o, l: o.name_kk),
              ("f_category", lambda o, l: o.category.name(l)), ("col_mentors", lambda o, l: o.n)],
    ),
    "locations": dict(
        model=Location, form=LocationForm, roles={ADMIN, MOD}, add=True, edit=True, delete=True,
        qs=lambda: Location.objects.order_by("id"),
        cols=[("col_id", lambda o, l: o.pk), ("f_name_en", lambda o, l: o.name_en), ("f_name_ru", lambda o, l: o.name_ru or "—"),
              ("f_name_kk", lambda o, l: o.name_kk or "—"), ("f_address", lambda o, l: o.address(l)),
              ("col_coords", lambda o, l: f"{o.latitude}, {o.longitude}"), ("col_active", lambda o, l: "✓" if o.is_active else "✗")],
    ),
    "lessons": dict(
        model=Lesson, form=None, roles={ADMIN, MOD}, add=False, edit=False, delete=False,
        qs=lambda: Lesson.objects.select_related("skill", "learner", "mentor").order_by("-id"),
        cols=[("col_id", lambda o, l: o.pk), ("col_skill", lambda o, l: o.skill.name(l)),
              ("col_learner", lambda o, l: o.learner.username), ("col_mentor", lambda o, l: o.mentor.username),
              ("col_when", lambda o, l: _dt(o.scheduled_at)), ("col_hours", lambda o, l: o.hours),
              ("col_status", lambda o, l: tr(l, f"status_{o.status}")),
              ("col_created", lambda o, l: _dt(o.created_at)), ("col_updated", lambda o, l: _dt(o.updated_at))],
    ),
    "transactions": dict(
        model=WalletTransaction, form=None, roles={ADMIN}, add=False, edit=False, delete=False,
        qs=lambda: WalletTransaction.objects.select_related("wallet__user", "lesson").order_by("-id"),
        cols=[("col_id", lambda o, l: o.pk), ("col_when", lambda o, l: _dt(o.created_at)),
              ("col_user", lambda o, l: o.wallet.user.username), ("col_kind", lambda o, l: tr(l, f"tx_{o.kind}")),
              ("col_hours", lambda o, l: f"{o.sign}{abs(o.hours)}"), ("col_balance", lambda o, l: f"{o.balance_after} + {o.reserved_after}"),
              ("col_lesson", lambda o, l: f"#{o.lesson_id}" if o.lesson_id else "—")],
    ),
    "complaints": dict(
        model=Complaint, form=None, roles={ADMIN, MOD}, add=False, edit=False, delete=False, resolve=True,
        qs=lambda: Complaint.objects.select_related("lesson__skill", "reporter").order_by("status", "-id"),
        cols=[("col_id", lambda o, l: o.pk), ("col_lesson", lambda o, l: f"#{o.lesson_id}"),
              ("col_reporter", lambda o, l: o.reporter.username), ("col_reason", lambda o, l: o.reason[:60]),
              ("col_status", lambda o, l: tr(l, f"complaint_{o.status}")), ("col_when", lambda o, l: _dt(o.created_at))],
    ),
}


def _check(request, entity=None):
    user = request.user
    if not user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not user.is_panel_user:
        raise PermissionDenied
    if entity is not None:
        cfg = ENTITIES.get(entity)
        if cfg is None:
            raise PermissionDenied
        if user.role not in cfg["roles"]:
            raise PermissionDenied
    return None


def _nav(user):
    return [k for k, c in ENTITIES.items() if user.role in c["roles"]]


def _ctx(request, **extra):
    return {"nav": _nav(request.user), "entities": ENTITIES, **extra}


def panel_home(request):
    if (r := _check(request)):
        return r
    stats = {
        "users": User.objects.filter(role=User.ROLE_STUDENT).count(),
        "lessons": Lesson.objects.count(),
        "active": Lesson.objects.filter(status__in=Lesson.ACTIVE).count(),
        "hours": Lesson.objects.filter(status=Lesson.COMPLETED).aggregate(s=Sum("hours"))["s"] or 0,
        "open_complaints": Complaint.objects.filter(status=Complaint.OPEN).count(),
        "skills": Skill.objects.count(),
        "locations": Location.objects.count(),
    }
    latest = Complaint.objects.filter(status=Complaint.OPEN).select_related("reporter")[:5]
    return render(request, "panel/home.html", _ctx(request, stats=stats, latest=latest))


def panel_list(request, entity):
    if (r := _check(request, entity)):
        return r
    cfg = ENTITIES[entity]
    lang = request.lang
    q = request.GET.get("q", "").strip().casefold()
    rows = []
    for obj in cfg["qs"]():
        cells = [fn(obj, lang) for _, fn in cfg["cols"]]
        if q and q not in " ".join(str(c) for c in cells).casefold():
            continue
        rows.append((obj, cells))
    page = Paginator(rows, 12).get_page(request.GET.get("page"))
    return render(request, "panel/list.html", _ctx(
        request, entity=entity, cfg=cfg, headers=[h for h, _ in cfg["cols"]], page=page, q=request.GET.get("q", "")))


def panel_edit(request, entity, pk=None):
    if (r := _check(request, entity)):
        return r
    cfg = ENTITIES[entity]
    if (pk is None and not cfg["add"]) or (pk is not None and not cfg["edit"]):
        raise PermissionDenied
    obj = get_object_or_404(cfg["model"], pk=pk) if pk else None
    form = cfg["form"](request.POST or None, instance=obj, lang=request.lang)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        if entity == "users":
            if saved.pk == request.user.pk and saved.role != ADMIN:
                saved.role = ADMIN  # an administrator cannot lock himself out
                saved.is_active = True
                saved.save()
                messages.warning(request, tr(request.lang, "err_self_demote"))
            Wallet.objects.get_or_create(user=saved)  # a student always needs a wallet
        messages.success(request, tr(request.lang, "msg_saved"))
        return redirect("panel_list", entity=entity)
    extra = {}
    if entity == "users" and obj and not obj.is_panel_user:  # only students trade hours
        extra["adjust_form"] = WalletAdjustForm(lang=request.lang)
        extra["wallet"] = getattr(obj, "wallet", None)
    return render(request, "panel/form.html", _ctx(request, entity=entity, form=form, obj=obj, **extra))


@require_POST
def panel_delete(request, entity, pk):
    if (r := _check(request, entity)):
        return r
    cfg = ENTITIES[entity]
    if not cfg["delete"]:
        raise PermissionDenied
    obj = get_object_or_404(cfg["model"], pk=pk)
    if entity == "users":
        if obj.pk == request.user.pk:
            messages.error(request, tr(request.lang, "err_self_delete"))
            return redirect("panel_list", entity=entity)
        if Lesson.objects.filter(learner=obj).exists() or Lesson.objects.filter(mentor=obj).exists():
            messages.error(request, tr(request.lang, "err_user_has_lessons"))
            return redirect("panel_list", entity=entity)
    try:
        obj.delete()
    except ProtectedError:
        messages.error(request, tr(request.lang, "err_in_use"))
    else:
        messages.success(request, tr(request.lang, "msg_deleted"))
    return redirect("panel_list", entity=entity)


@require_POST
def panel_wallet_adjust(request, pk):
    if (r := _check(request, "users")):
        return r
    user = get_object_or_404(User, pk=pk)
    form = WalletAdjustForm(request.POST, lang=request.lang)
    if form.is_valid():
        try:
            services.adjust_wallet(user, form.cleaned_data["hours"], request.user, form.cleaned_data["note"])
        except services.ServiceError as e:
            messages.error(request, tr(request.lang, e.key, **e.params))
        else:
            messages.success(request, tr(request.lang, "msg_saved"))
    else:
        messages.error(request, tr(request.lang, "err_invalid_form"))
    return redirect("panel_edit", entity="users", pk=pk)


def panel_complaint(request, pk):
    if (r := _check(request, "complaints")):
        return r
    complaint = get_object_or_404(Complaint.objects.select_related("lesson__skill", "lesson__learner", "lesson__mentor", "reporter"), pk=pk)
    form = ResolveForm(request.POST or None, lang=request.lang)
    if request.method == "POST" and form.is_valid():
        try:
            services.resolve_complaint(pk, request.user, form.cleaned_data["resolution"], form.cleaned_data["admin_note"])
        except services.ServiceError as e:
            messages.error(request, tr(request.lang, e.key, **e.params))
        else:
            messages.success(request, tr(request.lang, "msg_saved"))
            return redirect("panel_list", entity="complaints")
    return render(request, "panel/complaint.html", _ctx(
        request, entity="complaints", complaint=complaint, form=form,
        transactions=complaint.lesson.transactions.select_related("wallet__user")))
