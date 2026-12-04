# 28 — Login: acessibilidade e estado de erro

Onda 2. **Modelo: haiku.** Dependências: nenhuma de código (roda na onda 2 para não competir por revisão). Paraleliza com 20–27, 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md` (princípio 9), `.docs/seguranca.md` (provedor `local`, CSRF, rate limit).
- Edite **só** arquivos em `web/login/`. **Não** mude o protocolo (rota `POST /cockpit/api/auth/login`, campos, `?next=`), nem guarde nada em `localStorage`.
- **Não commite**, não publique, não reinicie nada. Nunca imprima senha.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

`web/login/` é publicado em `/cockpit/login/` por `deploy/publish-web.sh`. Com o modo `local` de volta (tarefa 16), é a porta de entrada. O servidor responde erro genérico (401) e 429 após 5 falhas em 15 min.

## Passos

1. Abra os arquivos de `web/login/` e confira: `<label for>` em cada campo, `autocomplete="username"`/`"current-password"`, foco no primeiro campo vazio ao abrir, botão com estado ocupado (`aria-busy`, desabilitado durante o envio).
2. Erro em `role="alert"` com ícone + texto ("Usuário ou senha incorretos." para 401; "Muitas tentativas. Espere 15 minutos." para 429; "Sem conexão com o servidor." para falha de rede). Sem chip.
3. `?next=` só aceita caminho relativo começando por `/cockpit/` (se já não for assim, corrija e diga no relatório).
4. Use tokens `--z-*` do zui já carregado pela página; não adicione dependência.

## Critérios de aceite

- [ ] Navegação só por teclado funciona (Tab, Enter)
- [ ] Mensagens de 401, 429 e rede distintas e anunciadas (`role=alert`)
- [ ] `next` externo (`https://evil`, `//evil`) é ignorado
- [ ] Nenhuma senha em log/console

## Testes

Se `web/login/` tiver lógica pura, extraia para um módulo e teste com `node --test` em `web/login/test/` (crie). Senão, descreva no relatório a conferência manual feita lendo o código.
