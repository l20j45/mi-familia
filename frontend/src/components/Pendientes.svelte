<script>
  import Icon from './Icon.svelte';
  import { api, session } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import { tempId, reconcile, takeById, insertAt, isTemp } from '../lib/optimistic.js';
  import PendingMedicalModal from './PendingMedicalModal.svelte';
  import { mapsHref, mapsLabel } from '../lib/maps.js';

  let { members = [], embedded = false } = $props();

  let items = $state([]);
  let filterMember = $state('all');
  let editing = $state(null);
  let error = $state('');
  let loaded = $state(false);

  async function load() {
    try {
      items = await api.get('/api/medical/pending');
    } catch {
      /* 401 handled globally */
    } finally {
      loaded = true;
    }
  }

  function sortItems() {
    items.sort(
      (a, b) =>
        Number(a.done) - Number(b.done) ||
        String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')) ||
        (Number(b.id) || 0) - (Number(a.id) || 0)
    );
  }

  function upsert(data) {
    if (!data || data.id == null) return;
    const i = items.findIndex((x) => x.id === data.id);
    if (i === -1) items.push(data);
    else items[i] = data;
    sortItems();
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (!m.type.startsWith('medical.pending')) return;
      const p = m.payload ?? {};
      if (m.type === 'medical.pending.deleted' || p.deleted) {
        takeById(items, p.id);
        return;
      }
      upsert(p);
    });
    return off;
  });

  function memberOf(id) {
    const m = members.find((x) => x.id === Number(id));
    if (!m) return { member_name: '?', member_color: '#64748b' };
    return {
      member_name: m.last_name ? `${m.name} ${m.last_name}` : m.name,
      member_color: m.color,
    };
  }

  async function savePending(body, existing) {
    error = '';
    if (existing?.id && isTemp(existing.id)) {
      error = 'Espera a que se guarde el pendiente.';
      return;
    }
    const who = memberOf(body.member_id);
    const kindLabel = body.kind === 'cita' ? 'Cita pendiente' : 'Tema médico';
    if (existing?.id) {
      const before = { ...existing };
      upsert({ ...before, ...body, ...who, kind_label: kindLabel });
      try {
        const saved = await api.patch(`/api/medical/pending/${existing.id}`, body);
        upsert(saved);
      } catch (err) {
        error = err.message;
        upsert(before);
      }
      return;
    }
    const tmp = {
      id: tempId('pending'),
      ...body,
      ...who,
      kind_label: kindLabel,
      created_by: session.member?.id ?? null,
      created_at: new Date().toISOString(),
    };
    upsert(tmp);
    try {
      const saved = await api.post('/api/medical/pending', body);
      reconcile(items, tmp.id, saved);
      // Si el WebSocket llegó antes que la respuesta HTTP puede haber duplicado por id.
      const seen = new Set();
      items = items.filter((x) => {
        if (seen.has(x.id)) return false;
        seen.add(x.id);
        return true;
      });
      sortItems();
    } catch (err) {
      error = err.message;
      takeById(items, tmp.id);
    }
  }

  async function toggleDone(item) {
    if (isTemp(item.id)) return;
    error = '';
    const before = { done: item.done, done_at: item.done_at };
    item.done = !item.done;
    item.done_at = item.done ? new Date().toISOString() : null;
    sortItems();
    try {
      const body = {
        member_id: item.member_id,
        kind: item.kind,
        title: item.title,
        doctor: item.doctor ?? '',
        place: item.place ?? '',
        notes: item.notes ?? '',
        done: item.done,
      };
      const saved = await api.patch(`/api/medical/pending/${item.id}`, body);
      upsert(saved);
    } catch (err) {
      item.done = before.done;
      item.done_at = before.done_at;
      sortItems();
      error = err.message;
    }
  }

  async function removePending(item) {
    if (isTemp(item.id)) return;
    error = '';
    const gone = takeById(items, item.id);
    try {
      await api.del(`/api/medical/pending/${item.id}`);
    } catch (err) {
      error = err.message;
      if (gone) insertAt(items, gone.index, gone.value);
      sortItems();
    }
  }

  function fmtDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleDateString('es-MX', { day: 'numeric', month: 'short' });
  }

  const filtered = $derived(
    items.filter((it) => filterMember === 'all' || it.member_id === Number(filterMember))
  );
  const pendingCitas = $derived(filtered.filter((it) => !it.done && it.kind === 'cita'));
  const pendingTemas = $derived(filtered.filter((it) => !it.done && it.kind === 'tema'));
  const resolved = $derived(filtered.filter((it) => it.done));
  const defaultMember = $derived(
    filterMember !== 'all' ? Number(filterMember) : (members[0]?.id ?? null)
  );
</script>

<div class="pendientes" class:embedded>
  {#if !embedded}
    <div class="head">
      <div>
        <h2>Pendientes médicos</h2>
        <p class="muted">Citas sin fecha y temas médicos por resolver, para no perderlos de vista.</p>
      </div>
      <button class="primary" onclick={() => (editing = { kind: 'tema' })}>+ Pendiente</button>
    </div>
  {:else}
    <div class="head">
      <p class="muted">
        Citas pendientes sin fecha y temas médicos por resolver. Se guardan aquí y también aparecen en el buscador global.
      </p>
      <button class="primary" onclick={() => (editing = { kind: 'tema' })}>+ Pendiente</button>
    </div>
  {/if}

  {#if members.length > 1}
    <div class="chips-filter" role="group" aria-label="Filtrar por persona">
      <button class:active={filterMember === 'all'} onclick={() => (filterMember = 'all')}>Todos</button>
      {#each members as m (m.id)}
        <button class:active={filterMember === String(m.id)} onclick={() => (filterMember = String(m.id))}>
          {m.name}
        </button>
      {/each}
    </div>
  {/if}

  {#if error}<p class="error">{error}</p>{/if}

  {#if !loaded}
    <section class="card"><p class="empty">Cargando…</p></section>
  {:else}
    <section class="card">
      <h3><Icon name="calendar" size={15} /> Citas pendientes sin fecha <span class="count">{pendingCitas.length}</span></h3>
      {#if pendingCitas.length}
        {#each pendingCitas as item (item.id)}
          {@render row(item)}
        {/each}
      {:else}
        <p class="empty">No hay citas pendientes por programar.</p>
      {/if}
    </section>

    <section class="card">
      <h3><Icon name="stethoscope" size={15} /> Temas médicos pendientes <span class="count">{pendingTemas.length}</span></h3>
      {#if pendingTemas.length}
        {#each pendingTemas as item (item.id)}
          {@render row(item)}
        {/each}
      {:else}
        <p class="empty">No hay temas médicos pendientes.</p>
      {/if}
    </section>

    {#if resolved.length}
      <section class="card resolved-card">
        <h3><Icon name="check" size={15} /> Resueltos <span class="count">{resolved.length}</span></h3>
        {#each resolved as item (item.id)}
          {@render row(item)}
        {/each}
      </section>
    {/if}
  {/if}
</div>

{#snippet row(item)}
  <div class="row" class:done={item.done}>
    <button
      type="button"
      class="check-btn"
      class:checked={item.done}
      onclick={() => toggleDone(item)}
      aria-label={item.done ? `Volver a pendiente: ${item.title}` : `Marcar como resuelto: ${item.title}`}
      title={item.done ? 'Volver a pendiente' : 'Marcar como resuelto'}
      disabled={isTemp(item.id)}
    >
      <span class="box">{#if item.done}✓{/if}</span>
    </button>
    <button type="button" class="row-main" onclick={() => (editing = item)}>
      <span class="txt">
        <strong>{item.title}</strong>
        <small class="muted">
          {item.member_name}{item.doctor ? ` · ${item.doctor}` : ''}{item.place ? ` · ${item.place}` : ''}
        </small>
        {#if item.notes}<small class="notes">{item.notes}</small>{/if}
      </span>
      <span class="when">{fmtDate(item.created_at)}</span>
    </button>
    {#if item.place}
      <a class="map-link" href={mapsHref(item.place)} target="_blank" rel="noopener noreferrer" title={`Abrir ${mapsLabel(item.place)} en Google Maps`} aria-label={`Abrir ${mapsLabel(item.place)} en Google Maps`}>
        <Icon name="pin" size={15} />
      </a>
    {/if}
    <button type="button" class="ghost danger" onclick={() => removePending(item)} title="Eliminar" aria-label={`Eliminar ${item.title}`}>
      <Icon name="trash" size={15} />
    </button>
  </div>
{/snippet}

{#if editing}
  <PendingMedicalModal
    pending={editing.id ? editing : null}
    defaultKind={editing.kind ?? 'tema'}
    defaultMemberId={defaultMember}
    {members}
    onsave={savePending}
    onremove={removePending}
    onclose={() => (editing = null)}
  />
{/if}

<style>
  .pendientes {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 860px;
  }

  .pendientes.embedded {
    max-width: none;
  }

  .head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.75rem;
    flex-wrap: wrap;
  }

  .head h2 {
    margin: 0 0 0.15rem;
    font-size: 1.25rem;
  }

  .head p {
    margin: 0;
  }

  .chips-filter {
    display: flex;
    gap: 0.35rem;
    flex-wrap: wrap;
  }

  .chips-filter button {
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--muted);
    border-radius: 999px;
    padding: 0.3rem 0.7rem;
    font-size: 0.8rem;
  }

  .chips-filter button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: var(--on-primary);
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.85rem 1rem;
  }

  .card h3 {
    margin: 0 0 0.4rem;
    font-size: 0.95rem;
    display: flex;
    align-items: center;
    gap: 0.35rem;
  }

  .count {
    font-size: 0.72rem;
    font-weight: 500;
    color: var(--muted);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 0 0.4rem;
  }

  .resolved-card {
    opacity: 0.82;
  }

  .map-link {
    display: grid;
    place-items: center;
    flex: 0 0 auto;
    width: 2rem;
    height: 2rem;
    border: 1px solid var(--border);
    border-radius: var(--radius-sm, 6px);
    background: var(--surface-2);
    color: var(--muted);
    text-decoration: none;
  }

  .map-link:hover,
  .map-link:focus-visible {
    border-color: var(--primary);
    color: var(--primary);
  }

  .row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.5rem 0;
    border-bottom: 1px solid var(--border);
  }

  .row:last-of-type {
    border-bottom: none;
  }

  .row.done .row-main .txt strong {
    text-decoration: line-through;
    color: var(--muted);
  }

  .check-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 0;
    border: none;
    background: none;
    flex-shrink: 0;
  }

  .box {
    width: 20px;
    height: 20px;
    border-radius: 6px;
    border: 1px solid var(--border-strong, var(--border));
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 0.78rem;
    color: var(--muted);
    background: var(--bg);
  }

  .check-btn.checked .box {
    background: var(--primary);
    border-color: var(--primary);
    color: var(--on-primary);
  }

  .row-main {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    flex: 1;
    min-width: 0;
    padding: 0;
    border: none;
    background: none;
    color: var(--text);
    font: inherit;
    text-align: left;
    cursor: pointer;
  }

  .txt {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    min-width: 0;
    flex: 1;
  }

  .txt strong {
    font-weight: 500;
    overflow-wrap: anywhere;
  }

  .notes {
    color: var(--muted);
    font-size: 0.78rem;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .when {
    white-space: nowrap;
    font-size: 0.75rem;
    color: var(--muted);
  }

  .empty {
    margin: 0;
    color: var(--muted);
    font-size: 0.85rem;
    padding: 0.15rem 0;
  }

  .error {
    margin: 0;
    color: #e5534b;
    font-size: 0.85rem;
  }
</style>
