from .models import Category, Complaint, Message, Notification
from .search import LEVELS


def globals(request):
    lang = getattr(request, "lang", "en")
    ctx = {
        "lang": lang,
        "language_choices": [("en", "EN"), ("ru", "RU"), ("kk", "ҚАЗ")],
        "sf_categories": Category.objects.all(),  # lazy: queried only where a search box is drawn
        "sf_levels": LEVELS,
    }
    user = request.user
    if user.is_authenticated:
        ctx["unread_notifications"] = Notification.objects.filter(user=user, is_read=False).count()
        ctx["unread_messages"] = Message.objects.filter(recipient=user, is_read=False).count()
        if user.is_panel_user:
            ctx["open_complaints"] = Complaint.objects.filter(status=Complaint.OPEN).count()
        else:
            ctx["my_wallet"] = getattr(user, "wallet", None)
    return ctx
