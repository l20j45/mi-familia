<script>
  import Icon from './Icon.svelte';
  import { api, session, mediaUrl } from '../lib/api.svelte.js';
  import { Lock } from 'lucide-svelte';
  import { on } from '../lib/realtime.js';
  import { tempId, reconcile, takeById, insertAt, isTemp } from '../lib/optimistic.js';
  import { whenOverlaysClosed } from '../lib/overlay.js';
  import FollowUpModal from './FollowUpModal.svelte';
  import { openPhotos } from '../lib/photoZoom.svelte.js';
  import { mapsHref, mapsLabel } from '../lib/maps.js';

  let { members = [], embedded = false, goto = null } = $props();

  let items = $state([]);
  let filterMember = $state('all');
  let editing = $state(null);
  let error = $state('');
  let loaded = $state(false);
  let calendarNotice = $state('');
  let calendarNoticeTimer = null;

  function openCalendarEvent(eventId) {
    if (eventId) whenOverlaysClosed(() => goto?.('calendar', { eventId }));
  }

  function showCalendarNotice(saved, wasEdit) {
    if (!saved?.calendar_event_id) return;
    calendarNotice = wasEdit
      ? 'Seguimiento actualizado y sincronizado con el calendario.'
      : 'Seguimiento añadido; la próxima cita también está en el calendario.';
    clearTimeout(calendarNoticeTimer);
    calendarNoticeTimer = setTimeout(() => (calendarNotice = ''), 4000);
  }

  const todayIso = new Date().toISOString().slice(0, 10);

  const STATUS_LABELS = {
    pending: 'Pendiente',
    done: 'Asistido',
    missed: 'No asistido',
    rescheduled: 'Reagendado',
    cancelled: 'Cancelado',
  };

  function serializeFollowup(f, overrides = {}) {
    return {
      member_id: f.member_id,
      kind: f.kind,
      title: f.title,
      doctor: f.doctor ?? '',
      place: f.place ?? '',
      day: f.day ?? null,
      notes: f.notes ?? '',
      next_date: f.next_date ?? null,
      status: f.status ?? 'pending',
      private: !!f.private,
      show_on_wall: !!f.show_on_wall,
      ...overrides,
    };
  }

  function openFollowupPhotos(f, index = 0) {
    const items = (f.photos ?? []).map((p) => ({
      src: mediaUrl(p.url),
      alt: p.caption || 'Foto del seguimiento',
    }));
    openPhotos(items, index);
  }

  async function load() {
    try {
      items = await api.get('/api/medical/followups');
    } catch {
      /* 401 handled globally */
    } finally {
      loaded = true;
    }
  }

  function sortItems() {
    items.sort((a, b) => {
      const d = String(b.day ?? '').localeCompare(String(a.day ?? ''));
      if (d !== 0) return d;
      if (typeof a.id === 'number' && typeof b.id === 'number') return b.id - a.id;
      return 0;
    });
  }

  function upsert(data) {
    if (!data || data.id == null) return;
    const i = items.findIndex((x) => x.id === data.id);
    if (i === -1) items.push(data);
    else items[i] = data;
    sortItems();
  }

  function apply(type, p) {
    if (type === 'followup.deleted') {
      takeById(items, p.id);
      return;
    }
    upsert(p);
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (!m.type.startsWith('followup.')) return;
      apply(m.type, m.payload ?? {});
    });
    return off;
  });

  function fmtDate(iso) {
    return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}` : '';
  }

  function memberOf(id) {
    const m = members.find((x) => x.id === Number(id));
    if (!m) return { member_name: '?', member_color: '#64748b' };
    return {
      member_name: m.last_name ? `${m.name} ${m.last_name}` : m.name,
      member_color: m.color,
    };
  }

  // Alta y edición desde el modal: la lista cambia al instante.
  async function saveFollowup(body, existing, pendingPhotos = []) {
    error = '';
    if (existing?.id && isTemp(existing.id)) {
      error = 'Espera a que se guarde el seguimiento.';
      return;
    }
    const who = memberOf(body.member_id);
    const kindLabel = {
      consulta: 'Consulta',
      receta: 'Receta',
      tratamiento: 'Tratamiento',
      control: 'Control',
      otro: 'Otro',
    }[body.kind] ?? 'Otro';
    const statusLabel = STATUS_LABELS[body.status] ?? 'Pendiente';
    if (existing?.id) {
      const before = { ...existing, photos: existing.photos ?? [] };
      upsert({ ...before, ...body, ...who, kind_label: kindLabel, status_label: statusLabel });
      try {
        const saved = await api.patch(`/api/medical/followups/${existing.id}`, body);
        upsert(saved);
        showCalendarNotice(saved, true);
      } catch (err) {
        error = err.message;
        upsert(before);
      }
      return;
    }
    const tmp = {
      id: tempId('followup'),
      ...body,
      ...who,
      kind_label: kindLabel,
      status_label: statusLabel,
      icon: 'clipboard',
      photos: [],
    };
    upsert(tmp);
    let saved;
    try {
      saved = await api.post('/api/medical/followups', body);
      reconcile(items, tmp.id, saved);
      sortItems();
      showCalendarNotice(saved, false);
    } catch (err) {
      error = err.message;
      takeById(items, tmp.id);
      return;
    }
    for (const p of pendingPhotos) {
      const form = new FormData();
      form.append('file', p.file);
      form.append('caption', p.caption ?? '');
      try {
        const updated = await api.postForm(`/api/medical/followups/${saved.id}/photos`, form);
        if (!updated?.queued) upsert(updated);
      } catch (err) {
        error = err.message || 'No se pudo subir alguna foto.';
      }
    }
  }

  function onUpdated(data) {
    if (!data || data.id == null) return;
    upsert(data);
    if (editing?.id === data.id) editing = data;
  }

  // Marca si asistió o no desde la propia fila; reagendar abre el modal para
  // poner la nueva fecha (que se sincroniza con el calendario).
  async function setStatus(f, status) {
    if (isTemp(f.id)) {
      error = 'Espera a que se guarde el seguimiento.';
      return;
    }
    if (status === 'rescheduled') {
      editing = { ...f, status: 'rescheduled' };
      return;
    }
    error = '';
    const before = { ...f };
    upsert({ ...f, status, status_label: STATUS_LABELS[status] ?? 'Pendiente' });
    try {
      const saved = await api.patch(`/api/medical/followups/${f.id}`, serializeFollowup(f, { status }));
      upsert(saved);
      showCalendarNotice(saved, true);
    } catch (err) {
      error = err.message;
      upsert(before);
    }
  }

  async function removeFollowup(f) {
    error = '';
    if (isTemp(f.id)) {
      error = 'Espera a que se guarde el seguimiento.';
      return;
    }
    const gone = takeById(items, f.id);
    try {
      await api.del(`/api/medical/followups/${f.id}`);
    } catch (err) {
      error = err.message;
      if (gone) insertAt(items, gone.index, gone.value);
      sortItems();
    }
  }

  const filtered = $derived(
    items.filter((f) => filterMember === 'all' || f.member_id === Number(filterMember))
  );

  // Próximas citas / controles ordenados por la fecha más cercana.
  const upcoming = $derived(
    filtered
      .filter(
        (f) =>
          f.next_date &&
          f.next_date >= todayIso &&
          f.status !== 'cancelled' &&
          f.status !== 'missed'
      )
      .sort((a, b) => String(a.next_date).localeCompare(String(b.next_date)))
  );

  const upcomingIds = $derived(new Set(upcoming.map((f) => f.id)));
  const past = $derived(filtered.filter((f) => !upcomingIds.has(f.id)));
</script>

<div class="seguimiento" class:embedded>
  {#if !embedded}
    <div class="head">
      <div>
        <h2>Seguimiento</h2>
        <p class="muted">Recetas, consultas y lo que tienes que manejar. Anota lo que te dijo el médico y guarda fotos.</p>
      </div>
      <button class="primary" onclick={() => (editing = {})}>+ Seguimiento</button>
    </div>
  {:else}
    <div class="head">
      <p class="muted">Recetas, consultas y controles. Anota lo que te dijo el médico, guarda fotos y la próxima cita.</p>
      <button class="primary" onclick={() => (editing = {})}>+ Seguimiento</button>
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
  {#if calendarNotice}<p class="cal-notice" role="status">{calendarNotice}</p>{/if}

  {#if upcoming.length}
    <section class="card">
      <h3><Icon name="calendar" size={15} /> Próximas citas y controles</h3>
      {#each upcoming as f (f.id)}
        <div class="row followup-row">
          <span class="dot" style={`background:${f.member_color}`}></span>
          {#if f.photos?.length}
            <button type="button" class="thumb-wrap" onclick={() => openFollowupPhotos(f)} title="Ver foto" aria-label={`Ver fotos de ${f.title}`}>
              <img class="thumb" src={mediaUrl(f.photos[0].url)} alt={f.photos[0].caption || 'Foto del seguimiento'} />
              {#if f.photos.length > 1}<span class="thumb-more">+{f.photos.length - 1}</span>{/if}
            </button>
          {/if}
          <div class="row-content">
            <button type="button" class="row-main" onclick={() => (editing = f)}>
              <span class="txt">
                <span class="title-line">
                  <strong>{#if f.private}<span class="priv" title="Privado: solo tú lo ves"><Lock size={12} strokeWidth={1.5} /></span>{/if}{f.title}</strong>
                  <span class="kind">{f.kind_label}</span>
                  <span class="status-badge {f.status || 'pending'}">{f.status_label || STATUS_LABELS[f.status] || 'Pendiente'}</span>
                </span>
                <small class="muted">{f.member_name}{f.doctor ? ` · ${f.doctor}` : ''}{f.place ? ` · ${f.place}` : ''}</small>
                {#if f.notes}<small class="notes">{f.notes}</small>{/if}
              </span>
              <span class="when next">{fmtDate(f.next_date)}</span>
            </button>
            <div class="row-actions">
              <button type="button" class="status-btn" class:active={f.status === 'done'} onclick={() => setStatus(f, 'done')} aria-label={`Marcar ${f.title} como asistido`}>
                <Icon name="check" size={13} /> Asistí
              </button>
              <button type="button" class="status-btn" class:active={f.status === 'missed'} onclick={() => setStatus(f, 'missed')} aria-label={`Marcar ${f.title} como no asistido`}>
                <Icon name="x" size={13} /> No asistí
              </button>
              <button type="button" class="status-btn" class:active={f.status === 'rescheduled'} onclick={() => setStatus(f, 'rescheduled')} aria-label={`Reagendar ${f.title}`}>
                <Icon name="calendar" size={13} /> Reagendar
              </button>
              {#if f.place}
                <a class="cal-link map-link" href={mapsHref(f.place)} target="_blank" rel="noopener noreferrer" title={`Abrir ${mapsLabel(f.place)} en Google Maps`} aria-label={`Abrir ${mapsLabel(f.place)} en Google Maps`}>
                  <Icon name="pin" size={15} />
                </a>
              {/if}
              {#if f.calendar_event_id}
                <button
                  type="button"
                  class="cal-link"
                  onclick={() => openCalendarEvent(f.calendar_event_id)}
                  title="Ver en el calendario"
                  aria-label={`Ver ${f.title} en el calendario`}
                ><Icon name="calendar" size={15} /></button>
              {/if}
            </div>
          </div>
        </div>
      {/each}
    </section>
  {/if}

  {#if past.length}
  <section class="card">
    <h3>Registros</h3>
    {#each past as f (f.id)}
      <div class="row followup-row">
        <span class="dot" style={`background:${f.member_color}`}></span>
        {#if f.photos?.length}
          <button type="button" class="thumb-wrap" onclick={() => openFollowupPhotos(f)} title="Ver foto" aria-label={`Ver fotos de ${f.title}`}>
            <img class="thumb" src={mediaUrl(f.photos[0].url)} alt={f.photos[0].caption || 'Foto del seguimiento'} />
            {#if f.photos.length > 1}<span class="thumb-more">+{f.photos.length - 1}</span>{/if}
          </button>
        {/if}
        <div class="row-content">
          <button type="button" class="row-main" onclick={() => (editing = f)}>
            <span class="txt">
              <span class="title-line">
                <strong>{#if f.private}<span class="priv" title="Privado: solo tú lo ves"><Lock size={12} strokeWidth={1.5} /></span>{/if}{f.title}</strong>
                <span class="kind">{f.kind_label}</span>
                <span class="status-badge {f.status || 'pending'}">{f.status_label || STATUS_LABELS[f.status] || 'Pendiente'}</span>
              </span>
              <small class="muted">
                {f.member_name}{f.doctor ? ` · ${f.doctor}` : ''}{f.place ? ` · ${f.place}` : ''}
              </small>
              {#if f.notes}<small class="notes">{f.notes}</small>{/if}
              {#if f.next_date}<small class="next-line">Siguiente cita: {fmtDate(f.next_date)}</small>{/if}
            </span>
            <span class="when">{fmtDate(f.day)}</span>
          </button>
          <div class="row-actions">
            <button type="button" class="status-btn" class:active={f.status === 'done'} onclick={() => setStatus(f, 'done')} aria-label={`Marcar ${f.title} como asistido`}>
              <Icon name="check" size={13} /> Asistí
            </button>
            <button type="button" class="status-btn" class:active={f.status === 'missed'} onclick={() => setStatus(f, 'missed')} aria-label={`Marcar ${f.title} como no asistido`}>
              <Icon name="x" size={13} /> No asistí
            </button>
            <button type="button" class="status-btn" class:active={f.status === 'rescheduled'} onclick={() => setStatus(f, 'rescheduled')} aria-label={`Reagendar ${f.title}`}>
              <Icon name="calendar" size={13} /> Reagendar
            </button>
            {#if f.place}
              <a class="cal-link map-link" href={mapsHref(f.place)} target="_blank" rel="noopener noreferrer" title={`Abrir ${mapsLabel(f.place)} en Google Maps`} aria-label={`Abrir ${mapsLabel(f.place)} en Google Maps`}>
                <Icon name="pin" size={15} />
              </a>
            {/if}
            {#if f.calendar_event_id}
              <button
                type="button"
                class="cal-link"
                onclick={() => openCalendarEvent(f.calendar_event_id)}
                title="Ver en el calendario"
                aria-label={`Ver ${f.title} en el calendario`}
              ><Icon name="calendar" size={15} /></button>
            {/if}
          </div>
        </div>
      </div>
    {/each}
  </section>
  {:else if !upcoming.length}
  <section class="card">
    <p class="empty">
      {#if !loaded}
        Cargando…
      {:else}
        Sin seguimientos todavía. Añade una consulta, una receta o un control.
      {/if}
    </p>
  </section>
  {/if}

  {#if past.length && upcoming.length}
    <p class="muted count">{filtered.length} seguimiento{filtered.length === 1 ? '' : 's'} en total</p>
  {/if}
</div>

{#if editing}
  <FollowUpModal
    followup={editing.id ? editing : null}
    {members}
    onsave={saveFollowup}
    onremove={removeFollowup}
    onupdated={onUpdated}
    onopencalendar={(eventId) => {
      editing = null;
      openCalendarEvent(eventId);
    }}
    onclose={() => (editing = null)}
  />
{/if}

<style>
.seguimiento {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  max-width: 860px;
}

.seguimiento.embedded {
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
  cursor: pointer;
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

.row {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0.5rem 0;
  border-bottom: 1px solid var(--border);
  width: 100%;
}

.followup-row {
  align-items: flex-start;
}

.row-content {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.row-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.3rem;
}

.status-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.2rem 0.55rem;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface-2);
  color: var(--muted);
  font-size: 0.72rem;
  line-height: 1.4;
  cursor: pointer;
}

.status-btn:hover {
  color: var(--text);
  border-color: var(--border-strong);
}

.status-btn.active {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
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

.row:last-of-type {
  border-bottom: none;
}

.dot {
  width: 0.65rem;
  height: 0.65rem;
  border-radius: 50%;
  flex-shrink: 0;
}

.txt {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
  min-width: 0;
}

.title-line {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  flex-wrap: wrap;
}

.status-badge {
  font-size: 0.68rem;
  border-radius: 999px;
  padding: 0.05rem 0.45rem;
  border: 1px solid var(--border);
  color: var(--muted);
}

.status-badge.done {
  color: var(--ok);
  border-color: rgb(0 217 146 / 0.35);
}

.status-badge.missed,
.status-badge.cancelled {
  color: #e5534b;
  border-color: #e5534b55;
}

.status-badge.rescheduled {
  color: var(--warn);
  border-color: rgb(232 163 61 / 0.4);
}

.kind {
  font-size: 0.68rem;
  border: 1px solid var(--border);
  background: var(--surface-2);
  border-radius: 999px;
  padding: 0.05rem 0.45rem;
  color: var(--muted);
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

.next-line {
  color: var(--primary);
  font-size: 0.76rem;
}

.when {
  white-space: nowrap;
  font-size: 0.8rem;
  color: var(--muted);
}

.when.next {
  color: var(--primary);
  font-weight: 600;
}

.thumb-wrap {
  position: relative;
  flex-shrink: 0;
  width: 44px;
  height: 44px;
  padding: 0;
  border: none;
  background: none;
  border-radius: 8px;
  cursor: zoom-in;
}

.thumb-wrap:hover .thumb {
  border-color: var(--primary);
}

.thumb {
  width: 44px;
  height: 44px;
  object-fit: cover;
  border-radius: 8px;
  border: 1px solid var(--border);
  display: block;
  background: var(--bg);
}

.thumb-more {
  position: absolute;
  right: -0.3rem;
  bottom: -0.3rem;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 999px;
  font-size: 0.62rem;
  line-height: 1;
  padding: 0.12rem 0.28rem;
  color: var(--muted);
}

.muted {
  color: var(--muted);
  font-size: 0.8rem;
}

.empty {
  color: var(--muted);
  font-size: 0.88rem;
  margin: 0.2rem 0;
}

.count {
  text-align: right;
}

.error {
  color: #ef4444;
  font-size: 0.88rem;
  margin: 0;
}

.priv {
  display: inline-flex;
  vertical-align: -0.15em;
  margin-right: 0.3rem;
  color: var(--muted);
}

.map-link {
  text-decoration: none;
}

.cal-link {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 2rem;
  height: 2rem;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm, 6px);
  background: var(--surface-2);
  color: var(--muted);
  cursor: pointer;
}

.cal-link:hover,
.cal-link:focus-visible {
  border-color: var(--primary);
  color: var(--primary);
}

.cal-notice {
  margin: 0;
  padding: 0.45rem 0.7rem;
  border: 1px solid var(--primary);
  border-radius: var(--radius);
  background: var(--primary-soft);
  color: var(--text);
  font-size: 0.84rem;
}
</style>
