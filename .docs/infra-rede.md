---
id: cockpit.infra-rede
title: "Infra: rede, certificados e o InfraPulse"
summary: "Índice da infra do cockpit: estados do InfraPulse, coletor de rede, tráfego e Turbo, certificados e demais sinais. Leia ao mexer no setor Infraestrutura do Hoje ou na página Infra e Quotas."
kind: index
tags: [infra, infrapulse, rede, mapa]
parent: cockpit
status: stable
updated: 2026-12-06
---

# Infra: rede, certificados e o InfraPulse

## Contexto

Desenho do que alimenta o setor "Infraestrutura" do Hoje e a página "Infra & Quotas". A spec do Hil (`z-cockpit-especificacao.md`): o InfraPulse mostra estado e última observação; desconhecido, desatualizado, falha e não aplicável são estados distintos; **nunca verde para dado antigo ou ausente**.

Os detalhes ficam nos filhos abaixo; o contrato das rotas está em [api.md](api.md).

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [estado.md](infra-rede/estado.md) | eixos `state` e `level`, regra única do `pulse_item` | ao interpretar ou alterar o estado de um item |
| [rede.md](infra-rede/rede.md) | coletor `rede`, sondas, régua `network`, rede no RAG | ao mexer em Tailscale, sondas ou alertas de rede |
| [trafego.md](infra-rede/trafego.md) | tráfego, CPU e memória a 5 s, coletor `trafego`, Turbo a 200 ms | ao mexer em gráficos ao vivo ou amostradores |
| [certificados.md](infra-rede/certificados.md) | coletor `tls`, `linkreg`, backup, bancos e quotas, limites | ao cadastrar links ou mexer nesses sinais |
