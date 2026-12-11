<script>
  import { api, session } from '../lib/api.svelte.js';
  import MedicalEntryModal from './MedicalEntryModal.svelte';
  import MedicalStudyModal from './MedicalStudyModal.svelte';

  let { member, members = [], onclose } = $props();

  const SECTIONS = [
    { kind: 'alergia', label: '🚨 Alergias' },
    { kind: 'condicion', label: '🩺 Condiciones' },
    { kind: 'medicacion', label: '💊 Medicación' },
    { kind: 'vacuna', label: '💉 Vacunas' },
    { kind: 'nota', label: '📝 Notas' },
  ];

  let entries = $state([]);
  let vitals = $state([]);
  let studies = $state([]);
  let editing = $state(null);
  let studying = $state(false);
  let error = $state('');

  async function load() {
    try {
      const [r, v, s] = await Promise.all([
        api.get(`/api/medical/records?member_id=${member.member_id}`),
        api.get(`/api/medical/vitals?member_id=${member.member_id}`),
        api.get(`/api/medical/studies?member_id=${member.member_id}`),
      ]);
      entries = r;
      vitals = v;
      studies = s;
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
  });

  function fmtDate(iso) {
    return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}` : '';
  }

  function byKind(kind) {
    return entries.filter((e) => e.kind === kind);
  }

  const age = $derived.by(() => {
    if (!member.birthday) return null;
    const b = new Date(`${member.birthday}T00:00:00`);
    const now = new Date();
    let years = now.getFullYear() - b.getFullYear();
    const m = now.getMonth() - b.getMonth();
    if (m < 0 || (m === 0 && now.getDate() < b.getDate())) years--;
    return years;
  });

  // última medición por tipo, para la tira de resumen
  const latestByKind = $derived.by(() => {
    const out = {};
    for (const v of vitals) if (!out[v.kind]) out[v.kind] = v;
    return out;
  });

  // serie del peso para la mini-gráfica (últimas 12, orden cronológico)
  const weightSeries = $derived(
    vitals.filter((v) => v.kind === 'peso').slice(0, 12).reverse()
  );

  const weightPath = $derived.by(() => {
    const pts = weightSeries;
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

  async function delEntry(entry) {
    if (!confirm(`¿Eliminar "${entry.title}"?`)) return;
    try {
      await api.del(`/api/medical/records/${entry.id}`);
      load();
    } catch (err) {
      error = err.message;
    }
  }

  async function delVital(v) {
    try {
      await api.del(`/api/medical/vitals/${v.id}`);
      load();
    } catch (err) {
      error = err.message;
    }
  }

  async function downloadStudy(s) {
    if (!s.papra_id) return;
    try {
      const res = await fetch(`/api/papra/documents/${s.papra_id}/file`, {
        headers: { Authorization: `Bearer ${session.token}` },
      });
      if (!res.ok) throw new Error('No se pudo descargar el estudio');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = s.filename || `${s.title}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      error = err.message;
    }
  }

  async function delStudy(s) {
    if (!confirm(`¿Eliminar el estudio "${s.title}"? También se borra de Papra.`)) return;
    try {
      await api.del(`/api/medical/studies/${s.id}`);
      load();
    } catch (err) {
      error = err.message;
    }
  }
</script>

<div class="detail">
  <header>
    <button class="ghost back" onclick={onclose}>← Salud</button>
    <span class="spacer"></span>
    <button class="ghost" onclick={() => (editing = { member_id: member.member_id })}>
      + Entrada
    </button>
  </header>

  <section class="card profile">
    <span class="avatar" style={`background:${member.color}`}>
      {member.name.slice(0, 1).toUpperCase()}
    </span>
    <div class="info">
      <h2>{member.name}</h2>
      <small class="muted">
        {#if age !== null}{age} años{#if member.birthday} · 🎂 {fmtDate(member.birthday)}{/if}{/if}
      </small>
    </div>
  </section>

  <div class="chips">
    <span class="chip red">🚨 {member.allergies} alergia{member.allergies === 1 ? '' : 's'}</span>
    <span class="chip">🩺 {member.conditions} condición{member.conditions === 1 ? '' : 'es'}</span>
    <span class="chip blue">💊 {member.active_meds} medicación activa</span>
    <span class="chip">💉 {member.vaccines} vacuna{member.vaccines === 1 ? '' : 's'}</span>
    {#if member.studies}<span class="chip">🔬 {member.studies} estudio{member.studies === 1 ? '' : 's'}</span>{/if}
  </div>

  {#if member.next_appointment}
    <section class="card appt">
      <strong>📅 Próxima cita</strong>
      <span>{member.next_appointment.title}</span>
      <small class="muted">
        {fmtDate(member.next_appointment.at.slice(0, 10))}
        {member.next_appointment.at.length > 10 ? ` · ${member.next_appointment.at.slice(11, 16)}` : ''}
        {#if member.next_appointment.doctor} · {member.next_appointment.doctor}{/if}
      </small>
    </section>
  {/if}

  {#if Object.keys(latestByKind).length}
    <section class="card vitals-strip">
      {#each Object.values(latestByKind) as v (v.kind)}
        <div class="vital-chip">
          <small class="muted">{v.icon} {v.kind_label}</small>
          <strong>{v.value}{v.value2 !== null && v.value2 !== undefined ? `/${v.value2}` : ''} <small>{v.unit}</small></strong>
        </div>
      {/each}
    </section>
  {/if}

  {#if weightSeries.length > 1}
    <section class="card chart-card">
      <h3>⚖️ Evolución del peso</h3>
      <svg viewBox="0 0 100 40" preserveAspectRatio="none" class="chart">
        <path d={weightPath} fill="none" stroke="var(--primary)" stroke-width="1.6" />
      </svg>
      <small class="muted">
        {weightSeries[0].value} kg ({fmtDate(weightSeries[0].day)}) →
        {weightSeries[weightSeries.length - 1].value} kg ({fmtDate(weightSeries[weightSeries.length - 1].day)})
      </small>
    </section>
  {/if}

  {#if error}<p class="error">{error}</p>{/if}

  {#each SECTIONS as s (s.kind)}
    <section class="card list">
      <header class="sec-head">
        <h3>{s.label}</h3>
        <button class="ghost" onclick={() => (editing = { member_id: member.member_id, kind: s.kind })}>+</button>
      </header>
      {#each byKind(s.kind) as e (e.id)}
        <div class="entry" class:inactive={e.active === false}>
          <div class="entry-main">
            <strong>{e.title}</strong>
            {#if e.dose || e.frequency}
              <small class="muted">{e.dose}{e.dose && e.frequency ? ' · ' : ''}{e.frequency}</small>
            {/if}
            {#if e.detail}<small class="muted">{e.detail}</small>{/if}
            {#if e.end_date}
              <small class="muted">
                {e.active === false ? 'Terminó' : 'Hasta'} {fmtDate(e.end_date)}
                {#if e.active === false} · inactiva{/if}
              </small>
            {/if}
          </div>
          <small class="muted">{fmtDate(e.day)}</small>
          <button class="ghost" onclick={() => (editing = e)} title="Editar">✏️</button>
          <button class="ghost danger" onclick={() => delEntry(e)} title="Eliminar">✕</button>
        </div>
      {:else}
        <p class="empty">Sin registros.</p>
      {/each}
    </section>
  {/each}

  <section class="card list">
    <header class="sec-head">
      <h3>🔬 Estudios</h3>
      <button class="ghost" onclick={() => (studying = true)}>+</button>
    </header>
    {#each studies as s (s.id)}
      <div class="entry">
        <div class="entry-main">
          <strong>{s.icon} {s.title}</strong>
          <small class="muted">{s.kind_label}{s.provider ? ` · ${s.provider}` : ''}</small>
          {#if s.notes}<small class="muted">{s.notes}</small>{/if}
        </div>
        <small class="muted">{fmtDate(s.day)}</small>
        {#if s.papra_id}
          <button class="ghost" onclick={() => downloadStudy(s)} title="Descargar">⬇️</button>
        {/if}
        <button class="ghost danger" onclick={() => delStudy(s)} title="Eliminar">✕</button>
      </div>
    {:else}
      <p class="empty">Sin estudios. Sube aquí análisis, radiografías o ecografías.</p>
    {/each}
  </section>

  {#if vitals.length}
    <section class="card list">
      <h3>📈 Mediciones recientes</h3>
      {#each vitals.slice(0, 10) as v (v.id)}
        <div class="entry">
          <div class="entry-main">
            <strong>{v.icon} {v.kind_label}: {v.value}{v.value2 !== null && v.value2 !== undefined ? `/${v.value2}` : ''} {v.unit}</strong>
            {#if v.notes}<small class="muted">{v.notes}</small>{/if}
          </div>
          <small class="muted">{fmtDate(v.day)}</small>
          <button class="ghost danger" onclick={() => delVital(v)} title="Eliminar">✕</button>
        </div>
      {/each}
    </section>
  {/if}
</div>

{#if editing}
  <MedicalEntryModal
    entry={editing.id ? editing : null}
    memberId={editing.member_id}
    members={members}
    onclose={() => {
      editing = null;
      load();
    }}
  />
{/if}

{#if studying}
  <MedicalStudyModal
    memberId={member.member_id}
    onclose={() => {
      studying = false;
      load();
    }}
  />
{/if}

<style>
  .detail {
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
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
    padding: 0.85rem 1rem;
  }

  .profile {
    display: flex;
    align-items: center;
    gap: 0.8rem;
  }

  .avatar {
    width: 3rem;
    height: 3rem;
    border-radius: 50%;
    display: grid;
    place-items: center;
    font-size: 1.2rem;
    font-weight: 700;
    color: #fff;
  }

  .info h2 {
    margin: 0;
    font-size: 1.2rem;
  }

  .chips {
    display: flex;
    gap: 0.35rem;
    flex-wrap: wrap;
  }

  .chip {
    border: 1px solid var(--border);
    background: var(--surface-2);
    border-radius: 999px;
    padding: 0.15rem 0.55rem;
    font-size: 0.75rem;
  }

  .chip.red { border-color: #ef4444; color: #ef4444; background: rgb(239 68 68 / 0.12); }
  .chip.blue { border-color: var(--primary); color: var(--primary); background: rgb(79 106 245 / 0.12); }

  .appt {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
    border-color: var(--primary);
  }

  .vitals-strip {
    display: flex;
    gap: 0.8rem;
    flex-wrap: wrap;
  }

  .vital-chip {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
  }

  .vital-chip strong {
    font-size: 1rem;
  }

  .chart-card h3 {
    margin: 0 0 0.3rem;
    font-size: 0.92rem;
  }

  .chart {
    width: 100%;
    height: 4rem;
    display: block;
  }

  .list h3 {
    margin: 0 0 0.35rem;
    font-size: 0.92rem;
  }

  .sec-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .entry {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.4rem 0;
    border-bottom: 1px solid var(--border);
  }

  .entry:last-of-type {
    border-bottom: none;
  }

  .entry.inactive {
    opacity: 0.55;
  }

  .entry-main {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .muted {
    color: var(--muted);
    font-size: 0.78rem;
  }

  .empty {
    color: var(--muted);
    font-size: 0.85rem;
  }

  .error {
    color: #ef4444;
    font-size: 0.88rem;
  }
</style>
