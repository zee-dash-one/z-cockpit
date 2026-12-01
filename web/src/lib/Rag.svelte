<script>
  let { rag } = $props();
  const labels = { red: 'Sem próxima ação', yellow: 'Parking lot', green: 'Em dia' };
</script>

<span class="rag rag-{rag}" title={labels[rag]}>
  <span class="dot" aria-hidden="true"></span>{labels[rag]}
</span>

<style>
  .rag { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--muted); }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--muted); }
  .rag-red .dot { background: var(--red); }
  .rag-yellow .dot { background: var(--amber); }
  .rag-green .dot { background: var(--green); }
</style>
