#!/bin/sh
# Alvo da rotina de reset de cotas (monthly). Substitui a linha do crontab do melchior.
exec /opt/data/MALICE/scripts/agent-cron-reset.sh monthly
