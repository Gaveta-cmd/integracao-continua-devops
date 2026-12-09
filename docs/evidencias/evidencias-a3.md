# Evidências da fase 3 (DevSecOps e observabilidade)

Saída real dos comandos, executados em 08/12/2026 a partir do código
desta branch. O pipeline repete as mesmas verificações no GitHub Actions.

![Dashboard no Grafana](dashboard-grafana.png)

O print mostra o ambiente local sob tráfego gerado por
`scripts/gerar_trafego.py`, com a troca de uma versão para outra
(`demo-local-1` para `demo-local-2`).

## 1. Testes e lint

```console
$ pytest tests/ -q
.................................                                        [100%]
33 passed in 10.55s
```

```console
$ flake8 src/ tests/ scripts/
sem apontamentos
```


## 2. SAST: Bandit

```console
$ bandit -r src scripts
Code scanned:
	Total lines of code: 446
	Total lines skipped (#nosec): 0
	Total potential issues skipped due to specifically being disabled (e.g., #nosec BXXX): 9

Run metrics:
	Total issues (by severity):
		Undefined: 0
		Low: 0
		Medium: 0
		High: 0
	Total issues (by confidence):
		Undefined: 0
		Low: 0
		Medium: 0
		High: 0
Files skipped (0):
```


## 3. Dependências: pip-audit

Versões da fase 2 (antes):

```console
$ pip-audit -r requirements-dev.txt   # versao da fase 2
Found 2 known vulnerabilities in 1 package
Name   Version ID              Fix Versions
------ ------- --------------- ------------
pytest 7.4.3   PYSEC-2026-1845 9.0.3
pytest 7.4.3   PYSEC-2026-1845 9.0.3
```

Versões atuais (depois):

```console
$ pip-audit -r requirements.txt -r requirements-dev.txt -r requirements-security.txt
No known vulnerabilities found
```


## 4. Trivy: segredos, configuração e dependências do repositório

```console
$ trivy fs --scanners vuln,secret,misconfig --severity HIGH,CRITICAL .

Report Summary

┌─────────────────────────────────┬────────────┬─────────────────┬─────────┬───────────────────┐
│             Target              │    Type    │ Vulnerabilities │ Secrets │ Misconfigurations │
├─────────────────────────────────┼────────────┼─────────────────┼─────────┼───────────────────┤
│ requirements.txt                │    pip     │        0        │    -    │         -         │
├─────────────────────────────────┼────────────┼─────────────────┼─────────┼───────────────────┤
│ Dockerfile                      │ dockerfile │        -        │    -    │         0         │
├─────────────────────────────────┼────────────┼─────────────────┼─────────┼───────────────────┤
│ k8s/configmap.yml               │ kubernetes │        -        │    -    │         0         │
├─────────────────────────────────┼────────────┼─────────────────┼─────────┼───────────────────┤
│ k8s/deployment.yml              │ kubernetes │        -        │    -    │         0         │
├─────────────────────────────────┼────────────┼─────────────────┼─────────┼───────────────────┤
│ k8s/exemplos/secret.example.yml │ kubernetes │        -        │    -    │         0         │
├─────────────────────────────────┼────────────┼─────────────────┼─────────┼───────────────────┤
│ k8s/pvc.yml                     │ kubernetes │        -        │    -    │         0         │
└─────────────────────────────────┴────────────┴─────────────────┴─────────┴───────────────────┘
Legend:
- '-': Not scanned
- '0': Clean (no security findings detected)

codigo de saida: 0
```


## 5. Trivy: imagem do contêiner

```console
$ trivy image --severity HIGH,CRITICAL --ignore-unfixed calculadora:local

Report Summary

┌──────────────────────────────────────────────────────────────────────────────────┬────────────┬─────────────────┬─────────┐
│                                      Target                                      │    Type    │ Vulnerabilities │ Secrets │
├──────────────────────────────────────────────────────────────────────────────────┼────────────┼─────────────────┼─────────┤
│ calculadora:local (alpine 3.25.0)                                                │   alpine   │        0        │    -    │
├──────────────────────────────────────────────────────────────────────────────────┼────────────┼─────────────────┼─────────┤
│ usr/local/lib/python3.11/site-packages/packaging-26.4.dist-info/METADATA         │ python-pkg │        0        │    -    │
├──────────────────────────────────────────────────────────────────────────────────┼────────────┼─────────────────┼─────────┤
│ usr/local/lib/python3.11/site-packages/prometheus_client-0.26.0.dist-info/METAD- │ python-pkg │        0        │    -    │
│ ATA                                                                              │            │                 │         │
└──────────────────────────────────────────────────────────────────────────────────┴────────────┴─────────────────┴─────────┘
Legend:
- '-': Not scanned
- '0': Clean (no security findings detected)

codigo de saida: 0
```


## 6. Demonstração do SAST bloqueando

O trecho usado na demonstração (`return eval(texto)`) reprova o Bandit:

```console
$ bandit -r src   # com src/atalho.py
>> Issue: [B307:blacklist] Use of possibly insecure function - consider using safer ast.literal_eval.
   Severity: Medium   Confidence: High
   Location: src\atalho.py:2:11
codigo de saida: 1
```


## 7. Métricas expostas pela aplicação

```console
$ curl app:9100/metrics (somente rede interna)
process_resident_memory_bytes 2.5767936e+07
process_cpu_seconds_total 6.23
calculadora_http_requisicoes_total{metodo="POST",rota="/api/calcular",status="200"} 790.0
calculadora_http_requisicoes_total{metodo="POST",rota="/api/calcular",status="400"} 109.0
calculadora_http_requisicoes_total{metodo="GET",rota="outra",status="404"} 52.0
calculadora_http_requisicoes_total{metodo="GET",rota="/api/historico",status="200"} 115.0
calculadora_http_requisicoes_total{metodo="GET",rota="/",status="200"} 109.0
calculadora_http_requisicoes_total{metodo="GET",rota="/api/info",status="200"} 101.0
calculadora_http_requisicoes_total{metodo="GET",rota="/healthz",status="200"} 11.0
calculadora_operacoes_total{operacao="multiplicacao",resultado="sucesso"} 201.0
calculadora_operacoes_total{operacao="invalida",resultado="erro"} 52.0
calculadora_operacoes_total{operacao="divisao",resultado="sucesso"} 195.0
calculadora_operacoes_total{operacao="soma",resultado="sucesso"} 199.0
calculadora_operacoes_total{operacao="subtracao",resultado="sucesso"} 195.0
calculadora_operacoes_total{operacao="divisao",resultado="erro"} 57.0
calculadora_build_info{versao="demo-local-2"} 1.0
```


## 8. Logs em JSON

```console
$ tail -n 4 /logs/app.log
{"ts": "2026-12-09T01:41:00.650+00:00", "nivel": "INFO", "mensagem": "requisicao", "pod": "b196847c410f", "versao": "demo-local-2", "metodo": "POST", "rota": "/api/calcular", "status": 200, "duracao_ms": 6.23}
{"ts": "2026-12-09T01:41:00.770+00:00", "nivel": "INFO", "mensagem": "requisicao", "pod": "b196847c410f", "versao": "demo-local-2", "metodo": "POST", "rota": "/api/calcular", "status": 200, "duracao_ms": 6.7}
{"ts": "2026-12-09T01:41:01.821+00:00", "nivel": "INFO", "mensagem": "requisicao", "pod": "b196847c410f", "versao": "demo-local-2", "metodo": "GET", "rota": "/", "status": 200, "duracao_ms": 0.61}
{"ts": "2026-12-09T01:41:01.880+00:00", "nivel": "WARNING", "mensagem": "requisicao", "pod": "b196847c410f", "versao": "demo-local-2", "metodo": "GET", "rota": "outra", "status": 404, "duracao_ms": 0.25}
```


## 9. Serviços da stack

```console
$ docker compose ps
SERVICE      STATE     IMAGE
alloy        running   grafana/alloy:v1.22.0
app          running   calculadora:local
grafana      running   grafana/grafana:13.3.3
loki         running   grafana/loki:3.7.11
prometheus   running   prom/prometheus:v3.16.0
```

```console
$ alvos do Prometheus
calculadora http://app:9100/metrics up
prometheus http://localhost:9090/metrics up
```


## 10. Endurecimento no Kubernetes

Os manifestos foram aplicados no cluster do Docker Desktop com esta imagem: 3 pods `Running` sem reinícios, cálculo e métricas respondendo, gravação fora de `/data` recusada (`Read-only file system`) e nenhum token da API do cluster montado no pod.

