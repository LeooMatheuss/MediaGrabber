# MediaGrabber — notas para desenvolvedores

## Branches

- `master` — estável, corresponde ao estado publicado/testado. Recebe merges de `develop`.
- `develop` — branch de trabalho padrão. Faça alterações aqui; quando estável, `git checkout master && git merge develop && git push origin master develop`.

- Ambiente: `./scripts/install.sh --dev` (cria `.venv`, Python >= 3.11). Executar: `./run.sh` ou `.venv/bin/python -m mediagrabber`.
- Testes offline: `.venv/bin/pytest` (padrão exclui `-m integration`). Testes com rede: `.venv/bin/pytest -m integration`.
- Testes de UI rodam com `QT_QPA_PLATFORM=offscreen` (definido em `tests/conftest.py`); use `qtbot.waitUntil`, nunca espera bloqueante, pois os sinais da fila chegam por conexão enfileirada.
- A UI só fala com `mediagrabber/core/service.py`; nunca chame yt-dlp a partir de `ui/`.
- Novo adaptador de plataforma: subclasse `platforms/base.py::PlatformAdapter`, registre em `platforms/registry.py`, adicione casos em `tests/test_urls_platforms.py`.
- Dependências fixadas em `requirements*.txt` e `pyproject.toml`; ao atualizar, prefira versões publicadas há mais de 7 dias.
- Nunca registre cookies/tokens em logs (`utils/redact.py` filtra, mas evite logar cabeçalhos).
