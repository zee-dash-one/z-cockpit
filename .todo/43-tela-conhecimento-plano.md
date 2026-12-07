# 43: plano de execução

Desenho: [43-tela-conhecimento.md](43-tela-conhecimento.md) (aprovado pelo Hil em 07/12/2026: "pode seguir com tudo; ajuste aparece no uso").
Execução na própria sessão, sem parada entre etapas. Testes antes do código (`node --test test/` em `web/app`), um commit e uma publicação (`deploy/publish-web.sh`) por etapa.

- [x] **1. Lista** (`lib/kn-ui.js`, `views/conhecimento.js`, `app.css`): linha = seta, título, avisos, nº de filhos, `⋯`; resumo em 2 linhas; tipo, tokens, tags e caminho dentro do `⋯`.
- [x] **2. Janela** (`views/conhecimento.js`, `lib/kn-ui.js`, `lib/kn-edit-ui.js`): documento em camada de tela inteira sobre a lista; seções em menu horizontal; só o texto rola; Salvar com uma confirmação (pedido e aprovação em sequência); motivo opcional.
- [x] **3. Docs com uma versão só e tarefas revisadas.**
- [x] **4. "De onde partir agora"** no topo do projeto.

Atenção: texto da API só como texto; fechar mantém filtro, expansão e rolagem; falha ao salvar mantém o digitado; o redesenho automático não pode apagar o editor; sessão sem `hil` só lê.
