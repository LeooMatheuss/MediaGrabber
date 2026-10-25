# MediaGrabber

Aplicação desktop para Linux (Ubuntu) para download de vídeos do **Instagram** (prioridade), **YouTube**,
**TikTok** e **X (Twitter)**. Interface em PySide6, motor de download yt-dlp, FFmpeg para mídia e SQLite
para fila e histórico persistentes.

> A aplicação não contorna autenticação, CAPTCHA, limites de acesso ou restrições de privacidade.
> Baixe apenas conteúdo que você tem o direito de usar e respeite os termos de cada plataforma.

## Requisitos (Ubuntu 22.04+)

| Componente | Para quê | Instalação |
|---|---|---|
| Python 3.11+ e `venv` | executar a aplicação | `sudo apt install python3 python3-venv` |
| FFmpeg | mesclar vídeo+áudio em alta qualidade, extrair áudio, gravar metadados | `sudo apt install ffmpeg` |
| Node.js **ou** Deno | o YouTube exige um runtime JavaScript para resolver os formatos | `sudo apt install nodejs` |
| `xdg-utils` | botão "Abrir pasta" | normalmente já instalado |

Nenhum passo exige privilégios de administrador além do `apt` para esses pacotes do sistema.

## Instalação e execução

```bash
git clone <este repositório> MediaGrabber
cd MediaGrabber
./scripts/install.sh        # cria .venv e instala as dependências fixadas
./run.sh                    # inicia a interface
./run.sh --check            # só verifica FFmpeg, yt-dlp, runtime JS e caminhos
./scripts/install-desktop-entry.sh   # (opcional) atalho no menu de aplicativos
```

Manual, sem os scripts:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m mediagrabber
```

### Onde os dados ficam

Seguem a especificação XDG; nada é enviado a servidores externos.

| Dado | Caminho padrão | Permissão |
|---|---|---|
| Configurações | `~/.config/mediagrabber/settings.json` | 0600 |
| Fila + histórico (SQLite) | `~/.local/share/mediagrabber/mediagrabber.db` | 0600 |
| Logs (rotativos, com credenciais removidas) | `~/.local/state/mediagrabber/logs/mediagrabber.log` | 0600 |
| Downloads | `<pasta Downloads do sistema>/MediaGrabber/` | — |

A variável `MEDIAGRABBER_HOME=/caminho` coloca tudo dentro de uma única pasta (modo portátil/testes).

### Organização dos arquivos baixados

```
Downloads/MediaGrabber/
├── Instagram/<nome_do_perfil>/   (perfil obtido dos metadados ou do processamento de perfil)
├── YouTube/                       (playlists em YouTube/<título da playlist>/)
├── TikTok/
├── X/
└── Audio/                         (quando "Somente áudio" está marcado)
```

Nome dos arquivos: `Título [id].ext` com caracteres inválidos removidos. Arquivos existentes **não** são
sobrescritos (há uma opção explícita em Configurações, com confirmação). Metadados (título, autor, data)
são gravados no arquivo quando o FFmpeg está disponível.

## Uso

**Downloads** — cole a URL, opcionalmente clique em *Analisar* (mostra título, duração e as qualidades
realmente disponíveis), escolha qualidade/formato ou *Somente áudio* e clique em *Baixar vídeo* (inicia
já) ou *Adicionar à fila*. A área *Várias URLs* aceita uma URL por linha; playlists/canais do YouTube,
perfis do TikTok e perfis do Instagram são expandidos em vídeos individuais. A lista mostra status
(aguardando, analisando, baixando, processando, pausado, concluído, erro, cancelado), progresso,
velocidade, tamanho e mensagem; botões para cancelar, pausar/retomar (o download continua de onde parou),
repetir, remover, abrir pasta e pausar toda a fila.

**Instagram — perfis** — informe `https://www.instagram.com/<perfil>/`. A aplicação lista as publicações
acessíveis, envia os vídeos para a fila (salvos em `Instagram/<perfil>/`) e gera um relatório com:
publicações identificadas, vídeos encontrados, enviados para a fila, concluídos, pendentes, itens
ignorados (imagens, carrosséis sem vídeo, já baixados) e URLs que falharam com o motivo. Execuções
ficam salvas e podem ser **retomadas** (reenvia o que falhou e continua a listagem do ponto onde parou).

**Histórico** — pesquisável, com abrir pasta, copiar URL, baixar novamente e limpar. Persiste entre
reinícios. Links já baixados são detectados como duplicados (pode-se forçar).

**Configurações** — pasta de destino, downloads simultâneos (1–8), tentativas automáticas e intervalo,
opções padrão, metadados, sobrescrita, limites de listagem, sessão autorizada e diagnóstico
(versões, FFmpeg, runtime JS, pasta de logs).

### Sessão autorizada (cookies) — quando e como

Algumas coisas só existem para usuários conectados: listar perfis do Instagram (quase sempre), Reels
marcados como restritos, conteúdo com restrição de idade no YouTube, posts sensíveis no X. Nesses casos a
aplicação informa a limitação e você **pode** fornecer sua própria sessão, de forma segura:

1. No seu navegador, já conectado à plataforma, exporte os cookies com uma extensão como
   *Get cookies.txt LOCALLY* (formato Netscape) **ou** escolha em Configurações o navegador instalado
   para que o yt-dlp leia os cookies dele diretamente.
2. Em *Configurações → Sessão autorizada*, selecione o arquivo (ou o navegador) e salve.

A aplicação nunca pede sua senha, não copia o conteúdo dos cookies para seu banco/configurações, remove
cookies e tokens dos logs e restringe o arquivo de cookies para permissão 0600. Sessões expiram:
quando a plataforma recusar a sessão, a mensagem "sessão expirada" indica exportar novamente.

## Arquitetura

```
mediagrabber/
├── app/        config.py (caminhos XDG), logging_setup.py, main.py (ponto de entrada / --check)
├── ui/         main_window, downloads_tab, instagram_tab, history_tab, settings_tab,
│               models (tabelas Qt), widgets, bridge (threads → sinais Qt), styles
├── core/       models.py (Platform, TaskStatus, DownloadTask, ProfileReport…), errors.py
│               (hierarquia + tradução de erros do yt-dlp), service.py (fachada usada pela UI)
├── download/   engine.py (wrapper do yt-dlp: progresso, cancelamento, cookies, fetch_json),
│               queue.py (fila: concorrência, pausa, cancelamento, repetição, persistência)
├── platforms/  base.py (interface PlatformAdapter), instagram.py, youtube.py, tiktok.py,
│               twitter.py, registry.py
├── storage/    database.py (SQLite: tasks, history, profile_runs, profile_items), settings.py
└── utils/      urls.py, paths.py, ffmpeg.py, redact.py, fmt.py
tests/          unitários (sem rede) + integration/ (rede, marcados `integration`)
```

Fluxo: a UI chama apenas `MediaGrabberService`. Operações bloqueantes rodam em `QThreadPool`
(`ui/bridge.py`); downloads rodam em threads da `DownloadQueue`, que emite eventos convertidos em sinais
Qt. Cada `PlatformAdapter` valida/classifica URLs, define opções do yt-dlp, a pasta de saída e traduz
erros específicos; o `DownloadEngine` é uma interface — nos testes é substituído por um motor simulado.

## Testes

```bash
./scripts/install.sh --dev
.venv/bin/pytest                      # 168 testes, sem rede (~10 s)
.venv/bin/pytest -m integration       # testes com internet (conteúdo público/CC); ~1 min
MG_TEST_COOKIES=~/cookies.txt .venv/bin/pytest -m integration   # com sua sessão (opcional)
```

Cobertura dos testes unitários: validação/classificação de URLs e identificação de plataforma; formatos
e organização de arquivos (usando o `prepare_filename` real do yt-dlp); fila (limite de concorrência,
ordem sequencial, duplicatas, cancelamento de tarefa em espera e em execução, pausa/retomada, repetição
automática com limite e manual, recuperação após queda do processo, encerramento preservando tarefas);
persistência de histórico/configurações/relatórios de perfil; tratamento e tradução de erros; redação
de credenciais em logs; módulo Instagram (parsing, paginação, limite, parede de login, perfil privado,
404, 429, cancelamento, relatório, retomada); motor yt-dlp real contra servidor HTTP local (download,
progresso, cancelamento removendo `.part`, pausa mantendo `.part` e retomada via `Range`, extração de
áudio, arquivo já existente, cookies sem vazar para o log); interface (inicialização, eventos da fila
na tabela, erros na barra de status, lote, botões, confirmação ao fechar, histórico, configurações).

### Resultado da última execução (25/10/2026, Ubuntu, Python 3.14.4, yt-dlp 2026.08.19)

* Unitários: **168 passed** (10,6 s).
* Integração: **8 passed, 3 xfailed**:
  * YouTube — análise (título/duração/qualidades), download 144p MP4, extração de áudio m4a, vídeo
    indisponível com mensagem clara, listagem de playlist: **OK**.
  * Instagram — publicação pública do feed: **OK**; reel de teste: exigiu sessão autenticada
    (limitação registrada); listagem de perfil sem cookies: Instagram respondeu "aguarde alguns
    minutos / login" (HTTP 401) — limitação registrada.
  * TikTok — "Your IP address is blocked from accessing this post" para o IP deste ambiente
    (rede de data center) — limitação registrada; o adaptador traduz em mensagem clara.
  * X — download de publicação pública com vídeo: **OK**.

## Limitações conhecidas por plataforma

**Instagram**
* O extrator de perfis do yt-dlp (`instagram:user`) está marcado como quebrado; a listagem é feita pela
  aplicação com as mesmas requisições da página web. Sem sessão o Instagram costuma devolver apenas a
  primeira página (12 itens) ou exigir login; com cookies o limite é maior, mas o Instagram impõe
  limites de requisições (a aplicação pausa entre páginas e para ao receber 429/"aguarde").
* Stories e highlights exigem sessão. Links `/share/…` devem ser abertos no navegador para obter o link
  definitivo. Contas privadas só com sessão de um seguidor aprovado — nunca contornado.
* Carrosséis: todos os vídeos são baixados; imagens são ignoradas e contadas no relatório.
* Links copiados com `?igsh=…` são normalizados; Reel e `/p/` com o mesmo código são a mesma mídia.

**YouTube**
* Requer runtime JavaScript (Node/Deno). Vídeos com restrição de idade ou "confirme que não é um robô"
  exigem cookies. Acima de 1080p o YouTube não oferece H.264; em MP4 a aplicação usa VP9/AV1 nesses casos.
* Playlists/canais são limitados pela configuração (padrão 200 itens); vídeos privados/removidos na
  playlist são listados como ignorados.

**TikTok**
* Depende do extrator do yt-dlp; o TikTok bloqueia IPs de data center/VPN e muda a página com frequência.
  Fotos (carrossel de imagens) e transmissões ao vivo não são suportadas. Perfis são listados via yt-dlp
  quando disponível.

**X (Twitter)**
* Apenas publicações individuais; não há listagem de perfis no motor de extração. Conteúdo sensível e
  contas protegidas exigem sessão. Publicações antigas com "amplify cards" podem estar indisponíveis.

**Geral**
* Pausar interrompe a transferência e mantém o `.part`; a retomada depende do servidor aceitar `Range`
  (HTTP) — para HLS/DASH o yt-dlp retoma por fragmentos. Não é possível interromper a fase de análise no
  meio; o cancelamento é aplicado logo após.
* Sem FFmpeg: sem extração de áudio e sem mescla — só formatos já combinados (qualidade limitada).

## Atualizando dependências

As versões são fixadas em `requirements.txt` / `pyproject.toml`. Os extratores do yt-dlp quebram quando
as plataformas mudam; quando downloads começarem a falhar com "Não foi possível extrair…", atualize:

```bash
.venv/bin/pip index versions yt-dlp          # veja as versões disponíveis
# edite requirements.txt / pyproject.toml com a nova versão (prefira versões com alguns dias de uso)
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest && .venv/bin/pytest -m integration
```

Faça o mesmo para PySide6 (verifique a compatibilidade com a versão do Python; `<3.15` em 6.11,
`<3.16` em 6.12).

## Gerando um pacote distribuível

Opção A — pacote Python (wheel), instalável com `pipx`:

```bash
.venv/bin/pip install build && .venv/bin/python -m build
pipx install dist/mediagrabber-1.0.0-py3-none-any.whl   # cria o comando `mediagrabber`
```

Opção B — pasta autônoma com PyInstaller (não inclui FFmpeg nem Node, que continuam do sistema):

```bash
.venv/bin/pip install pyinstaller
.venv/bin/pyinstaller packaging/mediagrabber.spec
dist/MediaGrabber/MediaGrabber
```

Para um `.deb` simples, empacote `dist/MediaGrabber/` em `/opt/mediagrabber` com o `.desktop` de
`packaging/` (ajustando `Exec=`), usando `dpkg-deb` ou `fpm`.

## Solução de problemas

| Mensagem | O que fazer |
|---|---|
| FFmpeg não encontrado | `sudo apt install ffmpeg` |
| Runtime JS nenhum (YouTube falha) | `sudo apt install nodejs` |
| "Sessão autenticada" / "sessão expirada" | exporte cookies novamente (ver Sessão autorizada) |
| "limitou as requisições" | aguarde alguns minutos; reduza downloads simultâneos |
| "Não foi possível extrair…" | atualize o yt-dlp (seção acima) |
| Pasta sem permissão / sem espaço | escolha outra pasta em Configurações |

Detalhes técnicos de cada erro ficam no log (sem credenciais): *Configurações → Abrir pasta de logs*.
