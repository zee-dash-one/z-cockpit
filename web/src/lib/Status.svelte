<script>
  // StatusIndicator: cor semântica sempre acompanhada de texto (regra da especificação).
  // tone: ok | warn | fail | unknown
  let { tone = 'unknown', label = '' } = $props();
</script>

<span class="status tone-{tone}">
  <span class="glyph" aria-hidden="true"></span>{label}
</span>

<style>
  .status {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-family: var(--mono);
    font-size: 12px;
    color: var(--muted);
    white-space: nowrap;
  }
  .glyph { width: 7px; height: 7px; border-radius: 50%; border: 1px solid currentColor; }
  .tone-ok { color: var(--ok); }
  .tone-ok .glyph { background: var(--ok); }
  .tone-warn { color: var(--warn); }
  .tone-warn .glyph { background: var(--warn); }
  .tone-fail { color: var(--fail); }
  .tone-fail .glyph { background: var(--fail); }
  .tone-unknown { color: var(--muted); }
  .tone-unknown .glyph { background: var(--unknown); border-color: var(--unknown); }
</style>
