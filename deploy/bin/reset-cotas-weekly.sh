#!/bin/sh
# Alvo da rotina de reset de cotas (weekly). Substitui a linha do crontab do melchior.
exec /opt/data/MALICE/scripts/agent-cron-reset.sh weekly
