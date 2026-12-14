#!/bin/sh
# Alvo da rotina "evolucao-esteira": ciclo de evolução da esteira de notícias do custo-zero (medir, evoluir, aplicar aprovações).
# O executor de rotinas roda sem HOME e com PATH mínimo: os dois vêm do usuário que roda o script.
export HOME="${HOME:-$(getent passwd "$(id -un)" | cut -d: -f6)}"
NODE_BIN="$(ls -d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | sort -V | tail -1)"
export PATH="${NODE_BIN:+$NODE_BIN:}/usr/local/bin:/usr/bin:/bin:$PATH"
exec /data/git/z-one/custo-zero/automacao/pipeline-noticias/evolucao/rodar.sh
