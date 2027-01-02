<script>
  import { backguard } from '../lib/backguard.js';
  import { Sparkles, Download, ExternalLink } from 'lucide-svelte';

  let {
    notice = null,
    updating = false,
    updateLabel = 'Actualizar',
    progress = '',
    error = '',
    onclose,
    onviewall,
    onupdate = null,
  } = $props();
</script>

<!-- unslop-anything-ignore clickable-div -->
<div
  class="overlay version-modal"
  role="dialog"
  aria-modal="true"
  aria-labelledby="version-modal-title"
  tabindex="-1"
  use:backguard={onclose}
  onclick={(e) => e.target === e.currentTarget && onclose()}
  onkeydown={(e) => e.key === 'Escape' && onclose()}
>
  <div class="modal">
    <div class="head">
      <span class="icon"><Sparkles size={18} strokeWidth={1.5} /></span>
      <div>
        <h3 id="version-modal-title">Hay una versión nueva</h3>
        <p class="version">Versión {notice.version}</p>
      </div>
    </div>

    {#if notice.changes?.length}
      <ul class="changes">
        {#each notice.changes as change, i (i)}
          <li>{change}</li>
        {/each}
      </ul>
    {:else}
      <p class="hint">La app se ha actualizado con mejoras y correcciones.</p>
    {/if}

    {#if updating && progress}
      <p class="hint" role="status">{progress}</p>
    {/if}
    {#if error}
      <p class="error" role="alert">{error}</p>
    {/if}

    <div class="actions">
      {#if notice.server && onupdate}
        <button type="button" class="primary" onclick={onupdate} disabled={updating}>
          <Download size={14} strokeWidth={1.5} /> {updating ? progress || 'Descargando…' : updateLabel}
        </button>
      {/if}
      <button type="button" class="ghost" onclick={onviewall}>
        Ver registro de cambios <ExternalLink size={13} strokeWidth={1.5} />
      </button>
      <span class="spacer"></span>
      <button type="button" onclick={onclose} disabled={updating}>Entendido</button>
    </div>
  </div>
</div>

<style>
  .overlay {
    position: fixed;
    inset: 0;
    z-index: 80;
    display: grid;
    place-items: center;
    padding: 1rem;
    background: rgb(0 0 0 / 0.6);
    animation: fw-fade-in 0.14s ease;
  }

  .modal {
    width: min(440px, 100%);
    max-height: 90dvh;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.8rem;
    padding: 1.2rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface);
    animation: fw-modal-in 0.16s ease;
  }

  .modal > * {
    flex-shrink: 0;
  }

  .head {
    display: flex;
    align-items: center;
    gap: 0.65rem;
  }

  .icon {
    display: grid;
    place-items: center;
    width: 2.3rem;
    height: 2.3rem;
    flex-shrink: 0;
    border-radius: 999px;
    background: var(--primary-soft);
    color: var(--primary);
  }

  h3 {
    margin: 0;
    font-size: 1.02rem;
  }

  .version {
    margin: 0.1rem 0 0;
    color: var(--muted);
    font-size: 0.82rem;
  }

  .changes {
    margin: 0;
    padding-left: 1.2rem;
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    color: var(--body);
    font-size: 0.88rem;
  }

  .hint {
    margin: 0;
    color: var(--muted);
    font-size: 0.88rem;
  }

  .error {
    margin: 0;
    color: var(--danger);
    font-size: 0.88rem;
  }

  .actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.4rem;
    margin-top: 0.15rem;
  }

  .actions button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.3rem;
    padding: 0.42rem 0.75rem;
    font-size: 0.84rem;
  }

  .spacer {
    flex: 1;
  }

  @media (prefers-reduced-motion: reduce) {
    .overlay,
    .modal {
      animation: none;
    }
  }
</style>
