<script>
  // Edição inline: grava ao sair do campo, só se mudou. Erro aparece abaixo.
  import { patchProject } from './api.js';

  let { project, onsaved = () => {} } = $props();
  let value = $state('');
  let saved = $state(project.next_action ?? '');
  let error = $state('');
  let busy = $state(false);

  $effect(() => {
    value = project.next_action ?? '';
    saved = project.next_action ?? '';
  });

  async function commit() {
    const next = value.trim();
    if (next === saved) return;
    busy = true;
    error = '';
    try {
      const res = await patchProject(project.slug, { next_action: next || null });
      saved = next;
      onsaved(res);
    } catch (e) {
      error = e.message;
      value = saved;
    } finally {
      busy = false;
    }
  }
</script>

<input
  class="next"
  aria-label="Próxima ação de {project.name}"
  placeholder="Defina a próxima ação"
  bind:value
  onblur={commit}
  onkeydown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
  disabled={busy}
/>
{#if error}<div class="err" role="alert">{error}</div>{/if}

<style>
  .next { width: 100%; }
  .err { color: var(--red); font-size: 13px; margin-top: 4px; }
</style>
