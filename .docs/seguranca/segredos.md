---
id: cockpit.seguranca.segredos
title: "Segurança: segredos, bancos externos e o que não fazer"
summary: "Exportador do 9router, regra de nenhum segredo no banco, auditoria, bancos de outros projetos em leitura, cofre (fase 2) e lista do que não fazer. Leia ao lidar com chaves ou exposição."
kind: reference
tags: [seguranca, segredos, cofre, 9router]
parent: cockpit.seguranca
status: stable
updated: 2026-12-12
---

# Segurança: segredos e o que não fazer

## Contexto

Regras sobre segredos: nenhum segredo no banco (só nomes e referências), auditoria em `events`, bancos de outros projetos só em leitura e o cofre da fase 2. Inclui o exportador do 9router (instalado em 09/12/2026, timer ativo). Cofre em [cofre.md](../cofre.md); bancos em [bancos.md](../bancos.md).

## Exportador do 9router (OpenRouter por conta; 06/12/2026; instalado em 09/12/2026)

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
- `dev` e `homol` podem ser revelados na tela só pelo dono humano `hil` com sessão `local` (não `stub`, não token de agente, não sessão emprestada); `homol` exige digitar o nome da chave (checado no servidor); `prod` é sempre 403 com a instrução `zvault get` (implementado em 05/12/2026, ver [cofre.md](../cofre.md)).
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

## Gestão do 9Router no cockpit

A tela 9Router usa a API administrativa em loopback pela variável COCKPIT_9ROUTER_URL. O acesso exige sessão local própria do Hil e origem válida nas escritas. O cockpit encaminha a senha e conserva somente a sessão do painel em memória até desconexão, expiração ou reinício. Chaves de provedor são enviadas diretamente ao 9Router. Elas não voltam na resposta. A rotação apaga a aprovação e o histórico de testes da conta.

A tela lê apenas estados permitidos de /opt/data/huggin-radar/health.json. O Radar não recebe os tokens do cockpit. A API consulta o catálogo público por HTTPS. Se a fonte passar de 48 horas ou se a conta tiver roteamento ambíguo, a sonda fica bloqueada. A confirmação da conta é necessária para testes de texto em ofertas gratuitas, com até três tentativas por conta em cada dia UTC. Uma atualização externa da conta pode exigir nova confirmação.

Combos começam em modo manual. A revisão é conferida antes de gravar. A troca automática exige opção habilitada, dois dias consecutivos de modelo explicitamente ausente, candidato aprovado nas últimas 24 horas, diferença de até dez pontos na mesma tarefa e capacidades verificadas sem redução. Cota, autenticação, timeout, resposta vazia, HTTP 503 e melhora no ranking não disparam a troca. Modelos dinâmicos sem limites conhecidos permanecem para revisão manual. O histórico registra a posição trocada pelos IDs anterior e novo. Para desfazer, edite o combo e recoloque o ID antigo na mesma posição.
