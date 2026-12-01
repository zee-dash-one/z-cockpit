-- z-cockpit — schema SQLite
-- Banco: /opt/data/z-cockpit/cockpit.db (WAL)
-- Aplicar com: sqlite3 cockpit.db < db/schema.sql
-- Migrações são idempotentes (IF NOT EXISTS).

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

-- ---------------------------------------------------------------- núcleo

CREATE TABLE IF NOT EXISTS projects (
    id             INTEGER PRIMARY KEY,
    slug           TEXT    NOT NULL UNIQUE,          -- igual à pasta em /data/git/z-one
    name           TEXT    NOT NULL,
    category       TEXT    NOT NULL DEFAULT 'outro', -- saas|game|bot|infra|devocional|outro
    stage          TEXT    NOT NULL DEFAULT 'ideia', -- ideia|prototipo|mvp|beta|producao|manutencao|arquivado
    is_active      INTEGER NOT NULL DEFAULT 0,       -- regra dos 3: aviso, não bloqueio
    parking_lot    INTEGER NOT NULL DEFAULT 0,
    next_action    TEXT,
    next_action_at TEXT,
    review_at      TEXT,                             -- marcos ficam em `milestones`
    created_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    CHECK (is_active   IN (0, 1)),
    CHECK (parking_lot IN (0, 1))
);

CREATE TABLE IF NOT EXISTS project_links (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind       TEXT    NOT NULL,                     -- repo|deploy|runbook|docs|preview
    label      TEXT,
    url        TEXT    NOT NULL,
    env        TEXT,                                 -- prod|preview|local
    internal   INTEGER NOT NULL DEFAULT 0            -- 1 = link de rede interna: o coletor http pode usar loopback/link-local
);

CREATE TABLE IF NOT EXISTS milestones (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title      TEXT    NOT NULL,
    due_at     TEXT,
    done_at    TEXT
);

-- ------------------------------------------------- observação (append-only)

CREATE TABLE IF NOT EXISTS checks (
    id          INTEGER PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    link_id     INTEGER REFERENCES project_links(id) ON DELETE SET NULL,
    ts          TEXT    NOT NULL,
    ok          INTEGER NOT NULL,
    http_status INTEGER,
    latency_ms  INTEGER,
    CHECK (ok IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_checks_project_ts ON checks(project_id, ts);

CREATE TABLE IF NOT EXISTS certs (
    id         INTEGER PRIMARY KEY,
    host       TEXT    NOT NULL,
    ts         TEXT    NOT NULL,
    not_after  TEXT    NOT NULL,
    days_left  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_certs_host_ts ON certs(host, ts);

CREATE TABLE IF NOT EXISTS deploys (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    ts         TEXT    NOT NULL,
    ref        TEXT,
    source     TEXT,                                 -- manual|ci|hook|job (job = runner, ao concluir um deploy)
    ok         INTEGER NOT NULL,
    note       TEXT,
    env        TEXT,                                 -- homol|prod (NULL = não informado: não gera alerta de publicação)
    commit_sha TEXT,                                 -- commit publicado ([0-9a-f]{7,40}); NULL = o script não informou
    job_id     INTEGER,                              -- job `deploy` que gravou a linha (source = 'job'); uma por job
    CHECK (ok IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_deploys_project_ts ON deploys(project_id, ts);
CREATE UNIQUE INDEX IF NOT EXISTS uq_deploys_job ON deploys(job_id) WHERE job_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS backups (
    id      INTEGER PRIMARY KEY,
    service TEXT    NOT NULL,
    ts      TEXT    NOT NULL,
    path    TEXT,
    size    INTEGER,
    ok      INTEGER NOT NULL,
    CHECK (ok IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_backups_service_ts ON backups(service, ts);

CREATE TABLE IF NOT EXISTS quotas (
    id       INTEGER PRIMARY KEY,
    provider TEXT    NOT NULL,
    window   TEXT    NOT NULL,                       -- daily|weekly|monthly (cota); 1m|30m (rate limit)
    ts       TEXT    NOT NULL,
    used     INTEGER,
    lim      INTEGER,
    reset_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_quotas_provider_ts ON quotas(provider, ts);

-- Estado do git por coleta (uma linha por projeto e coleta; retenção 30 dias).
CREATE TABLE IF NOT EXISTS git_state (
    id             INTEGER PRIMARY KEY,
    project_id     INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    ts             TEXT    NOT NULL,
    ok             INTEGER NOT NULL,
    last_commit_at TEXT,
    dirty          INTEGER,                          -- arquivos alterados (status --porcelain)
    error          TEXT,
    main_commit    TEXT,                             -- commit de refs/heads/main (local, sem fetch); NULL = sem main
    CHECK (ok IN (0, 1))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_git_state_project_ts ON git_state(project_id, ts);

-- Contagem de checkboxes de .todo/*.md: só o estado atual (uma linha por projeto).
CREATE TABLE IF NOT EXISTS todo_state (
    project_id  INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    ts          TEXT    NOT NULL,
    open_count  INTEGER NOT NULL,
    done_count  INTEGER NOT NULL,
    files       INTEGER NOT NULL,
    skipped     INTEGER NOT NULL DEFAULT 0
);

-- Execuções dos coletores: sustenta o selo stale/unknown. `error` leva o erro (ok=0) ou os avisos
-- (ok=1), truncado e sem segredo. `detail` é um JSON curto (docker, notificações).
CREATE TABLE IF NOT EXISTS collector_runs (
    id         INTEGER PRIMARY KEY,
    collector  TEXT    NOT NULL,
    started_at TEXT    NOT NULL,
    ended_at   TEXT,
    ok         INTEGER NOT NULL,
    items      INTEGER NOT NULL DEFAULT 0,
    error      TEXT,
    detail     TEXT,
    CHECK (ok IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_collector_runs_name ON collector_runs(collector, id);

-- Amostras do /snapshot do zlab-dashboard (coletor infra; retenção 30 dias). Valor inválido vira NULL.
CREATE TABLE IF NOT EXISTS infra_samples (
    id            INTEGER PRIMARY KEY,
    ts            TEXT    NOT NULL,
    cpu_percent   REAL,
    mem_percent   REAL,
    disks_json    TEXT,
    services_json TEXT,
    uptime_s      INTEGER,
    ok            INTEGER NOT NULL,
    error         TEXT,
    CHECK (ok IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_infra_samples_ts ON infra_samples(ts);

-- Índice de conhecimento (coletor knowledge): só metadados, nunca o conteúdo do arquivo.
-- O arquivo Markdown versionado é a fonte; esta tabela é cache derivável (ver .docs/conhecimento.md).
-- Colunas doc_id..child_order vêm do front matter do zk (só em kind='doc' com front matter válido; NULL = legado).
CREATE TABLE IF NOT EXISTS knowledge_docs (
    id          INTEGER PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind        TEXT    NOT NULL,                    -- adr|doc|runbook (origem)
    path        TEXT    NOT NULL,                    -- relativo à raiz do projeto, sem '..'
    title       TEXT    NOT NULL,
    mtime       TEXT,
    size        INTEGER,
    seen_at     TEXT    NOT NULL,
    doc_id      TEXT,                                -- id estável do front matter (cockpit.cofre)
    doc_kind    TEXT,                                -- index|guide|reference|decision|runbook|plan
    summary     TEXT,                                -- até 200 caracteres, redigido
    tags_json   TEXT,                                -- lista JSON
    parent_id   TEXT,                                -- doc_id do pai
    status      TEXT,                                -- draft|stable|deprecated
    updated     TEXT,                                -- AAAA-MM-DD
    tokens      INTEGER,                             -- estimativa (bytes / 3,5)
    sha256      TEXT,                                -- hash do arquivo na coleta (conflito na fase 2)
    issues_json TEXT,                                -- problemas do zk validate deste arquivo (até 10)
    child_order INTEGER,                             -- posição entre os irmãos (ordem dos links no pai)
    CHECK (kind IN ('adr', 'doc', 'runbook'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_knowledge_project_path ON knowledge_docs(project_id, path);
CREATE INDEX IF NOT EXISTS idx_knowledge_kind ON knowledge_docs(kind);
CREATE UNIQUE INDEX IF NOT EXISTS idx_knowledge_project_docid
    ON knowledge_docs(project_id, doc_id) WHERE doc_id IS NOT NULL;

-- Mapa de seções (## e ###) de cada doc de .docs/: só título, âncora e tamanho; o texto fica no arquivo.
CREATE TABLE IF NOT EXISTS knowledge_sections (
    id         INTEGER PRIMARY KEY,
    doc_row_id INTEGER NOT NULL REFERENCES knowledge_docs(id) ON DELETE CASCADE,
    ord        INTEGER NOT NULL,
    anchor     TEXT    NOT NULL,
    title      TEXT    NOT NULL,
    level      INTEGER NOT NULL,
    bytes      INTEGER NOT NULL,
    tokens     INTEGER NOT NULL,
    CHECK (level BETWEEN 1 AND 6)
);
CREATE INDEX IF NOT EXISTS idx_knowledge_sections_doc ON knowledge_sections(doc_row_id, ord);

-- ---------------------------------------------------------- bancos de dados

CREATE TABLE IF NOT EXISTS databases (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    label      TEXT    NOT NULL,
    engine     TEXT    NOT NULL DEFAULT 'sqlite', -- sqlite|d1|convex|supabase|postgres|outro
    scope      TEXT    NOT NULL DEFAULT 'local',  -- production|staging|local|dev|test
    path       TEXT,                              -- só para sqlite; caminho absoluto
    role       TEXT,                              -- app|queue|cache|analytics|auth
    critical   INTEGER NOT NULL DEFAULT 0,
    budget_mb  INTEGER,                           -- orçamento de tamanho
    monitor    TEXT    NOT NULL DEFAULT 'full',   -- full|metadata (metadata: só stat do arquivo, nunca abre o banco)
    notes      TEXT,
    created_at TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT    NOT NULL DEFAULT (datetime('now')),
    CHECK (engine IN ('sqlite', 'd1', 'convex', 'supabase', 'postgres', 'outro')),
    CHECK (scope  IN ('production', 'staging', 'local', 'dev', 'test')),
    CHECK (critical IN (0, 1)),
    CHECK (engine <> 'sqlite' OR path IS NOT NULL)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_databases_path
    ON databases(path) WHERE path IS NOT NULL;

CREATE TABLE IF NOT EXISTS db_stats (
    id              INTEGER PRIMARY KEY,
    database_id     INTEGER NOT NULL REFERENCES databases(id) ON DELETE CASCADE,
    ts              TEXT    NOT NULL,
    ok              INTEGER NOT NULL DEFAULT 1,
    error           TEXT,
    size_bytes      INTEGER,
    wal_bytes       INTEGER,
    shm_bytes       INTEGER,
    page_size       INTEGER,
    page_count      INTEGER,
    freelist_count  INTEGER,
    journal_mode    TEXT,
    user_version    INTEGER,
    table_count     INTEGER,
    schema_hash     TEXT,
    last_write_at   TEXT,
    quick_check_ok  INTEGER,
    quick_check_ms  INTEGER,
    quick_check_msg TEXT,
    open_ms         INTEGER,
    CHECK (ok IN (0, 1)),
    CHECK (quick_check_ok IS NULL OR quick_check_ok IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_db_stats_db_ts ON db_stats(database_id, ts);

-- Rede (tarefa 15). Alvos de sonda de saída definidos pelo usuário (nada fixo no código) e as medições.
-- tcp: connect com timeout, sem enviar nada. dns: resolve o nome e mede o tempo. Nunca HTTP, nunca lê conteúdo.
CREATE TABLE IF NOT EXISTS net_targets (
    id         INTEGER PRIMARY KEY,
    label      TEXT    NOT NULL,
    kind       TEXT    NOT NULL,                     -- tcp|dns
    host       TEXT    NOT NULL,                     -- hostname ou IP literal (tcp); só nome (dns)
    port       INTEGER,                              -- 1..65535 para tcp; NULL para dns
    enabled    INTEGER NOT NULL DEFAULT 1,
    created_at TEXT    NOT NULL DEFAULT (datetime('now')),
    CHECK (kind IN ('tcp', 'dns')),
    CHECK (enabled IN (0, 1)),
    CHECK ((kind = 'tcp' AND port BETWEEN 1 AND 65535) OR (kind = 'dns' AND port IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_net_targets ON net_targets(kind, host, COALESCE(port, 0));

-- target_id NULL = linha do Tailscale (campos seguros e reduzidos em `detail`). Apagar o alvo apaga o histórico dele
-- (CASCADE, nunca SET NULL: NULL é o Tailscale).
CREATE TABLE IF NOT EXISTS net_samples (
    id         INTEGER PRIMARY KEY,
    target_id  INTEGER REFERENCES net_targets(id) ON DELETE CASCADE,
    ts         TEXT    NOT NULL,
    ok         INTEGER NOT NULL,
    latency_ms INTEGER,
    error      TEXT,
    detail     TEXT,
    CHECK (ok IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_net_samples_target ON net_samples(target_id, id);
CREATE INDEX IF NOT EXISTS idx_net_samples_ts ON net_samples(ts);

-- Contadores de tráfego por interface (só bytes agregados, a cada 60 s; nenhum IP, peer ou destino).
-- Taxa = diferença entre linhas vizinhas / dt, calculada na leitura (contador que diminui = reinício, ponto descartado).
CREATE TABLE IF NOT EXISTS net_traffic (
    iface    TEXT    NOT NULL,
    ts       TEXT    NOT NULL,
    rx_bytes INTEGER NOT NULL,
    tx_bytes INTEGER NOT NULL,
    PRIMARY KEY (iface, ts),
    CHECK (rx_bytes >= 0 AND tx_bytes >= 0)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_net_traffic_ts ON net_traffic(ts);

CREATE TABLE IF NOT EXISTS agent_runs (
    id            INTEGER PRIMARY KEY,
    project_id    INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    job_id        INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    agent         TEXT    NOT NULL,                  -- claude|codex|gemini|opencode|agy|malice|grok
    model         TEXT,
    task          TEXT,
    status        TEXT    NOT NULL,                  -- queued|running|success|failed|awaiting_approval
    started_at    TEXT    NOT NULL,
    ended_at      TEXT,
    tokens_in     INTEGER,
    tokens_out    INTEGER,
    quota_before  INTEGER,
    quota_after   INTEGER,
    artifact      TEXT,
    error         TEXT
);
CREATE INDEX IF NOT EXISTS idx_agent_runs_project_ts ON agent_runs(project_id, started_at);
CREATE INDEX IF NOT EXISTS idx_agent_runs_status     ON agent_runs(status);

-- ------------------------------------------------------------- ações

CREATE TABLE IF NOT EXISTS jobs (
    id           INTEGER PRIMARY KEY,
    project_id   INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    kind         TEXT    NOT NULL,                   -- run_agent|deploy|restart_service|backup|docs_write
    template_id  TEXT,                               -- modelo fixo do servidor, quando criado pela UI
    summary      TEXT    NOT NULL,
    payload_json TEXT    NOT NULL,                   -- fixado na criação, imutável
    state        TEXT    NOT NULL DEFAULT 'requested',
    requested_by TEXT    NOT NULL,
    requested_at TEXT    NOT NULL DEFAULT (datetime('now')),
    approved_by  TEXT,
    approved_at  TEXT,
    started_at   TEXT,
    ended_at     TEXT,
    exit_code    INTEGER,
    log_path     TEXT,
    error        TEXT,                               -- motivo da falha, redigido e truncado
    confirm_hash TEXT,                               -- sha256 do confirm_token (deploy/restart_service); uso único
    confirm_expires_at TEXT,
    routine_run_id INTEGER,                          -- disparo de rotina que criou o job (NULL = manual)
    heartbeat_at TEXT,                               -- último batimento do runner enquanto `running`
    not_before   TEXT,                               -- agendamento: o runner só pega a partir daqui (UTC)
    report_json  TEXT,                               -- relatório final do agente: feito, não feito, precisa do Hil, git
    CHECK (kind IN ('run_agent', 'deploy', 'restart_service', 'backup', 'docs_write', 'script')),
    CHECK (state IN ('requested', 'approved', 'rejected', 'running', 'done', 'failed', 'expired'))
);
CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state);
CREATE INDEX IF NOT EXISTS idx_jobs_routine_run ON jobs(routine_run_id) WHERE routine_run_id IS NOT NULL;
-- estados finais não voltam atrás (a API só transita por UPDATE ... WHERE state='...').
CREATE TRIGGER IF NOT EXISTS trg_jobs_terminal_state
BEFORE UPDATE OF state ON jobs
WHEN OLD.state IN ('done', 'failed', 'rejected', 'expired') AND NEW.state != OLD.state
BEGIN
    SELECT RAISE(ABORT, 'job em estado final não muda de estado');
END;
-- payload e kind são imutáveis depois da criação (a API também não tem rota de edição).
CREATE TRIGGER IF NOT EXISTS trg_jobs_payload_immutable
BEFORE UPDATE OF payload_json, kind ON jobs
BEGIN
    SELECT RAISE(ABORT, 'payload e kind do job são imutáveis');
END;

-- Gestão dos docs (fase 2): mudança proposta pelo hil (sessão local) em `.docs/` de um repositório gravável.
-- Cada mudança gera um job `docs_write` (payload {change_id, plan_sha256}); o executor z-cockpit-docs-writer grava,
-- refaz o _index.json e faz o commit. `ops_json` guarda só metadados (op, caminhos, sha256 antes/depois, bytes, id);
-- `content_json` guarda o conteúdo proposto SÓ enquanto a mudança está aberta e é apagado no estado final. Sem FK
-- para projeto e job: o histórico sobrevive (como alerts). Plano e alvo são imutáveis (triggers abaixo).
CREATE TABLE IF NOT EXISTS knowledge_changes (
    id            INTEGER PRIMARY KEY,
    project_id    INTEGER NOT NULL,
    project_slug  TEXT    NOT NULL,
    repo_path     TEXT    NOT NULL,                  -- pasta real validada no pedido; o executor exige a mesma
    reason        TEXT    NOT NULL,                  -- motivo curto, redigido
    ops_json      TEXT    NOT NULL,                  -- metadados das operações (sem conteúdo)
    content_json  TEXT,                              -- conteúdos (lista alinhada a ops_json); NULL no estado final
    plan_sha256   TEXT    NOT NULL,                  -- sha256 de ops + conteúdos; vai no payload do job
    warnings_json TEXT,                              -- avisos do zk no pedido (sem conteúdo)
    state         TEXT    NOT NULL DEFAULT 'proposed',
    requested_by  TEXT    NOT NULL,
    requested_at  TEXT    NOT NULL,
    decided_by    TEXT,
    decided_at    TEXT,
    job_id        INTEGER,
    applied_at    TEXT,
    commit_sha    TEXT,
    result_code   TEXT,                              -- conflito|validacao|sujo|repositorio|git|interno (falha)
    error         TEXT,                              -- redigido, até 500
    CHECK (state IN ('proposed', 'approved', 'rejected', 'expired', 'applied', 'failed'))
);
CREATE INDEX IF NOT EXISTS idx_knowledge_changes_state ON knowledge_changes(state, project_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_changes_job ON knowledge_changes(job_id);
CREATE TRIGGER IF NOT EXISTS trg_knowledge_changes_immutable
BEFORE UPDATE OF project_id, project_slug, repo_path, reason, ops_json, plan_sha256, requested_by, requested_at
ON knowledge_changes
BEGIN
    SELECT RAISE(ABORT, 'plano, alvo e autoria da mudança de docs são imutáveis');
END;
CREATE TRIGGER IF NOT EXISTS trg_knowledge_changes_content_purge_only
BEFORE UPDATE OF content_json ON knowledge_changes
WHEN NEW.content_json IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'conteúdo da mudança de docs só pode ser apagado');
END;
CREATE TRIGGER IF NOT EXISTS trg_knowledge_changes_job_once
BEFORE UPDATE OF job_id ON knowledge_changes
WHEN OLD.job_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'job da mudança de docs é fixado uma vez');
END;
CREATE TRIGGER IF NOT EXISTS trg_knowledge_changes_terminal
BEFORE UPDATE OF state ON knowledge_changes
WHEN OLD.state IN ('rejected', 'expired', 'applied', 'failed') AND NEW.state != OLD.state
BEGIN
    SELECT RAISE(ABORT, 'mudança de docs em estado final não muda de estado');
END;

-- Pedido de coleta sob demanda (/api/sync, /api/databases/{id}/check).
-- O handler HTTP só grava a linha; o timer de coletores executa e registra o resultado.
CREATE TABLE IF NOT EXISTS collect_requests (
    id           INTEGER PRIMARY KEY,
    collector    TEXT    NOT NULL,                   -- all|git|http|tls|docker|todo|adr|quotas|backups|infra|knowledge|sqlite|notificacoes|rede|vault|ninerouter
    database_id  INTEGER REFERENCES databases(id) ON DELETE CASCADE, -- só para sqlite
    net_target_id INTEGER REFERENCES net_targets(id) ON DELETE CASCADE, -- só para rede (check de um alvo)
    requested_by TEXT    NOT NULL,
    requested_at TEXT    NOT NULL DEFAULT (datetime('now')),
    state        TEXT    NOT NULL DEFAULT 'requested',
    started_at   TEXT,
    ended_at     TEXT,
    error        TEXT,
    CHECK (state IN ('requested', 'running', 'done', 'failed'))
);
CREATE INDEX IF NOT EXISTS idx_collect_requests_state ON collect_requests(state);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    ts          TEXT    NOT NULL DEFAULT (datetime('now')),
    kind        TEXT    NOT NULL,                    -- incident|decision|note|alert
    severity    TEXT    NOT NULL DEFAULT 'info',     -- info|warning|critical
    body        TEXT    NOT NULL,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_project_ts ON events(project_id, ts);
CREATE INDEX IF NOT EXISTS idx_events_severity   ON events(severity, resolved_at);

-- --------------------------------------------------------- conhecimento

CREATE TABLE IF NOT EXISTS decisions (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    path       TEXT    NOT NULL,                     -- docs/adr/001-....md
    title      TEXT    NOT NULL,
    decided_at TEXT
);
-- path é relativo ao repositório: único por projeto, não globalmente
CREATE UNIQUE INDEX IF NOT EXISTS idx_decisions_project_path ON decisions(project_id, path);

-- ---------------------------------------------------------------- cofre

-- Espelho de metadados do zvault (fase 3). Nunca guarda valor, cifrado ou não.
-- Escrito só pelo coletor `vault` (operação `meta` do broker); `ref` é o caminho lógico z-vault://<ns>/<env>/<KEY>.
-- last_rotated_at = última troca do valor (set ou rotate); last_used_at = último `get` no cofre.
CREATE TABLE IF NOT EXISTS secrets (
    id              INTEGER PRIMARY KEY,
    project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    env             TEXT    NOT NULL,                -- dev|homol|prod
    key             TEXT    NOT NULL,                -- STRIPE_SECRET_KEY
    provider        TEXT    NOT NULL DEFAULT 'zvault',
    ref             TEXT,                            -- z-vault://devotio/prod/STRIPE_SECRET_KEY
    sensitivity     TEXT    NOT NULL DEFAULT 'secret',
    required        INTEGER NOT NULL DEFAULT 1,
    rotate_days     INTEGER,
    last_rotated_at TEXT,
    last_seen_at    TEXT,
    last_used_at    TEXT,
    present         INTEGER,                         -- 1|0|NULL (desconhecido)
    notes           TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (project_id, env, key),
    CHECK (env IN ('dev', 'homol', 'prod')),
    CHECK (provider IN ('zvault', 'bitwarden', 'envfile', 'manual')),
    CHECK (sensitivity IN ('secret', 'config', 'public')),
    CHECK (required IN (0, 1)),
    CHECK (present IS NULL OR present IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_secrets_project_env ON secrets(project_id, env);

CREATE TABLE IF NOT EXISTS secret_access (
    id        INTEGER PRIMARY KEY,
    secret_id INTEGER NOT NULL REFERENCES secrets(id) ON DELETE CASCADE,
    ts        TEXT    NOT NULL DEFAULT (datetime('now')),
    actor     TEXT    NOT NULL,
    action    TEXT    NOT NULL,                      -- reveal|copy|check|create|delete (rotação só na CLI do zvault)
    result    TEXT    NOT NULL,                      -- ok|denied|error
    CHECK (action IN ('reveal', 'copy', 'check', 'create', 'delete')),
    CHECK (result IN ('ok', 'denied', 'error'))
);
CREATE INDEX IF NOT EXISTS idx_secret_access_secret_ts ON secret_access(secret_id, ts);

-- ---------------------------------------------------------------- preferências de tela

-- Preferências pequenas da UI, guardadas no servidor (valem em qualquer navegador/PWA).
-- Só chaves da allowlist de server/app.py são aceitas; o conteúdo das telas continua calculado.
CREATE TABLE IF NOT EXISTS ui_settings (
    key        TEXT PRIMARY KEY,                    -- ex.: today_layout
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------- cérebro de tarefas

-- Agentes que consultam e, com concessão, escrevem tarefas. Só o hash do token é guardado.
CREATE TABLE IF NOT EXISTS agents (
    id          INTEGER PRIMARY KEY,
    slug        TEXT    NOT NULL UNIQUE,             -- ex.: claude-code, codex, hermes
    name        TEXT    NOT NULL,
    token_hash  TEXT    NOT NULL,                    -- sha256 do token; o token nunca entra no banco
    ssh_key_ref TEXT,                                -- nome da chave no ssh-agent do usuário; o material nunca entra no banco
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    revoked_at  TEXT                                 -- NULL = ativo
);

-- Concessão de escrita, sempre dada pelo Hil e revogável.
-- scope 'projetos': project_id = um projeto, ou NULL = todos os projetos.
-- scope 'servidor': tarefas genéricas do host (project_id NULL). Separada de "todos os projetos".
-- actions: JSON com as ações liberadas, entre "criar", "concluir" e "editar".
--          Sem "criar", o agente só propõe. Padrão: nenhuma ação.
-- Uma concessão ativa por agente, escopo e alcance.
CREATE TABLE IF NOT EXISTS agent_grants (
    id          INTEGER PRIMARY KEY,
    agent_id    INTEGER NOT NULL REFERENCES agents(id),
    project_id  INTEGER REFERENCES projects(id),     -- NULL = todos os projetos (ou servidor)
    granted_by  TEXT    NOT NULL,
    granted_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    revoked_at  TEXT,
    scope       TEXT    NOT NULL DEFAULT 'projetos', -- projetos|servidor
    actions     TEXT    NOT NULL DEFAULT '[]'         -- JSON: ["criar","concluir","editar"]
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_grant_active_scope
    ON agent_grants(agent_id, scope, COALESCE(project_id, 0)) WHERE revoked_at IS NULL;

-- Permissão de execução por agente (tarefa 40). Separada de agent_grants (que é escrita de tarefas).
-- Com permissão vigente (auto_run=1, não revogada, não vencida e dentro dos limites), o job de
-- despacho nasce 'approved' com approved_by = 'permissão:<agente>'. Fora dela, nasce 'requested'.
-- Todo limite é opcional: NULL = sem limite. Só o humano hil (sessão local própria) escreve aqui.
-- Trocar a permissão revoga a linha ativa e grava outra (o histórico fica na tabela).
CREATE TABLE IF NOT EXISTS agent_run_grants (
    id              INTEGER PRIMARY KEY,
    agent           TEXT    NOT NULL,                -- slug da lista fechada de execução (jobs_core.AGENTS)
    auto_run        INTEGER NOT NULL DEFAULT 0,      -- 0 = não roda sozinho (padrão)
    tiers_json      TEXT,                            -- JSON ["light","heavy"] ou NULL = qualquer
    repos_json      TEXT,                            -- JSON [slug, ...] ou NULL = qualquer sob COCKPIT_REPOS_BASE
    daily_limit     INTEGER,                         -- jobs pré-aprovados por dia UTC, ou NULL = sem limite
    expires_at      TEXT,                            -- ISO UTC, ou NULL = até revogar
    allow_sensitive INTEGER NOT NULL DEFAULT 0,      -- 1 = cobre também tarefas de segurança/deploy/cofre
    granted_by      TEXT    NOT NULL,
    granted_at      TEXT    NOT NULL,
    revoked_at      TEXT,
    revoked_by      TEXT,
    CHECK (auto_run IN (0, 1)),
    CHECK (allow_sensitive IN (0, 1)),
    CHECK (daily_limit IS NULL OR daily_limit >= 1)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_run_grant_active ON agent_run_grants(agent) WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_jobs_approved_by ON jobs(approved_by, approved_at);

-- Tarefa de um projeto. O código (ex.: '08') identifica a tarefa dentro do projeto.
CREATE TABLE IF NOT EXISTS tasks (
    id            INTEGER PRIMARY KEY,
    scope         TEXT    NOT NULL DEFAULT 'projeto', -- servidor (genérica, do host) | projeto (dentro de um projeto)
    project_id    INTEGER REFERENCES projects(id) ON DELETE CASCADE,  -- obrigatório só no escopo projeto
    code          TEXT    NOT NULL,                  -- '01', '08', ... (único dentro do escopo)
    title         TEXT    NOT NULL,
    status        TEXT    NOT NULL DEFAULT 'aberta', -- proposta|aberta|em_andamento|feita|descartada
    priority      TEXT,                              -- alta|media|baixa (NULL = não definida)
    body          TEXT    NOT NULL DEFAULT '',       -- objetivo e checklist em markdown
    depends_on    TEXT,                              -- JSON: lista de códigos do mesmo projeto
    proposed_by   TEXT,                              -- agente que propôs (NULL = Hil)
    origin        TEXT,                              -- import:<arquivo> ou manual
    source_hash   TEXT,                              -- hash do arquivo de origem (importação)
    created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    completed_at  TEXT,
    kind          TEXT    NOT NULL DEFAULT 'tarefa', -- tarefa | complexa (tem subtarefas em sequência) | recorrente (ligada a uma rotina)
    parent_id     INTEGER REFERENCES tasks(id) ON DELETE CASCADE, -- subtarefa: id da tarefa complexa (um nível só)
    routine_id    INTEGER REFERENCES routines(id) ON DELETE SET NULL, -- recorrente: a rotina (cron) que a dispara
    assigned_to   TEXT,                              -- responsável: agente de jobs_core.AGENTS ou agents.slug ativo (sem FK); NULL = sem responsável
    awaiting_mode       TEXT,                        -- NULL | 'handoff' | 'retomar' quando status = 'aguardando'
    delegated_from_id   INTEGER REFERENCES tasks(id) ON DELETE SET NULL, -- tarefa que delegou esta
    delegated_by_job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,  -- job que criou esta delegação
    unlocked_at         TEXT,                        -- UTC em que saiu de 'aguardando' para retomada
    CHECK (status IN ('proposta', 'aberta', 'aguardando', 'em_andamento', 'feita', 'descartada')),
    CHECK (awaiting_mode IS NULL OR awaiting_mode IN ('handoff', 'retomar')),
    CHECK (priority IS NULL OR priority IN ('alta', 'media', 'baixa')),
    CHECK (scope IN ('servidor', 'projeto')),
    CHECK (kind IN ('tarefa', 'complexa', 'recorrente')),
    CHECK ((scope = 'projeto' AND project_id IS NOT NULL) OR (scope = 'servidor' AND project_id IS NULL))
);
-- Código único dentro do escopo: por projeto, ou entre as tarefas de servidor.
CREATE UNIQUE INDEX IF NOT EXISTS uq_tasks_projeto ON tasks(project_id, code) WHERE scope = 'projeto';
CREATE UNIQUE INDEX IF NOT EXISTS uq_tasks_servidor ON tasks(code) WHERE scope = 'servidor';
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(scope, project_id, status);
CREATE INDEX IF NOT EXISTS idx_tasks_assigned ON tasks(assigned_to, status);
CREATE INDEX IF NOT EXISTS idx_tasks_parent ON tasks(parent_id);
CREATE INDEX IF NOT EXISTS idx_tasks_delegated_from ON tasks(delegated_from_id);
CREATE INDEX IF NOT EXISTS idx_tasks_delegated_job ON tasks(delegated_by_job_id);

-- Auditoria. Não usa cascata: o histórico continua mesmo se a tarefa for apagada.
CREATE TABLE IF NOT EXISTS task_events (
    id          INTEGER PRIMARY KEY,
    task_id     INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    task_ref    TEXT    NOT NULL,                    -- 'projeto#código', guardado mesmo sem a tarefa
    actor       TEXT    NOT NULL,                    -- 'hil', slug do agente ou 'import'
    action      TEXT    NOT NULL,                    -- create|propose|approve|update|complete|discard|delete|import
    detail_json TEXT,
    ts          TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_task_events_ref ON task_events(task_ref, ts);

-- ---------------------------------------------------------------- memória de mudanças por projeto

-- Um registro por mudança relevante: merge na main, push, publicação em homol ou prod.
-- Campos fixos para comparar entradas. Entradas antigas são resumidas (summary_id).
CREATE TABLE IF NOT EXISTS project_changes (
    id            INTEGER PRIMARY KEY,
    project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    occurred_at   TEXT    NOT NULL,                  -- data da mudança (ISO 8601)
    env           TEXT    NOT NULL,                  -- repo|homol|prod
    kind          TEXT    NOT NULL,                  -- merge|push|deploy|outro
    ref           TEXT,                              -- commit, tag ou versão
    what_changed  TEXT    NOT NULL,
    why           TEXT,
    files         TEXT,                              -- principais arquivos, separados por vírgula
    verification  TEXT,                              -- como foi verificado
    pending       TEXT,                              -- o que ficou em aberto
    actor         TEXT    NOT NULL,                  -- slug do agente ou 'hil'
    recorded_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    summary_id    INTEGER REFERENCES project_memory_summaries(id),  -- NULL = ainda completa
    CHECK (env IN ('repo', 'homol', 'prod')),
    CHECK (kind IN ('merge', 'push', 'deploy', 'outro'))
);
CREATE INDEX IF NOT EXISTS idx_project_changes_project ON project_changes(project_id, occurred_at);

-- Resumo rolante: condensa registros antigos. Os recentes continuam completos.
CREATE TABLE IF NOT EXISTS project_memory_summaries (
    id           INTEGER PRIMARY KEY,
    project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    covers_from  TEXT    NOT NULL,                   -- primeira data coberta
    covers_to    TEXT    NOT NULL,                   -- última data coberta
    covers_count INTEGER NOT NULL,                   -- quantos registros foram resumidos
    body         TEXT    NOT NULL,
    created_by   TEXT    NOT NULL,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- Onde o projeto está e como o agente o acessa. A chave não fica aqui: ela pertence ao agente
-- (agents.ssh_key_ref) e a concessão por projeto decide se ela pode ser usada.
CREATE TABLE IF NOT EXISTS project_access (
    project_id     INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    local_path     TEXT    NOT NULL,                 -- pasta do projeto no servidor
    git_remote     TEXT,                             -- URL do origin; NULL = sem remote
    default_branch TEXT    NOT NULL DEFAULT 'main',  -- branch de referência, não a branch atual
    is_git         INTEGER NOT NULL DEFAULT 1,
    updated_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    CHECK (is_git IN (0, 1))
);

-- ---------------------------------------------------------------- rotinas, portão e eventos (plano 09, fase 1)

-- As tabelas antigas `schedules` e `alerts` (vazias, sem uso) são descartadas por server/db.py (só se vazias e no
-- formato antigo; `alerts` antiga com dado vira `alerts_legacy_v1`). `alerts` volta, com outro formato, na fase 2.

-- Rotina: tudo que roda sem o Hil clicar. Nunca executa nada: o tick cria jobs pelo caminho de sempre.
-- Escrita só pelo humano hil com sessão local. Apagar = soft delete (o histórico de disparos fica).
CREATE TABLE IF NOT EXISTS routines (
    id                    INTEGER PRIMARY KEY,
    name                  TEXT    NOT NULL,          -- [a-z0-9][a-z0-9_-]{1,59}; único entre as não apagadas
    description           TEXT    NOT NULL DEFAULT '',
    owner                 TEXT    NOT NULL DEFAULT 'servidor', -- servidor | agente de jobs_core.AGENTS
    trigger_kind          TEXT    NOT NULL,          -- cron|intervalo|evento (evento: só modelado)
    trigger_expr          TEXT    NOT NULL,          -- cron: 5 campos; intervalo: minutos; evento: tipo do evento
    timezone              TEXT    NOT NULL DEFAULT 'America/Sao_Paulo', -- fuso do cron e do limite do dia
    action_kind           TEXT    NOT NULL,          -- vocabulário fechado (server/routines.py:ACTIONS)
    action_params_json    TEXT    NOT NULL DEFAULT '{}',
    enabled               INTEGER NOT NULL DEFAULT 1,
    paused_at             TEXT,                      -- pausada (pelo hil ou pelo portão); só o hil retoma
    paused_by             TEXT,
    paused_reason         TEXT,
    fail_streak           INTEGER NOT NULL DEFAULT 0, -- falhas finais seguidas (regra pausa_por_falha)
    next_due_at           TEXT,                      -- próximo disparo (UTC); NULL = evento
    last_due_at           TEXT,
    max_retries           INTEGER,                   -- NULL = padrão global (routine_settings)
    retry_delays_json     TEXT,                      -- NULL = padrão global
    heartbeat_timeout_min INTEGER,                   -- NULL = padrão global
    created_by            TEXT    NOT NULL,
    created_at            TEXT    NOT NULL,
    updated_at            TEXT    NOT NULL,
    deleted_at            TEXT,
    CHECK (trigger_kind IN ('cron', 'intervalo', 'evento')),
    CHECK (action_kind IN ('despachar_tarefas', 'resumo_diario', 'rodar_agente', 'script_zcron', 'coletor')),
    CHECK (enabled IN (0, 1)),
    CHECK (max_retries IS NULL OR max_retries BETWEEN 0 AND 3),
    CHECK (heartbeat_timeout_min IS NULL OR heartbeat_timeout_min BETWEEN 1 AND 1440)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_routines_name ON routines(name) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_routines_due ON routines(next_due_at) WHERE deleted_at IS NULL;

-- Disparo: cada vez que uma rotina venceu (ou uma nova tentativa), tendo rodado ou não.
-- UNIQUE(routine_id, scheduled_for, attempt): dois ticks ao mesmo tempo não criam o mesmo disparo.
CREATE TABLE IF NOT EXISTS routine_runs (
    id            INTEGER PRIMARY KEY,
    routine_id    INTEGER NOT NULL REFERENCES routines(id),
    scheduled_for TEXT    NOT NULL,                  -- horário do gatilho (UTC)
    attempt       INTEGER NOT NULL DEFAULT 1,        -- 1 = disparo; 2..4 = novas tentativas
    state         TEXT    NOT NULL,                  -- processando|pendente|aguardando|concluido|falhou|pulado|so_aviso|cancelado
    decision      TEXT,                              -- passou|fila|pulou|so_avisar
    reason        TEXT,                              -- motivo em português (redigido)
    failure_kind  TEXT,                              -- transitoria|cota|permanente|timeout
    job_id        INTEGER,                           -- ação de job único (aguardando o resultado)
    not_before    TEXT,                              -- nova tentativa agendada
    local_day     TEXT,                              -- dia no fuso da rotina em que o portão decidiu
    counted       INTEGER NOT NULL DEFAULT 0,        -- 1 = conta no limite do dia (passou ou fila)
    result_json   TEXT,
    created_at    TEXT    NOT NULL,
    started_at    TEXT,
    ended_at      TEXT,
    UNIQUE (routine_id, scheduled_for, attempt),
    CHECK (state IN ('processando', 'pendente', 'aguardando', 'concluido', 'falhou', 'pulado', 'so_aviso', 'cancelado')),
    CHECK (decision IS NULL OR decision IN ('passou', 'fila', 'pulou', 'so_avisar')),
    CHECK (failure_kind IS NULL OR failure_kind IN ('transitoria', 'cota', 'permanente', 'timeout')),
    CHECK (attempt BETWEEN 1 AND 4),
    CHECK (counted IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_routine_runs_state ON routine_runs(state, not_before);
CREATE INDEX IF NOT EXISTS idx_routine_runs_day ON routine_runs(routine_id, local_day, counted);

-- Regras de execução (portão). routine_id NULL = global; a regra da rotina substitui a global do mesmo tipo.
-- Tipo e parâmetros validados em server/gate.py; lixo no banco = o portão pula (falha fechada).
CREATE TABLE IF NOT EXISTS gate_rules (
    id          INTEGER PRIMARY KEY,
    routine_id  INTEGER REFERENCES routines(id),
    kind        TEXT    NOT NULL,                    -- janela|uma_por_vez|limite_dia|aprovacao|recursos|pausa_por_falha|sensivel|so_avisar
    params_json TEXT    NOT NULL DEFAULT '{}',
    enabled     INTEGER NOT NULL DEFAULT 1,
    created_by  TEXT    NOT NULL,
    created_at  TEXT    NOT NULL,
    updated_by  TEXT,
    updated_at  TEXT    NOT NULL,
    CHECK (enabled IN (0, 1))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_gate_rules_scope ON gate_rules(COALESCE(routine_id, 0), kind);

-- Padrões globais das rotinas (concorrência, timeout sem batimento, tentativas). Chaves fechadas; valor
-- inválido no banco = padrão do código (server/routines.py:DEFAULT_SETTINGS).
CREATE TABLE IF NOT EXISTS routine_settings (
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Espinha da automação: cada passo grava um evento. Só INSERT: sem FK (nada de SET NULL/CASCADE), UPDATE
-- recusado sempre e DELETE só depois da retenção (90 dias). detail_json já vem redigido de segredos.
CREATE TABLE IF NOT EXISTS pipeline_events (
    id          INTEGER PRIMARY KEY,
    ts          TEXT    NOT NULL,
    kind        TEXT    NOT NULL,                    -- lista fechada em server/routines.py:EVENT_KINDS
    severity    TEXT    NOT NULL DEFAULT 'info',     -- info|aviso|critico
    message     TEXT    NOT NULL,                    -- português, redigido, até 500 caracteres
    routine_id  INTEGER,
    run_id      INTEGER,
    job_id      INTEGER,
    agent       TEXT,
    detail_json TEXT,
    CHECK (severity IN ('info', 'aviso', 'critico'))
);
CREATE INDEX IF NOT EXISTS idx_pipeline_events_routine ON pipeline_events(routine_id, id);
CREATE INDEX IF NOT EXISTS idx_pipeline_events_kind ON pipeline_events(kind, id);
CREATE INDEX IF NOT EXISTS idx_pipeline_events_ts ON pipeline_events(ts);
CREATE TRIGGER IF NOT EXISTS trg_pipeline_events_no_update
BEFORE UPDATE ON pipeline_events
BEGIN
    SELECT RAISE(ABORT, 'pipeline_events é só de acréscimo');
END;
CREATE TRIGGER IF NOT EXISTS trg_pipeline_events_retention_only
BEFORE DELETE ON pipeline_events
WHEN julianday(OLD.ts) IS NULL OR julianday(OLD.ts) > julianday('now', '-90 days')
BEGIN
    SELECT RAISE(ABORT, 'pipeline_events: só a retenção (mais de 90 dias) apaga');
END;

-- ---------------------------------------------------------------- alertas, canais e entregas (plano 09, fase 2)

-- Alerta: um por TRANSIÇÃO ("passou a falhar" abre; "voltou ao normal" resolve). Dedupe por `fingerprint`: no
-- máximo um alerta vivo (aberto ou reconhecido) por fingerprint; voltar depois de resolvido = linha nova.
-- `summary` é texto curto de modelo fixo, redigido: nunca segredo nem texto livre de atacante (ex.: usuário de
-- login). `oneshot` = evento único (publicação concluída, resumo diário): nasce resolvido, mas é entregue.
-- Dispensado: some do sininho; apagado 90 dias depois (server.collect, retenção). Sem FK para rotina/job/projeto:
-- o histórico sobrevive a apagar a origem.
CREATE TABLE IF NOT EXISTS alerts (
    id               INTEGER PRIMARY KEY,
    fingerprint      TEXT    NOT NULL,                -- <detector>:<chave>, estável
    source           TEXT    NOT NULL,                -- detector que abriu (server/alert_detectors.py)
    kind             TEXT    NOT NULL,                -- tipo do catálogo (ex.: rotina.falhou)
    severity         TEXT    NOT NULL,                -- info|aviso|critico
    state            TEXT    NOT NULL DEFAULT 'aberto', -- aberto|reconhecido|resolvido
    summary          TEXT    NOT NULL,                -- português, redigido, até 300
    detail_json      TEXT,                            -- redigido, até 4000
    count            INTEGER NOT NULL DEFAULT 1,      -- ocorrências enquanto vivo
    oneshot          INTEGER NOT NULL DEFAULT 0,
    resolve_on_ack   INTEGER NOT NULL DEFAULT 0,      -- "Ciente" resolve (ex.: segurança)
    first_at         TEXT    NOT NULL,
    last_at          TEXT    NOT NULL,
    resolved_at      TEXT,
    resolved_reason  TEXT,
    acked_at         TEXT,
    acked_by         TEXT,
    dismissed_at     TEXT,
    dismissed_by     TEXT,
    last_notified_at TEXT,                            -- base do reaviso
    reminders        INTEGER NOT NULL DEFAULT 0,      -- reavisos já feitos
    routine_id       INTEGER,
    job_id           INTEGER,
    project          TEXT,                            -- slug
    agent            TEXT,
    task_id          INTEGER,                         -- tarefa aberta por "Chamar agente"; sem FK
    CHECK (severity IN ('info', 'aviso', 'critico')),
    CHECK (state IN ('aberto', 'reconhecido', 'resolvido')),
    CHECK (oneshot IN (0, 1)),
    CHECK (resolve_on_ack IN (0, 1)),
    CHECK (count >= 1)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_alerts_live ON alerts(fingerprint) WHERE state IN ('aberto', 'reconhecido');
CREATE INDEX IF NOT EXISTS idx_alerts_state ON alerts(state, severity);
CREATE INDEX IF NOT EXISTS idx_alerts_source ON alerts(source, state);
CREATE INDEX IF NOT EXISTS idx_alerts_dismissed ON alerts(dismissed_at) WHERE dismissed_at IS NOT NULL;

-- Canal: sininho (sempre existe, não apaga, não desliga), telegram e email (cadastrados pelo hil, nascem desligados).
-- `secret_ref` = referência no cofre (z-vault://<ns>/<env>/<CHAVE>); o segredo NUNCA entra no banco. `config_json`
-- só tem campos não secretos validados por tipo (chat_id, endereços, host SMTP).
CREATE TABLE IF NOT EXISTS channels (
    id          INTEGER PRIMARY KEY,
    kind        TEXT    NOT NULL,                     -- sininho|telegram|email
    name        TEXT    NOT NULL UNIQUE,
    enabled     INTEGER NOT NULL DEFAULT 0,
    config_json TEXT    NOT NULL DEFAULT '{}',
    secret_ref  TEXT,
    created_by  TEXT    NOT NULL,
    created_at  TEXT    NOT NULL,
    updated_by  TEXT,
    updated_at  TEXT    NOT NULL,
    CHECK (kind IN ('sininho', 'telegram', 'email')),
    CHECK (enabled IN (0, 1)),
    CHECK (kind = 'sininho' OR secret_ref IS NOT NULL)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_channels_sininho ON channels(kind) WHERE kind = 'sininho';
INSERT OR IGNORE INTO channels (id, kind, name, enabled, config_json, created_by, created_at, updated_at)
    VALUES (1, 'sininho', 'sininho', 1, '{}', 'sistema', strftime('%Y-%m-%dT%H:%M:%SZ', 'now'),
            strftime('%Y-%m-%dT%H:%M:%SZ', 'now'));
CREATE TRIGGER IF NOT EXISTS trg_channels_sininho_no_delete
BEFORE DELETE ON channels WHEN OLD.kind = 'sininho'
BEGIN
    SELECT RAISE(ABORT, 'o sininho não pode ser apagado');
END;
CREATE TRIGGER IF NOT EXISTS trg_channels_sininho_always_on
BEFORE UPDATE ON channels WHEN OLD.kind = 'sininho' AND (NEW.enabled != 1 OR NEW.kind != 'sininho')
BEGIN
    SELECT RAISE(ABORT, 'o sininho não pode ser desligado');
END;

-- Entrega: um envio de um alerta por um canal. ÚNICO por par (alerta, canal): nunca dois envios do mesmo aviso.
-- O reaviso rearma a MESMA linha (`round` + 1); nunca cria entrega para outro canal (sem escalada).
-- `claimed_at`/`claim_id`: reserva do enviador (dois enviadores não mandam a mesma rodada); reserva vencida após
-- 5 min volta a valer. `error` é categoria fixa e redigida, nunca texto de exceção com URL ou token.
CREATE TABLE IF NOT EXISTS deliveries (
    id              INTEGER PRIMARY KEY,
    alert_id        INTEGER NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    channel_id      INTEGER NOT NULL REFERENCES channels(id),
    state           TEXT    NOT NULL DEFAULT 'pendente', -- pendente|enviada|falhou|pulada
    round           INTEGER NOT NULL DEFAULT 1,          -- 1 = aviso; 2.. = reavisos
    attempts        INTEGER NOT NULL DEFAULT 0,          -- tentativas na rodada
    next_attempt_at TEXT,                                -- não antes de (silêncio noturno, nova tentativa)
    claimed_at      TEXT,
    claim_id        TEXT,
    sent_at         TEXT,
    error           TEXT,
    reason          TEXT,                                -- motivo de pulada (português)
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL,
    UNIQUE (alert_id, channel_id),
    CHECK (state IN ('pendente', 'enviada', 'falhou', 'pulada')),
    CHECK (round >= 1),
    CHECK (attempts >= 0)
);
CREATE INDEX IF NOT EXISTS idx_deliveries_state ON deliveries(state, next_attempt_at);

-- Regra de aviso: quando um alerta vai para quais canais. Casa por severidade, tipo (exato ou prefixo `x.*`),
-- rotina, agente e projeto (NULL = qualquer). Vence a mais específica (mais campos preenchidos; empate: menor id).
-- Sem regra que case: padrão global do código por severidade/tipo (ver server/alerts.py:default_channel_kinds).
CREATE TABLE IF NOT EXISTS notify_rules (
    id            INTEGER PRIMARY KEY,
    name          TEXT    NOT NULL DEFAULT '',
    severity      TEXT,
    kind          TEXT,
    routine_id    INTEGER,
    agent         TEXT,
    project       TEXT,
    channels_json TEXT    NOT NULL DEFAULT '[]',          -- ids de canal; [] = só histórico
    enabled       INTEGER NOT NULL DEFAULT 1,
    created_by    TEXT    NOT NULL,
    created_at    TEXT    NOT NULL,
    updated_by    TEXT,
    updated_at    TEXT    NOT NULL,
    CHECK (severity IS NULL OR severity IN ('info', 'aviso', 'critico')),
    CHECK (enabled IN (0, 1))
);

-- Configuração dos alertas (chaves fechadas, valor JSON validado; inválido no banco = padrão do código):
-- reaviso, silêncio noturno, silêncios temporários, janelas e faixa de cota, contas por provedor, prazos.
CREATE TABLE IF NOT EXISTS alert_settings (
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Estado interno do motor (chave/valor): batimento do tick (`tick_last_at`, último tick bem-sucedido) e cursores
-- de consumo dos alertas (`cursor:pipeline_events`, `cursor:deploys`, `cursor:deploys_backup`,
-- `cursor:project_changes`). Uma linha por chave.
CREATE TABLE IF NOT EXISTS engine_state (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
-- Cursores nascem no fim do que já existe quando a tabela aparece (o sininho começa vazio: nada de histórico).
-- INSERT OR IGNORE: rodar a migração de novo não mexe num cursor que já anda.
INSERT OR IGNORE INTO engine_state (key, value, updated_at)
    SELECT 'cursor:pipeline_events', COALESCE(MAX(id), 0), strftime('%Y-%m-%dT%H:%M:%SZ', 'now') FROM pipeline_events;
INSERT OR IGNORE INTO engine_state (key, value, updated_at)
    SELECT 'cursor:deploys', COALESCE(MAX(id), 0), strftime('%Y-%m-%dT%H:%M:%SZ', 'now') FROM deploys;
INSERT OR IGNORE INTO engine_state (key, value, updated_at)
    SELECT 'cursor:deploys_backup', COALESCE(MAX(id), 0), strftime('%Y-%m-%dT%H:%M:%SZ', 'now') FROM deploys;
INSERT OR IGNORE INTO engine_state (key, value, updated_at)
    SELECT 'cursor:project_changes', COALESCE(MAX(id), 0), strftime('%Y-%m-%dT%H:%M:%SZ', 'now') FROM project_changes;

-- ---------------------------------------------------------------- autenticação (provedor local)

-- Usuários humanos do provedor `local`. Só o hash scrypt fica no banco; a senha nunca.
-- Gerenciados pela CLI (python -m server.auth.cli); não há rota HTTP para criar usuário.
CREATE TABLE IF NOT EXISTS users (
    username    TEXT PRIMARY KEY,
    scrypt_hash TEXT NOT NULL,                       -- scrypt$log2n$r$p$salt_b64$hash_b64
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    disabled_at TEXT                                 -- NULL = ativo
);

-- Sessões do cookie zc_session. id_hash = sha256 do token; o token nunca entra no banco.
CREATE TABLE IF NOT EXISTS sessions (
    id_hash      TEXT PRIMARY KEY,
    username     TEXT NOT NULL REFERENCES users(username),
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,                      -- deslizante (12h), limitado a created_at + 7 dias
    last_seen_at TEXT NOT NULL,
    ip           TEXT,
    user_agent   TEXT,
    revoked_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(username);

-- Tentativas de login que falharam (limite de 5 por usuário e por IP a cada 15 min).
CREATE TABLE IF NOT EXISTS login_attempts (
    id       INTEGER PRIMARY KEY,
    username TEXT,
    ip       TEXT,
    at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_login_attempts_user ON login_attempts(username, at);
CREATE INDEX IF NOT EXISTS idx_login_attempts_ip ON login_attempts(ip, at);

-- Agentes executáveis (gestão pela tela Agentes). O tipo define o comando no código (server/executors.py).
CREATE TABLE IF NOT EXISTS executors (
    slug        TEXT    PRIMARY KEY,
    name        TEXT    NOT NULL,
    type        TEXT    NOT NULL,
    model       TEXT,                                -- NULL = padrão do tipo
    effort      TEXT,                                -- NULL = padrão do tipo
    tiers_json  TEXT,                                -- JSON {junior|padrao|senior: {model, effort}}
    enabled     INTEGER NOT NULL DEFAULT 1,
    position    INTEGER NOT NULL DEFAULT 0,
    updated_at  TEXT,
    CHECK (enabled IN (0, 1))
);
INSERT OR IGNORE INTO executors (slug, name, type, position) VALUES
    ('claude', 'Claude', 'claude', 1), ('codex', 'Codex', 'codex', 2), ('gemini', 'Gemini', 'gemini', 3),
    ('opencode', 'OpenCode', 'opencode', 4), ('agy', 'Antigravity', 'agy', 5),
    ('malice', 'MALICE', 'malice', 6), ('grok', 'Grok Build', 'grok', 7);

-- 9Router observations and preferences only. No credentials or raw upstream responses.
CREATE TABLE IF NOT EXISTS router_checks(account TEXT PRIMARY KEY, stamp TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS router_policy(combo TEXT PRIMARY KEY, revision TEXT NOT NULL, task TEXT NOT NULL, auto INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS router_probes(account TEXT, model TEXT, day INTEGER, at INTEGER, status TEXT, PRIMARY KEY(account,model,day));
CREATE TABLE IF NOT EXISTS router_events(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, message TEXT NOT NULL);
