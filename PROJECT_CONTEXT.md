# PROJECT_CONTEXT — MediaGrabber

> **Responde:** "O que estamos construindo e como funciona atualmente?"
> Referência descritiva. Padrões normativos estão em [ENGINEERING_STANDARDS.md](ENGINEERING_STANDARDS.md);
> problemas e evolução planejada estão em [TECHNICAL_ROADMAP.md](TECHNICAL_ROADMAP.md).
>
> Base desta versão: investigação do código em `develop` @ `6e8c4b1` (2026-12-19).
> Convenção: **[verificado]** = confirmado por leitura do código e/ou execução de testes;
> **[não verificado]** = afirmado em documentação ou inferido, sem confirmação;
> **[pendente]** = depende de validação por quem mantém o projeto.

---

## 1. Identificação do projeto

| Item | Valor |
|---|---|
| Nome | MediaGrabber (`APP_ID = mediagrabber`) |
| Versão | `1.0.0` (em `mediagrabber/__init__.py` e `pyproject.toml`) |
| Descrição | Aplicação desktop (Linux) para baixar vídeos de Instagram, YouTube, TikTok e X (Twitter) |
| Objetivo | Baixar, organizar e catalogar vídeos públicos (ou acessíveis à sessão do próprio usuário) com fila, retomada e relatórios |
| Problema resolvido | Download confiável e organizado de vídeos sem usar linha de comando, com tratamento de erros compreensível e processamento de perfis do Instagram |
| Público-alvo | O próprio autor. Repositório GitHub `LeooMatheuss/MediaGrabber` tornado **público** em 2026-12-19 [verificado via `gh`]. O README ainda declara "Projeto privado para uso pessoal" — divergência registrada em DOC-001 |
| Estágio | Versão 1.0.0 funcional; 5 commits; `master` = `develop` = `origin/*` em `6e8c4b1`; sem CI, PRs, releases ou tags [verificado via `gh`, 2026-12-19] |
| Escopo | Desktop local, um usuário, sem servidor, sem conta própria, sem telemetria |
| Plataforma-alvo | Linux (Ubuntu 22.04+ segundo o README); caminhos XDG, `xdg-open` |

Fora do escopo (por decisão explícita no código/README): contornar login, CAPTCHA, limites de
acesso, perfis privados ou bloqueios de IP; solicitar ou armazenar senhas.

## 2. Visão geral do produto

**O que é.** Uma interface PySide6 sobre o yt-dlp (usado como biblioteca), com fila concorrente
persistente em SQLite, organização automática de arquivos e um módulo próprio de listagem de perfis
do Instagram.

**Como funciona (resumo).**
1. O usuário cola uma URL (ou várias). A URL é normalizada, validada e classificada por um
   *adaptador de plataforma* (tipo de conteúdo, ID canônico, chave de deduplicação).
2. Coleções (playlist/canal do YouTube, perfil do TikTok, perfil do Instagram) são expandidas em
   itens individuais. Itens individuais viram `DownloadTask` na fila.
3. A fila executa até N downloads em paralelo (threads próprias), chamando o yt-dlp com opções
   geradas a partir das escolhas do usuário (qualidade, contêiner, somente áudio).
4. Progresso e mudanças de estado chegam à interface por sinais Qt. Estados terminais são gravados
   no histórico.

**Funcionalidades principais** — ver classificação na seção 3.

**Diferenciais observados no código.** Pausa/retomada real via arquivos `.part` + HTTP `Range`;
recuperação de tarefas após queda do processo; tradução de erros do yt-dlp em mensagens em
português com causa provável; relatório por perfil do Instagram com retomada de execução
interrompida; remoção de credenciais de logs.

**Limitações conhecidas** — ver seção 13.

## 3. Estado atual de desenvolvimento

Critério: "verificado" = existe no código **e** há teste offline que o exercita (suíte executada em
2026-12-19: `168 passed, 11 deselected`). "Não verificado" = existe no código, sem teste offline que
o cubra; ou depende de plataforma externa.

### 3.1 Implementadas e verificadas

| Funcionalidade | Onde | Teste |
|---|---|---|
| Normalização/validação de URL, remoção de parâmetros de rastreamento | `utils/urls.py` | `test_urls_platforms.py` |
| Classificação por plataforma (Instagram, YouTube, TikTok, X), rejeição de domínios parecidos | `platforms/*.py`, `registry.py` | `test_urls_platforms.py` |
| Fila: concorrência configurável, ordem FIFO, duplicatas, cancelar, pausar/retomar, repetição automática e manual | `download/queue.py` | `test_queue.py` |
| Persistência da fila e recuperação após queda | `queue.restore`, `storage/database.py` | `test_queue.py::test_persistence_and_recovery_after_crash` |
| Download real via yt-dlp, progresso, metadados, extração de áudio, mescla mkv | `download/engine.py` | `test_engine_offline.py` (servidor HTTP local; requer FFmpeg) |
| Cancelamento remove `.part`; pausa preserva `.part` e retoma via `Range` | `engine.py` | `test_engine_offline.py` |
| Arquivo existente não é sobrescrito por padrão | `engine.py` | `test_already_downloaded_is_not_overwritten` |
| Tradução de erros (≈20 padrões) e flags de repetição | `core/errors.py` | `test_errors.py` |
| Redação de cookies/tokens nos logs | `utils/redact.py` | `test_errors.py`, `test_fetch_json_uses_cookies_without_logging_them` |
| Organização por plataforma/perfil/playlist; nomes seguros; título malicioso não escapa da pasta | `platforms/base.py`, `utils/paths.py` | `test_storage_paths.py` |
| Configurações JSON com limites, permissão 0600, fallback se corrompido | `storage/settings.py` | `test_storage_paths.py` |
| Histórico persistente, pesquisa, detecção de "já baixado" | `storage/database.py`, `service.enqueue` | `test_storage_paths.py`, `test_service_instagram.py` |
| Listagem de perfil Instagram: paginação, limite, erros HTTP, perfil privado não contornado, cancelamento | `platforms/instagram.py` | `test_service_instagram.py` (respostas simuladas) |
| Relatório e retomada de execução de perfil | `service.process_instagram_profile`, `resume_profile` | `test_service_instagram.py` |
| Expansão de playlist do YouTube | `service.enqueue_collection` | `test_collection_expansion` |
| Interface: abas, eventos da fila na UI, botões de tarefa, confirmação ao fechar, histórico, salvar configurações | `ui/*.py` | `test_ui.py` (offscreen) |

**Verificadas contra as plataformas reais** (`pytest -m integration`, 2026-12-19, yt-dlp 2026.8.19,
sem cookies, rede doméstica: **8 aprovados, 3 xfail**, 35 s):

| Funcionalidade | Resultado |
|---|---|
| YouTube: análise (título, duração, qualidades), download 144p MP4, extração de áudio M4A, listagem de playlist, erro claro para vídeo indisponível | Aprovado |
| Instagram: download de publicação pública (`/p/…`) | Aprovado |
| X: download de publicação individual | Aprovado |
| Rejeição de plataforma não suportada | Aprovado |

### 3.2 Implementadas, mas não verificadas

| Funcionalidade | Motivo |
|---|---|
| Instagram: Reel `/reel/Cp-ARnd-V1t/` sem sessão | xfail em 2026-12-19: plataforma exigiu sessão autenticada (mensagem correta exibida) |
| Instagram: listagem de perfil sem sessão | xfail em 2026-12-19: plataforma limitou requisições ("aguarde alguns minutos") |
| TikTok: download de vídeo | xfail em 2026-12-19: TikTok bloqueou o IP para a publicação de teste |
| Cookies lidos diretamente do navegador (`cookies_browser`) | Sem teste; depende do navegador instalado |
| Expansão de perfil do TikTok e canal do YouTube | Mesmo caminho de código da playlist, sem teste específico |
| Stories do Instagram | Classificação testada; download depende do extrator do yt-dlp e de sessão |
| `--check` (diagnóstico de dependências) | Sem teste automatizado |
| Empacotamento PyInstaller (`packaging/mediagrabber.spec`) e wheel | Sem build registrado nem teste |
| Atalho de menu (`scripts/install-desktop-entry.sh`) | Sem teste |

### 3.3 Parcialmente implementadas

| Item | Situação |
|---|---|
| Carrosséis do Instagram | Vídeos baixados; imagens ignoradas e relatadas (por design) |
| Perfis do X | Rejeitados com mensagem; só publicações individuais |
| Links `/share/…` do Instagram | Rejeitados com orientação ao usuário |
| Estado `pending` de itens de perfil | Lido em `resume_profile`, mas nunca gravado (ver roadmap DB-003) |

### 3.4 Planejadas

Nenhuma funcionalidade planejada está registrada no repositório. Propostas estão no
TECHNICAL_ROADMAP.md com status "Recomendada" (não aprovadas).

### 3.5 Descontinuadas

Nenhuma.

## 4. Stack tecnológica

Versões conforme arquivos fixados e conforme instaladas no `.venv` local (idênticas em 2026-12-19).

| Camada | Tecnologia | Versão | Fonte |
|---|---|---|---|
| Linguagem | Python | `>=3.11` (declarado); `.venv` local usa 3.14.4; comentário em `requirements.txt` diz "testadas com 3.12–3.14" | `pyproject.toml` |
| GUI | PySide6 (Qt 6) | 6.12.0 | `requirements.txt`, `pyproject.toml` |
| Motor de download | yt-dlp `[default]` | 2026.8.19 | idem |
| Desafios JS do YouTube | yt-dlp-ejs | 0.8.0 | Fixado em `requirements.txt`; no `pyproject.toml` chega transitivamente por `yt-dlp[default]` (que exige `yt-dlp-ejs==0.8.0`) |
| HTTP com impersonação de navegador | curl-cffi | 0.16.3 | `requirements.txt`, `pyproject.toml` |
| Certificados | certifi | 2026.7.22 | Fixado em `requirements.txt`; transitivo e **sem versão fixa** via `yt-dlp[default]` no `pyproject.toml` |
| Banco de dados | SQLite (stdlib `sqlite3`) | lib 3.46.1 no ambiente local | — |
| Testes | pytest / pytest-qt | 9.1.1 / 4.5.0 | `requirements-dev.txt` |
| Build | setuptools (`>=68`), PyInstaller (opcional, não fixado) | — | `pyproject.toml`, `packaging/` |
| Dependências de sistema | FFmpeg (mescla, áudio, metadados); Node.js, Deno ou Bun (runtime JS do YouTube); `xdg-utils` | não fixadas | README, `engine.detect_js_runtimes` |

Não existem: servidor web, API própria, ORM, Docker, CI, linter/formatter/type checker configurados,
serviço de nuvem, telemetria.

Serviços externos acessados em tempo de execução: os sites das plataformas (via yt-dlp) e, para
perfis do Instagram, os endpoints web `api/v1/users/web_profile_info` e `api/v1/feed/user/{id}`.

## 5. Arquitetura do sistema

### 5.1 Modelo

Monólito desktop em camadas, com fachada única (`MediaGrabberService`) entre UI e núcleo, e
adaptadores por plataforma (padrão *Strategy* + *Registry*). Concorrência por threads; comunicação
assíncrona com a UI por sinais Qt.

```mermaid
flowchart TB
    subgraph UI["ui/ (thread da interface)"]
        MW[MainWindow] --> DT[DownloadsTab]
        MW --> IT[InstagramTab]
        MW --> HT[HistoryTab]
        MW --> ST[SettingsTab]
        AR[AsyncRunner<br/>QThreadPool, 4 threads]
        TE[TaskEvents<br/>QObject → Signal]
    end
    subgraph CORE["core/"]
        SVC[MediaGrabberService<br/>fachada]
        ERR[errors.py<br/>ErrorCode + classify_exception]
        MOD[models.py]
    end
    subgraph DL["download/"]
        Q[DownloadQueue<br/>dispatcher + 1 thread por download]
        ENG[YtDlpEngine<br/>Protocol DownloadEngine]
    end
    subgraph PL["platforms/"]
        REG[PlatformRegistry] --> IG[InstagramAdapter]
        REG --> YT[YouTubeAdapter]
        REG --> TT[TikTokAdapter]
        REG --> TW[TwitterAdapter]
    end
    subgraph ST2["storage/"]
        DB[(SQLite<br/>mediagrabber.db)]
        SET[(settings.json)]
    end
    DT & IT & HT -->|via AsyncRunner| SVC
    ST --> SVC
    SVC --> REG
    SVC --> Q
    SVC --> ENG
    Q -->|worker = service._work| SVC
    Q --> DB
    SVC --> DB
    SVC --> SET
    ENG -->|yt-dlp como biblioteca| NET((Plataformas))
    IG -->|fetch_json via engine| NET
    Q -->|eventos added/updated/removed| TE
    TE -->|sinal enfileirado| MW
```

### 5.2 Módulos e responsabilidades

| Pacote | Responsabilidade | Depende de |
|---|---|---|
| `app/` | Entrada (`main`), CLI (`--version`, `--debug`, `--check`), caminhos XDG (`AppPaths`), logging com rotação e redação | `core`, `storage`, `ui` (import tardio) |
| `ui/` | Janela, abas, modelos de tabela Qt, `AsyncRunner` (trabalho bloqueante fora da UI), `TaskEvents` (ponte thread→sinal), estilos | `core.service`, `core.models`, `core.errors`, `utils` (formatação, caminhos); acessa `service.queue` diretamente em alguns pontos (ver 5.5) |
| `core/` | Modelos de domínio (dataclasses/enums), hierarquia de erros e tradução, fachada de casos de uso | `download`, `platforms`, `storage`, `utils` |
| `download/` | `YtDlpEngine` (único ponto que importa `yt_dlp`), `DownloadQueue` (não conhece yt-dlp nem plataformas) | `core.errors`, `core.models`, `utils.redact` |
| `platforms/` | Classificação de URL, opções do yt-dlp por plataforma, tradução de erro específica, listagem de perfil do Instagram | `core`, `utils` |
| `storage/` | `Database` (SQLite, conexão única + `RLock`), `SettingsStore` (JSON atômico) | `core.models`, `utils.paths` |
| `utils/` | URLs, caminhos seguros, espaço em disco, FFmpeg, redação, formatação | `core.errors` |

### 5.3 Pontos de entrada

- `python -m mediagrabber` → `mediagrabber/__main__.py` → `app.main.main()`.
- `./run.sh` (define `QT_LOGGING_RULES` e executa o módulo no `.venv`).
- Script de console `mediagrabber` (`[project.gui-scripts]`) quando instalado como pacote.
- PyInstaller: `packaging/mediagrabber.spec` → `dist/MediaGrabber/MediaGrabber`.

### 5.4 Modelo de threads

| Thread | Quem cria | Faz |
|---|---|---|
| Interface (principal) | Qt | Widgets, modelos, leitura de histórico/relatórios (consultas SQLite síncronas) |
| `AsyncRunner` (até 4) | `QThreadPool` | `analyze`, `enqueue`, `enqueue_many`, `process_instagram_profile`, `resume_profile` |
| `queue-dispatcher` (daemon) | `DownloadQueue.start` | Escolhe próximas tarefas (`WAITING`, `not_before <= agora`, FIFO por `created_at`) |
| `download-<id>` (daemon, até `max_concurrent`) | `DownloadQueue._launch` | Executa `service._work` → `engine.download` |

Eventos da fila são emitidos na thread de origem; `TaskEvents` reemite como `Signal`, que o Qt entrega
na thread da interface (conexão enfileirada automática). Atualizações de progresso são limitadas a
~5/s por tarefa (`notify` em `queue._run`).

### 5.5 Desvios entre regra documentada e implementação

- `AGENTS.md` diz "A UI só fala com `mediagrabber/core/service.py`". A UI também acessa
  `service.queue` diretamente (`downloads_tab.py:32,307,312,316`; `main_window.py:51,66,84`) para
  listar tarefas, limpar finalizados, pausar/retomar a fila inteira e assinar eventos. Não viola a
  regra mais importante (nenhum `yt_dlp` em `ui/`, confirmado por busca), mas é acoplamento a um
  detalhe interno. Registrado como ENG-002 no roadmap.

## 6. Estrutura do repositório

```
.
├── mediagrabber/            pacote da aplicação (ver 5.2)
│   └── assets/              logo.svg e ícones PNG (logo "provisória", segundo o commit e487dbe)
├── tests/                   suíte offline (padrão) + tests/integration/ (rede, opt-in)
├── packaging/               .desktop (template com @PROJECT_DIR@) e receita PyInstaller
├── scripts/install.sh       cria .venv, instala dependências fixadas (--dev para testes), roda --check
├── scripts/install-desktop-entry.sh   instala atalho no menu do usuário
├── run.sh                   inicializador
├── pyproject.toml           metadados, dependências, configuração do pytest
├── requirements.txt / requirements-dev.txt   versões fixadas
├── README.md                guia do usuário
├── AGENTS.md                notas rápidas para desenvolvedores/agentes (branches, comandos, regras)
├── PROJECT_CONTEXT.md / ENGINEERING_STANDARDS.md / TECHNICAL_ROADMAP.md   governança técnica
└── .gitignore               .venv, caches, build/dist, *.egg-info, cookies*.txt
```

## 7. Fluxos funcionais

### 7.1 Analisar URL
- **Ator:** usuário (aba Downloads → *Analisar*).
- **Entrada:** URL.
- **Processamento:** `service.analyze` → `registry.classify` → para perfil do Instagram retorna
  `MediaInfo` sem rede; para coleções, `engine.extract_info(flat=True, playlistend=limite)`; para
  itens, `extract_info(noplaylist=True)` → `adapter.media_info`.
- **Saída:** título, autor, duração, alturas disponíveis (limitam o combo de qualidade), tamanho
  aproximado, presença de áudio.
- **Persistência:** nenhuma.
- **Erros:** `MediaGrabberError` traduzido, exibido em vermelho no rótulo.

### 7.2 Baixar / enfileirar um item
- **Ator:** usuário (*Baixar vídeo* ou *Adicionar à fila*; Enter no campo).
- **Entrada:** URL + `DownloadOptions` (qualidade, contêiner, somente áudio, formato de áudio).
- **Regras de negócio:**
  - Coleções não podem ser enfileiradas diretamente (`UnsupportedContentError`); a UI redireciona para `enqueue_many`.
  - Duplicata = mesma `queue_key` (`plataforma:media|coleção:id` + `|video` ou `|audio`).
    Bloqueia se houver tarefa ativa/aguardando/concluída-com-arquivo na fila, ou (com
    `skip_already_downloaded`) se o histórico tiver conclusão cujo arquivo ainda existe.
    O usuário pode forçar (`force=True`).
  - "Baixar vídeo" desmarca "Pausar fila" se estiver ativo; não há prioridade sobre a fila.
- **Processamento (worker):** verifica pasta gravável e ≥50 MB livres → `adapter.ydl_options` →
  `engine.download` (checa espaço de novo com o tamanho informado) → valida que há arquivo gerado.
- **Saída:** arquivo em `<destino>/<Plataforma|Audio>/[subpasta]/Título [id].ext`.
- **Persistência:** `tasks` (a cada mudança de status); `history` (ao chegar em estado terminal).
- **Erros:** repetição automática para erros `retryable` (rede, limite de requisições, interrupção)
  com atraso `retry_delay × tentativa` (×6 para limite de requisições), até `max_attempts`.

Máquina de estados da tarefa (de `download/queue.py`):

```mermaid
stateDiagram-v2
    [*] --> WAITING : add
    WAITING --> ANALYZING : dispatcher (_launch)
    ANALYZING --> DOWNLOADING : on_info / progresso
    DOWNLOADING --> PROCESSING : pós-processador iniciado
    ANALYZING --> COMPLETED
    DOWNLOADING --> COMPLETED
    PROCESSING --> COMPLETED
    ANALYZING --> WAITING : erro retryable (not_before) / fechamento do app
    DOWNLOADING --> WAITING : erro retryable / fechamento do app
    ANALYZING --> ERROR : erro não retryable ou tentativas esgotadas
    DOWNLOADING --> ERROR
    PROCESSING --> ERROR
    WAITING --> PAUSED : pause
    DOWNLOADING --> PAUSED : pause (mantém .part)
    PAUSED --> WAITING : resume
    WAITING --> CANCELLED : cancel
    DOWNLOADING --> CANCELLED : cancel (remove .part)
    PAUSED --> CANCELLED : cancel
    ERROR --> WAITING : retry (zera tentativas)
    CANCELLED --> WAITING : retry
    COMPLETED --> [*]
```

Ao iniciar, `queue.restore()` converte tarefas em `ANALYZING/DOWNLOADING/PROCESSING` para `WAITING`.

### 7.3 Várias URLs
- **Entrada:** texto livre; separadores: quebra de linha, espaço, vírgula, ponto e vírgula; linhas
  iniciadas por `#` ignoradas; duplicatas exatas removidas.
- **Processamento:** para cada token: perfil do Instagram → fluxo 7.4; outra coleção →
  `enqueue_collection` (limite `youtube_playlist_limit`, subpasta = título da coleção);
  item → `enqueue`.
- **Saída:** `BatchResult` (adicionadas, coleções expandidas, erros por URL). A caixa de texto
  passa a conter só as URLs que falharam.

### 7.4 Processar perfil do Instagram
- **Ator:** usuário (aba "Instagram — perfis", ou URL de perfil na área de várias URLs).
- **Processamento:**
  1. Cria `profile_runs` (status `running`).
  2. `InstagramAdapter.list_profile`: `web_profile_info` (primeira página) e depois `feed/user`
     com pausa `instagram_request_delay` entre páginas, até `instagram_profile_limit`.
     Cabeçalhos incluem o `X-IG-App-ID` público da aplicação web. Cookies, se configurados, vêm do
     yt-dlp (`engine.fetch_json`).
  3. Perfil privado sem itens visíveis → `AccessRestrictedError` (sem tentativa de contorno).
  4. Cada publicação vira `profile_items` (`skipped` se só imagem; vídeos são enfileirados com
     `subdir=<usuário>`, `group=@<usuário>`, estado `queued`, ou `skipped`/`failed` se a fila recusar).
  5. Status final da execução: `listed` (listagem completa) ou `partial` (cursor salvo em JSON
     para retomada). Falha total → `failed`.
  6. Conforme downloads terminam, `service._on_queue_event` atualiza o item (`completed`, `failed`,
     `skipped` para "sem vídeo").
- **Retomada (`resume_profile`):** reenvia itens `failed`/interrompidos e continua do cursor salvo.
- **Saída:** `ProfileReport` (texto) com identificadas, com vídeo, enfileiradas, concluídas,
  pendentes, ignoradas e falhas com motivo.
- **Concorrência:** `_profile_lock` serializa listagens (uma por vez).

### 7.5 Configurações
- Salvas atomicamente (arquivo temporário + `os.replace`, 0600). Valores são limitados em
  `Settings.validate` (ex.: concorrência 1–8, tentativas 1–10, atraso 1–600 s, limite Instagram
  1–1000, pausa 0,5–30 s, limite de playlist 1–5000; navegador fora da lista → `None`).
- Mudanças de concorrência/tentativas/atraso são aplicadas à fila em execução.
- Arquivo de cookies: verificado e, se for do próprio usuário e legível por outros, `chmod 0600`.
- "Sobrescrever arquivos existentes" exige confirmação.

### 7.6 Histórico
- Lista até 1000 entradas mais recentes, pesquisa `LIKE` em título/URL/grupo, "Abrir pasta",
  "Copiar URL", "Baixar novamente" (força, com as opções originais) e "Limpar histórico"
  (com confirmação; não apaga arquivos).

### 7.7 Encerramento
- Com downloads ativos, pede confirmação. `service.shutdown()` sinaliza tokens com
  `keep_partial=True`; tarefas voltam a `WAITING` com a tentativa devolvida, e retomam na próxima
  abertura. Espera até 5 s pelas threads.

## 8. Modelo de dados

### 8.1 SQLite — `mediagrabber.db`

Conexão única (`check_same_thread=False`, autocommit), protegida por `threading.RLock`;
`PRAGMA foreign_keys = ON`; `journal_mode = WAL` para arquivo em disco; `user_version = 1` gravado
a cada abertura (não lido). Esquema criado com `CREATE TABLE IF NOT EXISTS`; **não há mecanismo de
migração** (ver DB-001).

```mermaid
erDiagram
    tasks {
        TEXT id PK "uuid4 hex"
        TEXT queue_key "índice"
        TEXT status
        INTEGER position "ordem de inserção"
        TEXT data "DownloadTask serializado em JSON"
        REAL updated_at
    }
    history {
        INTEGER id PK
        TEXT task_id "sem FK"
        TEXT url
        TEXT canonical_url
        TEXT queue_key "índice"
        TEXT platform
        TEXT kind
        TEXT title
        TEXT group_name
        TEXT status "completed | error | cancelled"
        TEXT file_paths "JSON"
        TEXT error_code
        TEXT error_message
        TEXT options "JSON"
        REAL finished_at "índice"
    }
    profile_runs {
        INTEGER id PK
        TEXT platform
        TEXT username
        TEXT profile_url
        TEXT status "running | listed | partial | failed"
        TEXT message
        INTEGER posts_identified "nunca atualizado"
        INTEGER videos_found "nunca atualizado"
        TEXT cursor "JSON {cursor,user_id}"
        REAL created_at
        REAL updated_at
    }
    profile_items {
        INTEGER run_id PK,FK
        TEXT media_id PK
        TEXT url
        INTEGER is_video
        TEXT state "queued | completed | failed | skipped"
        TEXT reason
        TEXT task_id "referência lógica a tasks.id"
    }
    profile_runs ||--o{ profile_items : "ON DELETE CASCADE"
    tasks ||..o{ history : "task_id (lógica)"
    tasks ||..o| profile_items : "task_id (lógica)"
```

Regras de integridade efetivas:
- `tasks.data` é a fonte de verdade da tarefa; as colunas `queue_key`/`status` são cópias para
  consulta. Linhas com JSON inválido são ignoradas silenciosamente em `load_tasks`.
- Uma tarefa pode gerar **várias** linhas de histórico (cada vez que atinge estado terminal, ex.:
  erro → repetir → concluído).
- `history` não é apagado ao remover tarefas da fila ("Limpar finalizados" mantém histórico).
- Não há política de retenção; o crescimento de `history` e `profile_runs` é ilimitado.
- Arquivo com permissão 0600; diretório de dados 0700.

### 8.2 Configurações — `settings.json`

Campos de `storage/settings.py::Settings`: `download_dir`, `max_concurrent`, `max_attempts`,
`retry_delay_seconds`, `default_options{quality,container,audio_only,audio_format}`,
`embed_metadata`, `overwrite_existing`, `skip_already_downloaded`, `cookies_file` (só o caminho),
`cookies_browser`, `instagram_profile_limit`, `instagram_request_delay`, `youtube_playlist_limit`.
Campos desconhecidos são descartados; JSON inválido → padrões + aviso no log.

### 8.3 Localização dos dados

| Dado | Caminho padrão | `MEDIAGRABBER_HOME=<dir>` |
|---|---|---|
| Configurações | `$XDG_CONFIG_HOME/mediagrabber/settings.json` | `<dir>/config/` |
| Banco | `$XDG_DATA_HOME/mediagrabber/mediagrabber.db` | `<dir>/data/` |
| Logs | `$XDG_STATE_HOME/mediagrabber/logs/mediagrabber.log` (2 MB × 4) | `<dir>/logs/` |
| Downloads | `<XDG_DOWNLOAD_DIR>/MediaGrabber` (lê `user-dirs.dirs`) | `<dir>/downloads/` |

## 9. APIs e integrações

Não há API própria (nem HTTP, nem IPC, nem plugin). As interfaces internas relevantes são:

| Interface | Contrato |
|---|---|
| `MediaGrabberService` | Fachada usada pela UI. Métodos de rede são **síncronos** e devem rodar fora da thread da UI |
| `DownloadEngine` (`Protocol`) | `extract_info`, `download(progress, cancel, on_info) → DownloadResult`, `fetch_json`. Implementações: `YtDlpEngine`, `tests/conftest.py::FakeEngine` |
| `PlatformAdapter` (ABC) | `classify` (obrigatório), `ydl_options`, `output_dir_template`, `translate_error`, `media_info`, `collection_entry`; atributos `platform`, `hosts`, `collection_kinds` |
| `DownloadQueue` | Recebe `TaskStore` (Protocol) e `Worker = (task, CancelToken, notify)`; eventos `added`/`updated`/`removed` para listeners |
| `MediaGrabberError` | `code: ErrorCode`, `user_message` (pt-BR, para a UI), `detail` (técnico, para log), `retryable` |

Integrações externas:

| Integração | Como | Autenticação | Limitações conhecidas |
|---|---|---|---|
| Plataformas (download/metadados) | yt-dlp como biblioteca, sem shell | Opcional: `cookiefile` ou `cookiesfrombrowser` | Mudanças nas plataformas quebram extratores; exige atualizar yt-dlp |
| Instagram (listagem de perfil) | `fetch_json` (rede/cookies do yt-dlp) em endpoints web não documentados | Opcional: cookies | Sem sessão costuma liberar pouco ou exigir login; endpoints podem mudar sem aviso |
| FFmpeg | Via yt-dlp (`ffmpeg_location`); detecção com `subprocess.run([...])` sem shell | — | Sem FFmpeg: sem mescla de alta qualidade, sem áudio, sem metadados |
| Runtime JS (deno/node/bun) | `js_runtimes` passado ao yt-dlp | — | Necessário para YouTube |
| Gerenciador de arquivos | `xdg-open` via `Popen` sem shell | — | Linux |

## 10. Configuração e execução

```bash
sudo apt install python3 python3-venv ffmpeg nodejs   # pré-requisitos de sistema
./scripts/install.sh            # .venv + requirements.txt   (--dev para requirements-dev.txt)
./run.sh                        # interface
./run.sh --check                # diagnóstico (FFmpeg, yt-dlp, PySide6, runtime JS, caminhos)
./run.sh --debug                # log em nível DEBUG
.venv/bin/pytest                # suíte offline (exclui -m integration)
.venv/bin/pytest -m integration # rede; MG_TEST_COOKIES e MG_TEST_IG_PROFILE opcionais
```

Variáveis de ambiente lidas pela aplicação:

| Variável | Efeito |
|---|---|
| `MEDIAGRABBER_HOME` | Modo portátil: todos os dados sob um diretório |
| `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`, `XDG_DOWNLOAD_DIR` | Caminhos (apenas valores absolutos são aceitos, exceto `XDG_DOWNLOAD_DIR`) |
| `QT_LOGGING_RULES` | Definida por `run.sh` para silenciar avisos do Qt no Wayland |
| `QT_QPA_PLATFORM` | `offscreen` nos testes (`tests/conftest.py`) |
| `MG_TEST_COOKIES`, `MG_TEST_IG_PROFILE` | Somente testes de integração |

Não há `.env`, Docker, banco externo, nem segredos de aplicação. Build: ver README (wheel com
`python -m build`; pasta autônoma com PyInstaller — FFmpeg/Node continuam do sistema).

## 11. Ambientes

| Ambiente | Existe? | Observação |
|---|---|---|
| Desenvolvimento | Sim | Máquina local, `.venv`, branch `develop` |
| Testes | Sim, local | pytest offline com `QT_QPA_PLATFORM=offscreen`, `tmp_path`, `FakeEngine`, servidor HTTP local; integração opcional com internet |
| Homologação | Não | — |
| Produção | Não há servidor. O "ambiente de uso" é a instalação local do usuário (branch `master`, segundo `AGENTS.md`) | Sem releases/tags; distribuição por clone + `install.sh` |
| CI | Não | Não existe `.github/`; GitHub reporta 0 workflows [verificado, 2026-12-19] |
| Proteção de branch | Não configurada | `master` e `develop` sem proteção e 0 rulesets (HTTP 404 "Branch not protected"). Enquanto o repositório era privado o GitHub recusava o recurso no plano atual (HTTP 403); desde que ficou público (2026-12-19) ele está disponível [verificado] |

## 12. Decisões arquiteturais

Decisões **identificadas no código** (retroativas). Onde as alternativas não foram documentadas
pelo autor, isso é dito explicitamente.

| ID | Decisão | Contexto / problema | Justificativa (observada) | Consequências | Alternativas | Situação |
|---|---|---|---|---|---|---|
| ADR-001 | yt-dlp usado como **biblioteca**, nunca via shell; único import em `download/engine.py` | Suportar várias plataformas sem manter extratores | Evita injeção de comandos; permite hooks de progresso/cancelamento | Acoplamento à API interna do yt-dlp (`process_ie_result`, hooks, mensagens de erro) | Não registradas | Vigente |
| ADR-002 | Fachada única `MediaGrabberService` entre UI e núcleo | Manter UI sem lógica de download | Testabilidade (testes de serviço sem Qt) | UI ainda toca `service.queue` (ver 5.5) | Não registradas | Vigente |
| ADR-003 | Adaptador por plataforma + registro | Regras de URL/formatos/erros diferem por plataforma | Extensível: nova plataforma = nova subclasse | Ordem do registro importa em `identify` | Não registradas | Vigente |
| ADR-004 | Fila independente do yt-dlp (worker injetado) e motor como `Protocol` | Testar concorrência/pausa sem rede | `FakeEngine` e `Worker` de teste | — | Não registradas | Vigente |
| ADR-005 | SQLite local, conexão única + `RLock`, WAL, tarefa serializada como JSON em `tasks.data` | Persistir fila/histórico sem servidor | Simplicidade; uso monousuário | Todas as escritas serializadas; esquema da tarefa evolui sem migração, mas sem consultas por campo | Não registradas | Vigente |
| ADR-006 | Listagem de perfis do Instagram implementada no projeto | Extrator `instagram:user` do yt-dlp marcado como quebrado (`_WORKING = False`, docstring de `instagram.py`) | Única forma de listar perfis | Dependência de endpoints web não documentados | yt-dlp (descartado por estar quebrado) | Vigente |
| ADR-007 | Sessão apenas por cookies do próprio usuário; nunca senha; nenhuma tentativa de contornar privacidade/CAPTCHA/limites | Conteúdo restrito exige login | Segurança e conformidade com termos | Funcionalidades limitadas sem sessão | — | Vigente |
| ADR-008 | Erros traduzidos por expressões regulares para `ErrorCode` com `user_message`/`detail`/`retryable` | yt-dlp expõe erros como texto | Mensagens úteis e política de repetição única | Frágil a mudanças de texto do yt-dlp (mitigado por testes) | Não registradas | Vigente |
| ADR-009 | Pausa = cancelamento mantendo `.part`; retomada via `continuedl`/HTTP `Range` | yt-dlp não tem pausa nativa | Reaproveita mecanismo existente | Retomada depende do servidor aceitar `Range` | Não registradas | Vigente |
| ADR-010 | Caminhos XDG + modo portátil `MEDIAGRABBER_HOME`; dados 0600/0700 | Linux desktop; testes isolados | Padrão da plataforma; privacidade local | — | — | Vigente |
| ADR-011 | Dependências fixadas; atualizar preferindo versões publicadas há mais de 7 dias | Plataformas mudam; risco de cadeia de suprimentos | `AGENTS.md`, README | Atualização manual do yt-dlp quando extração quebra | — | Vigente |
| ADR-012 | Fluxo `develop` (trabalho) → `master` (estável) por merge | — | `AGENTS.md` | Sem PRs/CI registrados | — | Vigente |
| ADR-013 | Duplicidade por mídia **e** modo (vídeo/áudio) | Mesmo vídeo pode ser desejado como áudio | `DownloadTask.queue_key` | Reel e post com mesmo código são a mesma mídia | — | Vigente |

Decisões pendentes: nenhuma registrada. Propostas que alterariam estas decisões estão no roadmap.

## 13. Restrições e limitações

**Dependências externas e operacionais**
- Comportamento das plataformas muda sem aviso; extração quebrada exige atualizar o yt-dlp (README).
- Instagram: listagem de perfis sem sessão é muito limitada; perfis privados só com sessão de
  seguidor; stories/highlights/`/share/` com suporte parcial ou nenhum; imagens ignoradas.
- YouTube: exige runtime JS; restrição de idade e verificação anti-robô exigem cookies; acima de
  1080p não há H.264 (MP4 pode conter VP9/AV1).
- TikTok: bloqueios por IP (data center/VPN); fotos/carrosséis não suportados.
- X: apenas publicações individuais; conteúdo sensível exige sessão.
- Retomada de pausa depende de suporte a `Range`.

**Técnicas**
- Somente Linux (XDG, `xdg-open`, `os.getuid`, `.desktop`). Outros sistemas: não suportados/não testados.
- Uma instância por vez não é garantida **[verificado, 2026-12-19]**: dois processos reais abrem
  simultaneamente sobre o mesmo `MEDIAGRABBER_HOME` sem aviso; em simulação com dois serviços sobre o
  mesmo banco, as 3 tarefas `WAITING` foram baixadas **duas vezes cada** (6 downloads, 6 linhas de
  histórico). Ver ENG-008.
- Sem migração de esquema do banco.
- Leitura de histórico e relatórios ocorre na thread da UI (consultas SQLite síncronas).

**Pontos frágeis** (detalhes e tratamento no roadmap)
- Classificação de erros por texto do yt-dlp.
- Endpoints web do Instagram.
- Listeners da fila executados com o lock da fila adquirido em alguns caminhos.

## 14. Glossário

| Termo | Significado |
|---|---|
| Adaptador (`PlatformAdapter`) | Classe que conhece URLs, opções e erros de uma plataforma |
| URL canônica | Forma normalizada usada para baixar (ex.: `youtu.be/X` → `youtube.com/watch?v=X`) |
| `media_id` | Identificador da mídia na plataforma (shortcode, ID numérico, etc.) |
| `dedupe_key` | `plataforma:media:<id>` (ou `:<tipo_de_coleção>:<id>` para coleções) |
| `queue_key` | `dedupe_key` + `|video` ou `|audio`; chave de duplicidade na fila e no histórico |
| Coleção | Perfil, playlist ou canal; expandido em itens antes de enfileirar |
| Execução de perfil (`profile_run`) | Uma tentativa de listar/enfileirar um perfil do Instagram, retomável |
| Sessão autorizada | Cookies do próprio usuário (arquivo Netscape ou navegador local) |
| `.part` / `.ytdl` | Arquivos temporários do yt-dlp usados para retomada |
| `retryable` | Erro elegível a repetição automática |
| `CancelToken.keep_partial` | `True` = pausa/encerramento (mantém `.part`); `False` = cancelamento |
| Pós-processador | Etapa FFmpeg do yt-dlp (mescla, extração de áudio, metadados, remux) |

## 15. Referências

- Código: `mediagrabber/` (este repositório); `README.md`; `AGENTS.md`.
- yt-dlp — https://github.com/yt-dlp/yt-dlp (opções de `YoutubeDL`, `extract_flat`, hooks, `cookiefile`, `cookiesfrombrowser`, `js_runtimes`).
- yt-dlp-ejs — https://github.com/yt-dlp/ejs
- PySide6 / Qt for Python — https://doc.qt.io/qtforpython-6/
- pytest-qt — https://pytest-qt.readthedocs.io/
- SQLite (WAL, `user_version`) — https://www.sqlite.org/wal.html , https://www.sqlite.org/pragma.html#pragma_user_version
- XDG Base Directory — https://specifications.freedesktop.org/basedir-spec/latest/
- Desktop Entry — https://specifications.freedesktop.org/desktop-entry-spec/latest/
- PyInstaller — https://pyinstaller.org/
