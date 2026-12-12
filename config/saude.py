from django.http import HttpResponse


class SaudeMiddleware:
    """Responde /saude/ antes de tudo, sem banco, para os acessos que mantêm o site ligado."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/saude/":
            return HttpResponse("ok", content_type="text/plain")
        return self.get_response(request)
