<script>
  import { getProjects, patchProject, STAGES } from '../lib/api.js';
  import Status from '../lib/Status.svelte';
  import NextAction from '../lib/NextAction.svelte';

  const toneOf = (rag) => ({ red: 'fail', yellow: 'unknown', green: 'ok' })[rag] ?? 'unknown';
  const labelOf = (rag) => ({ red: 'sem próxima ação', yellow: 'na geladeira', green: 'em dia' })[rag] ?? '';

  let projects = $state([]);
  let warnings = $state([]);
  let error = $state('');

  async function load() {
    error = '';
    try {
      const res = await getProjects();
      projects = res.projects;
    } catch (e) {
      error = `Não carregou o portfólio: ${e.message}`;
    }
  }

  // Edição em linha: estágio e ativo gravam na hora; a linha recarrega com o sinal novo.
  async function change(p, fields) {
    error = '';
    try {
      const res = await patchProject(p.slug, fields);
      warnings = res.warnings ?? [];
      await load();
    } catch (e) {
      error = `${p.name}: ${e.message}`;
    }
  }

  $effect(() => {
    load();
  });
</script>

<header class="head">
  <h1 id="screen-title">Portfólio</h1>
  <p class="muted">todos os projetos, com edição em linha</p>
</header>

{#if error}<div class="banner fail" role="alert">{error}</div>{/if}
{#each warnings as w}
  <div class="banner warn" role="status">{w}</div>
{/each}

<div class="table-wrap">
  <table>
    <thead>
      <tr>
        <th scope="col">Projeto</th>
        <th scope="col">Estágio</th>
        <th scope="col">Ativo</th>
        <th scope="col">Situação</th>
        <th scope="col">Próxima ação</th>
      </tr>
    </thead>
    <tbody>
      {#each projects as p (p.slug)}
        <tr>
          <td><strong class="name">{p.name}</strong></td>
          <td>
            <select
              aria-label="Estágio de {p.name}"
              value={p.stage}
              onchange={(e) => change(p, { stage: e.currentTarget.value })}
            >
              {#each STAGES as s (s)}
                <option value={s}>{s}</option>
              {/each}
            </select>
          </td>
          <td>
            <input
              type="checkbox"
              aria-label="Ativo: {p.name}"
              checked={p.is_active}
              onchange={(e) => change(p, { is_active: e.currentTarget.checked })}
            />
          </td>
          <td><Status tone={toneOf(p.rag)} label={labelOf(p.rag)} /></td>
          <td class="next"><NextAction project={p} onsaved={load} /></td>
        </tr>
      {:else}
        <tr><td colspan="5" class="muted">Nenhum projeto cadastrado.</td></tr>
      {/each}
    </tbody>
  </table>
</div>

<style>
  .head h1 { margin: 0; font-size: 30px; font-weight: 500; }
  .head p { margin: 2px 0 22px; }
  .muted { color: var(--muted); }
  .banner { border: 1px solid var(--line); border-radius: var(--radius); padding: 10px 14px; margin-bottom: 10px; background: var(--surface); }
  .banner.warn { border-color: var(--warn); color: var(--warn); }
  .banner.fail { border-color: var(--fail); color: var(--fail); }
  .table-wrap { overflow-x: auto; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
  table { width: 100%; border-collapse: collapse; min-width: 720px; }
  th, td { padding: 12px 14px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: middle; }
  th { color: var(--muted); font-weight: 500; font-size: 12.5px; letter-spacing: 0.03em; }
  tr:last-child td { border-bottom: 0; }
  td.next { width: 38%; }
  .name { font-weight: 500; }
</style>
