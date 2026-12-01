<script>
  // FocusRing: arcos decorativos ao redor do núcleo de foco. Não contém informação exclusiva.
  let { size = 360, children } = $props();
  const r = 46;
  const c = 50;
</script>

<div class="ring" style="--size: {size}px">
  <svg viewBox="0 0 100 100" aria-hidden="true" focusable="false">
    <circle cx={c} cy={c} r="48" class="base" />
    <circle cx={c} cy={c} r={r} class="arc arc-a" />
    <circle cx={c} cy={c} r="44" class="arc arc-b" />
    <circle cx={c} cy={c} r="40" class="arc arc-c" />
  </svg>
  <div class="core">{@render children?.()}</div>
</div>

<style>
  .ring { position: relative; width: var(--size); max-width: 100%; aspect-ratio: 1; display: grid; place-items: center; }
  svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  circle { fill: none; stroke-linecap: round; }
  .base { stroke: var(--geometry); stroke-opacity: 0.35; stroke-width: 0.25; }
  .arc { stroke: var(--focus); stroke-width: 0.9; }
  .arc-a { stroke-dasharray: 60 240; stroke-dashoffset: -20; }
  .arc-b { stroke-dasharray: 24 252; stroke-dashoffset: -150; stroke-opacity: 0.7; }
  .arc-c { stroke-dasharray: 90 160; stroke-dashoffset: -80; stroke-opacity: 0.45; }
  .core {
    position: relative;
    width: 62%;
    height: 62%;
    border-radius: 50%;
    border: 1px solid var(--line);
    background: radial-gradient(circle at 30% 20%, var(--focus-soft), transparent 60%), var(--surface-2);
    display: grid;
    align-content: center;
    padding: 12% 10%;
    text-align: center;
    overflow: hidden;
  }
</style>
