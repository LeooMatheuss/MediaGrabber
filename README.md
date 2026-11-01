# MediaGrabber

<p align="center"><img src="mediagrabber/assets/icon-256.png" alt="MediaGrabber" width="128"></p>

Aplicativo desktop para Linux (Ubuntu) para download de vídeos de plataformas online.
Prioridade para **Instagram** (Reels, vídeos do feed e perfis públicos), com suporte também a
**YouTube**, **TikTok** e **X (Twitter)**.

Interface gráfica em PySide6, motor de download yt-dlp, processamento de mídia com FFmpeg e
persistência em SQLite. Projeto privado para uso pessoal.

> **Uso responsável:** a aplicação não contorna autenticação, CAPTCHA, limites de acesso nem
> restrições de privacidade. Baixe apenas conteúdo que você tem o direito de usar e respeite os
> termos de serviço de cada plataforma.

## Funcionalidades

- Campo de URL com análise prévia (título, duração e qualidades disponíveis)
- Download imediato ou enfileiramento; área para múltiplas URLs (uma por linha)
- Expansão de playlists/canais do YouTube, perfis do TikTok e perfis do Instagram em vídeos individuais
- Seleção de qualidade (144p até 4K, quando disponível), formato (mp4/mkv/webm) e extração de áudio (mp3/m4a/opus)
- Fila persistente com limite de downloads simultâneos, pausa/retomada (arquivos `.part` preservados),
  cancelamento e repetição automática de falhas temporárias
- Detecção de duplicatas (na fila e no histórico) e arquivos existentes nunca sobrescritos por padrão
- Processamento de perfil público do Instagram com relatório (identificadas, com vídeo, concluídas,
  ignoradas, falhas com motivo) e retomada de execuções interrompidas
- Organização automática por plataforma e por perfil; metadados gravados nos arquivos
- Histórico pesquisável persistido em SQLite; mensagens de erro claras e log técnico sem credenciais
- Sessão autorizada opcional via cookies do próprio usuário (sem senha, conteúdo nunca registrado em log)

## Requisitos (Ubuntu 22.04+)

| Componente | Para quê | Instalação |
|---|---|---|
| Python 3.11+ e `venv` | executar a aplicação | `sudo apt install python3 python3-venv` |
| FFmpeg | mesclar vídeo+áudio, extrair áudio, gravar metadados | `sudo apt install ffmpeg` |
| Node.js **ou** Deno | runtime JavaScript exigido pelo YouTube | `sudo apt install nodejs` |
| `xdg-utils` | botão "Abrir pasta" | normalmente já instalado |

## Instalação e execução

```bash
git clone <este repositório> MediaGrabber
cd MediaGrabber
./scripts/install.sh        # cria .venv e instala as dependências fixadas
./run.sh                    # inicia a interface
./run.sh --check            # verifica FFmpeg, yt-dlp, runtime JS e caminhos
./scripts/install-desktop-entry.sh   # (opcional) atalho no menu de aplicativos
```

Manual, sem os scripts:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m mediagrabber
```

## Uso

**Downloads** — cole a URL, use *Analisar* para ver título/duração/qualidades, escolha qualidade,
formato ou *Somente áudio* e clique em *Baixar vídeo* ou *Adicionar à fila*. Na área *Várias URLs*,
cole uma URL por linha; perfis e playlists são expandidos automaticamente. A tabela mostra status
(aguardando, analisando, baixando, processando, pausado, concluído, erro, cancelado), progresso,
velocidade e tamanho, com botões para cancelar, pausar/retomar, repetir, remover e abrir a pasta.

**Instagram — perfis** — informe `https://www.instagram.com/<perfil>/`. A aplicação lista as publicações
acessíveis, enfileira os vídeos (salvos em `Instagram/<perfil>/`) e gera um relatório detalhado.
Execuções ficam registradas e podem ser retomadas.

**Configurações** — pasta de destino, downloads simultâneos (1–8), tentativas e intervalo, opções
padrão, sobrescrita, limites de listagem por plataforma, sessão autorizada e diagnóstico do ambiente.

### Sessão autorizada (cookies)

Algumas operações só existem para usuários conectados — notadamente **listar perfis do Instagram**.
Nesses casos, forneça sua própria sessão, sem senha:

1. Com a sessão já aberta no navegador, exporte os cookies (extensão *Get cookies.txt LOCALLY*,
   formato Netscape) **ou** escolha o navegador instalado em Configurações.
2. Em *Configurações → Sessão autorizada*, selecione o arquivo ou o navegador e salve.

O arquivo de cookies tem a permissão restringida a 0600; seu conteúdo não é copiado nem registrado
em logs. Quando a sessão expirar, a aplicação avisa e basta exportar novamente.

### Organização dos arquivos

```
<Downloads>/MediaGrabber/
├── Instagram/<perfil>/            (perfil dos metadados ou do processamento)
├── YouTube/<título da playlist>/  (playlists em subpasta própria)
├── TikTok/
├── X/
└── Audio/                         (quando "Somente áudio" está marcado)
```

Nomes: `Título [id].ext` com caracteres inválidos removidos.

### Dados da aplicação (XDG)

| Dado | Caminho | Permissão |
|---|---|---|
| Configurações | `~/.config/mediagrabber/settings.json` | 0600 |
| Fila + histórico | `~/.local/share/mediagrabber/mediagrabber.db` | 0600 |
| Logs | `~/.local/state/mediagrabber/logs/mediagrabber.log` | 0600 |

A variável `MEDIAGRABBER_HOME=<pasta>` concentra tudo em um único diretório (modo portátil).
Nenhum dado é enviado a servidores externos.

## Arquitetura

```
mediagrabber/
├── app/        entrada (main), caminhos XDG, logging
├── ui/         janela e abas, modelos Qt, ponte threads→sinais, estilo
├── core/       modelos de domínio, erros, service (fachada usada pela UI)
├── download/   engine (wrapper do yt-dlp), queue (fila concorrente persistente)
├── platforms/  base (PlatformAdapter), instagram, youtube, tiktok, twitter, registry
├── storage/    database (SQLite), settings (JSON)
└── utils/      validação de URLs, caminhos, ffmpeg, redação de segredos, formatação
```

A interface chama apenas `MediaGrabberService`; nenhuma lógica de download vive nos componentes
gráficos. Operações de rede rodam fora da thread da interface (`QThreadPool` + threads da fila).

## Testes

```bash
./scripts/install.sh --dev
.venv/bin/pytest                      # suíte completa sem rede (168 testes, ~10 s)
.venv/bin/pytest -m integration       # testes com internet (conteúdo público/CC)
```

A suíte cobre classificação de URLs, formatos, organização de arquivos, fila (concorrência,
duplicatas, cancelamento, pausa/retomada, repetição, recuperação de queda), persistência,
tradução de erros, módulo Instagram (parsing, paginação, limites, relatório, retomada) e
interface. O motor yt-dlp é exercido de verdade contra um servidor HTTP local — incluindo
pausa/retomada via `Range` e cancelamento com limpeza de `.part`.

## Limitações conhecidas

- **Instagram**: o extrator de perfis do yt-dlp está quebrado; a listagem usa as mesmas requisições
  da página web. Sem sessão, o Instagram costuma liberar poucos itens ou exigir login. Perfis
  privados só com sessão de seguidor aprovado. Stories, highlights e links `/share/…` têm suporte
  parcial ou nenhum. Imagens em carrosséis são ignoradas e relatadas.
- **YouTube**: requer runtime JS (Node/Deno). Restrição de idade e verificação anti-robô exigem
  cookies. Acima de 1080p não há H.264 — em MP4 o arquivo pode usar VP9/AV1.
- **TikTok**: depende do extrator do yt-dlp; bloqueios por IP (data center/VPN) e fotos/carrosséis
  de imagens não são suportados. Perfis são listados quando o motor consegue.
- **X**: apenas publicações individuais; conteúdo sensível exige sessão.
- **Geral**: a retomada de pausa depende de o servidor aceitar `Range`. Atualize o yt-dlp quando
  plataformas mudarem (ver abaixo).

## Atualizando dependências

Versões fixadas em `requirements*.txt` e `pyproject.toml`. Se downloads passarem a falhar com
"Não foi possível extrair…", atualize o yt-dlp:

```bash
.venv/bin/pip index versions yt-dlp
# edite requirements.txt e pyproject.toml com a nova versão (prefira versões com alguns dias de uso)
.venv/bin/pip install -r requirements.txt && .venv/bin/pytest
```

## Empacotamento

```bash
# Wheel instalável com pipx
.venv/bin/pip install build && .venv/bin/python -m build

# Pasta autônoma com PyInstaller (FFmpeg/Node continuam do sistema)
.venv/bin/pip install pyinstaller && .venv/bin/pyinstaller packaging/mediagrabber.spec
dist/MediaGrabber/MediaGrabber
```

## Solução de problemas

| Sintoma | Ação |
|---|---|
| "FFmpeg não encontrado" | `sudo apt install ffmpeg` |
| YouTube falha / sem runtime JS | `sudo apt install nodejs` |
| "sessão autenticada" / "sessão expirada" | exporte os cookies novamente |
| "limitou as requisições" | aguarde alguns minutos; reduza downloads simultâneos |
| "Não foi possível extrair…" | atualize o yt-dlp |
| Erros detalhados | *Configurações → Abrir pasta de logs* |
