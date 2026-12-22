---
id: cockpit.web.notificacoes
title: "App web: tela de Notificações"
summary: "Tela #/notificacoes: alertas, canais, regras e catálogo; lógica em alerts-view, UI em alerts-ui, validação, erros e lacunas da API. Leia ao mexer em alertas ou canais no front."
kind: reference
tags: [web, app, notificacoes, alertas]
parent: cockpit.web
status: stable
updated: 2026-12-22
---

# App web: tela de Notificações

## Contexto

Tela de Notificações (plano 09, fase 3, segunda parte): quatro abas (alertas, canais, regras, catálogo) em `views/notificacoes.js`, com `lib/alerts-view.js` e `lib/alerts-ui.js`. Leia ao alterar alertas, canais ou regras no front. Contrato em `server/api_alerts.py`; o sininho do topo está em [sininho.md](sininho.md); regras do servidor em [../agendamento/regras-alertas.md](../agendamento/regras-alertas.md).

## Tela de Notificações

Código: `lib/alerts-view.js` (lógica pura: estados, filtros, validação local, corpos, erros, chamadas), `lib/alerts-ui.js` (componentes), `views/notificacoes.js` (as quatro abas). Contrato: `server/api_alerts.py` e `server/alerts.py`. Testes: `test/alerts-view.test.js` e `test/router.test.js`.

- **Alertas** (`#/notificacoes`): severidade (info, aviso, crítico), estado (aberto, reconhecido, resolvido; dispensado à parte), contagem, primeira e última ocorrência, origem (rotina, projeto, agente, job, detector). Filtros por estado e severidade no cliente (a tela carrega 500 alertas com `include_dismissed=true` e filtra sem refetch; padrão "abertos e reconhecidos"). **Ciente**, **Chamar agente** e **Dispensar** só com sessão local do hil (mesmo padrão do painel de permissões: botões desabilitados e aviso com `mcmds cockpit-senha`; 401/403 tardios viram o mesmo aviso). **Chamar agente** vale também em alerta reconhecido, resolvido ou dispensado: `POST /api/alerts/{id}/task` abre ou reusa a tarefa e a tela abre o mesmo modal de conversa das tarefas (`taskConversation`). Sem execução ainda, o modal já mostra o pedido e o campo para enviar. O envio segue o despacho da tarefa: o clique em **Enviar** pede a execução. Fechar o modal não muda o alerta. Cada alerta tem "Entregas" recolhível: canal, pendente/enviada/falhou/pulada, primeiro aviso ou reaviso N, tentativas, próxima tentativa, erro (categoria fixa do servidor) e motivo. A tela diz que **enviada = o provedor aceitou; Telegram e e-mail nunca confirmam leitura**. Avisos: relógio que nunca bateu ou parou (`clock` de `GET /api/alerts`) e entregas pendentes há mais de 10 min (passo de entrega provavelmente desligado). `?alerta=<id>` (link das mensagens, só inteiro) abre as entregas desse alerta; não muda estado.
- **Canais** (`#/notificacoes/canais`): sininho (fixo: não edita, não desliga, não apaga) e os cadastrados. Criar (nasce desligado; o corpo nunca leva `enabled`), editar (PATCH só do que mudou), ligar/desligar, **Testar** (só enfileira; o envio é do passo de entrega). O segredo é só a **referência do cofre** (`z-vault://<ns>/<env>/<CHAVE>`): não existe campo de senha, a tela mostra a referência e nunca pede nem exibe valor; valor com cara de segredo (token do Telegram, PEM, `xox`, `sk-`) é recusado localmente sem ser ecoado, igual ao servidor. Canal desligado mostra "Para ligar" (guardar o segredo no cofre, testar, conferir, ligar; o passo de entrega precisa estar ligado).
- **Regras e configuração** (`#/notificacoes/regras`): regras `notify_rules` (casam por severidade, tipo, rotina, agente e projeto; vence a mais específica; `channels: []` = só histórico, escolha explícita; "qualquer" vai como `null`) e cartões de configuração, cada um grava só a sua chave: reaviso por severidade e por tipo (1 a 168 h ou "nunca" = `null`), silêncio noturno (janela, fuso, canais), silêncio por tipo ou rotina (duração de até **24 h**, limite de segurança mostrado; os existentes são reenviados com o `ate` original, os novos viram `agora + horas`, com 1 min a menos em 24 h para não passar do limite do servidor), janelas de cota por provedor, prazos das tarefas em danger, prazos dos detectores e canais do resumo diário. A faixa de cota não tem mais cartão aqui (o servidor removeu `quota_faixa` em 06/12/2026 e responde 422 se vier): a aba traz uma frase com link para Configuração › Faixas, a régua única do usuário em `/cockpit/config/`. A tela ignora chave de configuração ausente ou desconhecida, nunca quebra por ela. `quota_contas` e `entrega` aparecem só para leitura. Listas (tipos, canais, rotinas) vêm da API; a validação local espelha a do servidor e o 422 aparece por campo (`config.x` vira `x`; campo sem lugar na tela vai ao texto geral).
- **Catálogo** (`#/notificacoes/catalogo`): detectores (nome, modo, onde roda, o que dispara, tipos), tipos de alerta (título, canais padrão por severidade, evento único, "Ciente resolve") e **Ainda não implementados** (de `not_implemented` da API; sem catálogo, o texto fixo de `agendamento.md`).
- **Estado vazio** explica o que é alerta, reaviso, que não há escalada e que o relógio e a entrega ainda precisam ser ligados pelo Hil. "Como funciona" é recolhível. Texto da API é sempre texto (`h()`).
- **Contador no menu**: não há padrão de contador no menu nem no cabeçalho, então não foi criado; o total de vivos aparece no cabeçalho do painel "Alertas".

### Lacunas da API

- **Apagar canal**: não há `DELETE alert-channels/{id}` (todo `channel_dict` traz `removable: false`). A tela explica e oferece desligar.
- **Lista de agentes** para a regra de aviso: a API não devolve; a tela usa a lista fixa (`claude`, `codex`, `gemini`, `opencode`, `agy`), como `jobs_core.AGENTS`. Projeto é texto (slug); o servidor confere se existe.
- **Entrega ligada?** Não há sinal do último passo `notify --deliver` (só o `clock` do tick). A tela infere por entregas pendentes há mais de 10 min.
- **Edição de `quota_contas` e `entrega`** (incluindo `link_base`) ficou fora desta parte; a API aceita, a tela só mostra.
- **Contador de alertas no menu** depende de um padrão de contador que ainda não existe.

## Detalhes de exibição

- **Notificações, catálogo**: `kindLabel` usa o título da API, depois `KIND_LABEL` (inclui `rotina.aviso`, `disco.enchendo`, `git.main_a_frente_de_prod`, `deploy.sem_backup`) e, para tipo desconhecido, `humanizeId` (texto curto, nunca o id cru comprido). Detectores têm `detectorLabel`. O texto de "ainda não implementados" sem a API ficou só com o que o servidor ainda lista.
