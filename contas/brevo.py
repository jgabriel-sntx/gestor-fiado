"""Envio de e-mail pela API do Brevo, por HTTPS."""
import json
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class EmailBackend(BaseEmailBackend):
    def send_messages(self, mensagens):
        enviadas = 0
        for m in mensagens:
            nome, email = parseaddr(m.from_email)
            pedido = urllib.request.Request(
                "https://api.brevo.com/v3/smtp/email",
                data=json.dumps({
                    "sender": {"name": nome or "Gestor de Fiado", "email": email},
                    "to": [{"email": e} for e in m.to],
                    "subject": m.subject, "textContent": m.body}).encode(),
                headers={"api-key": settings.BREVO_API_KEY, "Content-Type": "application/json",
                         "Accept": "application/json"})
            try:
                with urllib.request.urlopen(pedido, timeout=settings.EMAIL_TIMEOUT):
                    enviadas += 1
            except OSError:  # inclui recusa da API (HTTPError)
                if not self.fail_silently:
                    raise
        return enviadas
