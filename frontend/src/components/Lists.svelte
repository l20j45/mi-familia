<script>
  import { api } from '../lib/api.svelte.js';

  let { lists, members, kind = null } = $props();

  let tab = $state('shopping'); // 'shopping' | 'todo'
  let activeListId = $state(null);
  let newText = $state('');
  let newListName = $state('');
  let newListRotates = $state(false);
  let creating = $state(false);
  let error = $state('');
  let toast = $state('');

  // Menu shortcut: open directly on Compras / Tareas.
  $effect(() => {
    if (kind) tab = kind;
  });

  const visibleLists = $derived(lists.filter((l) => l.kind === tab));
  const activeList = $derived(visibleLists.find((l) => l.id === activeListId) ?? visibleLists[0] ?? null);

  function pickTab(t) {
    tab = t;
    activeListId = null;
  }

  async function createList() {
    if (!newListName.trim()) return;
    error = '';
    try {
      await api.post('/api/lists', { name: newListName.trim(), kind: tab, rotates: newListRotates });
      newListName = '';
      newListRotates = false;
      creating = false;
    } catch (err) {
      error = err.message;
    }
  }

  async function rotate(lst) {
    error = toast = '';
    try {
      const res = await api.post(`/api/lists/${lst.id}/rotate`);
      toast = `🔄 Turno asignado a ${res.assigned_to} (${res.count} tareas)`;
      setTimeout(() => (toast = ''), 3500);
    } catch (err) {
      error = err.message;
    }
  }

  async function deleteList(lst) {
    if (!confirm(`¿Eliminar la lista "${lst.name}"?`)) return;
    error = '';
    try {
      await api.del(`/api/lists/${lst.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  async function addItem() {
    if (!newText.trim() || !activeList) return;
    error = '';
    const text = newText.trim();
    newText = '';
    try {
      await api.post(`/api/lists/${activeList.id}/items`, { text });
    } catch (err) {
      error = err.message;
    }
  }

  async function toggle(item) {
    error = '';
    try {
      await api.patch(`/api/lists/items/${item.id}`, { done: !item.done });
    } catch (err) {
      error = err.message;
    }
  }

  async function assign(item, memberId) {
    error = '';
    try {
      await api.patch(`/api/lists/items/${item.id}`, {
        member_id: memberId === '' ? null : Number(memberId),
      });
    } catch (err) {
      error = err.message;
    }
  }

  async function removeItem(item) {
    error = '';
    try {
      await api.del(`/api/lists/items/${item.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  const pending = $derived(
    activeList ? activeList.items.filter((i) => !i.done) : []
  );
  const doneItems = $derived(
    activeList ? activeList.items.filter((i) => i.done) : []
  );
</script>

<div class="lists">
  <div class="tabs">
    <button class:active={tab === 'shopping'} onclick={() => pickTab('shopping')}>
      🛒 Compras
    </button>
    <button class:active={tab === 'todo'} onclick={() => pickTab('todo')}>
      ✅ Tareas
    </button>
    <span class="spacer"></span>
    <button class="primary" onclick={() => (creating = true)}>+ Lista</button>
  </div>

  {#if creating}
    <div class="new-list">
      <input
        type="text"
        placeholder="Nombre de la lista (Ej. Supermercado)"
        bind:value={newListName}
        onkeydown={(e) => e.key === 'Enter' && createList()}
      />
      <label class="rotate-check">
        <input type="checkbox" bind:checked={newListRotates} />
        Rotación de turnos
      </label>
      <button class="primary" onclick={createList}>Crear</button>
      <button class="ghost" onclick={() => (creating = false)}>✕</button>
    </div>
  {/if}

  {#if error}<p class="error">{error}</p>{/if}

  <div class="board">
    <nav class="sidebar">
      {#each visibleLists as lst (lst.id)}
        <button
          class="list-btn"
          class:active={activeList && activeList.id === lst.id}
          onclick={() => (activeListId = lst.id)}
        >
          {lst.name}
          <span class="count">{lst.items.filter((i) => !i.done).length}</span>
        </button>
      {:else}
        <p class="empty">No hay listas todavía.</p>
      {/each}
    </nav>

    {#if activeList}
      <section class="panel">
        <header>
          <h3>{activeList.name}{activeList.rotates ? ' 🔄' : ''}</h3>
          <div class="head-actions">
            {#if activeList.rotates}
              <button onclick={() => rotate(activeList)} title="Asignar pendientes al siguiente miembro">
                🔄 Rotar turno
              </button>
            {/if}
            <button class="ghost danger" onclick={() => deleteList(activeList)}>🗑️</button>
          </div>
        </header>

        <form class="add-item" onsubmit={(e) => { e.preventDefault(); addItem(); }}>
          <input type="text" placeholder="Añadir elemento…" bind:value={newText} />
          <button class="primary" type="submit">+</button>
        </form>

        {#each pending as item (item.id)}
          <div class="item">
            <input type="checkbox" checked={item.done} onchange={() => toggle(item)} />
            <span class="text">{item.text}</span>
            <select
              class="assign"
              value={item.member_id ?? ''}
              onchange={(e) => assign(item, e.currentTarget.value)}
              title="Asignar a"
            >
              <option value="">—</option>
              {#each members as m (m.id)}
                <option value={m.id}>{m.name}</option>
              {/each}
            </select>
            {#if item.member_color}
              <span class="dot" style={`background:${item.member_color}`}></span>
            {/if}
            <button class="ghost" onclick={() => removeItem(item)}>✕</button>
          </div>
        {:else}
          <p class="empty">Nada pendiente ✨</p>
        {/each}

        {#if doneItems.length}
          <h4>Comprado / hecho</h4>
          {#each doneItems as item (item.id)}
            <div class="item done">
              <input type="checkbox" checked onchange={() => toggle(item)} />
              <span class="text">{item.text}</span>
              <button class="ghost" onclick={() => removeItem(item)}>✕</button>
            </div>
          {/each}
        {/if}
      </section>
    {:else}
      <section class="panel">
        <p class="empty">Crea o elige una lista para ver sus elementos.</p>
      </section>
    {/if}
  </div>

  {#if toast}
    <div class="toast">{toast}</div>
  {/if}
</div>

<style>
  .tabs {
    display: flex;
    gap: 0.4rem;
    margin-bottom: 0.75rem;
  }

  .tabs button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: #fff;
  }

  .spacer {
    flex: 1;
  }

  .new-list {
    display: flex;
    gap: 0.4rem;
    margin-bottom: 0.75rem;
    align-items: center;
  }

  .rotate-check {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.85rem;
    color: var(--muted);
    white-space: nowrap;
  }

  .head-actions {
    display: flex;
    align-items: center;
    gap: 0.3rem;
  }

  .toast {
    position: fixed;
    bottom: 5.5rem;
    left: 50%;
    transform: translateX(-50%);
    background: var(--text);
    color: var(--bg);
    padding: 0.6rem 1rem;
    border-radius: 999px;
    font-size: 0.9rem;
    box-shadow: var(--shadow);
    z-index: 60;
  }

  .board {
    display: grid;
    grid-template-columns: 1fr;
    gap: 0.75rem;
  }

  @media (min-width: 700px) {
    .board {
      grid-template-columns: 220px 1fr;
    }
  }

  .sidebar {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    align-content: start;
  }

  .list-btn {
    display: flex;
    justify-content: space-between;
    align-items: center;
    text-align: left;
    border-radius: 10px;
  }

  .list-btn.active {
    border-color: var(--primary);
    font-weight: 600;
  }

  .count {
    background: var(--bg);
    border-radius: 999px;
    font-size: 0.75rem;
    padding: 0.1rem 0.5rem;
    color: var(--muted);
  }

  .panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1rem;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
  }

  .panel header {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .panel h3,
  .panel h4 {
    margin: 0.25rem 0;
  }

  .panel h4 {
    color: var(--muted);
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.03em;
  }

  .item {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.35rem 0.25rem;
    border-bottom: 1px solid var(--border);
  }

  .item:last-of-type {
    border-bottom: none;
  }

  .item .text {
    flex: 1;
  }

  .item.done .text {
    text-decoration: line-through;
    color: var(--muted);
  }

  .assign {
    width: auto;
    padding: 0.2rem 0.4rem;
    font-size: 0.8rem;
  }

  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
  }

  .add-item {
    display: flex;
    gap: 0.4rem;
    margin-top: 0.5rem;
  }

  .empty {
    color: var(--muted);
    font-size: 0.9rem;
  }
</style>
