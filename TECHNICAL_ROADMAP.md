# TECHNICAL_ROADMAP — MediaGrabber

> **Responde:** "O que precisa evoluir e quais melhorias foram aprovadas?"
> Referência de planejamento. Contexto do sistema em [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md);
> regras para implementar em [ENGINEERING_STANDARDS.md](ENGINEERING_STANDARDS.md).
>
> Diagnóstico inicial: 2026-12-19, sobre `develop` @ `6e8c4b1`.

---

## 1. Visão geral

**Objetivo.** Concentrar problemas identificados, riscos, dívida técnica e melhorias com prioridade,
dependências e critérios de aceite, separando o que foi **recomendado** do que foi **aprovado**.

**Situação atual (2026-12-19).** Aplicação 1.0.0 funcional, com arquitetura em camadas coerente e
boa cobertura offline (168 testes passando em ~11 s). Não há problema crítico (P0). Os achados são
defeitos pontuais, riscos de concorrência, ausência de ferramentas de qualidade/CI e falta de um
mecanismo de migração do banco. Testes de integração com rede executados em 2026-12-19 (sem cookies,
yt-dlp 2026.8.19): 8 aprovados, 3 xfail por limitação de plataforma (Reel do Instagram exigiu login,
listagem de perfil do Instagram limitada, TikTok bloqueou o IP).

**Critérios de priorização** (ordem): segurança e integridade dos dados do usuário → confiabilidade
de downloads/fila → capacidade de evoluir com segurança (migração, CI, lint) → desempenho →
conveniência. P1 = resolver antes de ampliar o alcance do projeto. Desde 2026-12-19 o repositório
é público, então DOC-001 (licença) passou a valer imediatamente; DB-001 continua condicionado à
distribuição de pacotes. Nenhum item bloqueia o uso pessoal.

**Regras de atualização.**
1. Item novo entra como **Recomendada** com ID único (nunca reutilizar IDs).
2. Só o mantenedor muda um item para **Aprovada**; registrar a data.
3. Implementação muda para **Em andamento**; conclusão exige a seção 8 preenchida com evidência.
4. Itens rejeitados vão para a seção 9 (não são apagados).
5. Concluir um item que muda arquitetura, dados ou padrões exige atualizar PROJECT_CONTEXT e/ou ENGINEERING_STANDARDS no mesmo commit.
6. Ideias sem problema identificável não entram; não há datas previstas (sem prazos fictícios).

Status possíveis: `Recomendada` · `Aprovada` · `Em andamento` · `Concluída` · `Descartada`.

## 2. Diagnóstico técnico atual

### 2.1 Problemas comprovados (por leitura de código; reprodução indicada no item)
| ID | Resumo |
|---|---|
| ENG-001 | Cancelar ou remover tarefa **pausada** deixa arquivos `.part`/`.ytdl` órfãos no disco |
| SEC-001 | Título/mensagem vindos da plataforma inseridos em rótulo Qt com rich text sem escape |
| ENG-005 | Arquivo de cookies ausente reportado com código de erro `invalid_url` |
| DB-002 | Colunas `profile_runs.posts_identified`/`videos_found` nunca são atualizadas |
| DB-003 | Estado `pending` de `profile_items` é lido em `resume_profile`, mas nunca gravado |
| ENG-009 | Duplicata na fila considera tarefa concluída mesmo que o arquivo tenha sido apagado |
| ENG-008 | Duas instâncias simultâneas executam as mesmas tarefas em duplicidade (reproduzido em 2026-12-19) |

### 2.2 Riscos potenciais
| ID | Resumo |
|---|---|
| ENG-003 | Listeners da fila (incluindo escrita no SQLite) executados com o lock da fila adquirido |
| ENG-007 | Ao fechar, trabalhos do `AsyncRunner` em andamento (ex.: listagem de perfil) não são cancelados |
| DB-001 | Ausência de migração: qualquer mudança de esquema futura arrisca o banco dos usuários |

### 2.3 Dívida técnica
Ver inventário na seção 7 (TD-01 a TD-07).

### 2.4 Melhorias recomendadas
ENG-002, ENG-004, ENG-006, DB-004, PERF-001, DEVOPS-001 a DEVOPS-004, DOC-001, DOC-002, TEST-001 (seção 3).

### 2.5 Melhorias aprovadas
Nenhuma até 2026-12-19.

### 2.6 Melhorias em andamento
Nenhuma.

### 2.7 Melhorias concluídas
Nenhuma (seção 8).

## 3. Registro de melhorias

Todos os itens abaixo: **Status = Recomendada**, **Data de registro = 2026-12-19**, data de
conclusão vazia. Complexidade: Baixa (< 1 dia), Média (1–3 dias), Alta (> 3 dias) — estimativas
relativas, não prazos.

---

### ENG-001 — Limpar arquivos parciais ao cancelar/remover tarefa pausada
- **Categoria:** Confiabilidade · **Prioridade:** P2 · **Complexidade:** Baixa
- **Descrição:** `DownloadQueue._interrupt` para tarefa que não está rodando só muda o status
  (`queue.py:145-148`); `remove` só apaga a linha (`queue.py:176-184`). A limpeza de `.part` existe
  apenas dentro de `YtDlpEngine.download` (quando o cancelamento ocorre durante o download).
  Uma tarefa pausada (que manteve `.part` de propósito) e depois cancelada ou removida deixa o
  parcial no disco indefinidamente.
- **Motivação / problema:** Lixo no disco (vídeos parciais podem ter centenas de MB); arquivos
  `.part` aparecem na pasta do usuário sem explicação.
- **Benefício:** Cancelar passa a significar "descartar", como já ocorre para downloads em execução.
- **Dependências:** Nenhuma. Requer que o caminho dos temporários seja conhecido fora do motor
  (ex.: persistir na tarefa o `tmpfilename` reportado pelo hook ou derivá-lo do template).
- **Módulos:** `download/queue.py`, `download/engine.py`, `core/service.py`, `core/models.py` (se novo campo).
- **Critérios de aceite:** pausar → cancelar remove `.part`/`.ytdl` da tarefa; pausar → remover idem;
  cancelar tarefa nunca iniciada não falha; arquivos concluídos nunca são removidos.
- **Validação:** teste em `test_engine_offline.py` (pausa real com servidor local + cancelamento) e
  teste unitário de fila; suíte completa.

### SEC-001 — Escapar texto remoto exibido com rich text
- **Categoria:** Segurança (UI) · **Prioridade:** P2 · **Complexidade:** Baixa
- **Descrição:** `ui/downloads_tab.py:200` monta `f"<b>{info.title}</b>"` e `:219` insere
  `err.user_message` (que pode conter texto da plataforma) num `QLabel` que interpreta HTML.
  `info.uploader` também entra sem escape.
- **Motivação:** Títulos são controlados por terceiros. O rich text do Qt não executa scripts, mas
  permite injetar marcação (links, imagens locais, layout enganoso) na interface.
- **Benefício:** Elimina uma classe de injeção de conteúdo na UI.
- **Dependências:** Nenhuma.
- **Módulos:** `ui/downloads_tab.py` (e revisão de outros `setText` com HTML).
- **Critérios de aceite:** todo valor de origem remota passa por `html.escape` antes de compor HTML,
  ou o rótulo usa `Qt.TextFormat.PlainText`.
- **Validação:** teste de UI com título `<a href='x'>y</a><img src='/etc/passwd'>` exibido literalmente.

### ENG-002 — Expor na fachada as operações de fila usadas pela UI
- **Categoria:** Arquitetura · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** A UI acessa `service.queue` em 7 pontos (`tasks`, `clear_finished`, `pause_all`,
  `resume_all`, `subscribe`) — ver PROJECT_CONTEXT §5.5.
- **Motivação:** Regra de `AGENTS.md`/ENGINEERING_STANDARDS §3.1; reduz acoplamento a detalhe interno.
- **Benefício:** Troca futura da implementação da fila sem tocar na UI; desvio registrado em
  ENGINEERING_STANDARDS §14 pode ser encerrado.
- **Dependências:** Nenhuma.
- **Módulos:** `core/service.py`, `ui/downloads_tab.py`, `ui/main_window.py`, testes de UI.
- **Critérios de aceite:** `grep -rn "service.queue" mediagrabber/ui` vazio; comportamento inalterado.
- **Validação:** suíte offline (em especial `test_ui.py`).

### ENG-003 — Não executar listeners da fila segurando o lock da fila
- **Categoria:** Concorrência · **Prioridade:** P2 · **Complexidade:** Média
- **Descrição:** `_set_status(..., emit=True)` é chamado dentro de `with self._cond` em
  `_interrupt` (tarefa parada), `resume`, `retry` e `_launch` (via dispatcher). Os listeners rodam
  com o lock: `service._on_queue_event` escreve no SQLite (adquirindo `Database._lock`) e
  `TaskEvents` emite sinal Qt. `_set_status` também faz `save_task`/`add_history` sob o lock.
- **Motivação:** Hoje não há deadlock conhecido (o lock é reentrante e os listeners não chamam de
  volta a fila a partir de outra thread), mas qualquer listener futuro que faça isso, ou I/O lento
  no disco, bloqueia o dispatcher e todas as chamadas da UI à fila.
- **Benefício:** Elimina uma classe de deadlocks/travamentos; padroniza "mutar sob lock, notificar fora".
- **Dependências:** Nenhuma; facilita ENG-002.
- **Módulos:** `download/queue.py`.
- **Critérios de aceite:** nenhum `_emit` ocorre com `_cond` adquirido; ordem de eventos
  preservada; testes existentes de fila e de perfil passam.
- **Validação:** teste com listener que chama `queue.get()` a partir de outra thread e um que
  bloqueia por 200 ms, verificando que `add`/`cancel` continuam respondendo.

### ENG-004 — Lint, formatação e checagem de tipos
- **Categoria:** Qualidade · **Prioridade:** P2 · **Complexidade:** Média
- **Descrição:** Não há linter, formatter, type checker nem medição de cobertura configurados,
  embora o código use anotações completas e comentários `# noqa: BLE001` (sintaxe de ruff/flake8).
- **Motivação:** Regras de ENGINEERING_STANDARDS §4/§15 hoje dependem de revisão manual.
- **Benefício:** Verificação automática de estilo, imports e tipos; base para CI.
- **Dependências:** Nenhuma; é pré-requisito útil de DEVOPS-001.
- **Módulos:** `pyproject.toml`, `requirements-dev.txt`, possivelmente pequenos ajustes no código.
- **Critérios de aceite:** ferramentas escolhidas fixadas em `requirements-dev.txt`; configuração em
  `pyproject.toml`; base atual sem erros (ou exceções listadas); comando documentado no AGENTS.md
  e ENGINEERING_STANDARDS §4/§8.
- **Validação:** execução limpa das ferramentas + suíte offline.

### ENG-005 — Código de erro correto para arquivo de cookies ausente
- **Categoria:** Correção · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `MediaGrabberService.secure_cookies_file` lança `InvalidURLError` quando o arquivo
  não existe (`service.py:101-102`); o código resultante é `invalid_url`. O motor já usa
  `CookiesError` para o mesmo caso.
- **Benefício:** Consistência de `ErrorCode` (usado em relatórios e testes de integração).
- **Módulos:** `core/service.py`, teste em `test_service_instagram.py`.
- **Critérios de aceite:** caminho inexistente → `CookiesError`; mensagem inalterada para o usuário.
- **Validação:** teste unitário novo.

### ENG-006 — Fonte única da versão
- **Categoria:** Manutenção · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** Versão `1.0.0` duplicada em `mediagrabber/__init__.py` e `pyproject.toml`.
- **Benefício:** Evita releases com versões divergentes na UI, `--version` e pacote.
- **Módulos:** `pyproject.toml` (`dynamic = ["version"]` com `setuptools` lendo o atributo) ou teste que compare ambos.
- **Critérios de aceite:** alterar a versão em um único lugar reflete em `--version`, título da janela e metadados do wheel.
- **Validação:** `python -m mediagrabber --version` e inspeção do wheel gerado.

### ENG-007 — Cancelar trabalhos em segundo plano ao fechar
- **Categoria:** Confiabilidade · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `MainWindow.closeEvent` chama `runner.pool.clear()`, que só descarta trabalhos não
  iniciados. Uma listagem de perfil em andamento continua (com pausas entre páginas) e pode atrasar
  o encerramento ou escrever no banco depois de `service.shutdown()`. O `threading.Event` de
  cancelamento da aba Instagram não é acionado.
- **Dependências:** Nenhuma.
- **Módulos:** `ui/main_window.py`, `ui/instagram_tab.py`, possivelmente `ui/bridge.py`.
- **Critérios de aceite:** ao fechar, eventos de cancelamento ativos são acionados e o processo
  termina em tempo limitado; execução de perfil fica `partial`/`failed` e retomável.
- **Validação:** teste de UI que fecha a janela durante `_process` com `FakeEngine` lento.

### ENG-008 — Instância única
- **Categoria:** Confiabilidade · **Prioridade:** P2 · **Complexidade:** Baixa
- **Descrição:** Nada impede duas instâncias sobre o mesmo banco e pasta. **Verificado em
  2026-12-19:** (1) dois processos reais (`python -m mediagrabber`, offscreen, mesmo
  `MEDIAGRABBER_HOME`) ficaram abertos ao mesmo tempo, sem aviso no log; (2) em simulação com dois
  `MediaGrabberService` sobre o mesmo banco e um motor falso, 3 tarefas `WAITING` resultaram em
  **6 downloads** (cada instância baixou todas) e **6 linhas de histórico**. Na prática: download
  em dobro, concorrência no mesmo arquivo `.part` e histórico duplicado. Pode acontecer ao clicar
  duas vezes no atalho do menu.
- **Módulos:** `app/main.py` (ex.: `QLockFile` no diretório de dados ou `fcntl.flock`).
- **Critérios de aceite:** segunda instância informa que já há uma aberta e encerra sem tocar no banco.
- **Validação:** teste automatizado do mecanismo de trava + verificação manual.

### ENG-009 — Duplicidade na fila deve considerar arquivo existente
- **Categoria:** Correção · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `DownloadQueue.find_active_duplicate` bloqueia novo download se há tarefa
  `COMPLETED` com `file_paths` na fila, mesmo que o arquivo tenha sido apagado. Já
  `service.enqueue` verifica existência para o histórico. Comportamento inconsistente; o usuário
  contorna com "baixar mesmo assim".
- **Módulos:** `download/queue.py` (ou checagem no serviço, mantendo a fila sem I/O de disco).
- **Critérios de aceite:** tarefa concluída cujo arquivo não existe não bloqueia novo enfileiramento.
- **Validação:** teste unitário.

### DB-001 — Mecanismo de migração do esquema SQLite
- **Categoria:** Banco de dados · **Prioridade:** P2 (P1 antes de distribuir) · **Complexidade:** Média
- **Descrição:** `SCHEMA_VERSION = 1` é gravado em `user_version` a cada abertura, mas nunca lido;
  o esquema usa apenas `CREATE ... IF NOT EXISTS`.
- **Motivação:** Qualquer mudança não aditiva (DB-002, DB-004, novos campos consultáveis) hoje
  exigiria código ad hoc e arriscaria fila/histórico dos usuários.
- **Benefício:** Evolução segura do banco; padrão de ENGINEERING_STANDARDS §6 deixa de ser provisório.
- **Dependências:** Bloqueia DB-002 (se a opção for remover colunas) e DB-004 (se exigir colunas/índices novos não aditivos).
- **Módulos:** `storage/database.py`, novos testes.
- **Critérios de aceite:** migrações numeradas aplicadas em transação conforme `user_version`;
  banco v1 existente abre sem perda; banco de versão **mais nova** que o código é recusado com
  mensagem clara (sem sobrescrever).
- **Validação:** teste que cria banco v1 com dados, abre com o código novo e confere dados e versão.

### DB-002 — Colunas de contagem nunca atualizadas em `profile_runs`
- **Categoria:** Banco de dados · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `posts_identified` e `videos_found` existem no esquema e em `update_profile_run.allowed`,
  mas o relatório calcula os números a partir de `profile_items`; as colunas ficam sempre 0.
- **Opções:** (a) remover do esquema (exige DB-001); (b) mantê-las e documentar como obsoletas; (c) atualizá-las. Decisão pendente do mantenedor.
- **Critérios de aceite:** nenhuma coluna com valor enganoso sem documentação.
- **Validação:** teste/inspeção do esquema.

### DB-003 — Estado `pending` de itens de perfil
- **Categoria:** Correção · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `resume_profile` trata `state in ("failed", "pending")`, mas nenhum código grava
  `pending`. Ou é resquício, ou falta gravá-lo em algum caminho.
- **Critérios de aceite:** conjunto de estados de `profile_items` definido em um único lugar
  (constante/enum) e todos os estados lidos são possíveis de gravar.
- **Validação:** testes de perfil existentes + teste de retomada.

### DB-004 — Retenção do histórico e das execuções de perfil
- **Categoria:** Banco de dados · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `history` e `profile_runs/items` crescem sem limite; a UI mostra só as 1000
  entradas mais recentes e a pesquisa `LIKE '%…%'` faz varredura completa.
- **Benefício:** Banco limitado e pesquisa previsível.
- **Dependências:** DB-001 se exigir novas colunas/índices não aditivos.
- **Critérios de aceite:** política de retenção configurável ou documentada; limpeza não apaga arquivos baixados.
- **Validação:** teste com banco grande sintético (ex.: 50 mil entradas) medindo tempo de pesquisa.

### PERF-001 — Tirar consultas SQLite da thread da UI
- **Categoria:** Performance · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `HistoryTab.reload` roda a cada tecla na pesquisa e ao trocar de aba;
  `InstagramTab` consulta o relatório a cada 2 s; ambos na thread da UI.
- **Benefício:** Interface responsiva com histórico grande.
- **Dependências:** Mais relevante depois de DB-004.
- **Critérios de aceite:** pesquisa com atraso (debounce) e/ou via `AsyncRunner`; nenhuma consulta pesada na thread da UI.
- **Validação:** teste de UI + medição manual com banco grande.

### DEVOPS-001 — Integração contínua
- **Categoria:** DevOps · **Prioridade:** P2 · **Complexidade:** Média
- **Descrição:** Não há pipeline. Proposta: workflow que instala `requirements-dev.txt`, FFmpeg e
  dependências de Qt offscreen e executa `pytest` (sem `-m integration`) em pushes/PRs para `develop` e `master`.
- **Dependências:** ENG-004 (opcional, para incluir lint/tipos no mesmo pipeline).
- **Critérios de aceite:** pipeline verde na versão atual; proteção de branch em `master` exigindo o status do CI (disponível desde que o repositório ficou público).
- **Validação:** execução registrada no provedor de CI.

### DEVOPS-002 — Alinhar `pyproject.toml` e `requirements.txt`
- **Categoria:** DevOps · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `requirements.txt` fixa `yt-dlp-ejs==0.8.0` e `certifi==2026.7.22`; `pyproject.toml`
  não os lista. Verificado: `yt-dlp[default]==2026.8.19` já exige `yt-dlp-ejs==0.8.0` e `certifi`
  (sem versão), portanto instalação via wheel funciona, mas com `certifi` não fixado.
- **Critérios de aceite:** política escrita (quais pacotes fixar em cada arquivo) e arquivos coerentes com ela.
- **Validação:** instalar o wheel num venv limpo e rodar `--check` + suíte.

### DEVOPS-003 — Completar `.gitignore`
- **Categoria:** DevOps/Segurança · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** Adicionar `.env`, `*.db`, `*.sqlite`, `*.log`, `settings.json` como defesa
  contra commit acidental de dados reais (por exemplo, ao usar `MEDIAGRABBER_HOME` dentro do repositório).
- **Critérios de aceite:** `git check-ignore` confirma os padrões.
- **Validação:** `git check-ignore -v .env foo.db settings.json`.

### DEVOPS-004 — Depender só de `PySide6-Essentials`
- **Categoria:** DevOps/Distribuição · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** O metapacote `PySide6` instala também Addons, WebEngine e Pdf. O código só usa
  `QtCore`, `QtGui` e `QtWidgets` (verificado por busca), presentes em `PySide6-Essentials`.
- **Benefício:** Instalação e pacote PyInstaller menores.
- **Critérios de aceite:** aplicação e suíte funcionam com apenas `PySide6-Essentials==<versão>`.
- **Validação:** venv limpo + suíte + inicialização manual + build PyInstaller.

### DOC-001 — Definir a licença
- **Categoria:** Documentação/Legal · **Prioridade:** P1 · **Complexidade:** Baixa
- **Descrição:** `pyproject.toml` declara `license = MIT`; o README diz "Projeto privado para uso
  pessoal"; não há arquivo `LICENSE`. Desde 2026-12-19 o repositório é **público**: sem `LICENSE`,
  o código fica visível mas, por padrão, sem permissão de uso por terceiros, e o README contradiz a
  visibilidade. Conflito documental sem decisão registrada.
- **Critérios de aceite:** decisão do mantenedor registrada; `pyproject.toml`, README e (se aplicável) `LICENSE` coerentes.
- **Validação:** revisão dos três arquivos.

### DOC-002 — `AGENTS.md` apontar para os documentos de governança
- **Categoria:** Documentação · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `AGENTS.md` é lido automaticamente por agentes, mas não menciona PROJECT_CONTEXT,
  ENGINEERING_STANDARDS e TECHNICAL_ROADMAP. Não foi alterado nesta etapa (fora da autorização).
- **Critérios de aceite:** `AGENTS.md` contém um parágrafo curto instruindo a consultar os três documentos.
- **Validação:** revisão.

### TEST-001 — Registrar execuções dos testes de integração
- **Categoria:** Qualidade · **Prioridade:** P3 · **Complexidade:** Baixa
- **Descrição:** `tests/integration/` existe, mas não havia registro de execuções. Primeira linha de base
  (2026-12-19, yt-dlp 2026.8.19, sem cookies): 8 aprovados, 3 xfail (Reel Instagram: login; perfil
  Instagram: limite de requisições; TikTok: IP bloqueado). Falhas de plataforma viram `xfail`, o que pode ocultar quebras prolongadas.
- **Dependências:** Pode ser automatizado por DEVOPS-001 (execução agendada) ou feito manualmente a cada atualização do yt-dlp.
- **Critérios de aceite:** cada atualização do yt-dlp registra no commit o resultado de `pytest -m integration` (aprovados/xfail).
- **Validação:** histórico de commits.

## 4. Classificação de prioridades

| Prioridade | Definição | Itens atuais |
|---|---|---|
| **P0 — Crítico** | Risco imediato à segurança, integridade dos dados ou operação | — |
| **P1 — Alta** | Resolver antes de disponibilizar a terceiros ou ampliar o uso | DOC-001 (repositório já público); DB-001 (antes de distribuir pacotes) |
| **P2 — Média** | Qualidade, manutenção, eficiência | ENG-001, SEC-001, ENG-003, ENG-004, ENG-008, DB-001 (uso pessoal), DEVOPS-001 |
| **P3 — Baixa** | Otimizações e melhorias posteriores | ENG-002, ENG-005, ENG-006, ENG-007, ENG-009, DB-002, DB-003, DB-004, PERF-001, DEVOPS-002, DEVOPS-003, DEVOPS-004, DOC-002, TEST-001 |
| **P4 — Estratégico** | Novas capacidades ou mudanças estruturais | Nenhuma registrada |

## 5. Roadmap por fases

Fases indicam ordem lógica, não datas.

| Fase | Foco | Itens | Saída esperada |
|---|---|---|---|
| 1 — Estabilização | Defeitos comprovados de baixo custo | ENG-001, SEC-001, ENG-008, ENG-005, DB-003, ENG-009 | Nenhum defeito conhecido em aberto nos fluxos principais |
| 2 — Segurança e confiabilidade | Concorrência, encerramento, dados | ENG-003, ENG-007, DB-001, DEVOPS-003 | Fila sem notificação sob lock; encerramento previsível; banco com migração |
| 3 — Qualidade e manutenção | Automação e coerência | ENG-004, DEVOPS-001, ENG-002, ENG-006, DB-002, DOC-002, TEST-001 | Lint/tipos/testes em CI; desvio de camada encerrado |
| 4 — Performance e escalabilidade | Volume de dados local | DB-004, PERF-001, DEVOPS-004 | UI responsiva com histórico grande; instalação menor |
| 5 — Evolução funcional | Novas capacidades | Nenhuma registrada. Novas funcionalidades entram aqui somente após pedido do mantenedor | — |
| 6 — Maturidade / distribuição | Publicar a terceiros | DOC-001, DEVOPS-002, tags/releases e CHANGELOG (a registrar quando houver decisão de distribuir) | Pacote instalável, licenciado e versionado |

## 6. Dependências entre melhorias

```mermaid
flowchart LR
    DB001[DB-001 migração] --> DB002[DB-002 colunas]
    DB001 --> DB004[DB-004 retenção]
    DB004 --> PERF001[PERF-001 consultas fora da UI]
    ENG004[ENG-004 lint/tipos] -.opcional.-> DEVOPS001[DEVOPS-001 CI]
    DEVOPS001 -.opcional.-> TEST001[TEST-001 integração]
    ENG003[ENG-003 eventos fora do lock] -.facilita.-> ENG002[ENG-002 fachada]
    DOC001[DOC-001 licença] --> DIST((Distribuição))
    DEVOPS002[DEVOPS-002 deps] --> DIST
    DB001 --> DIST
```

- **Bloqueadoras:** DB-001 (para DB-002 opção "remover" e para mudanças não aditivas em DB-004); DOC-001 (para distribuição).
- **Independentes (podem ser feitas em qualquer ordem):** ENG-001, SEC-001, ENG-005, ENG-006, ENG-007, ENG-008, ENG-009, DB-003, DEVOPS-003, DEVOPS-004, DOC-002.
- **Dependências de infraestrutura:** DEVOPS-001 requer um provedor de CI (GitHub Actions é o natural, pois o remoto é GitHub) e permissão do mantenedor. Bloquear merge com CI vermelho exige proteção de branch: indisponível enquanto o repositório era privado (HTTP 403), disponível desde que ficou público (2026-12-19), ainda não configurada.
- **Ordem recomendada:** Fase 1 → ENG-003 → DB-001 → ENG-004 → DEVOPS-001 → demais P3.

## 7. Dívida técnica

| ID | Problema | Origem | Impacto | Risco de manutenção | Custo de adiar | Estratégia |
|---|---|---|---|---|---|---|
| TD-01 | Classificação de erros por regex sobre texto do yt-dlp (`core/errors.py::_PATTERNS`) | Necessidade (yt-dlp não expõe códigos estruturados) | Mensagens/repetições erradas quando o texto muda | Médio | Cresce a cada atualização do yt-dlp | Manter testes parametrizados; aproveitar exceções tipadas do yt-dlp quando existirem (como já é feito para HTTP 429); TEST-001 |
| TD-02 | Listagem do Instagram em endpoints web não documentados + `WEB_APP_ID` fixo | ADR-006 (extrator quebrado) | Listagem pode parar sem aviso | Alto | Baixo enquanto funciona; alto quando quebra | Isolada em `instagram.py` com testes de parsing; reavaliar quando o yt-dlp reativar `instagram:user` |
| TD-03 | Uso de internos do yt-dlp (`process_ie_result`, `DownloadCancelled` mascarado como `DownloadError`, `requested_downloads`) | Pausa/cancelamento/arquivos existentes | Atualização do yt-dlp pode quebrar pausa/cancelamento | Médio | Médio | `test_engine_offline.py` cobre; rodar a cada atualização |
| TD-04 | Tarefa serializada em JSON (`tasks.data`) | ADR-005 | Sem consultas por campo; dados inválidos descartados silenciosamente | Baixo | Baixo | Aceitável; registrar no log linhas descartadas ao carregar |
| TD-05 | Esquema sem migração; colunas mortas | Versão inicial | Ver DB-001/DB-002 | Médio | Cresce com cada mudança de dados | DB-001 |
| TD-06 | Ausência de lint/tipos/CI | Versão inicial | Regras dependem de revisão manual | Médio | Cresce com o código | ENG-004, DEVOPS-001 |
| TD-07 | Notificação de eventos sob lock da fila | Implementação de `_set_status` | Ver ENG-003 | Médio | Alto se surgir deadlock em produção | ENG-003 |

## 8. Melhorias concluídas

Nenhuma. Formato obrigatório ao concluir:

| ID | Data de conclusão | Commit(s) | Evidência de validação (comando + resultado) | Documentos atualizados |
|---|---|---|---|---|
| — | — | — | — | — |

Um item só entra aqui com evidência objetiva (ex.: `pytest: 172 passed`, teste novo citado, resultado
de `grep` de conformidade). Alteração de código sem validação não conclui o item.

## 9. Itens descartados

Nenhum até 2026-12-19. Formato: ID · motivo · alternativa adotada · impacto da decisão.

Fora de escopo por princípio (não serão registrados como melhorias): contornar login, CAPTCHA,
limites de requisição, bloqueio de IP ou privacidade de perfis; coletar senhas; telemetria sem
consentimento (ver ENGINEERING_STANDARDS §3.3 e §5).

## 10. Critérios de evolução

Indicadores medidos a partir do repositório, sem metas artificiais:

| Dimensão | Indicador | Linha de base (2026-12-19) | Como medir |
|---|---|---|---|
| Vulnerabilidades | Itens SEC abertos; ocorrências de `shell=True`/SQL não parametrizado | 1 SEC aberto; 0 / 0 | Roadmap; critérios C5/C6 de ENGINEERING_STANDARDS |
| Dívida técnica | Itens TD abertos e itens P2+ abertos | 7 TD; 7 itens P2 | Seções 3 e 7 |
| Qualidade dos testes | Testes offline aprovados, duração; bugs corrigidos com teste de regressão | 168 aprovados, ~11 s; — | `.venv/bin/pytest` |
| Confiabilidade | Resultado de `pytest -m integration` por versão do yt-dlp | yt-dlp 2026.8.19: 8 aprovados, 3 xfail | TEST-001 |
| Performance | Tempo de pesquisa no histórico com banco grande | Não medido | DB-004/PERF-001 |
| Manutenibilidade | Erros de lint/tipos | Sem ferramenta | ENG-004 |
| Arquitetura | Acessos da UI a `service.queue` | 7 | `grep -rn "service.queue" mediagrabber/ui \| wc -l` |
| Cobertura documental | Divergências conhecidas código × docs | 2 (licença DOC-001; regra de UI/ENG-002) | Revisão a cada mudança (ENGINEERING_STANDARDS §12) |
| Estabilidade operacional | CI verde em `master` | Sem CI | DEVOPS-001 |
