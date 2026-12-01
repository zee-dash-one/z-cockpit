<script>
  import { getToday, getLayout, putLayout, getSnapshot, STAGES } from '../lib/api.js';
  import FocusRing from '../lib/FocusRing.svelte';
  import Status from '../lib/Status.svelte';
  import NextAction from '../lib/NextAction.svelte';

  const LAYOUTS = [
    { id: 'cards', label: 'Cartões' },
    { id: 'list', label: 'Lista' },
    { id: 'stage', label: 'Por estágio' },
  ];

  // Mapeia o sinal da API para o estado visual. Sem próxima ação = atenção; geladeira = desconhecido.
  const toneOf = (rag) => ({ red: 'fail', yellow: 'unknown', green: 'ok' })[rag] ?? 'unknown';
  const labelOf = (rag) => ({ red: 'sem próxima ação', yellow: 'na geladeira', green: 'em dia' })[rag] ?? '';

  let data = $state(null);
  let layout = $state('cards');
  let error = $state('');
  let staleSince = $state('');
  let selected = $state(null); // FocusController: selecionar não muda regra, prioridade nem ativação

  async function load() {
    error = '';
    try {
      const [today, pref] = await Promise.all([getToday(), getLayout()]);
      data = today;
      layout = pref.layout;
      staleSince = '';
    } catch (e) {
      try {
        const snap = await getSnapshot();
        data = snap.today;
        staleSince = snap.sampled_at ?? 'hora desconhecida';
      } catch {
        error = `Sem API e sem snapshot: ${e.message}`;
      }
    }
    if (data && !data.active.some((p) => p.slug === selected)) {
      selected = data.active[0]?.slug ?? null;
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

  $effect(() => {
    load();
  });

  const focus = $derived(data?.active.find((p) => p.slug === selected) ?? null);
  const byStage = $derived(
    data ? STAGES.map((s) => ({ stage: s, items: data.active.filter((p) => p.stage === s) })).filter((g) => g.items.length) : []
  );

  // Atenções: ativos sem próxima ação primeiro; avisos da API em seguida (sem repetir a mesma origem).
  const attention = $derived(
    data
      ? [
          ...data.active
            .filter((p) => p.rag === 'red')
            .map((p) => ({ key: `acao-${p.slug}`, level: 'alta', text: `${p.name}: sem próxima ação`, slug: p.slug })),
          ...data.warnings
            .filter((w) => !w.startsWith('Ativos sem próxima ação'))
            .map((w, i) => ({ key: `aviso-${i}`, level: 'média', text: w, slug: null })),
        ]
      : []
  );
</script>

<header class="head">
  <h1 id="screen-title">Hoje</h1>
  <p class="muted">o que merece atenção agora</p>
</header>

{#if staleSince}
  <div class="banner" role="status">Sem conexão com a API. Mostrando o snapshot de {staleSince}.</div>
{/if}
{#if error}
  <div class="banner fail" role="alert">{error}</div>
{/if}

{#if data}
  <div class="focus-grid">
    <section class="focus" aria-labelledby="focus-title">
      <h2 id="focus-title" class="section">Projeto em foco</h2>
      {#if focus}
        <FocusRing size={340}>
          <span class="mono muted">projeto</span>
          <strong class="focus-name">{focus.name}</strong>
          <span class="mono muted">estágio: {focus.stage}</span>
          <Status tone={toneOf(focus.rag)} label={labelOf(focus.rag)} />
        </FocusRing>
        <div class="next">
          <span class="mono muted">próxima ação</span>
          <NextAction project={focus} onsaved={load} />
        </div>
      {:else}
        <p class="muted">Nenhum projeto ativo. Escolha até 3 no Portfólio.</p>
      {/if}
    </section>

    <section class="rail-projects" aria-labelledby="active-title">
      <div class="sectionhead">
        <h2 id="active-title" class="section">Projetos ativos ({data.active.length}/3)</h2>
        <div class="layouts" role="group" aria-label="Modo de exibição">
          {#each LAYOUTS as opt (opt.id)}
            <button type="button" aria-pressed={layout === opt.id} onclick={() => choose(opt.id)}>{opt.label}</button>
          {/each}
        </div>
      </div>

      {#if data.active.length === 0}
        <p class="muted">Nenhum projeto ativo.</p>
      {:else if layout === 'stage'}
        {#each byStage as g (g.stage)}
          <h3 class="stage-name mono">{g.stage}</h3>
          {#each g.items as p (p.slug)}
            <button type="button" class="proj" class:is-focus={p.slug === selected} onclick={() => (selected = p.slug)}>
              <span>{p.name}</span><Status tone={toneOf(p.rag)} label={labelOf(p.rag)} />
            </button>
          {/each}
        {/each}
      {:else}
        {#each data.active as p (p.slug)}
          <button
            type="button"
            class="proj {layout === 'list' ? 'as-list' : ''}"
            class:is-focus={p.slug === selected}
            aria-pressed={p.slug === selected}
            onclick={() => (selected = p.slug)}
          >
            <span class="proj-name">{p.name}</span>
            <span class="mono muted">{p.stage}</span>
            <Status tone={toneOf(p.rag)} label={labelOf(p.rag)} />
          </button>
        {/each}
      {/if}
    </section>
  </div>

  <div class="lower">
    <section class="panel" aria-labelledby="attn-title">
      <h2 id="attn-title" class="section">Atenções de hoje ({attention.length})</h2>
      {#if attention.length === 0}
        <p class="muted">Sem pendências. Nada pede atenção agora.</p>
      {:else}
        <ul class="attn">
          {#each attention as row (row.key)}
            <li>
              <span class="dot level-{row.level === 'alta' ? 'alta' : 'media'}" aria-hidden="true"></span>
              <span class="grow">{row.text}</span>
              <span class="mono muted">{row.level}</span>
            </li>
          {/each}
        </ul>
      {/if}
    </section>

    <section class="panel" aria-labelledby="infra-title">
      <h2 id="infra-title" class="section">Infraestrutura</h2>
      <p class="muted small">Coletores ainda não existem (tarefa 02). Estes estados não são medidos.</p>
      <ul class="infra">
        <li><span>Rede</span><Status tone="unknown" label="não medido" /></li>
        <li><span>Backup</span><Status tone="unknown" label="não medido" /></li>
        <li><span>Bancos</span><Status tone="unknown" label="não medido" /></li>
        <li><span>Certificados</span><Status tone="unknown" label="não medido" /></li>
      </ul>
    </section>

    <section class="panel" aria-labelledby="agents-title">
      <h2 id="agents-title" class="section">Agentes e aprovações</h2>
      <p class="muted">Fila de solicitações ainda não existe (tarefa 03). Nenhuma aprovação pendente.</p>
    </section>

    <section class="panel" aria-labelledby="cap-title">
      <h2 id="cap-title" class="section">Capacidade do foco</h2>
      <p class="mono">ativos: {data.active.length}/3 · geladeira: {data.parking_lot_count}</p>
    </section>
  </div>
{:else if !error}
  <p class="muted">Carregando…</p>
{/if}

<style>
  .head h1 { margin: 0; font-size: 30px; font-weight: 500; }
  .head p { margin: 2px 0 22px; }
  .section { font-size: 13px; font-weight: 500; letter-spacing: 0.04em; color: var(--muted); margin: 0 0 14px; text-transform: none; }
  .banner { border: 1px solid var(--line); border-radius: var(--radius); padding: 10px 14px; margin-bottom: 12px; background: var(--surface); }
  .banner.fail { border-color: var(--fail); color: var(--fail); }
  .focus-grid { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); gap: 28px; align-items: start; }
  .focus { display: grid; gap: 14px; justify-items: center; }
  .focus :global(.focus-name) { font-size: 22px; font-weight: 500; }
  .focus :global(.ring) { margin: 4px 0; }
  .next { width: 100%; max-width: 340px; display: grid; gap: 6px; }
  .rail-projects { display: grid; gap: 10px; }
  .sectionhead { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; }
  .layouts { display: flex; gap: 6px; }
  .proj {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 4px 12px;
    text-align: left;
    background: var(--surface);
    border-color: var(--line);
    padding: 12px 14px;
    border-radius: var(--radius);
  }
  .proj.as-list { grid-template-columns: 1fr auto auto; align-items: center; }
  .proj.is-focus { border-color: var(--focus); box-shadow: 0 0 0 1px var(--focus-soft); }
  .proj-name { font-weight: 500; }
  .stage-name { margin: 8px 0 0; color: var(--focus); }
  .lower { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; margin-top: 26px; }
  .panel { border-top: 1px solid var(--line); padding-top: 14px; min-width: 0; }
  .attn, .infra { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
  .attn li, .infra li { display: flex; align-items: center; gap: 10px; justify-content: space-between; }
  .grow { flex: 1; min-width: 0; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); flex: none; }
  .dot.level-alta { background: var(--fail); }
  .dot.level-media { background: var(--warn); }
  .small { font-size: 13px; margin: 0 0 10px; }
  .muted { color: var(--muted); }
  @media (max-width: 760px) {
    .focus-grid { grid-template-columns: 1fr; }
    .proj.as-list { grid-template-columns: 1fr; }
  }
</style>
