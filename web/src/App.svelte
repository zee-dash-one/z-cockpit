<script>
  import Hoje from './routes/Hoje.svelte';
  import Portfolio from './routes/Portfolio.svelte';
  import EmptyState from './lib/EmptyState.svelte';

  // Cinco telas da especificação. As que não têm dados ainda mostram o estado vazio.
  const tabs = [
    { id: 'hoje', label: 'Hoje', component: Hoje },
    { id: 'portfolio', label: 'Portfólio', component: Portfolio },
    { id: 'agentes', label: 'Agentes', component: null, task: '03' },
    { id: 'infra', label: 'Infra & Quotas', component: null, task: '02' },
    { id: 'conhecimento', label: 'Conhecimento', component: null, task: '08' },
  ];

  const fromHash = () => location.hash.replace('#/', '') || 'hoje';
  let current = $state(fromHash());
  const active = $derived(tabs.find((t) => t.id === current) ?? tabs[0]);
  const Screen = $derived(active.component);

  let clock = $state(new Date());
  const stamp = $derived(clock.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }));

  function go(id) {
    location.hash = `/${id}`;
  }

  $effect(() => {
    const onHash = () => (current = fromHash());
    const tick = setInterval(() => (clock = new Date()), 30000);
    window.addEventListener('hashchange', onHash);
    return () => {
      window.removeEventListener('hashchange', onHash);
      clearInterval(tick);
    };
  });
</script>

<div class="shell">
  <aside class="rail" aria-label="Navegação">
    <div class="brand">
      <span class="mark" aria-hidden="true">Z</span>
      <div>
        <strong>z-cockpit</strong>
        <small class="mono muted">homelab · projetos · agentes</small>
      </div>
    </div>
    <nav>
      {#each tabs as tab (tab.id)}
        <button type="button" class="nav" aria-current={active.id === tab.id ? 'page' : undefined} onclick={() => go(tab.id)}>
          {tab.label}
        </button>
      {/each}
    </nav>
  </aside>

  <div class="main">
    <header class="sysbar">
      <span class="mono muted">z-cockpit v0.1</span>
      <span class="mono muted">{stamp}</span>
    </header>
    <section class="screen" aria-labelledby="screen-title">
      {#if Screen}
        <Screen />
      {:else}
        <EmptyState title={active.label} message={`Em construção. Depende da tarefa ${active.task}.`} />
      {/if}
    </section>
  </div>
</div>

<style>
  .shell { display: grid; grid-template-columns: 232px 1fr; min-height: 100vh; }
  .rail {
    border-right: 1px solid var(--line);
    padding: 22px 16px;
    display: flex;
    flex-direction: column;
    gap: 28px;
  }
  .brand { display: flex; gap: 12px; align-items: center; }
  .brand strong { display: block; font-weight: 600; letter-spacing: 0.01em; }
  .brand small { font-size: 11px; }
  .mark {
    width: 34px; height: 34px; border-radius: 10px;
    border: 1px solid var(--focus); color: var(--focus);
    display: grid; place-items: center; font-family: var(--mono); font-weight: 600;
  }
  nav { display: grid; gap: 4px; }
  .nav {
    text-align: left;
    background: transparent;
    border-color: transparent;
    color: var(--muted);
    padding: 9px 12px;
  }
  .nav[aria-current='page'] {
    background: linear-gradient(90deg, var(--focus-soft), transparent);
    border-color: var(--focus);
    color: var(--text);
  }
  .main { min-width: 0; display: flex; flex-direction: column; }
  .sysbar {
    display: flex;
    justify-content: space-between;
    padding: 12px 24px;
    border-bottom: 1px solid var(--line);
  }
  .screen { padding: 24px; max-width: 1200px; width: 100%; }

  @media (max-width: 760px) {
    .shell { grid-template-columns: 1fr; }
    .rail { border-right: 0; border-bottom: 1px solid var(--line); padding: 14px 16px; gap: 12px; }
    nav { display: flex; flex-wrap: wrap; gap: 6px; }
    .nav { padding: 7px 10px; }
    .screen { padding: 16px; }
    .sysbar { padding: 10px 16px; }
  }
</style>
