<script>
  import { api } from '../lib/api.svelte.js';

  let { onclose, goto } = $props();

  let q = $state('');
  let results = $state([]);
  let papraReady = $state(false);
  let busy = $state(false);
  let inputEl = $state(null);

  $effect(() => {
    inputEl?.focus();
    // Los resultados de Papra se mezclan solo si la integración está conectada.
    api.get('/api/papra/status').then((s) => (papraReady = !!(s.connected ?? s.configured))).catch(() => {});
  });

  let debounce;
  function oninput() {
    clearTimeout(debounce);
    if (!q.trim() || q.trim().length < 2) {
      results = [];
      return;
    }
    busy = true;
    debounce = setTimeout(async () => {
      try {
        const calls = [api.get(`/api/search?q=${encodeURIComponent(q.trim())}`)];
        if (papraReady) calls.push(api.get(`/api/papra/search?q=${encodeURIComponent(q.trim())}`));
        const [main, papra = []] = await Promise.all(calls);
        results = [
          ...main,
          ...papra.map((d) => ({
            view: '_papra',
            type: 'papra',
            icon: '🗂️',
            label: d.name,
            sub: 'Papra',
            url: d.url,
          })),
        ];
      } catch { /* ignore */ } finally {
        busy = false;
      }
    }, 300);
  }

  function open(r) {
    if (r.view === '_papra') {
      window.open(r.url, '_blank', 'noopener');
      onclose();
      return;
    }
    onclose();
    goto(r.view);
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <div class="panel">
    <input aria-label="Buscar"
      bind:this={inputEl}
      bind:value={q}
      oninput={oninput}
      type="text"
      placeholder="Buscar en todo: eventos, mensajes, recetas, documentos…"
    />

    {#if busy}
      <p class="muted">Buscando…</p>
    {:else if q.trim().length >= 2 && results.length === 0}
      <p class="muted">Sin resultados para "{q}"</p>
    {:else if results.length}
      <ul>
        {#each results as r (r.type + r.label)}
          <li>
            <button onclick={() => open(r)}>
              <span class="icon">{r.icon}</span>
              <span class="label">{r.label}</span>
              <span class="sub">{r.sub}</span>
            </button>
          </li>
        {/each}
      </ul>
    {:else}
      <p class="muted">Escribe para buscar en toda la app · Ctrl+K para abrir</p>
    {/if}
  </div>
</div>

<style>
  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.55);
    display: flex;
    justify-content: center;
    padding: 10vh 1rem 1rem;
    z-index: 80;
  }

  .panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    box-shadow: 0 20px 60px rgb(0 0 0 / 0.4);
    width: min(560px, 100%);
    height: fit-content;
    max-height: 70vh;
    overflow-y: auto;
    padding: 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }

  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  li button {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    width: 100%;
    border: none;
    background: transparent;
    border-radius: 10px;
    padding: 0.5rem 0.6rem;
    text-align: left;
  }

  li button:hover {
    background: var(--surface-2);
  }

  .icon {
    font-size: 1.05rem;
  }

  .label {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .sub {
    color: var(--muted);
    font-size: 0.78rem;
    white-space: nowrap;
  }

  .muted {
    color: var(--muted);
    font-size: 0.9rem;
    margin: 0.2rem 0;
  }
</style>
