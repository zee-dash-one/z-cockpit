# 44: o cockpit cai quando o nginx recarrega (todo dia à meia-noite e a cada reinício)

**Estado (07/12/2026):** causa encontrada, correção não aplicada (mexe no host; precisa do "sim" do Hil).

## Verificado

- `zs18-nginx-listen.service` roda `/usr/local/sbin/zs18-nginx.sh --apply` na inicialização e regera `/opt/zlab/nginx/nginx.conf` a partir de `nginx.conf.template`.
- O modelo não tem os blocos `/cockpit/`. Hoje: boot 10:39, arquivo regravado 10:40.
- O nginx em memória ainda atende o cockpit; o próximo recarregamento derruba.
- `zs18-nginx-renew.timer` roda todo dia às 00:00 e recarrega o nginx (log de 06 e 07/12).
- Voltar depois da queda: `bash /data/git/z-one/z-cockpit/deploy/nginx-cockpit.sh`.
- Explica as quedas de 05 e 06/12.

## Correção proposta

1. Inserir `deploy/nginx/cockpit-locations.conf` no modelo, antes de `# OpenCode notifications API` (cópia de segurança antes).
2. Rodar `deploy/nginx-cockpit.sh` para o `nginx.conf` atual (valida com `nginx -t` antes de recarregar).
