from django.utils import translation

SUPPORTED = ("en", "ru", "kk")


class LanguageMiddleware:
    """Picks the UI language: session choice -> user profile -> English."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        lang = request.session.get("lang")
        if lang not in SUPPORTED:
            user = getattr(request, "user", None)
            lang = user.language if user is not None and user.is_authenticated and user.language in SUPPORTED else "en"
        request.lang = lang
        translation.activate(lang)  # Django's own messages (validation errors, dates)
        response = self.get_response(request)
        response.headers.setdefault("Content-Language", lang)
        translation.deactivate()
        return response
