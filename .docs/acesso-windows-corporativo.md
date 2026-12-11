---
id: cockpit.acesso-windows-corporativo
title: "Acesso ao cockpit e ao z-server-01 pelo Windows corporativo"
summary: "Como o notebook Windows corporativo (WIN) alcança o servidor e o cockpit: Edge dedicado pelo launcher HomeLab.cmd, requisitos do WSL2, SSH só pela LAN e o que um agente nunca deve mexer."
kind: reference
tags: [acesso, windows, tailscale, wsl, edge, homelab]
parent: cockpit
status: stable
updated: 2026-12-11
---

# Acesso pelo Windows corporativo

## Contexto

Aparelhos do Hil que acessam o servidor: celular Galaxy A17 (Tailscale e Termux), Redmi 10C (liga/desliga o servidor), o Fire TV Stick (`192.168.2.39` por reserva no DHCP do roteador, pelo MAC; na tailnet desde 11/12/2026 como `100.80.203.117`; também envia o pacote mágico que liga o servidor), o próprio z-server-01 e o notebook corporativo **WIN** (NBPITANG-491). O WIN tem SonicWall e Bitdefender e **não pode** ter Tailscale nativo, proxy global, DNS, VPN, firewall ou certificados alterados. Validado em 11/12/2026.

## Como o WIN chega ao cockpit

Caminho único para navegador: Edge em perfil dedicado, aberto pelo launcher `HomeLab.cmd`.

```
Edge Z Homelab → proxy HTTP 127.0.0.1:1056 → container nbpitang-wsl-tailscale (WSL2) → tailnet → https://z-server-01.mandrill-court.ts.net/
```

O cockpit abre em `https://z-server-01.mandrill-court.ts.net/cockpit/app/` dentro desse Edge. Os navegadores habituais (Opera, Edge normal) não usam o proxy e não resolvem `*.ts.net`.

## Configurar o WIN (uma vez)

1. **WSL2 funcionando.** `wsl -d Ubuntu-24.04 -- echo ok` deve responder `ok`. Se der `HCS_E_SERVICE_NOT_AVAILABLE` ou "Não há suporte para WSL2", ligar em `optionalfeatures` a **Plataforma da Máquina Virtual** e a **Plataforma do Hipervisor do Windows**, e reiniciar. Ferramentas de otimização podem desligá-las; se voltarem desmarcadas, a política é da empresa (TI).
2. **Container existente.** `nbpitang-wsl-tailscale` no `Ubuntu-24.04` já está autenticado. Não criar chave, não recriar, não refazer login.
3. **Trazer o launcher.** No PowerShell do Windows: `mkdir C:\git\zapf\tailnet -Force` e `scp melchior@192.168.2.37:/data/git/z-one/z-server-01/scripts/windows/HomeLab.cmd C:\git\zapf\tailnet\`.
4. **Abrir.** `cd C:\git\zapf\tailnet`, `.\HomeLab.cmd --check` (termina com `Local homelab proxy is ready.`) e depois `.\HomeLab.cmd`. Manter a janela do launcher aberta: ela segura o WSL.

## Regras para agentes

- **SSH e scp do WIN: só pelo IP da LAN** `192.168.2.37`. A porta 22 pelo nome da tailnet expira nesse notebook. Rodar no PowerShell do Windows, nunca no terminal do servidor.
- A pasta de rede `\\192.168.2.37\nas\...` pode estar bloqueada (SMB); preferir `scp`.
- **Não** usar PAC/`AutoConfigURL` nem script que grave proxy global (o `tailnet-pac.ps1` do z-lab). Com o WSL parado, o Edge habitual deixa de abrir qualquer site. Para desfazer: `reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v AutoConfigURL /f` e `schtasks /Delete /TN ZLab-TailnetPac /F`.
- Não instalar Tailscale no Windows, não varrer rede, não contornar bloqueio. Se houver bloqueio, registrar e parar.
- Não pedir `TS_AUTHKEY`: o acesso funciona sem chave.

## Fontes

Passo a passo e diagnóstico por mensagem de erro: `scripts/windows/Tutorial-HomeLab.md` no repositório `z-server-01`; caminho aprovado e limites: `.docs/windows-navegador-homelab.md` e `.docs/acesso-ssh-tailscale.md` do mesmo repositório.
