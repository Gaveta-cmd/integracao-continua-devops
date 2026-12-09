"""Testes das metricas, dos logs e das protecoes do servidor."""
import json
import logging
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
from prometheus_client import REGISTRY

from src import app, banco, telemetria


@pytest.fixture
def servidor(tmp_path, monkeypatch):
    monkeypatch.setenv("HISTORICO_PATH", str(tmp_path / "historico.json"))
    monkeypatch.setenv("APP_VERSION", "9.9.9")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield "http://127.0.0.1:%d" % httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def chamar(url, corpo=None):
    dados = corpo if isinstance(corpo, bytes) else None
    if corpo is not None and dados is None:
        dados = json.dumps(corpo).encode("utf-8")
    pedido = urllib.request.Request(url, data=dados)
    try:
        with urllib.request.urlopen(pedido, timeout=5) as resposta:
            return resposta.status, resposta.headers, resposta.read()
    except urllib.error.HTTPError as erro:
        return erro.code, erro.headers, erro.read()


def amostra(nome, **rotulos):
    return REGISTRY.get_sample_value(nome, rotulos) or 0


def test_info_informa_a_versao(servidor):
    _, _, corpo = chamar(servidor + "/api/info")
    assert json.loads(corpo)["versao"] == "9.9.9"


def test_requisicao_entra_na_contagem_e_na_duracao(servidor):
    rotulos = {"metodo": "GET", "rota": "/api/info"}
    antes = amostra(
        "calculadora_http_requisicoes_total", status="200", **rotulos
    )
    medidas = amostra("calculadora_http_duracao_segundos_count", **rotulos)
    chamar(servidor + "/api/info")
    assert amostra(
        "calculadora_http_requisicoes_total", status="200", **rotulos
    ) == antes + 1
    assert amostra(
        "calculadora_http_duracao_segundos_count", **rotulos
    ) == medidas + 1


def test_caminho_desconhecido_vira_rota_outra(servidor):
    rotulos = {"metodo": "GET", "rota": "outra", "status": "404"}
    antes = amostra("calculadora_http_requisicoes_total", **rotulos)
    chamar(servidor + "/admin/qualquer-coisa")
    chamar(servidor + "/outra-coisa")
    total = amostra("calculadora_http_requisicoes_total", **rotulos)
    assert total == antes + 2


@pytest.mark.parametrize(
    "corpo, operacao, resultado",
    [
        ({"operacao": "+", "a": 1, "b": 2}, "soma", "sucesso"),
        ({"operacao": "dividir", "a": 1, "b": 0}, "divisao", "erro"),
        ({"operacao": "raiz", "a": 1, "b": 2}, "invalida", "erro"),
    ],
)
def test_operacoes_sao_contadas_por_tipo(
    servidor, corpo, operacao, resultado
):
    rotulos = {"operacao": operacao, "resultado": resultado}
    antes = amostra("calculadora_operacoes_total", **rotulos)
    chamar(servidor + "/api/calcular", corpo)
    assert amostra("calculadora_operacoes_total", **rotulos) == antes + 1


@pytest.mark.parametrize(
    "numero", ["1" + "0" * 400, "1e999", "NaN", "Infinity"]
)
def test_numero_absurdo_e_recusado_sem_erro_500(servidor, numero):
    corpo = ('{"operacao":"soma","a":%s,"b":1}' % numero).encode()
    status, _, _ = chamar(servidor + "/api/calcular", corpo)
    assert status == 400


def test_erro_inesperado_vira_500_e_e_contado(servidor, monkeypatch):
    def quebrar(*_args):
        raise RuntimeError("falha de teste")

    monkeypatch.setattr(banco, "carregar_historico", quebrar)
    rotulos = {"metodo": "GET", "rota": "/api/historico", "status": "500"}
    antes = amostra("calculadora_http_requisicoes_total", **rotulos)
    status, _, corpo = chamar(servidor + "/api/historico")
    assert status == 500
    assert "falha de teste" not in corpo.decode()  # sem vazar detalhes
    assert amostra("calculadora_http_requisicoes_total", **rotulos) == (
        antes + 1
    )


def test_respostas_tem_cabecalhos_de_seguranca(servidor):
    _, cabecalhos, _ = chamar(servidor + "/")
    assert cabecalhos["X-Content-Type-Options"] == "nosniff"
    assert cabecalhos["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in cabecalhos["Content-Security-Policy"]
    assert "Python" not in cabecalhos["Server"]


def test_log_sai_em_json_com_os_campos(tmp_path, monkeypatch):
    arquivo = tmp_path / "logs" / "app.log"
    monkeypatch.setenv("LOG_FILE", str(arquivo))
    telemetria.configurar_logs()
    telemetria.registrar_requisicao("POST", "/api/calcular", 400, 0.002)
    for saida in logging.getLogger("calculadora").handlers:
        saida.flush()
    linha = json.loads(arquivo.read_text(encoding="utf-8").splitlines()[-1])
    assert linha["nivel"] == "WARNING"
    assert linha["rota"] == "/api/calcular"
    assert linha["status"] == 400
    assert linha["duracao_ms"] == 2.0
    monkeypatch.delenv("LOG_FILE")
    telemetria.configurar_logs()


def test_historico_tem_limite(tmp_path, monkeypatch):
    monkeypatch.setattr(banco, "MAXIMO_REGISTROS", 3)
    caminho = str(tmp_path / "historico.json")
    for numero in range(5):
        banco.salvar_operacao("soma", numero, 0, numero, caminho)
    guardados = banco.carregar_historico(caminho)
    assert [item["a"] for item in guardados] == [2, 3, 4]
