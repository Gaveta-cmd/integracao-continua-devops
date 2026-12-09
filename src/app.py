"""Servidor HTTP da Calculadora DevOps.

Uso: python -m src.app

Variaveis de ambiente:
    PORT            porta da aplicacao (padrao 8080)
    METRICS_PORT    porta das metricas Prometheus (padrao 9100; 0 desliga)
    HISTORICO_PATH  arquivo do historico (padrao historico.json)
    ADMIN_TOKEN     token exigido para limpar o historico (DELETE)
    APP_VERSION     versao em execucao (definida no build da imagem)
    LOG_FILE        se definido, os logs tambem vao para este arquivo
"""
import hmac
import html
import json
import os
import signal
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from src import banco, calculadora, telemetria
from src.telemetria import log, nome_pod, versao

try:
    import fcntl
except ImportError:  # Windows: trava apenas entre threads
    fcntl = None

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGINA = os.path.join(RAIZ, "frontend", "index.html")
LIMITE_CORPO = 10000
LIMITE_NUMERO = 1e100
TRAVA_THREADS = threading.Lock()

OPERACOES = {
    "soma": ("soma", calculadora.somar),
    "somar": ("soma", calculadora.somar),
    "+": ("soma", calculadora.somar),
    "subtracao": ("subtracao", calculadora.subtrair),
    "subtrair": ("subtracao", calculadora.subtrair),
    "-": ("subtracao", calculadora.subtrair),
    "multiplicacao": ("multiplicacao", calculadora.multiplicar),
    "multiplicar": ("multiplicacao", calculadora.multiplicar),
    "*": ("multiplicacao", calculadora.multiplicar),
    "divisao": ("divisao", calculadora.dividir),
    "dividir": ("divisao", calculadora.dividir),
    "/": ("divisao", calculadora.dividir),
}

# A pagina usa script e estilo embutidos, por isso 'unsafe-inline'.
CABECALHOS_SEGURANCA = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'"
    ),
}


def caminho_historico():
    return os.environ.get("HISTORICO_PATH", banco.ARQUIVO_BANCO)


@contextmanager
def trava_historico():
    """Evita corrida entre threads e entre Pods que dividem o volume."""
    with TRAVA_THREADS:
        if fcntl is None:
            yield
            return
        pasta = os.path.dirname(os.path.abspath(caminho_historico()))
        os.makedirs(pasta, exist_ok=True)
        with open(caminho_historico() + ".lock", "w") as arquivo:
            fcntl.flock(arquivo, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(arquivo, fcntl.LOCK_UN)


def validar_numero(valor):
    ruim = isinstance(valor, bool) or not isinstance(valor, (int, float))
    # A comparacao tambem barra NaN, infinito e inteiros gigantes.
    if ruim or not -LIMITE_NUMERO <= valor <= LIMITE_NUMERO:
        raise ValueError("a e b devem ser numeros validos")
    return valor


def calcular(dados):
    if not isinstance(dados, dict):
        raise ValueError("corpo deve ser um objeto JSON")
    pedido = str(dados.get("operacao", "")).strip().lower()
    if pedido not in OPERACOES:
        telemetria.OPERACOES.labels("invalida", "erro").inc()
        raise ValueError("operacao invalida")
    nome, funcao = OPERACOES[pedido]
    try:
        a = validar_numero(dados.get("a"))
        b = validar_numero(dados.get("b"))
        resultado = funcao(a, b)
    except ValueError:
        telemetria.OPERACOES.labels(nome, "erro").inc()
        raise
    with trava_historico():
        registro = banco.salvar_operacao(
            pedido, a, b, resultado, caminho_historico()
        )
    telemetria.OPERACOES.labels(nome, "sucesso").inc()
    registro["pod"] = nome_pod()
    return registro


def pagina_inicial():
    with open(PAGINA, "r", encoding="utf-8") as arquivo:
        conteudo = arquivo.read()
    selo = (
        '<div style="position:fixed;bottom:8px;right:8px;'
        "padding:4px 10px;background:#1a1a24;color:#8a8aa0;"
        'font:12px monospace;border-radius:8px">'
        "Atendido pelo Pod: " + html.escape(nome_pod())
        + " | versao " + html.escape(versao()) + "</div>"
    )
    return conteudo.replace("</body>", selo + "</body>", 1)


class Handler(BaseHTTPRequestHandler):
    server_version = "CalculadoraDevOps"
    sys_version = ""  # nao anuncia a versao do Python
    timeout = 15  # conexao parada nao prende uma thread para sempre

    def log_message(self, formato, *args):
        pass  # substituido pelos logs estruturados em _atender

    def send_response(self, code, message=None):
        self._status = code
        super().send_response(code, message)

    def end_headers(self):
        for nome, valor in CABECALHOS_SEGURANCA.items():
            self.send_header(nome, valor)
        super().end_headers()

    def _atender(self, metodo, tratar):
        """Mede, registra e protege cada requisicao."""
        inicio = time.perf_counter()
        self._status = 500
        caminho = self.path.split("?", 1)[0]
        with telemetria.EM_ANDAMENTO.track_inprogress():
            try:
                tratar(caminho)
            except ConnectionError:
                log.info("cliente desconectou")  # nao e falha do servidor
            except TimeoutError:
                self._json(408, {"erro": "tempo esgotado"})
            except Exception:
                log.exception("erro inesperado")
                self._json(500, {"erro": "erro interno"})
            finally:
                telemetria.registrar_requisicao(
                    metodo,
                    caminho,
                    self._status,
                    time.perf_counter() - inicio,
                )

    def do_GET(self):
        self._atender("GET", self._get)

    def do_POST(self):
        self._atender("POST", self._post)

    def do_DELETE(self):
        self._atender("DELETE", self._delete)

    def _responder(self, status, corpo, tipo):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, status, dados):
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        self._responder(status, corpo, "application/json; charset=utf-8")

    def _ler_json(self):
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ValueError("Content-Length invalido")
        if tamanho <= 0 or tamanho > LIMITE_CORPO:
            raise ValueError("corpo ausente ou grande demais")
        try:
            return json.loads(self.rfile.read(tamanho))
        except (ValueError, RecursionError):
            raise ValueError("JSON invalido")

    def _get(self, caminho):
        if caminho == "/healthz":
            self._responder(200, b"ok", "text/plain; charset=utf-8")
        elif caminho == "/":
            try:
                corpo = pagina_inicial().encode("utf-8")
            except FileNotFoundError:
                self._json(404, {"erro": "frontend nao encontrado"})
                return
            self._responder(200, corpo, "text/html; charset=utf-8")
        elif caminho == "/api/info":
            self._json(200, {"pod": nome_pod(), "versao": versao()})
        elif caminho == "/api/historico":
            with trava_historico():
                historico = banco.carregar_historico(caminho_historico())
            self._json(200, historico)
        else:
            self._json(404, {"erro": "nao encontrado"})

    def _post(self, caminho):
        if caminho != "/api/calcular":
            self._json(404, {"erro": "nao encontrado"})
            return
        try:
            registro = calcular(self._ler_json())
        except ValueError as erro:
            self._json(400, {"erro": str(erro)})
            return
        self._json(200, registro)

    def _delete(self, caminho):
        if caminho != "/api/historico":
            self._json(404, {"erro": "nao encontrado"})
            return
        esperado = os.environ.get("ADMIN_TOKEN", "")
        recebido = self.headers.get("Authorization", "")
        valido = esperado and hmac.compare_digest(
            recebido.encode(), ("Bearer " + esperado).encode()
        )
        if not valido:
            self._json(401, {"erro": "nao autorizado"})
            return
        with trava_historico():
            banco.limpar_historico(caminho_historico())
        log.warning("historico apagado")
        self._json(200, {"ok": True})


def main():
    telemetria.configurar_logs()
    porta = int(os.environ.get("PORT", "8080"))
    porta_metricas = int(os.environ.get("METRICS_PORT", "9100"))
    if porta_metricas:
        telemetria.iniciar_metricas(porta_metricas)
    # Dentro do container e preciso escutar em todas as interfaces.
    servidor = ThreadingHTTPServer(("0.0.0.0", porta), Handler)  # nosec B104

    def encerrar(*_):
        # Como PID 1, sem isto o container ignora o SIGTERM e demora a sair.
        threading.Thread(target=servidor.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, encerrar)
    log.info(
        "servidor iniciado",
        extra={
            "campos": {"porta": porta, "porta_metricas": porta_metricas}
        },
    )
    servidor.serve_forever()
    log.info("servidor encerrado")


if __name__ == "__main__":
    main()
