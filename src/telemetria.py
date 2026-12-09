"""Telemetria da aplicacao: metricas Prometheus e logs em JSON.

As metricas ficam numa porta separada (METRICS_PORT), que nao e publicada
pelo Service nem pelo Compose: so o Prometheus, dentro da rede, as le.
"""
import json
import logging
import os
import socket
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

from prometheus_client import (
    Counter,
    Gauge,
    Histogram,
    Info,
    start_http_server,
)

log = logging.getLogger("calculadora")

# Rotas conhecidas. Qualquer outro caminho vira "outra": assim um robo
# varrendo URLs nao cria uma serie de metrica por endereco.
ROTAS = ("/", "/healthz", "/api/info", "/api/historico", "/api/calcular")

REQUISICOES = Counter(
    "calculadora_http_requisicoes",
    "Total de requisicoes HTTP",
    ["metodo", "rota", "status"],
)
DURACAO = Histogram(
    "calculadora_http_duracao_segundos",
    "Duracao das requisicoes HTTP em segundos",
    ["metodo", "rota"],
    buckets=(0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5),
)
EM_ANDAMENTO = Gauge(
    "calculadora_http_em_andamento", "Requisicoes HTTP em andamento"
)
OPERACOES = Counter(
    "calculadora_operacoes",
    "Operacoes de calculo executadas",
    ["operacao", "resultado"],
)
BUILD = Info("calculadora_build", "Versao em execucao")


def versao():
    return os.environ.get("APP_VERSION", "dev")


def nome_pod():
    return os.environ.get("HOSTNAME") or socket.gethostname()


class FormatoJSON(logging.Formatter):
    """Uma linha JSON por evento, pronta para o Loki."""

    def format(self, registro):
        instante = datetime.fromtimestamp(registro.created, timezone.utc)
        dados = {
            "ts": instante.isoformat(timespec="milliseconds"),
            "nivel": registro.levelname,
            "mensagem": registro.getMessage(),
            "pod": nome_pod(),
            "versao": versao(),
        }
        dados.update(getattr(registro, "campos", {}))
        if registro.exc_info:
            dados["excecao"] = self.formatException(registro.exc_info)
        return json.dumps(dados, ensure_ascii=False)


def configurar_logs():
    """Logs no stdout e, se LOG_FILE existir, tambem em arquivo."""
    for antigo in list(log.handlers):
        log.removeHandler(antigo)
        antigo.close()
    log.setLevel(logging.INFO)
    log.propagate = False
    saidas = [logging.StreamHandler(sys.stdout)]
    arquivo = os.environ.get("LOG_FILE")
    if arquivo:
        os.makedirs(os.path.dirname(os.path.abspath(arquivo)), exist_ok=True)
        saidas.append(
            RotatingFileHandler(
                arquivo,
                maxBytes=5_000_000,
                backupCount=2,
                encoding="utf-8",
            )
        )
    for saida in saidas:
        saida.setFormatter(FormatoJSON())
        log.addHandler(saida)
    return log


def iniciar_metricas(porta):
    BUILD.info({"versao": versao()})
    start_http_server(porta)


def registrar_requisicao(metodo, caminho, status, duracao):
    rota = caminho if caminho in ROTAS else "outra"
    REQUISICOES.labels(metodo, rota, str(status)).inc()
    DURACAO.labels(metodo, rota).observe(duracao)
    if status >= 500:
        nivel = logging.ERROR
    elif status >= 400:
        nivel = logging.WARNING
    elif rota == "/healthz":
        nivel = logging.DEBUG  # sondas de saude nao poluem o log
    else:
        nivel = logging.INFO
    log.log(
        nivel,
        "requisicao",
        extra={
            "campos": {
                "metodo": metodo,
                "rota": rota,
                "status": status,
                "duracao_ms": round(duracao * 1000, 2),
            }
        },
    )
