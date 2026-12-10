<script>
  import { api } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import AppointmentModal from './AppointmentModal.svelte';
  import MedicalEntryModal from './MedicalEntryModal.svelte';

  let { members = [], initialTab = null } = $props();

  let tab = $state('appointments'); // 'appointments' | 'records'
  let selectedMember = $state(null); // member id for the record view
  let appointments = $state([]);
  let records = $state([]);
  let editingAppt = $state(null); // appointment or {}
  let editingEntry = $state(null); // entry or {} (needs selectedMember)
  let error = $state('');

  const KIND_ICONS = {
    alergia: '🚨', condicion: '🩺', medicacion: '💊', vacuna: '💉', nota: '📝',
  };

  async function loadAppointments() {
    try {
      appointments = await api.get('/api/medical/appointments');
    } catch { /* 401 handled globally */ }
  }

  async function loadRecords() {
    if (!selectedMember) return;
    try {
      records = await api.get(`/api/medical/records?member_id=${selectedMember}`);
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    if (initialTab) tab = initialTab;
  });

  $effect(() => {
    loadAppointments();
    const off = on('*', (m) => {
      if (m.type.startsWith('appointment.')) loadAppointments();
      if (m.type.startsWith('medical.')) loadRecords();
    });
    return off;
  });

  $effect(() => {
    loadRecords();
  });

  async function setStatus(appt, status) {
    try {
      await api.patch(`/api/medical/appointments/${appt.id}`, {
        member_id: appt.member_id, title: appt.title, doctor: appt.doctor,
        place: appt.place, at: appt.at, status, notes: appt.notes,
      });
    } catch (err) {
      error = err.message;
    }
  }

  async function removeAppt(appt) {
    if (!confirm(`¿Eliminar la cita "${appt.title}"?`)) return;
    try {
      await api.del(`/api/medical/appointments/${appt.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  async function removeEntry(entry) {
    if (!confirm(`¿Eliminar "${entry.title}" del expediente?`)) return;
    try {
      await api.del(`/api/medical/records/${entry.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  const upcoming = $derived(
    appointments
      .filter((a) => a.status === 'scheduled')
      .sort((a, b) => a.at.localeCompare(b.at))
  );
  const history = $derived(
    appointments
      .filter((a) => a.status !== 'scheduled')
      .sort((a, b) => b.at.localeCompare(a.at))
  );
  const byKind = $derived.by(() => {
    const map = new Map();
    for (const e of records) {
      if (!map.has(e.kind)) map.set(e.kind, []);
      map.get(e.kind).push(e);
    }
    return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  });

  function fmtWhen(iso) {
    const d = new Date(iso);
    return `${d.toLocaleDateString('es-ES', { weekday: 'short', day: 'numeric', month: 'short' })} · ${iso.slice(11, 16)}`;
  }

  function fmtDay(iso) {
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
  }

  function memberName(id) {
    return members.find((m) => m.id === id)?.name ?? '?';
  }
</script>

<div class="salud">
  <div class="toolbar">
    <h2>🩺 Salud</h2>
    <span class="spacer"></span>
    <div class="tabs">
      <button class:active={tab === 'appointments'} onclick={() => (tab = 'appointments')}>
        Citas médicas
      </button>
      <button class:active={tab === 'records'} onclick={() => (tab = 'records')}>
        Expediente
      </button>
    </div>
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  {#if tab === 'appointments'}
    <div class="section-head">
      <h3>Próximas citas</h3>
      <button class="primary" onclick={() => (editingAppt = {})}>+ Cita</button>
    </div>

    {#each upcoming as appt (appt.id)}
      <div class="card appt">
        <span class="date-badge" style={`background:${appt.member_color}`}>
          <b>{new Date(appt.at).getDate()}</b>
          <small>{new Date(appt.at).toLocaleDateString('es-ES', { month: 'short' })}</small>
        </span>
        <div class="appt-info">
          <strong>{appt.title}</strong>
          <small class="muted">
            {memberName(appt.member_id)} · {fmtWhen(appt.at)}
            {#if appt.doctor} · 🧑‍⚕️ {appt.doctor}{/if}
            {#if appt.place} · 📍 {appt.place}{/if}
          </small>
          {#if appt.notes}<small class="muted">📝 {appt.notes}</small>{/if}
        </div>
        <div class="appt-actions">
          <button class="primary sm" onclick={() => setStatus(appt, 'done')} title="Marcar realizada">✔</button>
          <button class="ghost" onclick={() => (editingAppt = appt)}>✏️</button>
          <button class="ghost danger" onclick={() => removeAppt(appt)}>🗑️</button>
        </div>
      </div>
    {:else}
      <p class="empty">Sin citas programadas 🌤️</p>
    {/each}

    {#if history.length}
      <h3 class="sub">Historial</h3>
      {#each history as appt (appt.id)}
        <div class="card appt dim">
          <div class="appt-info">
            <strong>
              {appt.title}
              {#if appt.status === 'cancelled'}<span class="pill red">cancelada</span>{/if}
            </strong>
            <small class="muted">
              {memberName(appt.member_id)} · {fmtWhen(appt.at)}
              {#if appt.doctor} · 🧑‍⚕️ {appt.doctor}{/if}
            </small>
          </div>
          <div class="appt-actions">
            <button class="ghost" onclick={() => setStatus(appt, 'scheduled')} title="Reactivar">↺</button>
            <button class="ghost danger" onclick={() => removeAppt(appt)}>🗑️</button>
          </div>
        </div>
      {/each}
    {/if}
  {:else}
    <div class="member-chips">
      {#each members as m (m.id)}
        <button
          class:active={selectedMember === m.id}
          onclick={() => (selectedMember = m.id)}
        >
          <span class="dot" style={`background:${m.color}`}></span>
          {m.name}
        </button>
      {/each}
    </div>

    {#if selectedMember}
      <div class="section-head">
        <h3>Expediente de {memberName(selectedMember)}</h3>
        <button class="primary" onclick={() => (editingEntry = {})}>+ Entrada</button>
      </div>

      {#each byKind as [kind, entries] (kind)}
        <h3 class="sub">{KIND_ICONS[kind]} {entries[0].kind_label.replace(/^[^ ]+ /, '')}</h3>
        {#each entries as entry (entry.id)}
          <div class="card entry">
            <div class="appt-info">
              <strong>{entry.title}</strong>
              {#if entry.day}<small class="muted">· {fmtDay(entry.day)}</small>{/if}
              {#if entry.detail}<small class="muted">📝 {entry.detail}</small>{/if}
            </div>
            <div class="appt-actions">
              <button class="ghost" onclick={() => (editingEntry = entry)}>✏️</button>
              <button class="ghost danger" onclick={() => removeEntry(entry)}>🗑️</button>
            </div>
          </div>
        {/each}
      {:else}
        <p class="empty">Expediente vacío: añade alergias, medicación, vacunas o notas.</p>
      {/each}
    {:else}
      <p class="empty">Elige una persona para ver su expediente médico.</p>
    {/if}
  {/if}
</div>

{#if editingAppt}
  <AppointmentModal
    appt={editingAppt}
    {members}
    onclose={() => (editingAppt = null)}
  />
{/if}

{#if editingEntry}
  <MedicalEntryModal
    entry={editingEntry}
    memberId={selectedMember}
    onclose={() => (editingEntry = null)}
  />
{/if}

<style>
  .salud {
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
    max-width: 760px;
  }

  .toolbar {
    display: flex;
    align-items: center;
    gap: 1rem;
  }

  .toolbar h2 {
    margin: 0;
    font-size: 1.1rem;
  }

  .spacer {
    flex: 1;
  }

  .tabs {
    display: flex;
    gap: 0.35rem;
  }

  .tabs button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: #fff;
  }

  .section-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .section-head h3,
  .sub {
    margin: 0.4rem 0 0;
    font-size: 1rem;
  }

  .sub {
    margin-top: 0.8rem;
    color: var(--muted);
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 0.7rem 0.9rem;
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .appt.dim {
    opacity: 0.65;
  }

  .date-badge {
    width: 46px;
    min-width: 46px;
    height: 46px;
    border-radius: 10px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    color: #fff;
    line-height: 1;
  }

  .date-badge b {
    font-size: 1.1rem;
  }

  .date-badge small {
    font-size: 0.62rem;
    text-transform: uppercase;
  }

  .appt-info {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .muted {
    color: var(--muted);
    font-size: 0.8rem;
  }

  .appt-actions {
    display: flex;
    align-items: center;
    gap: 0.25rem;
  }

  .sm {
    padding: 0.3rem 0.55rem;
    font-size: 0.8rem;
  }

  .pill {
    font-size: 0.68rem;
    padding: 0.1rem 0.45rem;
    border-radius: 999px;
    margin-left: 0.4rem;
  }

  .pill.red {
    background: rgb(239 68 68 / 0.85);
    color: #fff;
  }

  .member-chips {
    display: flex;
    gap: 0.4rem;
    flex-wrap: wrap;
  }

  .member-chips button {
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }

  .member-chips button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: #fff;
  }

  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
  }

  .empty {
    color: var(--muted);
    margin: 0.8rem 0;
  }
</style>
