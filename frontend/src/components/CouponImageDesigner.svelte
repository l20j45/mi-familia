<script>
  import { untrack } from 'svelte';
  import { backguard } from '../lib/backguard.js';
  import { X, Check } from 'lucide-svelte';

  let { title = '', subtitle = '', onapply, onclose } = $props();

  const PALETTES = [
    { label: 'Tinta', from: '#1f3a5f', to: '#40658a', ink: '#f8f5ef', soft: '#d7e2ec' },
    { label: 'Cobre', from: '#7c4a35', to: '#b07a52', ink: '#fff8ef', soft: '#f2dfcc' },
    { label: 'Salvia', from: '#345246', to: '#5d7d68', ink: '#f5f8f3', soft: '#d8e6da' },
    { label: 'Cereza', from: '#6d2d3b', to: '#9b4b5c', ink: '#fff6f7', soft: '#ecd3d8' },
    { label: 'Noche', from: '#232832', to: '#454f60', ink: '#f4f5f8', soft: '#d5dbe5' },
  ];
  const SYMBOLS = ['🎁', '🍿', '🎬', '☕', '🍕', '🛋️', '🌙', '⭐', '🎲', '📚', '🚗', '🧹'];

  let canvas = $state(null);
  let palette = $state(0);
  let symbol = $state('🎁');
  let headline = $state(untrack(() => title) || 'Cupón familiar');
  let subline = $state(untrack(() => subtitle) || 'Un detalle para disfrutar juntos');
  let busy = $state(false);
  let error = $state('');

  function wrapLines(ctx, text, maxWidth) {
    const words = String(text ?? '').trim().split(/\s+/).filter(Boolean);
    if (!words.length) return [];
    const lines = [];
    let current = words[0];
    for (const word of words.slice(1)) {
      const next = `${current} ${word}`;
      if (ctx.measureText(next).width <= maxWidth) current = next;
      else {
        lines.push(current);
        current = word;
      }
    }
    lines.push(current);
    return lines.slice(0, 3);
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  function draw() {
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;
    const pal = PALETTES[palette] ?? PALETTES[0];

    const gradient = ctx.createLinearGradient(0, 0, w, h);
    gradient.addColorStop(0, pal.from);
    gradient.addColorStop(1, pal.to);
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    ctx.globalAlpha = 0.1;
    ctx.fillStyle = pal.ink;
    ctx.beginPath();
    ctx.arc(w - 70, 60, 180, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.arc(40, h - 20, 150, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.strokeStyle = pal.soft;
    ctx.globalAlpha = 0.45;
    ctx.lineWidth = 2;
    roundRect(ctx, 26, 26, w - 52, h - 52, 24);
    ctx.stroke();
    ctx.globalAlpha = 1;

    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    if (symbol) {
      ctx.font = '64px system-ui, -apple-system, sans-serif';
      ctx.fillText(symbol, w / 2, 126);
    }

    ctx.fillStyle = pal.ink;
    ctx.font = '700 48px system-ui, -apple-system, sans-serif';
    const lines = wrapLines(ctx, headline || 'Cupón familiar', w - 170);
    const startY = lines.length > 1 ? 238 : 260;
    lines.forEach((line, i) => ctx.fillText(line, w / 2, startY + i * 58));

    const lineY = startY + (lines.length - 1) * 58 + 42;
    ctx.strokeStyle = pal.soft;
    ctx.globalAlpha = 0.55;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(w / 2 - 46, lineY);
    ctx.lineTo(w / 2 + 46, lineY);
    ctx.stroke();
    ctx.globalAlpha = 1;

    ctx.fillStyle = pal.soft;
    ctx.font = '400 24px system-ui, -apple-system, sans-serif';
    const subLines = wrapLines(ctx, subline || '', w - 200);
    subLines.slice(0, 2).forEach((line, i) => {
      ctx.fillText(line, w / 2, lineY + 34 + i * 32);
    });
  }

  $effect(() => {
    palette;
    symbol;
    headline;
    subline;
    if (canvas) draw();
  });

  function apply() {
    if (!canvas || busy) return;
    error = '';
    if (!headline.trim()) {
      error = 'Escribe un título para la imagen.';
      return;
    }
    busy = true;
    try {
      draw();
      canvas.toBlob((blob) => {
        busy = false;
        if (!blob) {
          error = 'No se pudo generar la imagen.';
          return;
        }
        onapply?.(blob);
        onclose?.();
      }, 'image/png');
    } catch {
      busy = false;
      error = 'No se pudo generar la imagen.';
    }
  }
</script>

<div
  class="overlay"
  use:backguard={onclose}
  role="dialog"
  aria-modal="true"
  aria-label="Diseñar imagen del cupón"
  tabindex="-1"
  onclick={(e) => e.target === e.currentTarget && onclose()}
  onkeydown={(e) => e.key === 'Escape' && onclose()}
>
  <div class="modal">
    <header>
      <h3>Diseñar imagen del cupón</h3>
      <button type="button" class="ghost icon-btn" onclick={onclose} aria-label="Cerrar diseñador">
        <X size={17} strokeWidth={1.5} />
      </button>
    </header>

    <canvas bind:this={canvas} width="800" height="500" aria-label="Vista previa de la imagen del cupón"></canvas>

    <div class="fields">
      <label>
        Título de la imagen
        <input type="text" maxlength="60" bind:value={headline} />
      </label>
      <label>
        Texto inferior
        <input type="text" maxlength="90" bind:value={subline} />
      </label>
      <label>
        Símbolo
        <select bind:value={symbol} aria-label="Símbolo de la imagen">
          <option value="">Sin símbolo</option>
          {#each SYMBOLS as s (s)}
            <option value={s}>{s}</option>
          {/each}
        </select>
      </label>
    </div>

    <div class="row">
      <span class="row-label">Color</span>
      <div class="swatches" role="group" aria-label="Color de la imagen">
        {#each PALETTES as p, i (p.label)}
          <button
            type="button"
            class="swatch"
            class:active={palette === i}
            style={`--from:${p.from};--to:${p.to}`}
            aria-label={`Color ${p.label}`}
            aria-pressed={palette === i}
            onclick={() => (palette = i)}
          >
            {#if palette === i}<Check size={15} strokeWidth={2} />{/if}
          </button>
        {/each}
      </div>
    </div>

    {#if error}<p class="error" role="alert">{error}</p>{/if}

    <div class="actions">
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="button" class="primary" onclick={apply} disabled={busy}>
        {busy ? 'Generando…' : 'Usar esta imagen'}
      </button>
    </div>
  </div>
</div>

<style>
  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.55);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 70;
    overflow-y: auto;
  }

  .modal {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1rem;
    width: min(620px, 100%);
    max-height: calc(100dvh - 2rem);
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }

  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
  }

  h3 {
    margin: 0;
    font-size: 1rem;
  }

  .icon-btn {
    padding: 0.3rem;
  }

  canvas {
    width: 100%;
    height: auto;
    border-radius: var(--radius);
    border: 1px solid var(--border);
    display: block;
    background: var(--surface-2);
  }

  .fields {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 0.6rem;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 0.28rem;
    font-size: 0.82rem;
    color: var(--muted);
  }

  .row {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    flex-wrap: wrap;
  }

  .row-label {
    color: var(--muted);
    font-size: 0.82rem;
  }

  .swatches {
    display: flex;
    gap: 0.45rem;
    flex-wrap: wrap;
  }

  .swatch {
    width: 32px;
    height: 32px;
    padding: 0;
    border-radius: 999px;
    border: 2px solid transparent;
    background: linear-gradient(135deg, var(--from), var(--to));
    color: #fff;
    display: grid;
    place-items: center;
  }

  .swatch.active {
    border-color: var(--text);
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .error {
    margin: 0;
    color: var(--danger);
    font-size: 0.84rem;
  }
</style>
