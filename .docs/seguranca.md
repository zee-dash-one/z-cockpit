# Segurança

Premissa: acesso **interno** (LAN e Tailscale), atrás do TLS atual. Isso reduz o risco, mas não autoriza ingenuidade — o cockpit aprova execução de comandos.

## Superfície

| Camada | Regra |
| --- | --- |
| Processo | escuta **só** `127.0.0.1:9090`; nunca `0.0.0.0` |
| nginx | `location /cockpit/` no bloco `:443` existente; serve a casca da SPA e `snapshot.json` (estático) e faz proxy de `/cockpit/api/` |
| Rede | `allow ${COCKPIT_LAN_CIDR}; allow ${COCKPIT_TAILNET_CIDR}; deny all;` |
| TLS | certificado `${COCKPIT_HOST}` já instalado |
| systemd | usuário de sistema dedicado `zcockpit` (sem login); `ProtectSystem=strict`, `ReadWritePaths=/opt/data/z-cockpit` |
| Unidades | `z-cockpit.service` (HTTP): `IPAddressDeny=any`, `IPAddressAllow=localhost`. `z-cockpit-collect` (coletores): saída liberada para http/tls. `z-cockpit-runner`: jobs aprovados |
| Banco | arquivo `0600`, dono `zcockpit`, fora do Git |

## Usuário e permissões de arquivo

Os três serviços rodam como o usuário de sistema `zcockpit`. Ele é dono de `/opt/data/z-cockpit/` e recebe **ACL de leitura** (`setfacl -m u:zcockpit:rX`), nunca escrita, só nos caminhos que os coletores precisam:

- repositórios em `/data/git/z-one/*` (git, `.todo/`, `.docs/`, `docs/adr/`)
- arquivos SQLite registrados em `databases` (e o diretório deles, para ler `-wal`/`-shm`)
- `/home/melchior/backups` (idade dos backups)
- `~/.config/opencode/cron/notifications.db` e demais bancos de infra registrados

MALICE e SIX são pessoas/agentes, **não usuários Linux**: acessam pela aplicação e não recebem permissão de arquivo nenhuma.

Pendências de implementação (não decididas):

- coletor `docker`: `docker ps` exige o grupo `docker`, que equivale a root. Não dar esse grupo ao `zcockpit` sem decisão do Hil.
- `cli/proj` roda como `melchior` e precisa escrever no `cockpit.db`, que é `0600` do `zcockpit`: definir se a CLI escreve pela API local ou por outro caminho.

## Papéis

| Quem | Pode |
| --- | --- |
| `melchior` (Hil) | ler, editar projeto, criar job a partir de modelo, **aprovar/rejeitar jobs**, **revelar segredo** (fase 2) |
| MALICE, SIX | **só leitura** do painel |

### Pendência: autenticação de pessoas

**Não decidido.** Ainda não está definido como `melchior`, MALICE e SIX se autenticam na aplicação. Enquanto isso não for decidido, a aplicação não consegue distinguir os papéis acima: qualquer acesso que passe pela rede + TLS chega com o mesmo poder. Esta pendência precisa ser fechada pelo Hil antes de considerar a separação de papéis garantida. Nenhum mecanismo é assumido aqui.

Basic auth (`terminal.htpasswd`) segue como opção para o caso de o cockpit sair da LAN, sem ser decisão.

## Escrita vinda da UI

- Exige header `X-Cockpit: 1` (bloqueia formulário cross-site simples).
- Cookie/sessão com `SameSite=Strict`, quando houver sessão (depende da pendência de autenticação).
- Valida `Origin` contra o `Host` do servidor.
- Rate limit de escrita: 60/min por IP.
- Métodos permitidos no nginx: `GET POST PATCH`; todo o resto `deny`.
- `client_max_body_size 16k` — payload de escrita é pequeno.

## Aprovação e execução

Separação rígida:

| Quem | Pode |
| --- | --- |
| UI (navegador) | listar `jobs`, criar job **só a partir de modelo fixo do servidor**, aprovar, rejeitar (só `melchior`), editar campos do projeto |
| Produtor (agente/script) | criar `jobs` com token, ingerir deploy e execução |
| Runner | executar `jobs` em `state=approved` |
| Timer de coletores | executar `collect_requests` gravados por `/api/sync` e `/api/databases/{id}/check` |

Regras:

1. **Nenhum handler HTTP executa comando.** Execução de job só no `runner.py`; coleta sob demanda só no timer de coletores. O handler apenas grava o pedido.
2. `kind` fechado: `run_agent`, `deploy`, `restart_service`, `backup`.
3. `payload` é validado por schema na criação e **imutável** depois. A UI não envia comando nem conteúdo: escolhe o id de um modelo fixo definido no servidor, e `kind`, projeto e `payload` vêm do modelo. Todo job criado assim passa por aprovação.
4. `timeout` obrigatório por `kind` (ex.: agente 900s, deploy 300s, backup 3600s).
5. Log em `/opt/data/z-cockpit/logs/{job_id}.log`, `0600`.
6. Job sem aprovação expira em 24h.
7. `restart_service` e `deploy` exigem confirmação dupla na UI (dois cliques, não um).
8. Toda execução gera `event` com alvo, resultado e como voltar atrás.

## Token de produtor

- Arquivo `/opt/data/z-cockpit/producer.token`, dono `zcockpit`. Como os produtores (scripts e agentes que rodam como `melchior`) leem o token é pendência de implementação.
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
- `quick_check` por tamanho: semanal abaixo de 200MB, mensal acima de 200MB, pulado acima de 2GB (fica "não verificado" em vez de travar o coletor).
- Falha de abertura é registrada como erro, nunca como saúde verde.

## Cofre de segredos (fase 2)

- Componente separado (`zvault`): processo, banco e chave próprios. Nunca usa `ANIMA_KEYS_SECRET` nem o `vault.db` da Anima.
- O cockpit guarda **só metadados** (`secrets`, `secret_access`); nenhum valor cifrado no banco do cockpit.
- Duas chaves separadas: a **chave de dados** (`ZVAULT_SECRET`, decifra) e a **chave admin** (deriva o `admin_token`). O broker só recebe a chave de dados e o `consumer_token`; **nunca vê a chave admin**.
- O broker fala por socket UNIX (`/run/z-vault/broker.sock`) com `consumer_token`; escrita e rotação são só da CLI com `admin_token`. O cockpit não rotaciona: mostra "rotação vencida".
- Trancado = a chave de dados saiu da memória do broker; só volta com `zvault unlock` pela CLI. Trancado ou sem chave, o cofre falha fechado e a tela mostra "trancado" — nunca verde.
- `dev` e `homol` podem ser revelados na tela, com confirmação e só pelo `melchior`; `prod` só por CLI/CUBU por padrão.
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
