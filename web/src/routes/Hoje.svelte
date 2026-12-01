<script>
  import { getToday, getLayout, putLayout, getSnapshot, STAGES } from '../lib/api.js';
  import Rag from '../lib/Rag.svelte';
  import NextAction from '../lib/NextAction.svelte';

  const LAYOUTS = [
    { id: 'cards', label: 'Cartões' },
    { id: 'list', label: 'Lista' },
    { id: 'stage', label: 'Por estágio' },
  ];

  let data = $state(null);
  let layout = $state('cards');
  let error = $state('');
  let staleSince = $state('');

  async function load() {
    error = '';
    try {
      const [today, pref] = await Promise.all([getToday(), getLayout()]);
      data = today;
      layout = pref.layout;
      staleSince = '';
    } catch (e) {
      // API fora: tenta o snapshot estático, com selo de idade.
      try {
        const snap = await getSnapshot();
        data = snap.today;
        staleSince = snap.sampled_at ?? 'hora desconhecida';
      } catch {
        error = `Sem API e sem snapshot: ${e.message}`;
      }
    }
  }

  async function choose(id) {
    layout = id;
    try {
      await putLayout(id);
    } catch (e) {
      error = `Não salvou o layout: ${e.message}`;
    }
  }

  // Após salvar a próxima ação, recalcula a tela (RAG e avisos mudam no servidor).
  function onsaved() {
    load();
  }

  $effect(() => {
    load();
  });

  const byStage = $derived(
    data
      ? STAGES.map((s) => ({ stage: s, items: data.active.filter((p) => p.stage === s) })).filter(
          (g) => g.items.length
        )
      : []
  );
</script>

{#if staleSince}
  <div class="banner" role="status">Sem conexão com a API. Mostrando o snapshot de {staleSince}.</div>
{/if}
{#if error}
  <div class="banner err" role="alert">{error}</div>
{/if}

{#if data}
  {#each data.warnings as w}
    <div class="banner warn" role="status">{w}</div>
  {/each}

  <div class="bar">
    <span class="muted">{data.active.length} ativo(s) · {data.parking_lot_count} no parking lot</span>
    <div class="layouts" role="group" aria-label="Layout do Hoje">
      {#each LAYOUTS as opt (opt.id)}
        <button aria-pressed={layout === opt.id} onclick={() => choose(opt.id)}>{opt.label}</button>
      {/each}
    </div>
  </div>

  {#if data.active.length === 0}
    <p class="muted">Nenhum projeto ativo. Escolha até 3 no Portfólio.</p>
  {:else if layout === 'cards'}
    <div class="cards">
      {#each data.active as p (p.slug)}
        <article class="card">
          <h2>{p.name}</h2>
          <Rag rag={p.rag} />
          <NextAction project={p} {onsaved} />
        </article>
      {/each}
    </div>
  {:else if layout === 'list'}
    <ul class="list">
      {#each data.active as p (p.slug)}
        <li>
          <strong>{p.name}</strong>
          <Rag rag={p.rag} />
          <div class="grow"><NextAction project={p} {onsaved} /></div>
        </li>
      {/each}
    </ul>
  {:else}
    <div class="stages">
      {#each byStage as g (g.stage)}
        <section class="col">
          <h3>{g.stage}</h3>
          {#each g.items as p (p.slug)}
            <article class="card">
              <h2>{p.name}</h2>
              <Rag rag={p.rag} />
              <NextAction project={p} {onsaved} />
            </article>
          {/each}
        </section>
      {/each}
    </div>
  {/if}
{:else if !error}
  <p class="muted">Carregando…</p>
{/if}

<style>
  .bar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin: 8px 0 14px; }
  .layouts { display: flex; gap: 6px; }
  .muted { color: var(--muted); }
  .banner { border: 1px solid var(--line); border-radius: var(--radius); padding: 10px 12px; margin-bottom: 10px; background: var(--panel); }
  .banner.warn { border-color: var(--amber); color: var(--amber); }
  .banner.err { border-color: var(--red); color: var(--red); }
  .cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; }
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: var(--radius); padding: 14px; display: grid; gap: 8px; }
  .card h2 { margin: 0; font-size: 17px; }
  .list { list-style: none; padding: 0; margin: 0; display: grid; gap: 8px; }
  .list li { display: grid; grid-template-columns: 180px 170px 1fr; gap: 12px; align-items: center; background: var(--panel); border: 1px solid var(--line); border-radius: var(--radius); padding: 10px 12px; }
  .grow { min-width: 0; }
  .stages { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 16px; align-items: start; }
  .col { display: grid; gap: 10px; }
  .col h3 { margin: 0; color: var(--accent); text-transform: capitalize; font-size: 14px; }
  @media (max-width: 640px) {
    .list li { grid-template-columns: 1fr; }
  }
</style>
