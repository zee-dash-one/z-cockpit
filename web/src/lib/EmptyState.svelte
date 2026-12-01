<script>
  let { title = '', message = '' } = $props();
</script>

<div class="empty" role="status">
  <strong>{title}</strong>
  <p>{message}</p>
</div>

<style>
  .empty { border: 1px dashed var(--line); border-radius: var(--radius); padding: 28px; color: var(--muted); }
  .empty strong { color: var(--text); font-weight: 500; }
  .empty p { margin: 6px 0 0; }
</style>
