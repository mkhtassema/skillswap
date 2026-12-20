from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, Q, Sum
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import gamify, services
from .forms import (
    BookingForm, DisputeForm, MaterialForm, MeetingLinkForm, MessageForm, ProfileForm, RegisterForm, ReviewForm, UserSkillForm,
)
from .i18n import tr
from .middleware import SUPPORTED
from .models import (
    Lesson, Location, Material, Message, Notification, Progress, Review, Skill, User, UserSkill, Wallet,
    WalletTransaction, Category,
)
from .search import LEVELS, SORTS, clean_filters, clean_rating, clean_sort, run_search


# ------------------------------------------------------------------ helpers
def flash_error(request, exc):
    messages.error(request, tr(request.lang, exc.key, **exc.params))


def flash(request, key, level="success", celebrate=False, **params):
    getattr(messages, level)(request, tr(request.lang, key, **params), extra_tags="celebrate" if celebrate else "")


def student_only(view):
    """Learner / mentor pages. Administrators and moderators have their own interface (the panel),
    so they are sent there instead."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.user.is_panel_user:
            return redirect("panel_home")
        return view(request, *args, **kwargs)
    return login_required(wrapper)


def permission_denied(request, exception=None):
    return render(request, "403.html", status=403)


# ------------------------------------------------------------------ public pages
def home(request):
    done = Lesson.objects.filter(status=Lesson.COMPLETED)
    stats = {
        "users": User.objects.filter(is_active=True, role=User.ROLE_STUDENT).count(),
        "lessons": done.count(),
        "hours": done.aggregate(s=Sum("hours"))["s"] or 0,
        "skills": Skill.objects.count(),
    }
    skills = Skill.objects.annotate(n=Count("offers")).order_by("-n", "name_en")[:8]
    categories = Category.objects.prefetch_related("skills").all()
    return render(request, "home.html", {"stats": stats, "skills": skills, "categories": categories})


def set_language(request, code):
    if code in SUPPORTED:
        request.session["lang"] = code
        if request.user.is_authenticated and request.user.language != code:
            request.user.language = code
            request.user.save(update_fields=["language"])
    target = request.META.get("HTTP_REFERER") or "/"
    if not target.startswith(("http://", "https://")) or request.get_host() in target:
        return redirect(target)
    return redirect("home")


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegisterForm(request.POST or None, lang=request.lang)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.language = request.lang
        user.save()
        services.create_wallet_with_bonus(user)
        login(request, user)
        flash(request, "msg_welcome", celebrate=True, hours=settings.STARTING_HOURS)
        return redirect("dashboard")
    return render(request, "register.html", {"form": form})


# ------------------------------------------------------------------ dashboard
@student_only
def dashboard(request):
    user = request.user
    lessons = (Lesson.objects.filter(Q(learner=user) | Q(mentor=user), status__in=Lesson.ACTIVE)
               .select_related("skill", "learner", "mentor", "location").order_by("scheduled_at"))
    todo = []
    for l in lessons:
        if l.mentor_id == user.pk and l.status == Lesson.BOOKED:
            todo.append((l, "todo_accept"))
        elif l.mentor_id == user.pk and l.status == Lesson.ACCEPTED:
            todo.append((l, "todo_teach"))
        elif l.learner_id == user.pk and l.status == Lesson.TAUGHT:
            todo.append((l, "todo_confirm"))
    ctx = {
        "lessons": lessons[:6],
        "todo": todo,
        "notifications": Notification.objects.filter(user=user)[:5],
        "progress": Progress.objects.filter(user=user).select_related("skill")[:3],
        "transactions": WalletTransaction.objects.filter(wallet__user=user)[:4],
    }
    return render(request, "dashboard.html", ctx)


# ------------------------------------------------------------------ profile & skills
@student_only
def profile(request):
    user = request.user
    ctx = {
        "offered": UserSkill.objects.filter(user=user).select_related("skill__category"),
        "rating": Review.objects.filter(lesson__mentor=user).aggregate(a=Avg("rating"), n=Count("id")),
        "skill_form": UserSkillForm(user=user, lang=request.lang),
    }
    return render(request, "profile.html", ctx)


@login_required
def profile_edit(request):
    form = ProfileForm(request.POST or None, instance=request.user, lang=request.lang)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        request.session["lang"] = user.language
        request.lang = user.language
        flash(request, "msg_profile_saved")
        return redirect("panel_home" if user.is_panel_user else "profile")
    return render(request, "profile_edit.html", {"form": form})


@student_only
@require_POST
def skill_add(request):
    form = UserSkillForm(request.POST, user=request.user, lang=request.lang)
    if form.is_valid():
        obj = form.save(commit=False)
        obj.user = request.user
        obj.save()
        flash(request, "msg_skill_added")
    else:
        flash(request, "err_invalid_form", "error")
    return redirect("profile")


@student_only
@require_POST
def skill_remove(request, pk):
    obj = get_object_or_404(UserSkill, pk=pk, user=request.user)
    obj.delete()
    flash(request, "msg_skill_removed")
    return redirect("profile")


def skills(request):
    cats = Category.objects.prefetch_related("skills").all()
    counts = dict(UserSkill.objects.values_list("skill_id").annotate(n=Count("id")))
    return render(request, "skills.html", {"categories": cats, "counts": counts})


def skill_detail(request, pk):
    skill = get_object_or_404(Skill.objects.select_related("category"), pk=pk)
    offers = (UserSkill.objects.filter(user__is_active=True, user__role=User.ROLE_STUDENT, skill=skill).select_related("user")
              .annotate(rating=Avg("user__lessons_taught__review__rating")))
    return render(request, "skill_detail.html", {"skill": skill, "offers": offers})


def public_profile(request, username):
    mentor = get_object_or_404(User, username=username, is_active=True, role=User.ROLE_STUDENT)
    offered = UserSkill.objects.filter(user=mentor).select_related("skill__category")
    reviews = Review.objects.filter(lesson__mentor=mentor).select_related("author", "lesson__skill")[:6]
    rating = Review.objects.filter(lesson__mentor=mentor).aggregate(a=Avg("rating"), n=Count("id"))
    taught = Lesson.objects.filter(mentor=mentor, status=Lesson.COMPLETED).aggregate(n=Count("id"), h=Sum("hours"))
    form = None
    if request.user.is_authenticated and not request.user.is_panel_user and request.user != mentor and offered:
        initial = {"skill": request.GET.get("skill")} if request.GET.get("skill") else None
        form = BookingForm(request.POST or None, mentor=mentor, lang=request.lang, initial=initial)
        if request.method == "POST" and form.is_valid():
            cd = form.cleaned_data
            try:
                lesson = services.book_lesson(
                    request.user, mentor, cd["skill"], cd["hours"], cd["scheduled_at"], cd["location"], cd["note"])
            except services.ServiceError as e:
                flash_error(request, e)
            else:
                flash(request, "msg_lesson_booked", hours=lesson.hours)
                return redirect("lesson_detail", pk=lesson.pk)
    elif request.method == "POST":
        raise PermissionDenied
    ctx = {"mentor": mentor, "offered": offered, "reviews": reviews, "rating": rating, "taught": taught,
           "form": form}
    return render(request, "public_profile.html", ctx)


# ------------------------------------------------------------------ lessons
@student_only
def lessons(request):
    user = request.user
    role = request.GET.get("role", "all")
    qs = Lesson.objects.filter(Q(learner=user) | Q(mentor=user)).select_related("skill", "learner", "mentor", "location")
    if role == "learner":
        qs = qs.filter(learner=user)
    elif role == "mentor":
        qs = qs.filter(mentor=user)
    status = request.GET.get("status", "")
    if status in dict(Lesson.STATUSES):
        qs = qs.filter(status=status)
    return render(request, "lessons.html", {"lessons": qs, "role": role, "status": status,
                                            "statuses": [s for s, _ in Lesson.STATUSES]})


def _lesson_for(request, pk):
    lesson = get_object_or_404(Lesson.objects.select_related("skill__category", "learner", "mentor", "location"), pk=pk)
    if request.user.pk not in (lesson.learner_id, lesson.mentor_id):
        raise PermissionDenied
    return lesson


def lesson_history(lesson, lang):
    """Every step of the lesson with its date and who did it, oldest first.
    Steps that have not happened yet are returned with when=None (shown greyed out)."""
    complaints = list(lesson.complaints.select_related("reporter", "resolved_by"))
    events = [("booked", lesson.created_at, lesson.learner.display_name)]
    if lesson.accepted_at:
        events.append(("accepted", lesson.accepted_at, lesson.mentor.display_name))
    if lesson.taught_at:
        events.append(("taught", lesson.taught_at, lesson.mentor.display_name))
    for c in complaints:
        events.append(("disputed", c.created_at, c.reporter.display_name))
    refund = lesson.transactions.filter(kind=WalletTransaction.REFUND).order_by("created_at").first()
    if refund and lesson.status in (Lesson.CANCELLED, Lesson.DECLINED):
        actor = lesson.mentor if lesson.status == Lesson.DECLINED else None
        resolved = next((c for c in complaints if c.resolved_by), None)
        who = (actor.display_name if actor else
               resolved.resolved_by.label(lang) if resolved else "")
        events.append((lesson.status, refund.created_at, who))
    if lesson.completed_at:
        resolved = next((c for c in complaints if c.resolution == "pay_mentor" and c.resolved_by), None)
        events.append(("completed", lesson.completed_at,
                       resolved.resolved_by.label(lang) if resolved else lesson.learner.display_name))
    events.sort(key=lambda e: e[1])
    done = {e[0] for e in events}
    if lesson.status in (Lesson.BOOKED, Lesson.ACCEPTED, Lesson.TAUGHT):  # what is still to come
        for step in ("accepted", "taught", "completed"):
            if step not in done:
                events.append((step, None, ""))
    return [{"status": s, "when": w, "who": who} for s, w, who in events]


@student_only
def lesson_detail(request, pk):
    lesson = _lesson_for(request, pk)
    u = request.user
    is_mentor, is_learner = u.pk == lesson.mentor_id, u.pk == lesson.learner_id
    st = lesson.status
    can = {
        "accept": is_mentor and st == Lesson.BOOKED,
        "decline": is_mentor and st == Lesson.BOOKED,
        "cancel": (is_learner and st in (Lesson.BOOKED, Lesson.ACCEPTED)) or (is_mentor and st == Lesson.ACCEPTED),
        "taught": is_mentor and st == Lesson.ACCEPTED,
        "confirm": is_learner and st == Lesson.TAUGHT,
        "dispute": st in (Lesson.ACCEPTED, Lesson.TAUGHT),
        "upload": st not in (Lesson.CANCELLED, Lesson.DECLINED),
        "review": is_learner and st == Lesson.COMPLETED and not hasattr(lesson, "review"),
    }
    ctx = {
        "lesson": lesson, "can": can, "is_mentor": is_mentor, "partner": lesson.other_party(u),
        "materials": lesson.materials.select_related("uploader"),
        "material_form": MaterialForm(lang=request.lang) if can["upload"] else None,
        "review_form": ReviewForm(lang=request.lang) if can["review"] else None,
        "dispute_form": DisputeForm(lang=request.lang) if can["dispute"] else None,
        "transactions": lesson.transactions.select_related("wallet__user"),
        "complaints": lesson.complaints.select_related("reporter"),
        "history": lesson_history(lesson, request.lang),
        "demo_mode": settings.DEMO_MODE,
    }
    return render(request, "lesson_detail.html", ctx)


LESSON_ACTIONS = {
    "accept": (services.accept_lesson, "msg_lesson_accepted"),
    "decline": (services.decline_lesson, "msg_lesson_declined"),
    "cancel": (services.cancel_lesson, "msg_lesson_cancelled"),
    "taught": (services.mark_taught, "msg_lesson_taught"),
    "confirm": (services.confirm_lesson, "msg_lesson_completed"),
}


@student_only
@require_POST
def lesson_action(request, pk, action):
    if action not in LESSON_ACTIONS:
        raise Http404
    func, ok_key = LESSON_ACTIONS[action]
    try:
        lesson = func(pk, request.user)
    except services.ServiceError as e:
        flash_error(request, e)
    else:
        flash(request, ok_key, celebrate=(action == "confirm"), hours=lesson.hours)
    return redirect("lesson_detail", pk=pk)


@student_only
@require_POST
def lesson_link(request, pk):
    form = MeetingLinkForm(request.POST, lang=request.lang)
    if not form.is_valid():
        messages.error(request, form.errors["meeting_link"][0])
    else:
        try:
            lesson = services.set_meeting_link(pk, request.user, form.cleaned_data["meeting_link"])
        except services.ServiceError as e:
            flash_error(request, e)
        else:
            flash(request, "msg_link_saved" if lesson.meeting_link else "msg_link_removed")
    return redirect("lesson_detail", pk=pk)


@student_only
@require_POST
def lesson_dispute(request, pk):
    lesson = _lesson_for(request, pk)
    form = DisputeForm(request.POST, lang=request.lang)
    if not form.is_valid():
        flash(request, "err_reason_short", "error")
    else:
        try:
            services.open_dispute(lesson.pk, request.user, form.cleaned_data["reason"])
        except services.ServiceError as e:
            flash_error(request, e)
        else:
            flash(request, "msg_dispute_opened", "warning")
    return redirect("lesson_detail", pk=pk)


@student_only
@require_POST
def lesson_material(request, pk):
    lesson = _lesson_for(request, pk)
    if lesson.status in (Lesson.CANCELLED, Lesson.DECLINED):
        raise PermissionDenied
    form = MaterialForm(request.POST, request.FILES, lang=request.lang)
    if form.is_valid():
        m = form.save(commit=False)
        m.lesson, m.uploader = lesson, request.user
        m.save()
        services.notify(lesson.other_party(request.user), "material_uploaded", url=f"/lessons/{lesson.pk}/",
                        who=request.user.display_name, title=m.title)
        flash(request, "msg_material_uploaded")
    else:
        for errs in form.errors.values():
            for e in errs:
                messages.error(request, e)
    return redirect("lesson_detail", pk=pk)


@student_only
def material_download(request, pk):
    m = get_object_or_404(Material.objects.select_related("lesson"), pk=pk)
    if request.user.pk not in (m.lesson.learner_id, m.lesson.mentor_id):
        raise PermissionDenied  # materials are private to the two lesson participants
    return FileResponse(m.file.open("rb"), as_attachment=True, filename=m.filename)


@student_only
@require_POST
def lesson_review(request, pk):
    lesson = _lesson_for(request, pk)
    form = ReviewForm(request.POST, lang=request.lang)
    if (request.user.pk != lesson.learner_id or lesson.status != Lesson.COMPLETED
            or Review.objects.filter(lesson=lesson).exists()):
        flash(request, "err_wrong_status", "error")
    elif form.is_valid():
        Review.objects.create(lesson=lesson, author=request.user, **form.cleaned_data)
        services.notify(lesson.mentor, "review_received", url=f"/lessons/{lesson.pk}/",
                        who=request.user.display_name, rating=form.cleaned_data["rating"])
        flash(request, "msg_review_saved")
    else:
        flash(request, "err_invalid_form", "error")
    return redirect("lesson_detail", pk=pk)


# ------------------------------------------------------------------ wallet & progress
@student_only
def wallet(request):
    w, _ = Wallet.objects.get_or_create(user=request.user)
    txs = WalletTransaction.objects.filter(wallet=w).select_related("lesson__skill")
    earned = sum(t.hours for t in txs if t.kind == "earn")
    spent = sum(t.hours for t in txs if t.kind == "spend")
    return render(request, "wallet.html", {"wallet": w, "transactions": txs, "earned": earned, "spent": spent})


@student_only
def progress(request):
    user = request.user
    rows = Progress.objects.filter(user=user).select_related("skill__category")
    stats = {
        "learned": rows.aggregate(s=Sum("hours_learned"))["s"] or 0,
        "taught": Lesson.objects.filter(mentor=user, status=Lesson.COMPLETED).aggregate(s=Sum("hours"))["s"] or 0,
        "lessons": Lesson.objects.filter(learner=user, status=Lesson.COMPLETED).count(),
        "rating": Review.objects.filter(lesson__mentor=user).aggregate(a=Avg("rating"))["a"],
    }
    return render(request, "progress.html", {"rows": rows, "stats": stats, "goal": Progress.GOAL_HOURS, "game": gamify.summary(user, request.lang)})


# ------------------------------------------------------------------ chat
def _partners(user):
    msgs = Message.objects.filter(Q(sender=user) | Q(recipient=user)).select_related("sender", "recipient").order_by("-created_at", "-id")
    seen, out = {}, []
    for m in msgs:
        partner = m.recipient if m.sender_id == user.pk else m.sender
        if partner.pk not in seen:
            seen[partner.pk] = True
            unread = Message.objects.filter(sender=partner, recipient=user, is_read=False).count()
            out.append({"partner": partner, "last": m, "unread": unread})
    return out


@student_only
def chat_inbox(request):
    return render(request, "chat_inbox.html", {"conversations": _partners(request.user)})


def _chat_partner(request, username):
    partner = get_object_or_404(User, username=username, is_active=True, role=User.ROLE_STUDENT)
    if partner.pk == request.user.pk:
        raise Http404
    return partner


@student_only
def chat_thread(request, username):
    partner = _chat_partner(request, username)
    Message.objects.filter(sender=partner, recipient=request.user, is_read=False).update(is_read=True)
    thread = Message.objects.filter(
        Q(sender=request.user, recipient=partner) | Q(sender=partner, recipient=request.user))
    return render(request, "chat_thread.html", {
        "partner": partner, "thread": thread, "last_id": thread.last().pk if thread else 0,
        "conversations": _partners(request.user),
    })


def _msg_json(m, me):
    return {"id": m.pk, "mine": m.sender_id == me.pk, "body": m.body,
            "time": timezone.localtime(m.created_at).strftime("%H:%M")}


@student_only
@require_POST
def chat_send(request, username):
    partner = _chat_partner(request, username)
    form = MessageForm(request.POST)
    ajax = request.headers.get("X-Requested-With") == "fetch"
    if not form.is_valid():
        if ajax:
            return JsonResponse({"ok": False}, status=400)
        return redirect("chat_thread", username=username)
    m = Message.objects.create(sender=request.user, recipient=partner, body=form.cleaned_data["body"])
    if not Notification.objects.filter(user=partner, kind="new_message", is_read=False,
                                       payload__username=request.user.username).exists():
        services.notify(partner, "new_message", url=f"/chat/{request.user.username}/",
                        who=request.user.display_name, username=request.user.username)
    if ajax:
        return JsonResponse({"ok": True, "message": _msg_json(m, request.user)})
    return redirect("chat_thread", username=username)


@student_only
def chat_poll(request, username):
    partner = _chat_partner(request, username)
    try:
        after = int(request.GET.get("after", 0))
    except ValueError:
        after = 0
    new = Message.objects.filter(
        Q(sender=request.user, recipient=partner) | Q(sender=partner, recipient=request.user), pk__gt=after)
    out = [_msg_json(m, request.user) for m in new]
    new.filter(sender=partner, is_read=False).update(is_read=True)
    return JsonResponse({"messages": out})


# ------------------------------------------------------------------ notifications
@login_required
def notifications(request):
    items = Notification.objects.filter(user=request.user)[:100]
    return render(request, "notifications.html", {"items": items})


@login_required
@require_POST
def notifications_read(request):
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return redirect("notifications")


@login_required
def notification_go(request, pk):
    n = get_object_or_404(Notification, pk=pk, user=request.user)
    n.is_read = True
    n.save(update_fields=["is_read"])
    return redirect(n.url if n.url.startswith("/") else "notifications")


# ------------------------------------------------------------------ map & search
def map_view(request):
    return render(request, "map.html", {"locations": Location.objects.filter(is_active=True)})


def locations_api(request):
    data = [{
        "id": l.pk, "name": l.name(request.lang), "address": l.address(request.lang), "description": l.description(request.lang),
        "lat": float(l.latitude), "lng": float(l.longitude),
        "lessons": l.lessons.filter(status__in=Lesson.ACTIVE).count(),
    } for l in Location.objects.filter(is_active=True)]
    return JsonResponse({"locations": data})


def search(request):
    q = request.GET.get("q", "").strip()
    kind = request.GET.get("type", "all")
    if kind not in ("all", "mentors", "skills", "places"):
        kind = "all"
    category, level = clean_filters(request.GET.get("category"), request.GET.get("level"))
    sort, min_rating = clean_sort(request.GET.get("sort")), clean_rating(request.GET.get("rating"))
    results, counts = None, {}
    if q or category or level or min_rating or sort != "relevance":
        res = run_search(q, "all", request.lang, category, level, sort, min_rating)  # always count every tab
        counts = {"all": res["total"], **{k: len(res[k]) for k in ("mentors", "skills", "places")}}
        results = res if kind == "all" else {**{k: [] for k in ("mentors", "skills", "places")}, kind: res[kind],
                                              "total": counts[kind]}
    ctx = {
        "q": q, "kind": kind, "results": results, "counts": counts,
        "category": category, "level": level, "filtered": bool(category or level or min_rating),
        "sort": sort, "min_rating": min_rating, "sorts": SORTS,
        "categories": Category.objects.all(), "levels": LEVELS,
        "tabs": [("all", "search_all"), ("mentors", "search_mentors"), ("skills", "search_skills"), ("places", "search_places")],
    }
    return render(request, "search.html", ctx)
