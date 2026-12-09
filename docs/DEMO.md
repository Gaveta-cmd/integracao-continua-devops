# Roteiro da demonstração ao vivo (A3)

Fluxo pedido: **commit → testes/SAST → build/deploy → dados no dashboard**.
Duração: cerca de 10 minutos.

## Quem faz o quê

| Pessoa | Parte |
|---|---|
| Davi | arquitetura, pipeline, deploy, dashboard e rollback |
| Adrian | a alteração de código ao vivo |
| Pedro Vitor | segurança (SAST bloqueando) e testes; aprova o PR |

## Antes (na véspera)

1. O PR da fase 3 já está na `main` e a tag `v1.1.0` foi criada.
2. Abrir o PR "isca" da parte do Pedro (veja o passo 4) e deixar aberto,
   **sem fazer merge**.
3. Adrian e Pedro testam o login no GitHub.

## Preparar (15 minutos antes)

1. Abrir o Docker Desktop e esperar ficar pronto. Se aparecer erro de arquivo
   `.sock`, feche-o e renomeie as pastas `%LOCALAPPDATA%\Docker\run` e
   `%LOCALAPPDATA%\docker-secrets-engine`.
2. Terminal 1, na pasta do projeto (põe no ar a imagem da `main` e passa a
   acompanhar novas publicações):

```powershell
.\scripts\deploy-local.ps1 -Observar
```

3. Terminal 2 (tráfego durante a apresentação inteira):

```powershell
python scripts\gerar_trafego.py --segundos 1800 --por-segundo 4
```

4. Abrir as abas: calculadora (http://localhost:8080), Grafana
   (http://localhost:3000, usuário `admin`, senha no `.env`), Actions e
   Security do repositório.

## Apresentação

### 1. Visão geral (Davi, 1 min)

README: diagrama da arquitetura e do pipeline. No Grafana, mostrar a versão no
ar, tráfego, erros, latência, CPU, memória e os logs.

### 2. Alteração ao vivo (Adrian, 2 min)

O botão `=` da calculadora fica sozinho numa linha. A correção é uma linha em
`frontend/index.html`: na regra `.btn-equals`, trocar `grid-column: span 2;`
por `grid-column: span 1;`.

```bash
git checkout main
git pull
git checkout -b demo/botao-igual
```

Editar o arquivo e então:

```bash
git commit -am "fix: alinha o botao igual na grade"
git push -u origin demo/botao-igual
```

Abrir o Pull Request: mostrar os
jobs de testes, SAST, dependências e imagem rodando em paralelo. Pedro ou Davi
aprova e faz o merge.

### 3. Deploy automático (Davi, 3 min)

- Actions: o CD roda na `main`, repete as barreiras, publica a imagem e faz o
  deploy de homologação no Kubernetes.
- Terminal 1: em até 15 s após a publicação aparece
  `no ar: versao sha-xxxxxxx`.
- Atualizar a calculadora: o botão `=` está no lugar e o selo mostra a nova
  versão.
- Grafana: "Versão no ar" mudou, há uma nova barra na linha do tempo de
  versões e a marca roxa de deploy.

### 4. Segurança bloqueando (Pedro, 2 min)

Mostrar o PR isca, já preparado, que adiciona o arquivo `src/atalho.py`:

```python
def calcular_expressao(texto):
    return eval(texto)
```

O job SAST reprova (Bandit B307: `eval` executa qualquer código enviado), o
`build-and-test` fica vermelho e o merge é bloqueado. Fechar o PR sem merge.

Para criar o PR isca (na véspera, depois do merge da fase 3), crie o arquivo
`src/atalho.py` com o conteúdo acima e rode:

```bash
git checkout main
git pull
git checkout -b demo/codigo-inseguro
git add src/atalho.py
git commit -m "feat: atalho para calcular expressoes"
git push -u origin demo/codigo-inseguro
```

### 5. Rollback (Davi, 1 min)

No terminal 1, parar o observador (Ctrl+C) e voltar para a versão estável:

```powershell
.\scripts\deploy-local.ps1 -Tag 1.1.0
```

O botão volta à posição antiga e o Grafana registra a troca de versão. Pelo
pipeline, o equivalente é Actions > CD > Run workflow com `version = 1.1.0`.

## Plano B (sem internet ou GitHub lento)

- Mostrar a última execução verde em Actions (print, se necessário).
- Fazer o deploy local sem o pipeline; o dashboard registra a nova versão:

```powershell
$env:APP_VERSION = "plano-b"
docker compose up --build -d app
```

## Perguntas prováveis

- **Por que o deploy local é um script e não o GitHub?** O GitHub não alcança o
  notebook. O script só baixa a imagem publicada; nada fica exposto para fora.
- **E se o SAST achar um falso positivo?** Marca-se a linha com `# nosec` e a
  justificativa, revisada no Pull Request.
- **Por que métricas em outra porta?** Para não ficarem visíveis para quem
  acessa a aplicação.

## Depois

```powershell
docker compose down
```
