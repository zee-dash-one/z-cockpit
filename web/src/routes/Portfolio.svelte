<script>
  import { getProjects, patchProject, STAGES } from '../lib/api.js';
  import Rag from '../lib/Rag.svelte';
  import NextAction from '../lib/NextAction.svelte';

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

  // Edição inline: cada alteração grava na hora (estágio e ativo) e recarrega a linha.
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

{#if error}<div class="banner err" role="alert">{error}</div>{/if}
{#each warnings as w}
  <div class="banner warn" role="status">{w}</div>
{/each}

<div class="table-wrap">
  <table>
    <thead>
      <tr>
        <th>Projeto</th>
        <th>Estágio</th>
        <th>Ativo</th>
        <th>Situação</th>
        <th>Próxima ação</th>
      </tr>
    </thead>
    <tbody>
      {#each projects as p (p.slug)}
        <tr>
          <td><strong>{p.name}</strong></td>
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
          <td><Rag rag={p.rag} /></td>
          <td class="next"><NextAction project={p} onsaved={load} /></td>
        </tr>
      {:else}
        <tr><td colspan="5" class="muted">Nenhum projeto. Rode o seed.</td></tr>
      {/each}
    </tbody>
  </table>
</div>

<style>
  .table-wrap { overflow-x: auto; border: 1px solid var(--line); border-radius: var(--radius); background: var(--panel); }
  table { width: 100%; border-collapse: collapse; min-width: 720px; }
  th, td { padding: 10px 12px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: middle; }
  th { color: var(--muted); font-weight: 600; font-size: 13px; }
  td.next { width: 40%; }
  .muted { color: var(--muted); }
  .banner { border: 1px solid var(--line); border-radius: var(--radius); padding: 10px 12px; margin-bottom: 10px; background: var(--panel); }
  .banner.warn { border-color: var(--amber); color: var(--amber); }
  .banner.err { border-color: var(--red); color: var(--red); }
</style>
