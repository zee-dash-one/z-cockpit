#!/bin/sh
# Alvo da rotina "coleta-noticias": coleta diária do Reserva em Dia no espelho, sem agente.
# O token do painel fica num arquivo do melchior (nunca na rotina nem no log).
TOKEN_ARQ="${PAINEL_TOKEN_ARQ:-$HOME/.config/reserva-em-dia/painel.token}"
[ -r "$TOKEN_ARQ" ] || { echo "falta o token do painel em $TOKEN_ARQ (crie o arquivo, modo 600)"; exit 2; }
export PAINEL_TOKEN="$(cat "$TOKEN_ARQ")"
exec /data/git/z-one/custo-zero/automacao/pipeline-noticias/esteira/rodar_coleta.sh http://127.0.0.1:8796
