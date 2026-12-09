# Calculadora DevOps: imagem enxuta (alpine), sem root e sem pip em producao.

# Estagio 1: instala as dependencias numa pasta separada.
FROM python:3.11-alpine AS dependencias
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/deps -r requirements.txt

# Estagio 2: imagem final, so com o necessario para executar.
FROM python:3.11-alpine

ARG APP_VERSION=dev
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080 \
    METRICS_PORT=9100 \
    HISTORICO_PATH=/data/historico.json \
    APP_VERSION=${APP_VERSION}

# Correcoes de seguranca do Alpine; usuario sem privilegios; pastas de dados.
RUN apk upgrade --no-cache \
    && addgroup -S -g 10001 app \
    && adduser -S -u 10001 -G app app \
    && mkdir -p /data /logs \
    && chown app:app /data /logs \
    && pip uninstall -y setuptools wheel pip

COPY --from=dependencias /deps /usr/local

WORKDIR /app
COPY src/ ./src/
COPY frontend/ ./frontend/

USER app
# 8080: aplicacao | 9100: metricas (somente rede interna)
EXPOSE 8080 9100

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -qO- "http://127.0.0.1:${PORT}/healthz" || exit 1

CMD ["python", "-m", "src.app"]
