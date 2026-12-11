<script>
  import { api } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import AppointmentModal from './AppointmentModal.svelte';
  import MemberHealth from './MemberHealth.svelte';

  let { members = [], initialTab = null } = $props();

  const TABS = [
    { key: 'appointments', label: '📅 Citas médicas' },
    { key: 'records', label: '📋 Expediente' },
    { key: 'vitals', label: '📈 Signos vitales' },
  ];
  const VITAL_KINDS = [
    { key: 'peso', label: '⚖️ Peso', unit: 'kg', two: false },
    { key: 'talla', label: '📏 Talla', unit: 'cm', two: false },
    { key: 'presion', label: '🩸 Presión', unit: 'mmHg', two: true },
    { key: 'glucosa', label: '🍬 Glucosa', unit: 'mg/dL', two: false },
    { key: 'temperatura', label: '🌡️ Temperatura', unit: '°C', two: false },
    { key: 'pulso', label: '❤️ Pulso', unit: 'lpm', two: false },
    { key: 'saturacion', label: '🫁 Saturación', unit: '%', two: false },
  ];

  let tab = $state('appointments');
  let appts = $state([]);
  let overview = $state([]);
  let editingAppt = $state(null);
  let healthMember = $state(null); // mini-perfil abierto
  let error = $state('');

  // signos vitales
  let vitalMember = $state('');
  let vitals = $state([]);
  let vitalKind = $state('peso');
  let vitalValue = $state('');
  let vitalValue2 = $state('');
  let vitalDay = $state(new Date().toISOString().slice(0, 10));
  let vitalNotes = $state('');
  let busy = $state(false);

  $effect(() => {
    if (initialTab) tab = initialTab;
  });

  async function load() {
    try {
      const [a, o] = await Promise.all([
        api.get('/api/medical/appointments'),
        api.get('/api/medical/overview'),
      ]);
      appts = a;
      overview = o.members;
      if (!vitalMember && members.length) vitalMember = members[0].id;
    } catch { /* 401 handled globally */ }
  }

  async function loadVitals() {
    if (!vitalMember) return;
    try {
      vitals = await api.get(`/api/medical/vitals?member_id=${vitalMember}`);
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type.startsWith('appointment.') || m.type.startsWith('medical.')) {
        load();
        if (tab === 'vitals') loadVitals();
      }
    });
    return off;
  });

  $effect(() => {
    if (vitalMember) loadVitals();
  });

  function fmtDate(iso) {
    return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}` : '';
  }

  function fmtWhen(iso) {
    const d = fmtDate(iso.slice(0, 10));
    return iso.length > 10 ? `${d} · ${iso.slice(11, 16)}` : d;
  }

  async function addVital(e) {
    e.preventDefault();
    error = '';
    const value = parseFloat(String(vitalValue).replace(',', '.'));
    if (!value) {
      error = 'Pon un valor válido.';
      return;
    }
    const kindMeta = VITAL_KINDS.find((k) => k.key === vitalKind);
    busy = true;
    try {
      await api.post('/api/medical/vitals', {
        member_id: Number(vitalMember),
        kind: vitalKind,
        value,
        value2: kindMeta.two ? parseFloat(String(vitalValue2).replace(',', '.')) || null : null,
        day: vitalDay || null,
        notes: vitalNotes.trim(),
      });
      vitalValue = vitalValue2 = vitalNotes = '';
      loadVitals();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function delVital(v) {
    try {
      await api.del(`/api/medical/vitals/${v.id}`);
      loadVitals();
    } catch (err) {
      error = err.message;
    }
  }

  const todayIso = new Date().toISOString().slice(0, 10);
  const upcoming = $derived(
    appts
      .filter((a) => a.status === 'scheduled' && a.at.slice(0, 10) >= todayIso)
      .sort((a, b) => a.at.localeCompare(b.at))
  );
  const past = $derived(
    appts
      .filter((a) => a.status !== 'scheduled' || a.at.slice(0, 10) < todayIso)
      .sort((a, b) => b.at.localeCompare(a.at))
  );

  const vitalKindMeta = $derived(VITAL_KINDS.find((k) => k.key === vitalKind) ?? VITAL_KINDS[0]);
  const selectedVitalMember = $derived(members.find((m) => m.id === Number(vitalMember)));

  // serie del tipo seleccionado (cronológica, últimas 15)
  const vitalSeries = $derived(
    vitals.filter((v) => v.kind === vitalKind).slice(0, 15).reverse()
  );
  const vitalPath = $derived.by(() => {
    const pts = vitalSeries;
    if (pts.length < 2) return '';
    const values = pts.map((p) => p.value);
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min || 1;
    return pts
      .map((p, i) => {
        const x = (i / (pts.length - 1)) * 100;
        const y = 40 - ((p.value - min) / span) * 34 - 3;
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');
  });
</script>

{#if healthMember}
  <MemberHealth
    member={healthMember}
    {members}
    onclose={() => (healthMember = null)}
  />
{:else}
  <div class="salud">
    <div class="tabs">
      {#each TABS as t (t.key)}
        <button class:active={tab === t.key} onclick={() => (tab = t.key)}>{t.label}</button>
      {/each}
      <span class="spacer"></span>
      {#if tab === 'appointments'}
        <button class="primary" onclick={() => (editingAppt = {})}>+ Cita</button>
      {/if}
    </div>

    {#if error}<p class="error">{error}</p>{/if}

    {#if tab === 'appointments'}
      <section class="card">
        <h3>Próximas</h3>
        {#each upcoming as a (a.id)}
          <button class="row" onclick={() => (editingAppt = a)}>
            <span class="dot" style={`background:${a.member_color}`}></span>
            <span class="txt">
              <strong>{a.title}</strong>
              <small class="muted">{a.member_name}{a.doctor ? ` · ${a.doctor}` : ''}{a.place ? ` · ${a.place}` : ''}</small>
            </span>
            <span class="when">{fmtWhen(a.at)}</span>
          </button>
        {:else}
      <p class="empty">Sin citas programadas</p>
        {/each}
      </section>

      {#if past.length}
        <section class="card">
          <h3>Historial</h3>
          {#each past as a (a.id)}
            <button class="row muted-row" onclick={() => (editingAppt = a)}>
              <span class="dot" style={`background:${a.member_color}`}></span>
              <span class="txt">
                <strong>{a.title}</strong>
                <small class="muted">{a.member_name}{a.status === 'cancelled' ? ' · cancelada' : ''}</small>
              </span>
              <span class="when">{fmtWhen(a.at)}</span>
            </button>
          {/each}
        </section>
      {/if}
    {:else if tab === 'records'}
      <div class="grid">
        {#each overview as m (m.member_id)}
          <button class="card member" onclick={() => (healthMember = m)}>
            <span class="avatar" style={`background:${m.color}`}>{m.name.slice(0, 1).toUpperCase()}</span>
            <div class="minfo">
              <strong>{m.name}</strong>
              <div class="chips">
                {#if m.allergies}<span class="chip red">🚨 {m.allergies}</span>{/if}
                {#if m.conditions}<span class="chip">🩺 {m.conditions}</span>{/if}
                {#if m.active_meds}<span class="chip blue">💊 {m.active_meds}</span>{/if}
                {#if m.vaccines}<span class="chip">💉 {m.vaccines}</span>{/if}
                {#if m.studies}<span class="chip">🔬 {m.studies}</span>{/if}
                {#if !m.allergies && !m.conditions && !m.active_meds && !m.vaccines && !m.studies}
                  <span class="muted">Sin datos todavía</span>
                {/if}
              </div>
              {#if m.next_appointment}
                <small class="muted">📅 {m.next_appointment.title} · {fmtDate(m.next_appointment.at.slice(0, 10))}</small>
              {/if}
            </div>
            <span class="arrow">›</span>
          </button>
        {:else}
          <p class="empty">Añade miembros en Familia para empezar el expediente.</p>
        {/each}
      </div>
    {:else if tab === 'vitals'}
      <div class="vitals-top">
        <label>
          Miembro
          <select bind:value={vitalMember}>
            {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
          </select>
        </label>
        <label>
          Medición
          <select bind:value={vitalKind}>
            {#each VITAL_KINDS as k (k.key)}<option value={k.key}>{k.label}</option>{/each}
          </select>
        </label>
      </div>

      <form class="card add" onsubmit={addVital}>
        <div class="row">
          <input aria-label="Valor de la medición"
            type="text"
            inputmode="decimal"
            placeholder={vitalKindMeta.two ? 'Sistólica' : `Valor (${vitalKindMeta.unit})`}
            bind:value={vitalValue}
            required
          />
          {#if vitalKindMeta.two}
            <input type="text" inputmode="decimal" placeholder="Diastólica" aria-label="Diastólica" bind:value={vitalValue2} />
          {/if}
          <input type="date" bind:value={vitalDay} />
        </div>
        <input type="text" placeholder="Nota (opcional)" aria-label="Nota (opcional)" bind:value={vitalNotes} />
        <button class="primary" type="submit" disabled={busy}>Registrar medición</button>
      </form>

      {#if vitalSeries.length > 1}
        <section class="card">
          <h3>{vitalKindMeta.label} de {selectedVitalMember?.name ?? ''}</h3>
          <svg viewBox="0 0 100 40" preserveAspectRatio="none" class="chart">
            <path d={vitalPath} fill="none" stroke="var(--primary)" stroke-width="1.6" />
          </svg>
          <small class="muted">
            {vitalSeries[0].value} → {vitalSeries[vitalSeries.length - 1].value} {vitalKindMeta.unit}
            ({fmtDate(vitalSeries[0].day)} → {fmtDate(vitalSeries[vitalSeries.length - 1].day)})
          </small>
        </section>
      {/if}

      <section class="card">
        <h3>Mediciones</h3>
        {#each vitals.filter((v) => v.kind === vitalKind) as v (v.id)}
          <div class="row static">
            <span class="txt">
              <strong>{v.value}{v.value2 !== null && v.value2 !== undefined ? `/${v.value2}` : ''} {v.unit}</strong>
              {#if v.notes}<small class="muted">{v.notes}</small>{/if}
            </span>
            <span class="when">{fmtDate(v.day)}</span>
            <button class="ghost danger" onclick={() => delVital(v)}>✕</button>
          </div>
        {:else}
          <p class="empty">Sin mediciones de {vitalKindMeta.label.toLowerCase()} todavía.</p>
        {/each}
      </section>
    {/if}
  </div>
{/if}

{#if editingAppt}
  <AppointmentModal
    appt={editingAppt}
    {members}
    onclose={() => (editingAppt = null)}
  />
{/if}

<style>
  .salud {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 860px;
  }

  .tabs {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    flex-wrap: wrap;
  }

  .tabs button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: #fff;
  }

  .spacer {
    flex: 1;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 0.85rem 1rem;
  }

  .card h3 {
    margin: 0 0 0.4rem;
    font-size: 0.95rem;
  }

  .row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.45rem 0;
    border-bottom: 1px solid var(--border);
    background: none;
    border-left: none;
    border-right: none;
    border-top: none;
    width: 100%;
    text-align: left;
    cursor: pointer;
    color: var(--text);
  }

  .row:last-of-type {
    border-bottom: none;
  }

  .row.static {
    cursor: default;
  }

  .muted-row {
    opacity: 0.65;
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
    min-width: 0;
  }

  .when {
    white-space: nowrap;
    font-size: 0.8rem;
    color: var(--muted);
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
    gap: 0.6rem;
  }

  .member {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    text-align: left;
    cursor: pointer;
  }

  .member:hover {
    border-color: var(--primary);
  }

  .avatar {
    width: 2.6rem;
    height: 2.6rem;
    border-radius: 50%;
    display: grid;
    place-items: center;
    font-weight: 700;
    color: #fff;
    flex-shrink: 0;
  }

  .minfo {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    min-width: 0;
  }

  .chips {
    display: flex;
    gap: 0.25rem;
    flex-wrap: wrap;
  }

  .chip {
    border: 1px solid var(--border);
    background: var(--surface-2);
    border-radius: 999px;
    padding: 0 0.45rem;
    font-size: 0.72rem;
  }

  .chip.red { border-color: #ef4444; color: #ef4444; background: rgb(239 68 68 / 0.12); }
  .chip.blue { border-color: var(--primary); color: var(--primary); background: rgb(79 106 245 / 0.12); }

  .arrow {
    color: var(--muted);
    font-size: 1.3rem;
  }

  .vitals-top {
    display: flex;
    gap: 0.6rem;
    flex-wrap: wrap;
  }

  .vitals-top label {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    font-size: 0.82rem;
    flex: 1;
    min-width: 10rem;
  }

  .add {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .add .row {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(7rem, 1fr));
    gap: 0.45rem;
    border: none;
    padding: 0;
  }

  .chart {
    width: 100%;
    height: 4.5rem;
    display: block;
    margin: 0.3rem 0;
  }

  .muted {
    color: var(--muted);
    font-size: 0.78rem;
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
