# Glossário do cockpit

Termos usados nas regras dos agentes e na tela. Quando um termo aparecer nas regras, o sentido é o deste arquivo.

| Termo | Significado |
| --- | --- |
| **Cockpit** | o cérebro compartilhado: tarefas, decisões, memória dos projetos, saúde do servidor e agendamentos. |
| **Hil** | dono de tudo. Toda permissão é dele primeiro. |
| **Agente** | um agente cadastrado, com token próprio e chave SSH própria. |
| **Concessão** | permissão dada pelo Hil a um agente. Pode ser por projeto, para todos os projetos ou para o servidor. Pode ser revogada. |
| **Ação** | o que a concessão libera: **criar**, **concluir** ou **editar** tarefas. |
| **Tarefa de servidor** | tarefa genérica do host (ex.: rotacionar backup, renovar certificado). Não pertence a um projeto. |
| **Tarefa de projeto** | tarefa dentro de um projeto. Fica no escopo dele. |
| **Proposta** | tarefa sugerida por um agente sem a ação de criar. Vira tarefa só depois da aprovação do Hil. |
| **Ajuste pequeno** | mudança que não mexe em segurança, dados, funcionamento de serviços nem acessos (ex.: CSS, texto, planos, testes). Não exige tarefa. |
| **Registro de mudança** | entrada na memória do projeto, feita depois de merge na `main`, push relevante, homologação ou produção. |
| **Resumo** | condensação dos registros mais antigos, feita pelo agente que concluiu a tarefa, quando o projeto passa de 30 registros completos. |
| **PRD** | documento de produto vigente, guardado no cockpit. Tem versão e status. |
| **`.docs/`** | documentação auxiliar dos repos. Pode ser descartada. Não é PRD. |
| **Decisão (ADR)** | decisão técnica registrada, com projeto e data. |
| **Agendamento** | execução periódica, sempre pelo cockpit, executada pelo z-cron. |
| **Alerta** | aviso de falha de agendamento, mostrado no sininho do portal. |
| **Saúde do servidor** | estado dos serviços, containers, certificados, backups, quotas e bancos, lido pelos coletores. |
