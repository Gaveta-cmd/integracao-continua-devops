"""Gera trafego na calculadora para alimentar o dashboard.

Uso:
    python scripts/gerar_trafego.py
    python scripts/gerar_trafego.py --segundos 120 --por-segundo 8 --erros 0.3

--erros e a fracao de requisicoes que devem falhar (divisao por zero,
operacao invalida e rota inexistente), para mexer na taxa de erros.
"""
import argparse
import json
import random
import time
import urllib.error
import urllib.request
from collections import Counter

OPERACOES = ("soma", "subtracao", "multiplicacao", "divisao")


def sortear_pedido(proporcao_de_erros):
    # Sorteio de trafego de teste, nao de segredos (por isso o nosec B311).
    if random.random() < proporcao_de_erros:  # nosec B311
        return random.choice(  # nosec B311
            [
                ("/api/calcular", {"operacao": "divisao", "a": 1, "b": 0}),
                ("/api/calcular", {"operacao": "raiz", "a": 4, "b": 2}),
                ("/nao-existe", None),
            ]
        )
    if random.random() < 0.7:  # nosec B311
        conta = {
            "operacao": random.choice(OPERACOES),  # nosec B311
            "a": random.randint(1, 999),  # nosec B311
            "b": random.randint(1, 99),  # nosec B311
        }
        return ("/api/calcular", conta)
    caminho = random.choice(["/", "/api/historico", "/api/info"])  # nosec B311
    return (caminho, None)


def enviar(base, caminho, corpo):
    dados = None if corpo is None else json.dumps(corpo).encode("utf-8")
    pedido = urllib.request.Request(base + caminho, data=dados)
    try:
        # O esquema da URL e validado em main (somente http/https).
        with urllib.request.urlopen(pedido, timeout=5) as r:  # nosec B310
            r.read()
            return r.status
    except urllib.error.HTTPError as erro:
        return erro.code
    except (urllib.error.URLError, OSError):
        return "sem resposta"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--segundos", type=int, default=60)
    parser.add_argument("--por-segundo", type=float, default=5)
    parser.add_argument("--erros", type=float, default=0.1)
    args = parser.parse_args()
    if not args.url.startswith(("http://", "https://")):
        parser.error("a URL deve comecar com http:// ou https://")

    contagem = Counter()
    fim = time.monotonic() + args.segundos
    print("Gerando trafego em", args.url, "(Ctrl+C para parar)")
    try:
        while time.monotonic() < fim:
            caminho, corpo = sortear_pedido(args.erros)
            contagem[enviar(args.url.rstrip("/"), caminho, corpo)] += 1
            time.sleep(1 / args.por_segundo)
    except KeyboardInterrupt:
        pass
    print("Respostas por status:", dict(contagem))


if __name__ == "__main__":
    main()
