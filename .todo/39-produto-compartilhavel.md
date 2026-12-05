# 39 — Transformar o z-cockpit em produto compartilhável (plano)

**Status:** plano, nada implementado. **Pedido do Hil (05/12/2026):** "colocar como plano de transformar o z-cockpit em produto compartilhável" (para passar a um amigo com outro Linux ou Windows Server). Modelo para executar: **opus** para o desenho (fases 0 e 1), **sonnet/haiku** para o resto. Cada fase termina com testes passando e commit; **nenhuma** mexe no servidor do Hil sem o "sim" dele.

## Ponto de partida (medido em 05/12/2026)

O que **já é portátil**: API FastAPI + SQLite, autenticação local (scrypt), faixas/alertas, front em ES modules sem build.

O que **amarra ao servidor do Hil** (contagem por arquivo, não por linha):

| Amarra | Onde (hoje) |
|--------|-------------|
| Caminho `/data/git/z-one` | `server/config.py`, `seed.py`, `seed_access.py`, `dbreg.py`, `todo_import.py`; `deploy/README.md`, `publish-web.sh`, `systemd/z-cockpit-runner.service`, `z-cockpit-collect.service`; `web/app/views/bancos.js`, `lib/secrets-view.js` |
| Usuários `melchior` / `zcockpit` | `dbreg.py`, `collectors/sqlite.py`, `seed_access.py`, `auth/cli.py`; `publish-web.sh`; todas as unidades `deploy/systemd/*`; `polkit/50-z-cockpit.rules`; `bin/host-snapshot.sh`, `backup-db.sh` |
| Docker / Tailscale | `server/collectors/docker.py`, `rede.py`, `traffic.py`, `netreg.py`, `api_infra.py`, `api_network.py`, `api_traffic.py`, `derive.py`, `thresholds.py`, `collect.py` |
| systemd, `/proc`, `/sys` | coletores de host/serviços/tráfego; unidades e timers; polkit |
| Instalação manual | `deploy/README.md` (passos que dependem de decisão do dono), nginx dentro de docker em `/opt/zlab/nginx` |
| Agentes do Hil | `agent-fallback.sh`, CLIs claude/codex/gemini/opencode, cotas, `opencode.db`, `mcmds` |
| z-vault | socket UNIX + `SO_PEERCRED` (só Linux), usuário `zvault` |

## Decisões a tomar antes (do Hil)

- [ ] Quem é o público: um amigo técnico (instala sozinho com o README) ou qualquer pessoa (instalador de um comando)?
- [ ] Licença e repositório: o repositório `zee-dash-one/z-cockpit` já é público; confirmar licença e se segredos/dados do Hil nunca entraram no histórico.
- [ ] Agentes de IA entram no produto ou ficam como "extra opcional"?
- [ ] Windows: só via Docker/WSL2 (recomendado) ou nativo (projeto separado)?

## Fases

### Fase 0 — Auditoria e limpeza (haiku + 1 revisão opus) · ~1 dia
- Varrer o repositório e o histórico git por dados do Hil (nomes de pessoas, IPs, hosts `*.ts.net`, e-mails, tokens, caminhos de homologação); `git log -p` + busca por padrões. Remover ou anonimizar. Se houver segredo no histórico, **parar e avisar o Hil** (rotacionar, reescrever histórico só com o "sim" dele).
- Listar todo valor fixo do servidor do Hil em `deploy/` e `docs` (inventário acima, confirmado por `grep`).
- Critério: relatório sem pendência crítica; nenhum segredo no repositório.

### Fase 1 — Configuração em vez de valores fixos (opus desenha, sonnet implementa) · ~2 dias
- Arquivo único `cockpit.env` documentado (já existe `.env.example`) com **todas** as chaves: caminho base dos repositórios, usuário de serviço, diretório de dados, porta, URL pública, lista de coletores ligados.
- Substituir os `/data/git/z-one` e nomes de usuário por configuração (`server/config.py` primeiro; depois seeds, `dbreg`, `todo_import`, front via `/api/settings` ou `config.js`).
- Seeds e dados do Hil (`seed.py`, `seed_access.py`) viram **exemplo opcional**, não padrão; instalação limpa começa vazia e cria o primeiro dono por `set-password`.
- Critério: com `COCKPIT_*` diferentes, a suíte passa e o cockpit sobe sem tocar em `/data/git/z-one`.

### Fase 2 — Coletores opcionais e degradação limpa (sonnet/haiku) · ~2 dias
- Cada coletor declara dependências (docker, tailscale, systemd, `/sys`, rede). Sem a dependência: **"não aplicável"** (estado `na`), nunca vermelho nem erro.
- Ligar/desligar coletores em Configuração e no `cockpit.env`; telas escondem o que está desligado (Infra sem Docker não mostra card vazio).
- Critério: instalar numa VM Linux **sem** docker e **sem** Tailscale e ter Infra verde/neutra, sem alertas falsos.

### Fase 3 — Instalador Linux (sonnet, revisão opus de segurança) · ~2 dias
- `deploy/install.sh` idempotente e com `--dry-run`: cria usuário de serviço, diretórios (`0700/0600`), venv, banco, unidade systemd + timers, regra de polkit mínima, proxy reverso (nginx **ou** Caddy, escolha por flag; padrão: TLS de `localhost`/Tailscale/LAN configurável, nunca aberto à internet).
- `deploy/uninstall.sh` e `deploy/upgrade.sh` (backup do banco antes, migração do schema, rollback).
- Testar em **duas** distribuições (Debian/Ubuntu e Fedora/Alma) em contêiner/VM descartáveis.
- Critério: máquina limpa → cockpit no ar em ≤ 10 min seguindo só o README; `--dry-run` não altera nada.

### Fase 4 — Segurança para quem não é o Hil (opus) · ~1–2 dias
- Padrão **seguro por padrão**: instalação nova nasce em modo `local` com senha obrigatória; **modo `stub` removido do instalador** (só por flag explícita e com aviso).
- Primeiro usuário e troca de senha guiados; política de senha; limite de tentativas já existe (revisar).
- Revisar nginx/Caddy: cabeçalhos, `Origin`, cookies `Secure`/`HttpOnly`/`SameSite`; documentar o que **não** expor (a API de escrita, o broker do cofre).
- Critério: teste red (tentativas sem sessão, token de agente, cross-origin) passa na instalação limpa.

### Fase 5 — Agentes e cofre como módulos opcionais (opus) · ~2 dias
- Agentes: interface de **adaptador** (comando configurável por agente no `cockpit.env`), em vez de `agent-fallback.sh` fixo; sem CLIs instalados, a aba Agentes mostra "nenhum agente configurado" com passo a passo.
- Cofre: documentar como módulo opcional do repositório `z-vault`; sem ele, a aba Segredos fica oculta. No Linux o tutorial atual (`z-vault/.docs/tutorial.md`) já serve; trocar usuários fixos por variáveis.
- Critério: instalação sem agentes e sem cofre funciona por completo (Hoje, Portfólio, Tarefas, Infra, Conhecimento).

### Fase 6 — Documentação e empacotamento (haiku) · ~1 dia
- `README` de produto (o que é, requisitos, instalação em 3 comandos, capturas de tela, FAQ), `docs/INSTALL.md`, `docs/SEGURANCA.md`, `docs/ATUALIZAR.md`.
- Pacote opcional: contêiner Docker (`docker compose up`) para Windows/WSL2 e quem não quer systemd; `.deb` ou tarball versionado com `VERSION`.
- Critério: alguém que nunca viu o projeto instala só pelos documentos (teste com o amigo ou com um agente "novato" sem contexto).

### Fase 7 (opcional) — Windows
- **Via Docker Desktop/WSL2** (recomendado): reaproveita a imagem da fase 6; custo baixo, valor médio (Host/serviços do Windows não aparecem).
- **Nativo** (projeto separado, ~semanas): reescrever coletores de host com WMI/PowerShell, serviço Windows, ACLs no lugar de `0600/0400`, named pipe no lugar do socket UNIX (e substituto de `SO_PEERCRED` no z-vault). Só se houver demanda real.

## Riscos
- **Vazamento de dados do Hil** no repositório público → fase 0 antes de qualquer outra coisa.
- **Modo `stub`/sem senha** exposto por descuido → fase 4 remove do instalador.
- **Regressão no servidor do Hil** ao trocar valores fixos por configuração → manter os valores atuais como padrão do arquivo de configuração **dele** e rodar a suíte completa a cada passo.
- **Escopo**: agentes e cofre são o que mais acopla; manter como módulos opcionais.

## Ordem sugerida e estimativa
0 → 1 → 2 → 3 → 4 → 5 → 6 (≈ 10–12 dias de trabalho de agente, com revisão do Hil nas decisões acima). Fase 7 só sob demanda.

## Verificação final
- [ ] Instalação limpa em Debian/Ubuntu e em Fedora/Alma, sem docker e sem Tailscale
- [ ] Nenhum caminho, usuário ou host do Hil no repositório (`grep` zerado)
- [ ] Suíte completa passa com configuração diferente da do Hil
- [ ] `install.sh --dry-run` não altera nada; `uninstall.sh` remove o que criou
- [ ] Instalação nova exige senha; nenhum modo sem senha no instalador
- [ ] README permite instalar sem ajuda
