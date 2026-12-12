"""O entregador: esvazia a fila e gera os lembretes de cobrança."""
import datetime as dt
import logging
import threading
import time
from zoneinfo import ZoneInfo

from django.db import close_old_connections, connection
from django.utils import timezone

from cobranca.servicos import gerar_lembretes
from mensageria import fila
from mensageria.models import Mensagem

PAUSA = 3  # segundos entre mensagens
REGUA = 30 * 60  # de quanto em quanto tempo olhar os lembretes
log = logging.getLogger(__name__)


def esvaziar(avisar=None, parar=None):
    while not (parar and parar.is_set()):
        m = fila.processar_uma()
        if m is None:
            return
        if avisar:
            avisar(m)
        time.sleep(PAUSA if m.situacao != Mensagem.Situacao.CANCELADA else 0)


def _espera():
    """Segundos até a próxima mensagem agendada, no máximo o intervalo da régua."""
    proxima = (Mensagem.objects.filter(situacao=Mensagem.Situacao.PENDENTE)
               .order_by("proxima_em").values_list("proxima_em", flat=True).first())
    if proxima is None:
        return REGUA
    return min(REGUA, max(1, (proxima - timezone.now()).total_seconds()))


def _dia_util(agora):
    """Cobre o horário de cobrança de todos os fusos do Brasil. Fora dele, o banco descansa."""
    return 7 <= agora.astimezone(ZoneInfo("America/Sao_Paulo")).hour < 21


def rodar(parar: threading.Event):
    """Fica ligado dentro do site. Só consulta o banco quando há motivo."""
    proxima_regua = 0.0
    espera = 1.0
    while not parar.is_set():
        fila.novidade.wait(espera)
        fila.novidade.clear()
        if parar.is_set():
            return
        try:
            close_old_connections()
            if time.monotonic() >= proxima_regua:
                fila.marcar_interrompidas()
                if _dia_util(timezone.now()):
                    gerar_lembretes()
                proxima_regua = time.monotonic() + REGUA
            esvaziar(parar=parar)
            espera = _espera() if _dia_util(timezone.now()) else max(_espera(), dt.timedelta(
                minutes=5).total_seconds())
        except Exception:  # um erro não pode desligar o entregador
            log.exception("Erro no entregador de mensagens")
            espera = 60
        finally:
            connection.close()  # conexão aberta não deixa o banco grátis descansar
