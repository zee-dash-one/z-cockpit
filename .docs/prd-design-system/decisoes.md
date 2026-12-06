---
id: cockpit.design.prd.decisoes
title: "Design system: decisões pendentes do Hil (8 itens)"
summary: "Oito decisões abertas do PRD (paleta, geladeira x parking lot, limite de três ativos, solicitações, fundo e tema, percentuais, saúde na API, componentes). Leia antes de implementar qualquer uma."
kind: decision
tags: [design, decisoes, pendencias]
parent: cockpit.design.prd
status: draft
updated: 2026-12-06
---

# Design system: decisões pendentes do Hil (8 itens)

## Contexto

Seção 11 do PRD: cada item traz fatos, opções e recomendação. Regra do documento: PENDÊNCIA não se implementa antes da decisão do Hil. Algumas podem ter sido resolvidas depois no código (a paleta, por exemplo, está DECIDIDA em [4.3](fundamentos.md#43-paleta-adotada)); confira o estado atual antes de tratar um item como aberto.

## 11. Decisões pendentes do Hil

### 1. Paleta

- **Fatos:** spec e portal têm valores diferentes (seções 4.1 e 4.2). A casca atual usa uma terceira paleta de seis cores de seção.
- **Opções:**
  - A. Paleta da especificação (fundo `#101219`, destaque `#B7AEDC`, verde `#83AA95`, âmbar `#C0A16E`, vermelho `#C98285`).
  - B. Paleta do portal (fundo `#10131b`, destaque `#b8a3ff`, verde `#77dfb0`, âmbar `#f3ce84`, vermelho `#ff7b8a`).
  - C. Híbrida: fundo e destaque da especificação, semânticos do portal.
- **DECIDIDO (01/12/2026): A.** Ver seção 4.3. Os seis tons de seção da casca estão aposentados no protótipo `web/shell/index.html`, que usa um tom só.

### 2. Nome: "Geladeira" ou "parking lot"

- **Fatos:** a interface (imagem e spec) diz "geladeira". O glossário e a API dizem `parking_lot`. O glossário não define o termo.
- **Opções:** A. Interface "Geladeira", código `parking_lot`. B. Tudo "parking lot". C. Tudo "Geladeira", incluindo a API.
- **Recomendação:** A. Texto da interface em português, nome técnico estável na API (`parking_lot` não muda). Registrar "Geladeira" no glossário como termo de interface. Este PRD não altera o glossário. **PENDÊNCIA.**

### 3. Limite de três ativos: na API ou só na interface

- **Fatos:** a spec exige escolha explícita de qual projeto retirar, sem substituição automática. A API hoje avisa e não bloqueia (`warnings`).
- **Opções:** A. Só na interface. B. Na API: recusa a ativação do quarto sem indicar o projeto a retirar (409 ou 422). C. Interface com a escolha, API aceita uma operação única "ativar X e retirar Y".
- **Recomendação:** C. Interface sozinha deixa agentes e scripts burlarem o limite. A operação única mantém a regra num lugar. Enquanto isso, a interface bloqueia e a API continua só avisando. Esse é um comportamento diferente da API atual e precisa de tarefa própria. **PENDÊNCIA.**

### 4. Papel das solicitações de agentes

- **Fatos:** o glossário define **Proposta** como tarefa sugerida por agente sem a ação de criar. A spec define **Solicitação** (ação operacional com alvo, efeitos, escopo, validade e execução separada). A API planejada tem `jobs` com `approve`.
- **Opções:** A. `AgentInbox` mostra só propostas de tarefa. B. Mostra propostas e solicitações de execução, com tipos distintos. C. Só solicitações de execução.
- **Recomendação:** B, com selo de tipo em cada item, porque aprovar uma proposta cria tarefa e aprovar uma solicitação autoriza ação. As consequências são diferentes e o texto deve dizer qual. Na primeira versão, só propostas existem na API; o resto aparece como "sem coleta". **PENDÊNCIA.**

### 5. Preferências de fundo e tema

- **Fatos:** a spec pede cor base, imagem opcional, opacidade, posição, intensidade e restaurar padrão. Preferências ficam separadas e sem segredos (spec 5). A API só guarda `today_layout` hoje. A casca atual não tem imagem (design.md).
- **Opções:** A. Só cor base fixa nesta fase. B. Imagem de fundo com ajustes, guardada no navegador. C. Guardada no servidor, para valer em todos os dispositivos.
- **Recomendação:** A agora. Quando houver imagem, C, para valer no PC e na PWA (paridade entre plataformas). Exige rota de preferências (hoje só `today_layout`). Tema claro: não propor nesta fase, a spec só descreve o escuro. **PENDÊNCIA.**

### 6. Percentuais e barras

- **Fatos:** a imagem mostra barras "Operacional" e "Progresso". A spec só aceita com métrica real, denominador e origem. Nenhuma métrica dessas existe na API.
- **Opções:** A. Sem barras até haver métrica. B. Arco qualitativo (estado, sem número).
- **Recomendação:** B no núcleo, A para números. **PENDÊNCIA.**

### 7. Saúde operacional e movimento na API

- **Fatos:** a API devolve `rag`. A spec pede saúde operacional (cinco estados), movimento (quatro) e atualidade.
- **Recomendação:** abrir tarefa para expor os eixos. Até lá, mostrar "sem coleta". **PENDÊNCIA.**

### 8. Componentes `ProjectPreview`, `NextActionEditor` e `FreshnessIndicator`

- **Fato:** não estão na seção 9 do `.md`. Foram incluídos a partir do pedido.
- **Opções:** A. Manter os três como componentes. B. Tratar `NextActionEditor` como uso de `InlineEditor` e `FreshnessIndicator` como variante de `FreshnessLabel`.
- **Recomendação:** B para os dois últimos, porque a spec manda não criar abstração por semelhança superficial. Manter `ProjectPreview`. Conferir o apêndice do PDF. **PENDÊNCIA.**
