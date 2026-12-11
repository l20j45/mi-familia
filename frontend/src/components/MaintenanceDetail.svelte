<script>
  import { api, money } from '../lib/api.svelte.js';

  let { item, onclose, onedit } = $props();

  let error = $state('');
  let busy = $state(false);
  let doneDay = $state(new Date().toISOString().slice(0, 10));
  let doneCost = $state('');
  let doneNotes = $state('');
  let fileInput = $state(null);

  function fmtDate(iso) {
    return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}` : '';
  }

  async function markDone(e) {
    e.preventDefault();
    error = '';
    busy = true;
    try {
      await api.post(`/api/maintenance/${item.id}/done`, {
        day: doneDay || null,
        cost: doneCost === '' ? null : parseFloat(String(doneCost).replace(',', '.')),
        notes: doneNotes.trim(),
      });
      doneCost = '';
      doneNotes = '';
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function delLog(id) {
    try {
      await api.del(`/api/maintenance/logs/${id}`);
    } catch (err) {
      error = err.message;
    }
  }

  async function uploadPhoto(e) {
    const file = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!file) return;
    try {
      const form = new FormData();
      form.append('file', file);
      await api.postForm(`/api/maintenance/${item.id}/photo`, form);
    } catch (err) {
      error = err.message;
    }
  }
</script>

<div class="detail">
  <header>
    <button class="ghost back" onclick={onclose}>← Mantenimiento</button>
    <span class="spacer"></span>
    <button class="ghost" onclick={() => onedit(item)}>✏️ Editar</button>
  </header>

  <section class="card profile">
    <div class="title-row">
      {#if item.image}
        <img src={item.image} alt={item.title} class="photo" />
      {:else}
        <span class="icon">{item.icon}</span>
      {/if}
      <div class="info">
        <strong>{item.title}</strong>
        <small class="muted">{item.category_label} · cada {item.interval_days} días{item.provider ? ` · ${item.provider}` : ''}</small>
        {#if item.member_name}<small class="muted">👤 {item.member_name}</small>{/if}
      </div>
      {#if item.next_due}
        <span class="pill" class:red={item.overdue} class:amber={item.soon}>
          {item.overdue
            ? `⚠️ ${Math.abs(item.days_left)} días tarde`
            : item.days_left === 0
              ? 'Hoy'
              : `📅 ${fmtDate(item.next_due)}`}
        </span>
      {:else}
        <span class="pill">Sin fecha</span>
      {/if}
    </div>
    {#if item.notes}<p class="muted notes">📝 {item.notes}</p>{/if}
    <div class="actions">
      <button class="ghost" onclick={() => fileInput.click()}>
        📷 {item.image ? 'Cambiar recibo' : 'Añadir foto del recibo'}
      </button>
      <input type="file" accept="image/*" hidden bind:this={fileInput} onchange={uploadPhoto} />
      <span class="spacer"></span>
      {#if item.total_cost}<small class="muted">Total histórico: {money(item.total_cost)}</small>{/if}
    </div>
  </section>

  <form class="card add" onsubmit={markDone}>
    <h3>✅ Registrar que se hizo</h3>
    <div class="row">
      <input type="date" bind:value={doneDay} />
      <input type="text" inputmode="decimal" placeholder="Coste (opcional)" aria-label="Coste (opcional)" bind:value={doneCost} />
    </div>
    <input type="text" placeholder="Notas (qué se cambió, taller…)" aria-label="Notas (qué se cambió, taller…)" bind:value={doneNotes} />
    <button class="primary" type="submit" disabled={busy}>Registrar y reprogramar</button>
  </form>

  {#if error}<p class="error">{error}</p>{/if}

  <section class="card list">
    <h3>Historial</h3>
    {#each item.logs ?? [] as l (l.id)}
      <div class="rec">
        <div class="rec-main">
          {#if l.cost !== null && l.cost !== undefined}
            <strong>{money(l.cost)}</strong>
          {:else}
            <strong class="muted">Sin coste</strong>
          {/if}
          {#if l.notes}<small class="muted">{l.notes}</small>{/if}
        </div>
        <small class="muted">{fmtDate(l.day)}</small>
        <button class="ghost danger" onclick={() => delLog(l.id)} title="Quitar">✕</button>
      </div>
    {:else}
      <p class="empty">Sin realizaciones registradas.</p>
    {/each}
  </section>
</div>

<style>
  .detail {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 720px;
  }

  header {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .back {
    font-weight: 700;
  }

  .spacer {
    flex: 1;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 0.9rem 1rem;
  }

  .title-row {
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .photo {
    width: 3.4rem;
    height: 3.4rem;
    border-radius: 12px;
    object-fit: cover;
    border: 1px solid var(--border);
  }

  .icon {
    font-size: 2rem;
  }

  .info {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .pill {
    border: 1px solid var(--border);
    background: var(--surface-2);
    border-radius: 999px;
    padding: 0.2rem 0.6rem;
    font-size: 0.75rem;
    white-space: nowrap;
  }

  .pill.red { background: rgb(239 68 68 / 0.15); border-color: #ef4444; color: #ef4444; }
  .pill.amber { background: rgb(250 204 21 / 0.15); border-color: #facc15; color: #facc15; }

  .notes {
    margin: 0.5rem 0 0;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-top: 0.7rem;
    flex-wrap: wrap;
  }

  .add {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .add h3,
  .list h3 {
    margin: 0;
    font-size: 0.95rem;
  }

  .row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.45rem;
  }

  .rec {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.45rem 0;
    border-bottom: 1px solid var(--border);
  }

  .rec:last-of-type {
    border-bottom: none;
  }

  .rec-main {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .muted {
    color: var(--muted);
    font-size: 0.8rem;
  }

  .empty {
    color: var(--muted);
    font-size: 0.88rem;
  }

  .error {
    color: #ef4444;
    font-size: 0.88rem;
  }
</style>
