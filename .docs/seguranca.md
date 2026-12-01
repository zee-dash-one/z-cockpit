# Segurança

Premissa: acesso **interno** (LAN e Tailscale), atrás do TLS atual. Isso reduz o risco, mas não autoriza ingenuidade — o cockpit aprova execução de comandos.

## Superfície

| Camada | Regra |
| --- | --- |
| Processo | escuta **só** `127.0.0.1:9090`; nunca `0.0.0.0` |
| nginx | `location /cockpit/` no bloco `:443` existente |
| Rede | `allow 192.168.2.0/24; allow 100.64.0.0/10; deny all;` |
| TLS | certificado `z-server-01` já instalado |
| systemd | `DynamicUser=yes`, `ProtectSystem=strict`, `IPAddressAllow=localhost` |
| Banco | arquivo `0600`, fora do Git |

Sem senha adicional no MVP: a rede + TLS bastam para um usuário. Basic auth (`terminal.htpasswd`) é o próximo passo se o cockpit sair da LAN.

## Escrita vinda da UI

- Exige header `X-Cockpit: 1` (bloqueia formulário cross-site simples).
- Cookie/sessão com `SameSite=Strict`.
- Valida `Origin` contra o `Host` do servidor.
- Rate limit de escrita: 60/min por IP.
- Métodos permitidos no nginx: `GET POST PATCH`; todo o resto `deny`.
- `client_max_body_size 16k` — payload de escrita é pequeno.

## Aprovação e execução

Separação rígida:

| Quem | Pode |
| --- | --- |
| UI (navegador) | listar `jobs`, aprovar, rejeitar, editar campos do projeto |
| Produtor (agente/script) | criar `jobs` com token, ingerir deploy e execução |
| Runner | executar `jobs` em `state=approved` |

Regras:

1. **Nenhum handler HTTP executa comando.** Execução só no `runner.py`.
2. `kind` fechado: `run_agent`, `deploy`, `restart_service`, `backup`.
3. `payload` é validado por schema na criação e **imutável** depois. A UI não envia comando.
4. `timeout` obrigatório por `kind` (ex.: agente 900s, deploy 300s, backup 3600s).
5. Log em `/opt/data/z-cockpit/logs/{job_id}.log`, `0600`.
6. Job sem aprovação expira em 24h.
7. `restart_service` e `deploy` exigem confirmação dupla na UI (dois cliques, não um).
8. Toda execução gera `event` com alvo, resultado e como voltar atrás.

## Token de produtor

- Arquivo `/opt/data/z-cockpit/producer.token`, `0600`, dono `melchior`.
- Lido só pelo servidor; nunca exposto em resposta, log ou SPA.
- Rotação manual: gerar novo, reiniciar o serviço, atualizar quem consome.
- Comparação em tempo constante (`hmac.compare_digest`).

## Segredos

- **Nenhum segredo no banco.** Só nomes, caminhos e referências.
- Variáveis de ambiente de projeto: só checklist de quais existem, nunca o valor.
- `.env`, tokens e chaves ficam fora do Git (ver `.gitignore`).
- Logs não imprimem corpo de requisição com token.

## Auditoria

- `events` registra aprovação, rejeição, execução e resultado, com horário.
- `jobs` guarda `requested_by`, `approved_by`, `approved_at`.
- Retenção de `jobs` e `agent_runs`: 90 dias.

## Bancos de outros projetos

- Abertura **somente leitura**: `file:...?mode=ro` + `PRAGMA query_only=ON`.
- Caminho precisa estar no registro `databases`; nada de abrir caminho vindo da requisição.
- Nunca `VACUUM`, nunca `integrity_check` rotineiro, nunca escrita.
- `quick_check` tem janela (semanal/mensal) e teto de tamanho; banco grande fica "não verificado" em vez de travar o coletor.
- Falha de abertura é registrada como erro, nunca como saúde verde.

## Cofre de segredos

- Componente separado (`zvault`): processo, banco e chave próprios. Nunca usa `ANIMA_KEYS_SECRET` nem o `vault.db` da Anima.
- O cockpit guarda **só metadados** (`secrets`, `secret_access`); nenhum valor cifrado no banco do cockpit.
- O broker fala por socket UNIX (`/run/z-vault/broker.sock`) com `consumer_token` derivado; escrita e rotação são da CLI com `admin_token`.
- Sem `ZVAULT_SECRET`, o cofre falha fechado e a tela mostra "trancado" — nunca verde.
- `dev` e `homol` podem ser revelados na tela, com confirmação; `prod` só por CLI/CUBU por padrão.
- O valor revelado vai para a área de transferência com expiração e nunca entra no DOM, `localStorage` ou log.
- Toda leitura, cópia, rotação e recusa grava auditoria sem o valor.

## O que não fazer

- Expor `/cockpit/` pelo Tailscale Funnel (hoje o Funnel só publica `/cubu/app/`).
- Dar ao cockpit acesso a `docker.sock` no processo HTTP.
- Deixar a UI montar `payload` de job.
- Guardar senha do 9router, Supabase ou Convex no banco.
- Abrir banco de projeto em `mode=rw` ou deixar o coletor escrever nele.
- Guardar valor de segredo no banco do cockpit ou reutilizar `ANIMA_KEYS_SECRET`.
- Revelar `prod` no navegador sem decisão explícita.
