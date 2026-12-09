# Calculadora DevOps — Python

Projeto da disciplina Integração DevOps — CEUB 2026/2
Prof. Danilo Silva

Calculadora com interface web e API HTTP, usada como aplicação-alvo de um
pipeline **DevSecOps** completo: testes, análise de segurança (SAST,
dependências e contêiner), publicação no GitHub Container Registry (GHCR),
deploy em Kubernetes e **observabilidade** com Prometheus, Loki e Grafana.

![Dashboard no Grafana](docs/evidencias/dashboard-grafana.png)

## Equipe

- **Davi** — Operações / Infraestrutura
- **Adrian** — Desenvolvedor
- **Pedro Vitor** — Qualidade (QA)

## Arquitetura

### Aplicação e observabilidade (Docker Compose)

```mermaid
flowchart LR
    U["Navegador"] -->|":8080"| A["app (Python)"]
    A --> H[("volume: historico.json")]
    A -->|"logs em JSON"| LV[("volume de logs")]
    LV --> AL["Alloy"] --> LK["Loki"]
    PR["Prometheus"] -->|"coleta :9100 a cada 5s"| A
    GR["Grafana :3000"] --> PR
    GR --> LK
```

### Kubernetes

```mermaid
flowchart LR
    U["Cliente HTTP"] --> S["Service (NodePort 30080)"]
    S --> P1["Pod 1"]
    S --> P2["Pod 2"]
    S --> P3["Pod 3"]
    P1 --> V[("PVC /data/historico.json")]
    P2 --> V
    P3 --> V
    CM["ConfigMap (PORT, HISTORICO_PATH)"] -.-> P1
    SE["Secret (ADMIN_TOKEN)"] -.-> P1
```

- **Aplicação** (`src/app.py`): servidor HTTP com a biblioteca padrão do Python
  e `prometheus-client`. A tela chama a API, então cada conta feita nela vira
  métrica, log e registro no histórico. Reaproveita `src/calculadora.py`
  (operações) e `src/banco.py` (histórico em JSON, até 1000 registros).
- **Persistência:** arquivo JSON num volume. Os Pods dividem o mesmo arquivo e
  usam trava de arquivo para não perder gravações.
- **Configuração:** `PORT` e `HISTORICO_PATH` vêm de um ConfigMap; o
  `ADMIN_TOKEN` vem de um Secret criado fora do Git.
- **Réplicas:** o Deployment sobe 3 Pods atrás de um Service, com probes de
  saúde em `/healthz`.

### API

| Método e rota | Descrição |
|---|---|
| `GET /` | Página da calculadora (mostra o Pod e a versão) |
| `GET /healthz` | Responde `ok` (probes) |
| `GET /api/info` | Pod que atendeu e versão em execução |
| `GET /api/historico` | Lista o histórico |
| `POST /api/calcular` | Corpo `{"operacao","a","b"}`; calcula e grava. Entrada inválida e divisão por zero retornam `400` |
| `DELETE /api/historico` | Limpa o histórico. Exige `Authorization: Bearer <ADMIN_TOKEN>`; sem ele, `401` |
| `GET :9100/metrics` | Métricas Prometheus, em porta separada e não publicada |

Operações aceitas: `soma`, `subtracao`, `multiplicacao`, `divisao` (também
`somar`, `subtrair`, `multiplicar`, `dividir` e os símbolos `+ - * /`).

## Pipeline DevSecOps

```mermaid
flowchart LR
    C["Commit / Pull Request"] --> T["Lint e testes"]
    C --> S["SAST<br/>Bandit + Trivy"]
    C --> D["Dependências<br/>pip-audit + Trivy"]
    C --> I["Build e varredura<br/>da imagem (Trivy)"]
    T --> G{"build-and-test<br/>(barreira)"}
    S --> G
    D --> G
    I --> G
    G -->|"merge na main<br/>ou tag vX.Y.Z"| P["Publica no GHCR"]
    P --> H["Deploy de homologação<br/>Kubernetes (kind) + teste de fumaça"]
    P --> L["Ambiente local<br/>deploy-local.ps1 -Observar"]
    L --> O["Dashboard no Grafana"]
    R["Execução manual<br/>version = X.Y.Z"] -.->|"rollback"| H
```

| Etapa | Ferramenta | Quando bloqueia |
|---|---|---|
| Lint e testes | flake8, pytest | qualquer erro |
| SAST do código | Bandit | qualquer achado |
| Segredos e configuração (Dockerfile, Kubernetes) | Trivy | alto ou crítico |
| Vulnerabilidades em dependências | pip-audit, Trivy | CVE conhecida |
| Vulnerabilidades no contêiner | Trivy (imagem) | alto ou crítico com correção disponível |

- **CI** (`.github/workflows/ci.yml`): roda em todo Pull Request. O check
  `build-and-test` é a barreira exigida pela `main` e só fica verde se todas as
  etapas passarem. O relatório do Bandit também vai para a aba **Security**.
- **CD** (`.github/workflows/cd.yml`): a cada merge na `main` ou tag `vX.Y.Z`,
  chama o CI, publica a imagem no GHCR (`main` e `sha-<commit>`; nas tags,
  `X.Y.Z`, `X.Y` e `latest`) e faz o deploy num cluster Kubernetes efêmero.
- **Rollback:** Actions > "Pipeline CD - GHCR e Deploy" > Run workflow,
  informando a versão estável. Nada é reconstruído. Passo a passo em
  [docs/ROLLBACK.md](docs/ROLLBACK.md).

### Decisões de segurança

- **Sem senhas no código:** o GHCR usa o `GITHUB_TOKEN` do workflow; o
  `ADMIN_TOKEN` vem do GitHub Secrets; localmente, de um `.env` ignorado pelo
  Git. O Trivy procura segredos a cada execução.
- **Cadeia de suprimentos:** actions fixadas pelo commit e Trivy fixado pelo
  digest. As tags do Trivy foram sequestradas em março de 2026
  (GHSA-69fq-xp46-6x23); um commit ou digest não pode ser trocado.
- **Contêiner:** usuário sem root, disco somente leitura, sem capacidades do
  Linux, `seccomp` padrão, sem token da API do cluster e sem `pip` na imagem.
- **Aplicação:** limite de tamanho e de valor das entradas, cabeçalhos de
  segurança (CSP, `nosniff`, `X-Frame-Options`), tela sem `innerHTML` com dados
  e erros internos sem detalhes na resposta.

## Observabilidade

O Prometheus coleta as métricas; o Alloy lê os logs da aplicação e envia ao
Loki; o Grafana já sobe com as duas fontes e o dashboard provisionados.

| Métrica | O que mostra |
|---|---|
| `calculadora_http_requisicoes_total{metodo,rota,status}` | tráfego e erros |
| `calculadora_http_duracao_segundos` (histograma) | latência p50, p95 e p99 |
| `calculadora_operacoes_total{operacao,resultado}` | uso por operação |
| `calculadora_build_info{versao}` | versão no ar e momento de cada deploy |
| `process_cpu_seconds_total`, `process_resident_memory_bytes`, `process_open_fds` | consumo de recursos |

Cada requisição também gera uma linha de log em JSON:

```json
{"ts": "...", "nivel": "WARNING", "mensagem": "requisicao", "pod": "...", "versao": "1.1.0", "metodo": "POST", "rota": "/api/calcular", "status": 400, "duracao_ms": 0.23}
```

Os painéis: aplicação no ar, versão, tráfego, taxa de erros, latência, erros
por status, operações, CPU, memória, conexões, linha do tempo de versões e
logs (todos e somente avisos e erros).

## Como executar

### Ambiente completo (aplicação + Grafana)

Requer Docker Desktop.

```powershell
copy .env.example .env
```

Edite o `.env` e troque os valores. Depois:

```bash
docker compose up --build -d
```

| Serviço | Endereço |
|---|---|
| Calculadora | http://localhost:8080 |
| Grafana | http://localhost:3000 (usuário `admin`, senha em `GRAFANA_PASSWORD`) |
| Prometheus | http://localhost:9090 |

Para encher o dashboard com tráfego (inclusive erros):

```bash
python scripts/gerar_trafego.py --segundos 120
```

Parar: `docker compose down` (os dados ficam; `down -v` apaga tudo).

### Rodar a versão publicada pelo pipeline

```powershell
.\scripts\deploy-local.ps1 -Observar
```

Baixa do GHCR a imagem da `main` e, enquanto estiver aberto, põe no ar cada
nova publicação. `-Tag 1.1.0` fixa (ou volta para) uma versão.

### Sem contêiner, testes e linter

```bash
pip install -r requirements-dev.txt
python -m src.app
```

```bash
pytest tests/ -v
flake8 src/ tests/ scripts/
```

Segurança, localmente:

```bash
pip install -r requirements-security.txt
bandit -r src scripts
pip-audit -r requirements.txt -r requirements-dev.txt
```

### Kubernetes (Docker Desktop com Kubernetes ligado)

```bash
docker build -t calculadora:local .
kubectl create secret generic app-secret --from-literal=ADMIN_TOKEN='troque-isto'
kubectl apply -f k8s/
kubectl set image deployment/calculadora-deployment calculadora=calculadora:local
kubectl get pods -w
kubectl port-forward service/calculadora-service 8080:8080
```

Limpeza: `kubectl delete -f k8s/` e `kubectl delete secret app-secret`.
Autocura, escala e balanceamento: [docs/A2-tarefas.md](docs/A2-tarefas.md).

## Demonstração ao vivo

Roteiro com preparação, passos, tempos, falas por pessoa e plano B:
[docs/DEMO.md](docs/DEMO.md).

## Evidências

- [Fase 3 (segurança e observabilidade)](docs/evidencias/evidencias-a3.md):
  saída das varreduras, métricas, logs e o dashboard.
- [Fase 2 (Kubernetes e CD)](docs/evidencias/evidencias-a2.md): subida,
  autocura, balanceamento, escala, persistência e rollback.

## Análise de riscos

| Risco | Mitigação | Limite atual |
|---|---|---|
| Segredo vazar no código ou no Git | GitHub Secrets, `.env` ignorado, varredura de segredos | Quem escreve no repositório pode usar o secret em workflows |
| Falha de segurança no código | SAST com Bandit bloqueando o merge | O Bandit cobre Python; o JavaScript da tela não tem SAST |
| Dependência ou imagem vulnerável | pip-audit e Trivy bloqueando | Só vulnerabilidades já publicadas; sem correção disponível, apenas relata |
| Ferramenta ou action adulterada | Fixação por commit e digest | A imagem base segue a tag `3.11-alpine`, de propósito, para receber correções |
| Release com defeito | Imagens versionadas, rollback, RollingUpdate | Homologação é um ambiente efêmero e simulado |
| Exposição de métricas e painéis | Porta de métricas separada; serviços só em `127.0.0.1` | Prometheus e Loki não têm autenticação dentro da rede |
| Abuso da API | Limites de entrada, rotas agrupadas nas métricas, histórico limitado, tempo máximo de conexão | Não há limite de requisições por cliente |
| Perda de gravações com várias réplicas | Trava de arquivo (`flock`) | O volume é `ReadWriteOnce` (1 nó). Com vários nós, trocar o arquivo por um banco |

## Post-mortem e achados

### Falha no primeiro deploy de homologação (v1.0.0)

- **O que aconteceu:** testes e publicação passaram, mas o deploy falhou.
- **Causa:** `kind load docker-image` procurava um cluster chamado `kind`, e a
  action cria o cluster com outro nome (`no nodes found for cluster "kind"`).
- **Correção:** `cluster_name: homologacao` e `--name homologacao` (PR #10).
- **Verificação:** execução manual com `version = 1.0.0` concluída com sucesso.
- **Aprendizado:** o CD só rodava em tag, então o defeito apareceu só na
  release. Agora o pipeline completo roda em todo merge na `main`.

### O que a fase de segurança encontrou

| Achado | Como apareceu | Correção |
|---|---|---|
| `pytest 7.4.3` com vulnerabilidade conhecida (PYSEC-2026-1845) | pip-audit | `pytest 9.2.0` |
| O contêiner no Kubernetes podia gravar no próprio disco (KSV-0014, alto) | Trivy | `readOnlyRootFilesystem` e demais restrições |
| A aplicação ignorava o pedido de parada e era morta à força (código 137) | teste de `docker stop` | tratamento de `SIGTERM` (código 0) |
| O histórico crescia sem limite | revisão do código | máximo de 1000 registros |

## Estrutura do projeto

```
.
├── .github/workflows/
│   ├── ci.yml                  # testes, SAST, dependências e contêiner
│   └── cd.yml                  # GHCR e deploy de homologação
├── docs/
│   ├── DEMO.md                 # roteiro da apresentação
│   ├── ROLLBACK.md             # versionamento e rollback
│   ├── A2-tarefas.md           # divisão de tarefas e roteiro Kubernetes
│   └── evidencias/
├── frontend/index.html         # interface web
├── k8s/                        # manifestos Kubernetes
├── observabilidade/            # Prometheus, Loki, Alloy e Grafana
├── scripts/
│   ├── deploy-local.ps1        # implanta a imagem publicada pelo CD
│   └── gerar_trafego.py        # tráfego para o dashboard
├── src/
│   ├── app.py                  # servidor HTTP
│   ├── telemetria.py           # métricas e logs
│   ├── banco.py                # histórico em JSON
│   └── calculadora.py          # operações
├── tests/                      # testes automatizados
├── docker-compose.yml          # aplicação + observabilidade
├── Dockerfile
└── requirements*.txt
```
