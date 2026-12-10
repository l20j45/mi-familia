<script>
  import { api } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import MaintenanceModal from './MaintenanceModal.svelte';

  let items = $state([]);
  let editing = $state(null);
  let error = $state('');

  async function load() {
    try {
      items = await api.get('/api/maintenance');
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type.startsWith('maintenance.')) load();
    });
    return off;
  });

  async function markDone(item) {
    try {
      await api.post(`/api/maintenance/${item.id}/done`);
    } catch (err) {
      error = err.message;
    }
  }

  async function remove(item) {
    if (!confirm(`¿Eliminar "${item.title}"?`)) return;
    try {
      await api.del(`/api/maintenance/${item.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  function fmtDate(iso) {
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
  }

  const sorted = $derived(
    [...items].sort((a, b) => {
      if (a.overdue !== b.overdue) return a.overdue ? -1 : 1;
      if (a.next_due && b.next_due) return a.next_due.localeCompare(b.next_due);
      return (a.next_due ? 1 : 0) - (b.next_due ? 1 : 0);
    })
  );
</script>

<div class="wrap">
  <div class="toolbar">
    <h2>🔧 Mantenimiento</h2>
    <span class="spacer"></span>
    <button class="primary" onclick={() => (editing = {})}>+ Tarea</button>
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  <div class="list">
    {#each sorted as item (item.id)}
      <div class="card" class:overdue={item.overdue}>
        <div class="head">
          <div class="info">
            <strong>{item.title}</strong>
            <small class="muted">
              Cada {item.interval_days} días
              {#if item.next_due}
                · próxima: {fmtDate(item.next_due)}
              {:else}
                · sin registrar aún
              {/if}
            </small>
            {#if item.notes}<small class="muted">📝 {item.notes}</small>{/if}
          </div>
          {#if item.overdue}
            <span class="pill red">⚠️ Atrasada</span>
          {:else if item.soon}
            <span class="pill amber">⏳ Pronto</span>
          {/if}
          <div class="actions">
            <button class="primary sm" onclick={() => markDone(item)} title="Hecho hoy">✔ Hecho</button>
            <button class="ghost" onclick={() => (editing = item)}>✏️</button>
            <button class="ghost danger" onclick={() => remove(item)}>🗑️</button>
          </div>
        </div>
      </div>
    {:else}
      <p class="empty">Añade mantenimientos periódicos: cambio de filtros, ITV, revisión del calentón…</p>
    {/each}
  </div>
</div>

{#if editing}
  <MaintenanceModal item={editing} onclose={() => (editing = null)} />
{/if}

<style>
  .wrap {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 760px;
  }

  .toolbar {
    display: flex;
    align-items: center;
  }

  .toolbar h2 {
    margin: 0;
    font-size: 1.1rem;
  }

  .spacer {
    flex: 1;
  }

  .list {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 0.8rem 1rem;
  }

  .card.overdue {
    border-color: rgb(239 68 68 / 0.45);
  }

  .head {
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .info {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .muted {
    color: var(--muted);
  }

  .pill {
    font-size: 0.72rem;
    font-weight: 700;
    padding: 0.2rem 0.55rem;
    border-radius: 999px;
    white-space: nowrap;
  }

  .pill.red {
    background: rgb(239 68 68 / 0.9);
    color: #fff;
  }

  .pill.amber {
    background: #fde68a;
    color: #92400e;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.25rem;
  }

  .sm {
    padding: 0.3rem 0.6rem;
    font-size: 0.8rem;
  }

  .empty {
    color: var(--muted);
    text-align: center;
    margin: 1.5rem 0;
  }
</style>
