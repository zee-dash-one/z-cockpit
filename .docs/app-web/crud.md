---
id: cockpit.web.crud
title: "App web: CRUD e formulários"
summary: "Regras de toda gravação no front (validação, erro por campo, toast, recarga) e lacunas da API sem inventar rota. Leia ao criar formulário ou gravação nova."
kind: reference
tags: [web, app, crud, formularios]
parent: cockpit.web
status: stable
updated: 2026-12-06
---

# App web: CRUD e formulários

## Contexto

Regras comuns de gravação do app: valida no cliente com as mesmas regras da API, mostra erro 422 por campo ou em `z-alert`, avisa por toast e recarrega mantendo o estado da tabela. Código em `lib/forms.js` e `lib/crud.js` (ver [libs.md](libs.md)). Leia ao criar formulário, diálogo de gravação ou nova escrita. Endpoints em [endpoints.md](endpoints.md).

## Regras de gravação

- Toda gravação valida no cliente (mesmas regras da API), mostra erro por campo (422) ou em `z-alert` (403, 409, outros), fecha o diálogo no sucesso, avisa por toast e recarrega mantendo busca, ordenação e página.
- Exclusão e ação destrutiva passam por `z-dialog` com confirmação (checkbox ou digitar o nome).
- **Token de agente**: aparece uma vez num `z-dialog` com botão de copiar (o aviso de "Copiado" fica dentro do diálogo); ao fechar, o diálogo inteiro sai do DOM. Nunca vai para `localStorage`, URL nem variável que sobreviva.
- Sem sessão, qualquer escrita leva ao login com `?next=` (cockpit-api.js).

### Lacunas da API

- Tarefa: sem DELETE (usa-se `descartada`) e sem histórico de alterações; só `origin` e `updated_at`.
- Mudança de memória: sem editar nem apagar.
- PRD: sem editar o texto nem apagar (uma versão nova substitui); `PATCH` só muda o estado.
- Projeto: sem `POST` nem `DELETE` (só `PATCH` de `next_action`, `next_action_at`, `stage`, `is_active`). Criar projeto pela UI depende de uma decisão do Hil.
- Evento: sem editar nem apagar; só resolver.
- Banco: o item não devolve `monitor`; "só metadados" e "vazio: candidato a limpeza" são lidos do `reason` e do tamanho.
- Agente: sem editar `slug`; concessão: não troca escopo nem projeto (revoga e cria outra).
