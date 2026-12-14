#!/bin/sh
# Alvo da rotina "coleta-noticias": rotina semanal do Reserva em Dia no espelho (coleta da semana + poda das brutas sem uso).
# O token do painel fica num arquivo do melchior (nunca na rotina nem no log).
# O executor de rotinas roda sem HOME e com PATH mínimo: os dois vêm do usuário que roda o script.
export HOME="${HOME:-$(getent passwd "$(id -un)" | cut -d: -f6)}"
NODE_BIN="$(ls -d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | sort -V | tail -1)"
export PATH="${NODE_BIN:+$NODE_BIN:}/usr/local/bin:/usr/bin:/bin:$PATH"
TOKEN_ARQ="${PAINEL_TOKEN_ARQ:-$HOME/.config/reserva-em-dia/painel.token}"
[ -r "$TOKEN_ARQ" ] || { echo "falta o token do painel em $TOKEN_ARQ (crie o arquivo, modo 600)"; exit 2; }
export PAINEL_TOKEN="$(cat "$TOKEN_ARQ")"
exec /data/git/z-one/custo-zero/automacao/pipeline-noticias/esteira/rotina_semanal.sh http://127.0.0.1:8796
