<script>
  import Hoje from './routes/Hoje.svelte';
  import Portfolio from './routes/Portfolio.svelte';

  const tabs = [
    { id: 'hoje', label: 'Hoje', component: Hoje },
    { id: 'portfolio', label: 'Portfólio', component: Portfolio },
  ];

  let current = $state(location.hash.replace('#/', '') || 'hoje');

  function go(id) {
    location.hash = `/${id}`;
    current = id;
  }

  $effect(() => {
    const onHash = () => (current = location.hash.replace('#/', '') || 'hoje');
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  });

  const active = $derived(tabs.find((t) => t.id === current) ?? tabs[0]);
  const Screen = $derived(active.component);
</script>

<header class="top">
  <strong class="brand">z-cockpit</strong>
  <nav>
    {#each tabs as tab (tab.id)}
      <button aria-pressed={active.id === tab.id} onclick={() => go(tab.id)}>{tab.label}</button>
    {/each}
  </nav>
</header>

<main>
  <Screen />
</main>

<style>
  .top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
    padding: 14px 16px;
    border-bottom: 1px solid var(--line);
    background: var(--panel);
  }
  .brand { color: var(--accent); font-size: 16px; }
  nav { display: flex; gap: 8px; }
  main { padding: 16px; max-width: 1100px; margin: 0 auto; }
</style>
