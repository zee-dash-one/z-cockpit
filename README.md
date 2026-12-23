# z-cockpit

Cockpit pessoal de portfólio e operações de um homelab, e **cérebro compartilhado dos agentes de IA**: tarefas, decisões, rotinas, alertas, cotas e memória dos projetos. Os agentes propõem e executam dentro de regras; o dono aprova.

O objetivo não é medir tudo. É reduzir o número de contextos ativos e mostrar o próximo passo certo.

> Estado verificado em 22/12/2026. Números lidos da API local em modo leitura. Funcionalidades marcadas como "pendente" não estão no ar.

## O que ele já faz

- **Cinco visões sobre uma única base SQLite:** Hoje (foco, bloqueios, aprovações), Portfólio, Agentes de IA, Infra e Quotas, Conhecimento e Decisões.
- **Cérebro de tarefas:** tarefas de servidor e de projeto, com tipos simples, complexa e recorrente. Agentes leem o contexto por API e criam ou concluem tarefas conforme a concessão.
- **Agente propõe, humano aprova:** agente sem permissão de criar gera uma `proposta`, que só vira tarefa depois da aprovação. Mudar a chave de um agente, por exemplo, é ação exclusiva do dono autenticado.
- **Concessões por agente e por ação** (criar, concluir, editar), por projeto ou para todos, revogáveis pela tela.
- **Execução controlada:** jobs de uma allowlist fechada (`run_agent`, `deploy`, `restart_service`, `backup`, `docs_write`, `script`). Nenhuma requisição HTTP executa comando; a tela cria um job a partir de um modelo fixo do servidor, e a aprovação é humana, por permissão revogável do agente (com limite diário e validade) ou por uma rotina já aprovada.
- **Rotinas, regras e alertas:** um relógio avalia as rotinas, um portão de regras de vocabulário fechado decide se rodam (janela, uma por vez, limite do dia, pausa por falha, aprovação, só avisar), e os alertas têm severidade, canais e resolução por evento.
- **Quotas dos agentes:** limite do plano e consumo por provedor (Claude, Codex, Grok, Antigravity, OpenCode) na tela Infra e Quotas.
- **Conhecimento em níveis:** os `.docs/` de cada projeto são indexados pelo `zk` (`find`, `show`, `--section`), com busca barata em tokens para agentes e pessoas.
- **Gestão de docs (`docs_write`):** grava só em `.docs/`, valida com o `zk`, faz um commit próprio e nunca faz push.
- **Bancos por projeto, sempre em leitura:** tamanho, crescimento, WAL, integridade e backup.
- **Agentes cadastrados:** cada um com token próprio e chave SSH própria (só o nome da chave fica no banco; o material fica fora). Seis hoje: Claude, Codex, Gemini, Grok, MALICE e OpenCode.
- **Limiares do usuário:** o que é aviso e o que é perigo é configurado pelo dono, nunca fixo no código.
- **Honestidade na tela:** todo widget tem fallback e selo "desatualizado há X". Sem fonte não há número: a tela mostra "sem medição", nunca zero nem um teto chutado.

## Números (API local, 22/12/2026)

- 199 tarefas: 133 feitas, 35 abertas, 22 descartadas, 8 propostas, 1 em andamento.
- 6 agentes cadastrados; 8 rotinas (7 ligadas); 22 projetos monitorados.
- 77 alertas: 75 resolvidos, 2 abertos.
- Jobs de agente (`run_agent`) finalizados: 163 de 185 concluídos (88%). A maior parte das aprovações é do dono; uma parte menor vem de permissão revogável do agente.
- Mais de 1.700 funções de teste em Python (`tests/blue` para comportamento, `tests/red` para abuso) e centenas de casos de interface em `web/app/test`. A execução da suíte não foi reverificada nesta revisão.

## Decisões fechadas

| Tema | Decisão |
| --- | --- |
| Frontend | A tela publicada em `/cockpit/app/` é HTML, CSS e módulos ES nativos, sem build, sobre o [zui](.docs/zui.md); servida pelo nginx, abre mesmo com a API fora. Há também um front em Svelte/Vite em `web/src` |
| Backend | Python/FastAPI em um processo, só em loopback, atrás do nginx, com usuário de sistema próprio |
| Dados | SQLite em modo WAL; fonte do schema em [`db/schema.sql`](db/schema.sql) |
| Escrita | A tela lê e edita; ação que executa algo vira job de modelo fixo e passa pela fila de aprovação |
| Autenticação | Token de agente guardado como hash; login humano local com CSRF por origem; OIDC e passkeys **pendentes** |
| Papéis | O dono aprova e revela; agentes só escrevem dentro da concessão |
| Acesso | Interno (rede local e Tailscale), em `/cockpit/` |
| Cofre | Componente separado (`z-vault`); o cockpit guarda só metadados |
| Dado | Uma única fonte de verdade por dado ([regra](.docs/fonte-unica.md)) |

## Princípios

1. **Barato de manter.** Se um coletor morre, a tela diz que morreu em vez de mentir.
2. **"Hoje" é calculado, nunca curado.** A regra é manter até três projetos ativos em foco e o resto em *parking lot*; a interface avisa ao passar disso, mas não bloqueia (hoje há mais de três).
3. **A tela aprova; não compõe comando.** O executor roda só jobs de uma allowlist.
4. **Teste antes do código.** O comportamento e o abuso têm suítes separadas.

## Como roda

```
navegador (rede local / Tailscale)
  └─ /cockpit/            nginx: casca estática + snapshot.json
       └─ /cockpit/api/   FastAPI (loopback)
            ├─ SQLite (WAL)
            ├─ timers de coleta: coletores e snapshot.json
            ├─ tick e notificações: rotinas, portão e alertas
            └─ runner: jobs aprovados da allowlist
```

## Limites conhecidos

- Uso de uma única pessoa, sem multiusuário.
- OIDC e passkeys ainda não existem.
- Há falhas reais de operação nos números acima (jobs de agente com falha, alertas de serviço fora). O cockpit as registra, não as esconde.
- A listagem de conhecimento e de jobs pela API tem teto; a contagem exata do total não é verificada.

## Documentação

Comece pelo [`AGENTS.md`](AGENTS.md) e pelo [`.docs/INDEX.md`](.docs/INDEX.md) (mapa por níveis). Para buscar: `python3 zk find --q <termos>` → `zk show <id> --toc` → `zk show <id> --section <âncora>`; não use `grep -r` em `.docs/`.

| Assunto | Onde |
| --- | --- |
| As cinco visões, regras de sinal e KPIs | [`.docs/visoes.md`](.docs/visoes.md) |
| Cérebro de tarefas, concessões e acesso dos agentes | [`.docs/cerebro.md`](.docs/cerebro.md) |
| Rotinas, regras, eventos e alertas | [`.docs/agendamento.md`](.docs/agendamento.md) |
| Arquitetura, fluxo de escrita e coletores | [`.docs/arquitetura.md`](.docs/arquitetura.md) |
| Modelo de dados | [`.docs/modelo-dados.md`](.docs/modelo-dados.md) e [`db/schema.sql`](db/schema.sql) |
| API | [`.docs/api.md`](.docs/api.md) |
| Segurança, autenticação e execução | [`.docs/seguranca.md`](.docs/seguranca.md) |
| Bancos por projeto | [`.docs/bancos.md`](.docs/bancos.md) |
| Cofre de segredos | [`.docs/cofre.md`](.docs/cofre.md) |
| Fonte única de verdade | [`.docs/fonte-unica.md`](.docs/fonte-unica.md) |
| Design, design system e zui | [`.docs/design.md`](.docs/design.md), [`.docs/prd-design-system.md`](.docs/prd-design-system.md), [`.docs/zui.md`](.docs/zui.md) |
| Glossário | [`.docs/glossario.md`](.docs/glossario.md) |
