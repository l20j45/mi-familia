<script>
  import { backguard } from '../lib/backguard.js';
  import { photoZoom, closeZoom } from '../lib/photoZoom.svelte.js';
  import { X, ZoomIn, ZoomOut, ChevronLeft, ChevronRight } from 'lucide-svelte';

  let scale = $state(1);
  let tx = $state(0);
  let ty = $state(0);
  let dragging = $state(false);
  let moved = false;
  let startX = 0;
  let startY = 0;
  let startTx = 0;
  let startTy = 0;

  const current = $derived(photoZoom.items[photoZoom.index] ?? null);
  const multiple = $derived(photoZoom.items.length > 1);

  function resetView() {
    scale = 1;
    tx = 0;
    ty = 0;
    dragging = false;
    moved = false;
  }

  function go(dir) {
    if (!multiple) return;
    const n = photoZoom.items.length;
    photoZoom.index = (photoZoom.index + dir + n) % n;
    resetView();
  }

  function zoomBy(delta) {
    scale = Math.min(4, Math.max(1, Math.round((scale + delta) * 100) / 100));
    if (scale === 1) {
      tx = 0;
      ty = 0;
    }
  }

  function toggleZoom() {
    if (scale > 1) {
      scale = 1;
      tx = 0;
      ty = 0;
    } else {
      scale = 2;
    }
  }

  function onPointerDown(e) {
    if (scale <= 1 || (e.pointerType === 'mouse' && e.button !== 0)) return;
    dragging = true;
    moved = false;
    startX = e.clientX;
    startY = e.clientY;
    startTx = tx;
    startTy = ty;
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      /* puntero ya liberado */
    }
  }

  function onPointerMove(e) {
    if (!dragging) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) moved = true;
    tx = startTx + dx;
    ty = startTy + dy;
  }

  function onPointerUp() {
    dragging = false;
  }

  function onImageClick() {
    if (moved) {
      moved = false;
      return;
    }
    toggleZoom();
  }

  $effect(() => {
    if (photoZoom.open && current) resetView();
  });

  $effect(() => {
    if (!photoZoom.open) return;
    const onKey = (e) => {
      if (e.key === 'Escape') closeZoom();
      else if (e.key === 'ArrowRight') go(1);
      else if (e.key === 'ArrowLeft') go(-1);
      else if (e.key === '+' || e.key === '=') zoomBy(0.25);
      else if (e.key === '-') zoomBy(-0.25);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });
</script>

{#if photoZoom.open && current}
  <div
    class="zoom-overlay"
    role="dialog"
    aria-modal="true"
    aria-label="Visor de fotos"
    tabindex="-1"
    use:backguard={closeZoom}
    onclick={(e) => e.target === e.currentTarget && closeZoom()}
    onkeydown={(e) => e.key === 'Escape' && closeZoom()}
  >
    <div class="zoom-top">
      <span class="zoom-count">
        {#if multiple}{photoZoom.index + 1} / {photoZoom.items.length}{/if}
      </span>
      <span class="spacer"></span>
      <button type="button" onclick={() => zoomBy(-0.25)} disabled={scale <= 1} title="Alejar" aria-label="Alejar">
        <ZoomOut size={18} strokeWidth={1.5} />
      </button>
      <button type="button" onclick={() => zoomBy(0.25)} disabled={scale >= 4} title="Acercar" aria-label="Acercar">
        <ZoomIn size={18} strokeWidth={1.5} />
      </button>
      <button type="button" onclick={closeZoom} title="Cerrar" aria-label="Cerrar visor">
        <X size={20} strokeWidth={1.5} />
      </button>
    </div>

    {#if multiple}
      <button type="button" class="zoom-nav prev" onclick={() => go(-1)} title="Anterior" aria-label="Foto anterior">
        <ChevronLeft size={28} strokeWidth={1.5} />
      </button>
      <button type="button" class="zoom-nav next" onclick={() => go(1)} title="Siguiente" aria-label="Foto siguiente">
        <ChevronRight size={28} strokeWidth={1.5} />
      </button>
    {/if}

    <div
      class="zoom-stage"
      role="presentation"
      onclick={(e) => e.target === e.currentTarget && closeZoom()}
      onkeydown={(e) => e.key === 'Escape' && closeZoom()}
    >
      {#key `${photoZoom.index}-${current.src}`}
        <div class="zoom-anim">
          <button
            type="button"
            class="zoom-frame"
            class:zoomed={scale > 1}
            class:dragging={dragging}
            style={`transform: translate(${tx}px, ${ty}px) scale(${scale})`}
            aria-label={scale > 1 ? 'Reducir foto' : 'Ampliar foto'}
            onpointerdown={onPointerDown}
            onpointermove={onPointerMove}
            onpointerup={onPointerUp}
            onpointercancel={onPointerUp}
            onclick={onImageClick}
          >
            <img src={current.src} alt={current.alt || 'Foto'} draggable="false" />
          </button>
        </div>
      {/key}
    </div>
    {#if current.alt}<p class="zoom-caption">{current.alt}</p>{/if}
  </div>
{/if}

<style>
  .zoom-overlay {
    position: fixed;
    inset: 0;
    z-index: 95;
    background: rgb(0 0 0 / 0.86);
    backdrop-filter: blur(4px);
    display: flex;
    flex-direction: column;
    animation: overlayIn 0.18s ease-out;
  }

  .zoom-top {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    padding: calc(0.65rem + env(safe-area-inset-top)) 0.85rem 0.4rem;
    color: #fff;
    z-index: 2;
  }

  .zoom-count {
    font-size: 0.82rem;
    opacity: 0.85;
  }

  .spacer {
    flex: 1;
  }

  .zoom-top button,
  .zoom-nav {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border: 1px solid rgb(255 255 255 / 0.25);
    background: rgb(20 20 20 / 0.55);
    color: #fff;
    border-radius: 999px;
    cursor: pointer;
    padding: 0.4rem;
    min-width: 38px;
    min-height: 38px;
  }

  .zoom-top button:hover:not(:disabled),
  .zoom-nav:hover {
    background: rgb(50 50 50 / 0.8);
  }

  .zoom-top button:disabled {
    opacity: 0.35;
    cursor: default;
  }

  .zoom-nav {
    position: absolute;
    top: 50%;
    transform: translateY(-50%);
    z-index: 3;
    min-width: 44px;
    min-height: 44px;
    padding: 0.45rem;
  }

  .zoom-nav.prev {
    left: 0.6rem;
  }

  .zoom-nav.next {
    right: 0.6rem;
  }

  .zoom-stage {
    flex: 1;
    min-height: 0;
    display: grid;
    place-items: center;
    overflow: hidden;
    padding: 0.5rem 1rem 1rem;
    touch-action: none;
  }

  .zoom-anim {
    animation: zoomPop 0.28s cubic-bezier(0.22, 0.61, 0.36, 1);
  }

  .zoom-frame {
    display: inline-flex;
    max-width: 94vw;
    max-height: 82dvh;
    border: 0;
    background: none;
    padding: 0;
    color: inherit;
    transition: transform 0.24s cubic-bezier(0.22, 0.61, 0.36, 1);
    transform-origin: center center;
    will-change: transform;
  }

  .zoom-frame.dragging {
    transition: none;
    cursor: grabbing;
  }

  .zoom-frame img {
    display: block;
    max-width: 94vw;
    max-height: 82dvh;
    width: auto;
    height: auto;
    border-radius: var(--radius);
    box-shadow: 0 24px 70px rgb(0 0 0 / 0.55);
    cursor: zoom-in;
    user-select: none;
    pointer-events: none;
  }

  .zoom-frame.zoomed {
    cursor: zoom-out;
  }

  .zoom-frame.dragging {
    cursor: grabbing;
  }

  .zoom-caption {
    margin: 0;
    padding: 0 1rem calc(0.85rem + env(safe-area-inset-bottom));
    text-align: center;
    color: rgb(255 255 255 / 0.86);
    font-size: 0.85rem;
  }

  @keyframes overlayIn {
    from {
      opacity: 0;
    }
    to {
      opacity: 1;
    }
  }

  @keyframes zoomPop {
    from {
      opacity: 0;
      transform: scale(0.84);
    }
    to {
      opacity: 1;
      transform: scale(1);
    }
  }
</style>
