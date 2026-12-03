# 13 — Casca: falar com a API e tratar login

Passagem para o agente da casca (`web/shell/`). Desde 03/12/2026 a escrita na API exige sessão
(ver [`.docs/seguranca.md`](../.docs/seguranca.md)). Hoje a casca não chama a API (nenhum `fetch`).

## Usar o cliente pronto

`web/lib/cockpit-api.js`, publicado em `/cockpit/lib/cockpit-api.js`:

```html
<script type="module">
  import { api, mountSession } from "/cockpit/lib/cockpit-api.js";
  mountSession(document.querySelector("#sessao"));          // "entrar" ou "hil · sair"
  const { projects } = await api("projects");                // leitura (aberta)
  await api("projects/z-cockpit", { method: "PATCH", body: { next_action: "…" } }); // escrita
</script>
```

- 401 em escrita leva a `/cockpit/login/?next=<página atual>` e volta depois do login.
- 403 vira `ApiError` com a mensagem do servidor (ação e escopo que faltam): mostrar ao usuário.
- Não guardar senha nem token no navegador; o cookie `zc_session` é `HttpOnly`.

## Passos

- [ ] Lugar do indicador de sessão na casca (topo, perto da navegação).
- [ ] Trocar dados fixos da casca por `api(...)` tela a tela (Hoje: `/api/today`; Portfólio: `/api/projects`; Infra: `/api/infra`).
- [ ] Edição inline (próxima ação) com `PATCH` e tratamento de 401/403.
- [ ] Faixas de sinal: link para `/cockpit/config/` (o usuário define aviso e perigo).

## Verificação

- [ ] sem sessão, a casca lê normalmente e mostra "entrar"
- [ ] editar sem sessão leva ao login e volta para a mesma tela
- [ ] erro 403 aparece com a mensagem do servidor, sem quebrar a tela
