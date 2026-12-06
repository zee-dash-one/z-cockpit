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
- `${COCKPIT_BACKUP_DIR}` (idade dos backups)
- `~/.config/opencode/cron/notifications.db` e demais bancos de infra registrados

MALICE e SIX são pessoas/agentes, **não usuários Linux**: acessam pela aplicação e não recebem permissão de arquivo nenhuma.

**Leitura de docs no pedido (06/12/2026):** as rotas `GET /api/knowledge/doc` são as únicas da API que leem arquivo durante a requisição (só leitura; nenhuma escreve). O caminho vem só do índice gravado pelo coletor, nunca do cliente; é recusado se absoluto, com `..` ou fora do projeto depois de resolvido; arquivo regular, UTF-8, até 256 KB. O banco guarda só metadados e títulos de seção redigidos, nunca o corpo. A escrita de docs pela tela é fase 2 e não passa pelo processo HTTP ([conhecimento/gestao.md](conhecimento/gestao.md)).

Pendências de implementação (não decididas):

- coletor `docker`: `docker ps` exige o grupo `docker`, que equivale a root. Não dar esse grupo ao `zcockpit` sem decisão do Hil.
- `cli/proj` roda como `melchior` e precisa escrever no `cockpit.db`, que é `0600` do `zcockpit`: definir se a CLI escreve pela API local ou por outro caminho.

## Papéis

| Quem | Tipo | Pode |
| --- | --- | --- |
| `hil` (Hil) | humano | tudo: ler, editar, aprovar/rejeitar jobs e propostas, administrar agentes e concessões |
| outro usuário humano (`users`) | humano | só ler e pedir `/api/sync`. Sem poder de dono: o único humano com poder é o id `hil` |
| MALICE, SIX, claude, codex, gemini, opencode | agente | o que as concessões do agente permitem (abaixo); nunca as ações só-humano |

## Autenticação e autorização (implementado)

Código em `server/auth/`. Toda rota de escrita passa por `require_principal`, que devolve um `Principal` imutável (`kind` human|agent, `id`, `display`, `via`).

### Como o principal é decidido

1. **Veio `Authorization: Bearer`?** Então só vale o token de agente (`zc_...`): sha256 comparado com `agents.token_hash` (`hmac.compare_digest`); agente revogado, token adulterado, com espaço ou NUL: **401**. Um Bearer inválido **nunca** cai para o cookie. Se vier `X-Actor` diferente do slug do token: **403**. O autor registrado é o slug do token. Vale em qualquer modo.
2. **Senão, o provedor humano** escolhido por `COCKPIT_AUTH_MODE`.
3. Sem principal: **401**. Principal sem permissão: **403** com a ação e o escopo que faltam.

As concessões são lidas do banco **a cada pedido**: revogar uma concessão (ou o agente) vale no pedido seguinte.

### Provedores humanos (plugáveis)

Interface `HumanAuthProvider` (`server/auth/base.py`): `name`, `authenticate(request)`, `login(...)`, `logout(...)`, `needs_csrf`.

| `COCKPIT_AUTH_MODE` | O que é |
| --- | --- |
| `local` (padrão) | usuário e senha. scrypt (n=2^15, r=8, p=1, sal de 16 bytes, comparação em tempo constante, NFKC). Tabelas `users`, `sessions` e `login_attempts`. Cookie `zc_session`: `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/cockpit/`, validade deslizante de 12h, teto absoluto de 7 dias; só o sha256 do token fica no banco. Rate limit de login no banco: 5 falhas por usuário e por IP a cada 15 min (a 6ª tentativa é bloqueada mesmo com a senha certa, 429). Erro genérico (não revela se o usuário existe). Senha acima de 1024 bytes é recusada antes do scrypt. Login emite sempre um token novo e revoga a sessão antiga mandada no cookie (sem fixação). |
| `stub` | **só testes e desenvolvimento, não é autenticação**: o humano é o que vier em `X-Actor` (padrão `hil`). O serviço **se recusa a iniciar** sem `COCKPIT_AUTH_STUB_ACK=i-know-this-is-insecure`. |
| `oidc` | esqueleto (`server/auth/oidc.py`): levanta `NotImplementedError` na subida. Marca o ponto de troca. |

`COCKPIT_AUTH_READS`: `open` (padrão; GET anônimo, porque a casca de outro agente lê a API sem login) ou `required` (todo GET exige sessão ou Bearer; só `/api/health` fica aberto). Valor inválido impede a subida.

O header `X-Actor` só vale no `stub`; no `local` é ignorado (exceto o confronto com o slug do token de agente).

### Como trocar o provedor (OIDC, passkeys)

1. Implementar `HumanAuthProvider` (ver o docstring de `server/auth/oidc.py`): `login` valida o fluxo externo e abre uma linha em `sessions` (mesmo cookie, expiração e revogação); `authenticate` devolve `Principal(kind="human", id=<usuário do cockpit>, via="oidc")`.
2. Registrar: `register_provider("oidc", MinhaClasse)` e `COCKPIT_AUTH_MODE=oidc`.
3. Nada mais muda: rotas e autorização só enxergam `Principal`. Só o id `hil` tem poder de dono (`server/auth/principal.py:OWNER_ID`).

### CSRF

Escrita com cookie exige `Origin` (ou, sem ele, `Referer`) com o mesmo host do pedido (`X-Forwarded-Host` ou `Host`, porta padrão normalizada). Sem os dois, `Origin: null` ou outro host: **403**. Também vale em login e logout. Com Bearer não há checagem de origem (não há cookie ambiente).

### Ação por rota

| Rota | Exige |
| --- | --- |
| `POST /api/tasks` | `criar` no escopo (projeto ou servidor). Agente sem `criar` ainda propõe: status forçado a `proposta`, 201 com `note` |
| `PATCH /api/tasks/{id}` | status `feita`/`descartada`: `concluir`; qualquer outro campo ou status: `editar`. Agente não tira uma proposta de `proposta` (só descarta, com `concluir`) |
| `POST /api/tasks/{id}/approve` | só humano `hil` |
| `POST /api/tasks/{id}/dispatch` | só humano `hil`; corpo fechado `{agent, tier}`; cria job `run_agent` `requested` (aprovação do Hil), ou `approved` se o agente tem permissão de execução vigente (`approved_by = "permissão:<agente>"`) |
| `PUT` e `DELETE /api/agents/{agent}/run-grant` | só humano `hil` com sessão do provedor `local` própria (não stub, não sessão emprestada); agente e outro usuário 403, sem sessão 401 |
| `POST/PATCH/DELETE /api/routines*`, `POST /api/routines/{id}/pause|resume`, `PUT/DELETE /api/gate-rules*`, `PUT /api/routines/settings` | mesma regra do `run-grant`: só o `hil` com sessão `local` própria |
| `POST /api/alerts/{id}/ack|dismiss`, `POST/PATCH /api/alert-channels*`, `POST /api/alert-channels/{id}/test`, `POST/PATCH/DELETE /api/notify-rules*`, `PUT /api/alerts/settings` | mesma regra do `run-grant`: só o `hil` com sessão `local` própria, **inclusive o "Ciente" e o dispensar** (ver Alertas) |
| `/api/agents*` e `/api/grants*` (POST, PATCH, DELETE) | só humano `hil` |
| `POST /api/jobs/{id}/approve` e `/reject` | só humano `hil` |
| `PUT /api/settings/today_layout` | só humano `hil` |
| `POST /api/projects/{slug}/changes` e `/changes/summaries` | `editar` no projeto |
| `POST` e `PATCH /api/projects/{slug}/docs` | `editar` no projeto |
| `PATCH /api/projects/{slug}` | `editar` no projeto |
| `POST /api/events` e `/api/events/{id}/resolve` | `editar` no escopo `servidor` |
| `POST /api/sync` | qualquer principal autenticado |
| `POST /api/jobs` | token de produtor (arquivo) **ou** token de agente com `criar` em `servidor` |
| `POST /api/jobs/from-template` | `criar` em `servidor` (humano `hil` ou agente com a concessão); o job ainda exige aprovação |
| `POST /api/projects/{slug}/secrets/{id}/reveal` | só humano `hil` com sessão do provedor `local` (não stub, não sessão emprestada); `prod` sempre 403 |
| `POST /api/auth/login`, `/logout` | sem principal; checagem de Origin |
| `GET /api/auth/me` | principal atual ou 401 |

Escopos: concessão `projetos` com um projeto vale só nele; com projeto vazio vale em todos; `servidor` é separada (não é herdada de "todos os projetos"). O cadastro de usuários humanos é só pela CLI: não há rota HTTP para criar usuário ou trocar senha.

### Padrão das concessões (vai mudar)

`POST /api/agents` aceita `default_grants`: `"all"` (**padrão atual, decisão do Hil**: concessão projetos-todos e concessão servidor, ambas com criar, concluir e editar) ou `"none"` (sem concessões; o agente só propõe). **O padrão vai mudar para `"none"`** quando o Hil decidir; a aplicação já é real e testada com concessões limitadas.

### CLI de usuários

`python -m server.auth.cli set-password <user> | list-users | disable <user> | enable <user> | revoke-sessions <user>`. A senha vem de `getpass` (duas vezes, mínimo 12 caracteres), nunca é impressa nem registrada; trocar a senha revoga as sessões. Rode como o dono do banco (`zcockpit`).

**Sessão emprestada a um agente:** `sudo -u zcockpit env COCKPIT_DB=/opt/data/z-cockpit/cockpit.db /opt/z-cockpit/venv/bin/python -m server.auth.cli grant-session hil` pede a senha uma vez no terminal do Hil, confere e grava um token de sessão que vale 3 minutos (`--minutes`, máximo 10) em `/opt/data/z-cockpit/.loan-session` (0640, grupo `zcockpit`). Não renova (o teto absoluto cai no fim do empréstimo) e nem a senha nem o token são impressos. O agente o usa como cookie `zc_session` e apaga o arquivo no fim. A sessão é do próprio `hil`, então vale as mesmas permissões dele.

`--hold` (atalho: `mcmds cockpit-acesso [minutos]` ou o menu do `melchior-commands`, padrão 30, máximo 60) fica em primeiro plano: Ctrl+C, SIGTERM ou fechar o terminal revoga a sessão e apaga o arquivo. Se o processo morrer à força, vale o prazo.

### Pendências da autenticação

- Nginx: hoje remove `Cookie` e `Authorization` em `/cockpit/api/`; precisa repassá-los (e `Origin`, `Host`, `X-Real-IP $remote_addr`, `X-Forwarded-Host`) para o `local` e os tokens funcionarem.
- Publicar `web/login/` em `/cockpit/login/` e fazer a casca apontar para ele (a casca é de outro agente).
- Provedores externos (OIDC, passkeys) e MFA.
- Leituras seguem abertas (`COCKPIT_AUTH_READS=open`) enquanto a casca lê sem login; trocar para `required` depois que ela souber entrar.
- Rate limit de escrita por IP (60/min) previsto na seção abaixo continua só no nginx.
- Limite de login por usuário permite que um atacante bloqueie o Hil por 15 min digitando senhas erradas (troca aceita por segurança); o IP do atacante também é bloqueado.

## Escrita vinda da UI

- Cookie de sessão `SameSite=Strict` e validação de `Origin`/`Referer` contra o host do pedido (implementado em `server/auth/csrf.py`).
- Rate limit de escrita: 60/min por IP.
- Métodos permitidos no nginx: `GET POST PATCH`; todo o resto `deny`.
- `client_max_body_size 16k` — payload de escrita é pequeno.

## Aprovação e execução

Separação rígida:

| Quem | Pode |
| --- | --- |
| UI (navegador) | listar `jobs`, criar job **só a partir de modelo fixo do servidor ou despachando uma tarefa existente** (id da tarefa + agente + tier, listas fechadas; prompt e pasta montados pelo servidor), aprovar, rejeitar (só `melchior`), editar campos do projeto |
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

### Permissão de execução por agente (tarefa 40)

A aprovação de um job de despacho é **humana** (`hil`, `POST /api/jobs/{id}/approve`) ou **antecipada** por uma
permissão vigente do agente (tabela `agent_run_grants`, definida só pelo `hil` e revogável). Regras:

- Padrão: agente sem permissão (ou com `auto_run: false`) **não roda sozinho**.
- Todo limite é opcional (`null` = sem limite): `tiers`, `repos`, `daily_limit`, `expires_at`. Liberdade total só
  se o Hil conceder. Tarefa sensível (segurança, deploy, cofre, segredos; lista de palavras em
  `server/run_grants.py`) fica fora por padrão; `allow_sensitive: true` libera.
- Mesmo com liberdade total: prompt e `cwd` continuam montados pelo servidor; a pasta precisa estar dentro de
  `COCKPIT_REPOS_BASE` na criação e é revalidada pelo runner; o cofre não é aberto por job.
- Escrita da permissão: só o `hil` com sessão `local` própria (mesma regra do reveal de segredo). Um agente com
  sessão emprestada não se concede execução.
- Avaliação, contagem do dia (UTC, por agente: trocar a permissão não zera) e INSERT na mesma transação
  `BEGIN IMMEDIATE`.
- Revogar (ou trocar) tem efeito imediato: jobs pré-aprovados ainda `approved` viram `rejected`; a permissão é
  relida a cada criação. Revogar o agente revoga a permissão de execução.
- Auditoria: `approved_by = "permissão:<agente>"`; evento com o resumo da permissão usada (id, limites, uso do dia);
  evento ao definir e ao revogar; histórico das permissões fica na tabela.

#### Rotinas e portão (plano 09, fase 1; substitui o cron de tarefas)

O antigo `server/task_cron.py` virou a ação `despachar_tarefas` (`server/routine_dispatch.py`), disparada por uma
rotina no relógio único `python -m server.routines --tick` (timer `z-cockpit-tick`, versionado e não instalado; as
unidades `z-cockpit-task-cron.*` saíram do repo). Garantias:

- **A rotina nunca executa.** O tick só lê e grava SQLite (sem rede, sem agente, sem subprocesso; a unidade tem
  `PrivateNetwork=yes`, `/run/z-vault` inacessível e roda como `zcockpit`). Jobs saem pelo mesmo caminho do
  despacho manual (`build_dispatch` + `create_dispatch_job`); quem executa é o runner.
- **Vocabulário fechado.** Ação é um tipo da lista do servidor (`despachar_tarefas`; `rodar_agente`, `script_zcron`
  e `coletor` só modeladas e recusadas), com parâmetros estritos; nunca comando em texto livre. A CHECK do banco
  também barra ação ou gatilho fora da lista. Ação, parâmetro ou regra adulterados no banco fecham o portão
  (disparo `pulou`, com o motivo); gatilho inválido no banco pausa a rotina.
- **Permissão não é reavaliada em outro lugar.** Agente sem permissão vigente nunca recebe job, nem `requested`,
  nem com `aprovacao: sempre_humana` ou `sensivel: pedir_aprovacao` (`create_dispatch_job(require_grant=True,
  force_requested=...)`). Tier, repositório, sensíveis e limite diário continuam os da permissão.
- **Escrita** de rotina, regra e padrões: só o `hil` com sessão `local` própria (mesma dependência de `run-grant`,
  `local_owner_dependency`). Agente lê rotinas e eventos, nunca cria nem altera; não há rota que escreva eventos.
- **Dois ticks ao mesmo tempo** não duplicam: reivindicação numa transação `BEGIN IMMEDIATE` curta, compare-and-set
  em `next_due_at` e `UNIQUE(routine_id, scheduled_for, attempt)`. Banco ocupado: o tick sai limpo (`busy`); disparo que o
  portão ainda não decidiu volta para a fila, sem contar como falha. Disparo largado em `processando` por mais de
  10 min: sem decisão do portão volta para a fila; com decisão é fechado como falho (a ação pode ter rodado; não
  repete).
- **Depois de parado**, cada rotina dispara uma vez só e salta para o próximo horário (sem rajada).
- **`pipeline_events` é só de acréscimo:** sem FK; trigger recusa todo `UPDATE` e todo `DELETE` de evento com menos
  de 90 dias (só a retenção apaga). `message` e `detail_json` passam por `redact()` e por máscara de chave
  (token, password, senha, secret, api_key, authorization, cookie, credential...), com limite de tamanho e
  profundidade.
- **Novas tentativas:** só falha transitória, só ação idempotente, até 3 (esperas 1, 5 e 30 min, configuráveis),
  cada uma passando de novo pelo portão e contando no limite do dia. Job `deploy` ou `restart_service` **nunca**
  repete sozinho, qualquer que seja a configuração. Cota esgotada, falha permanente e timeout sem batimento não
  repetem. N falhas finais seguidas (padrão 3) pausam a rotina; só o hil retoma.
- **Concorrência global** no runner (`claim`, dentro da transação): padrão 1 job de agente e 2 scripts, e nunca
  dois jobs do mesmo agente; o resto espera `approved`. Valor inválido em `routine_settings` cai no padrão do código.

#### Alertas, canais e entregas (plano 09, fase 2)

- **Segredo de canal nunca no banco.** `channels` guarda só `secret_ref` (`z-vault://<ns>/<env>/<CHAVE>`, regex
  fechada) e `config` não secreta validada por tipo (chat_id, endereços, host SMTP). Campo extra ou valor com cara de
  segredo (token de bot, chave privada...) em qualquer campo: 422, sem ecoar o valor. O segredo é buscado no cofre
  **pela referência, na hora do envio**, só pelo passo `python -m server.notify --deliver`; nunca é gravado, logado,
  posto em evento, alerta ou resposta.
- **Erro de entrega é categoria fixa** (`telegram: HTTP 401`, `telegram: falha de rede`, `email: autenticação
  recusada`, `cofre trancado`...), nunca o texto da exceção (a URL da API do Telegram contém o token); ainda passa
  por `redact` e pela troca explícita do valor do segredo. Teste red varre todas as tabelas, o log e todas as leituras
  com um segredo sentinela.
- **Rede só fora do tick.** O tick (sem rede, sem cofre) roda os detectores e grava entregas `pendente`; quem envia
  é o passo de entrega (unidade própria, versionada e não instalada). A rota "testar canal" só enfileira (202): o
  processo HTTP continua sem rede (`IPAddressDeny=any`) e nenhum handler envia.
- **Canais externos nascem desligados**; o sininho existe sempre (semeado pela migração), não se apaga nem desliga
  (triggers no banco) e é único.
- **"Ciente" e dispensar exigem a mesma sessão local do hil (decisão).** Pergunta: o hil com qualquer sessão válida
  poderia reconhecer? Resposta: não. A sessão emprestada (`grant-session`) é um agente com o cookie do hil; com
  "qualquer sessão", esse agente poderia dar Ciente ou dispensar o alerta da própria falha (ou de um login em série)
  e calar o reaviso e os outros canais. Reconhecer é uma ação de silenciar, então segue a regra mais forte. Agente,
  outro humano, `stub` e sessão emprestada: 403; sem sessão: 401; CSRF (Origin de outro host ou ausente): 403.
- **Link "Ciente" das mensagens só abre a tela** (`<link_base>#/notificacoes?alerta=<id>`): sem token na URL, sem
  GET que mude estado; reconhecer exige entrar no cockpit.
- **Sem escalada:** os canais do alerta são fixados quando ele abre; o reaviso rearma as mesmas entregas
  (`UNIQUE(alert_id, channel_id)`); alerta reconhecido não reavisa nem usa outro canal.
- **Sem envio duplicado:** entrega única por par no banco; o enviador reserva a rodada (compare-and-set em
  `claim_id`, reserva de 5 min) antes de enviar; dois enviadores ao mesmo tempo mandam uma vez.
- **Corrida de ticks:** detectores, cursores e transições numa transação `BEGIN IMMEDIATE`; no máximo um alerta vivo
  por fingerprint (índice único parcial). O motor nunca consome os próprios eventos (`alert.*`).
- **Texto hostil:** resumo e mensagens são texto puro (Telegram sem `parse_mode`, e-mail `text/plain`); controle,
  CR e caracteres bidi saem; assunto do e-mail só de partes fixas (sem injeção de cabeçalho); linhas e mensagem com
  tamanho máximo. O alerta de login em série nunca traz o usuário tentado (texto do atacante; pode ser uma senha).
- **Silêncio por tipo ou rotina: no máximo 24 h** (validado na escrita; valor adulterado no banco é ignorado).
  Silêncio noturno nunca segura `critico`.
- Falha de um envio vira `falhou` (até `max_tentativas`, esperas 1/5/30 min) e nunca derruba a volta; detector com
  defeito é isolado (savepoint) e não derruba o tick.

#### Lacunas fechadas em 06/12/2026 (so_avisar, exemplos, cota, disco, deploys)

- **`rotina.aviso` vem do estado, não de evento solto:** rotina ativa + regra `so_avisar` efetiva + último disparo
  decidido `so_avisar`. Um `routine.notice` gravado à mão na espinha não abre alerta. `severidade` é lista fechada
  (`info|aviso|critico`); valor adulterado no banco fecha o portão (pulou) e não alerta. A descrição da rotina entra
  no resumo só depois de `redact` e `one_line` (sem quebra de linha, sem bidi, até 300). `so_avisar` nunca cria job.
- **Comando de operador `python -m server.routines_cli seed-examples|remove-examples`** roda no servidor com o banco
  de `COCKPIT_DB`; não é rota e não muda a regra das rotas (escrita de rotina continua só do hil com sessão local;
  o autor `seed:exemplos` nem cabe num `X-Actor`). Usa o mesmo caminho de validação (`create_routine`,
  `upsert_rule`, `update_routine`), grava `created_by = seed:exemplos` e o evento `seed.examples`. Os exemplos nascem
  desligados, recebem a regra e só então ligam (falha no meio = rotina desligada, nunca dispara sem a regra). Nome
  ocupado por rotina de outra pessoa nunca é tocado; `remove-examples` só apaga `created_by = seed:exemplos`.
- **Régua única de cota e disco:** os alertas leem `thresholds` (a mesma régua do painel, só o dono humano edita);
  não há segunda faixa a manter em sincronia. Valor corrompido na régua cai no padrão de fábrica (nunca cala alerta
  por erro de leitura).
- **Deploy gravado só com dados do servidor:** projeto e ambiente vêm do alvo na allowlist (`/etc/z-cockpit/
  job-targets.json`, forma objeto), nunca do payload do job (que segue estrito: `{"target"}`). Ambiente fora de
  `homol|prod`, slug inválido, chave a mais ou projeto inexistente = não grava (evento explica). O commit só é aceito
  na linha exata `z-cockpit-deploy-commit: <hex minúsculo 7..40>` da saída do script (a última vale); qualquer outra
  coisa vira NULL. Uma linha por job (índice único); fechamento repetido do job não grava de novo. Nada novo é
  executado e as regras de aprovação do deploy (confirmação dupla, nunca repete sozinho) não mudaram.
- **Commit da main:** o coletor git lê só a ref local `refs/heads/main` (`rev-parse --verify`, mesmas proteções:
  sem hooks, sem fsmonitor, sem lock); saída fora do formato vira NULL. O detector não roda git.
- **Testes nunca tocam o banco de produção:** o `conftest` troca o padrão de `server.db` por um caminho inexistente e
  envolve `sqlite3.connect` para recusar qualquer caminho em `/opt/data/z-cockpit`, no import (nenhum
  `monkeypatch.undo()` desfaz). Teste red repete o incidente (sem `COCKPIT_DB`: tick e CLI falham em vez de abrir a
  produção).

## Token de produtor

- Arquivo `/opt/data/z-cockpit/producer.token`, dono `zcockpit`. Como os produtores (scripts e agentes que rodam como `melchior`) leem o token é pendência de implementação.
- Lido só pelo servidor; nunca exposto em resposta, log ou SPA.
- Rotação manual: gerar novo e atualizar quem consome. O arquivo é lido a cada requisição, sem reiniciar.
- Falha fechada: arquivo ausente, vazio, com menos de 16 caracteres ou com caractere não imprimível dá 503. Quebra de linha final é ignorada.
- Geração: `install -m 600 -o zcockpit` e `openssl rand -hex 32` no host, nunca impresso (ver `deploy/README.md`).
- Comparação em tempo constante (`hmac.compare_digest`).

## Exportador do 9router (OpenRouter por conta; 06/12/2026; não instalado)

- O banco de uso do 9router só o root lê e a coluna `providerConnections.data` GUARDA CHAVES. Por isso a leitura é um
  exportador mínimo (`deploy/bin/ninerouter-usage-export.py`), como root **só para isso**, em unidade própria:
  `ProtectSystem=strict`, `ReadWritePaths` só na pasta de retratos, `ReadOnlyPaths` no volume, `PrivateNetwork`,
  `NoNewPrivileges`, `CapabilityBoundingSet=CAP_CHOWN CAP_DAC_READ_SEARCH`, `MemoryMax`, `CPUQuota`, `ProtectHome`.
  O cockpit (zcockpit) nunca abre o banco do 9router nem ganha acesso ao volume.
- Banco aberto `mode=ro` (fallback `immutable=1`) com `PRAGMA query_only`. Consulta única e fixa; um `set_authorizer`
  NEGA a leitura de qualquer coluna fora de `ALLOWED_READS` (`data`, `email` e chaves ficam fora) e toda escrita/DDL.
  Teste falha se a consulta tocar `data`. Nada sai com id de conexão, e-mail ou chave; nome de conta fora de
  `[A-Za-z0-9_.-]{1,64}` (ex.: e-mail) é descartado.
- Saída: só dentro da pasta permitida (caminho resolvido, sem link simbólico, nome simples), tmp + rename, `0640
  zcockpit`. Falha de leitura ou banco sem contas não sobrescreve o JSON anterior (ele envelhece e o coletor marca
  `unavailable`).
- O coletor lê o JSON como dado não confiável: arquivo regular sem link, até 64 KB, esquema estrito (chaves exatas,
  tipos, limites numéricos, nomes validados), `generated_at` sem futuro e com até 15 min; qualquer desvio = sem dado.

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
- `dev` e `homol` podem ser revelados na tela só pelo dono humano `hil` com sessão `local` (não `stub`, não token de agente, não sessão emprestada); `homol` exige digitar o nome da chave (checado no servidor); `prod` é sempre 403 com a instrução `zvault get` (implementado em 05/12/2026, ver [cofre.md](cofre.md)).
- O valor revelado vai para a área de transferência com expiração (30 s) e nunca entra no DOM, `localStorage` ou log; a resposta é `no-store`.
- O `consumer_token` do cockpit fica num arquivo 0400 do `zcockpit` (`COCKPIT_ZVAULT_TOKEN_FILE`), relido a cada uso; nunca no banco, ambiente, resposta ou log.
- Toda leitura, cópia, rotação e recusa grava auditoria sem o valor.

## O que não fazer

- Expor `/cockpit/` pelo Tailscale Funnel (hoje o Funnel só publica `/cubu/app/`).
- Dar ao cockpit acesso a `docker.sock` no processo HTTP.
- Deixar a UI montar `payload` de job.
- Guardar senha do 9router, Supabase ou Convex no banco.
- Abrir banco de projeto em `mode=rw` ou deixar o coletor escrever nele.
- Guardar valor de segredo no banco do cockpit ou reutilizar `ANIMA_KEYS_SECRET`.
- Revelar `prod` no navegador sem decisão explícita.

## Jobs e runner (implementado na tarefa 03)

- `payload` validado por kind com `extra="forbid"` e tipos estritos; `target` é um **nome** que o servidor resolve na allowlist
  (`COCKPIT_JOB_TARGETS_FILE`: script absoluto ou `*.service`); o runner revalida na hora de executar. Trigger no SQLite
  impede editar `payload_json`/`kind` e reabrir job em estado final.
- Runner: `shell=False`, lista de argumentos, ambiente mínimo (PATH, LANG; HOME só para `run_agent`), timeout por kind
  (agente 900s, deploy 300s, restart 60s, backup 3600s), grupo de processos morto no timeout, saída guardada até 1 MB.
  O prompt vai como um único argumento.
- Log do job em `COCKPIT_JOB_LOG_DIR/{id}.log`, `0600`, aberto com `O_NOFOLLOW`, passado por `redact`; `jobs.error`,
  `agent_runs.error` e `events` também. O prompt nunca vai para o log nem para eventos.
- Cada job roda uma vez: `approved → running` é reivindicação atômica (`BEGIN IMMEDIATE`). Job `running` há mais de 2h vira
  `failed` (runner interrompido) e não é reexecutado.
- Confirmação dupla: token de uso único (5 min), só o sha256 no banco. **Não é defesa contra um cliente com acesso à API**
  (quem pode aprovar também recebe o token); protege contra clique acidental. A defesa real é a autenticação pendente.
- Pendências para o Hil: autenticação de quem aprova (hoje `X-Actor` não é prova); permissão de `restart_service` para
  `zcockpit` (polkit); credenciais e escrita do `agent-fallback.sh` para `zcockpit`; como os produtores leem o token.
- `run_agent` só define diretório de trabalho quando o payload traz `cwd_project` (despacho de tarefa de projeto,
  `POST /api/tasks/{id}/dispatch`). Regra do `cwd`: o runner, **na hora de executar** (não só na criação), calcula
  `realpath(COCKPIT_REPOS_BASE/<slug>)` e recusa (job `failed`, erro redigido, nada executa, sem `agent_runs`) se o slug
  não casar com a regex de slug ou tiver `..`, se a pasta não existir ou não for diretório, ou se o caminho real não
  começar com `realpath(base) + "/"` (symlink para fora, a própria base). O caminho resolvido vai para `run_limited(cwd=)`.
  Sem `cwd_project`, o projeto só vincula o registro. `agent_runs.task` recebe a ref da tarefa despachada. Quota "depois"
  é do agente pedido, mesmo que o `agent-fallback.sh` troque de agente.
- Despacho: nenhum texto do cliente entra no prompt. O corpo aceita só `agent` e `tier` (listas fechadas); o prompt é um
  texto fixo do servidor com ref, título redigido (até 200), slug e pasta. O corpo da tarefa não entra.
