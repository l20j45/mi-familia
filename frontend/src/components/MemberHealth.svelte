<script>
  import Icon from './Icon.svelte';
 import { api, session } from '../lib/api.svelte.js';
 import { apiUrl } from '../lib/server.js';
 import { on } from '../lib/realtime.js';
 import { tempId, reconcile, takeById, insertAt, isTemp } from '../lib/optimistic.js';
 import MedicalEntryModal from './MedicalEntryModal.svelte';
 import MedicalStudyModal from './MedicalStudyModal.svelte';

 let { member, members = [], onclose } = $props();

 const SECTIONS = [
 { kind: 'alergia', icon: 'alert-triangle', label: 'Alergias' },
 { kind: 'condicion', icon: 'stethoscope', label: 'Condiciones' },
 { kind: 'medicacion', icon: 'pill', label: 'Medicación' },
 { kind: 'vacuna', icon: 'syringe', label: 'Vacunas' },
 { kind: 'nota', icon: 'file', label: 'Notas' },
 ];

 const KIND_LABEL = {
 alergia: 'Alergias',
 condicion: 'Condiciones',
 medicacion: 'Medicación',
 vacuna: 'Vacunas',
 nota: 'Notas',
 };

 const STUDY_LABEL = {
 analisis: 'Análisis',
 radiografia: 'Radiografía',
 ecografia: 'Ecografía',
 resonancia: 'Resonancia',
 tomografia: 'Tomografía',
 otro: 'Otro',
 };

 const STUDY_ICON = {
 analisis: 'flask-conical',
 radiografia: 'bone',
 ecografia: 'scan',
 resonancia: 'layers',
 tomografia: 'layers',
 otro: 'file',
 };

 let entries = $state([]);
 let vitals = $state([]);
 let studies = $state([]);
 let editing = $state(null);
 let studying = $state(false);
 let error = $state('');

 const todayIso = new Date().toISOString().slice(0, 10);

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
 // El WS se aplica en local, con dedupe por id.
 const off = on('*', (m) => {
 const p = m.payload ?? {};
 if (!m.type.startsWith('medical.')) return;
 if (m.type === 'medical.vital') {
 if (p.deleted) {
 takeById(vitals, p.id);
 return;
 }
 if (p.member_id !== member.member_id) return;
 if (p.id == null) return;
 const i = vitals.findIndex((v) => v.id === p.id);
 if (i === -1) vitals.unshift(p);
 else vitals[i] = p;
 vitals.sort((a, b) => (b.day ?? '').localeCompare(a.day ?? ''));
 return;
 }
 if (m.type === 'medical.study') {
 if (p.deleted) {
 takeById(studies, p.id);
 return;
 }
 if (p.member_id !== member.member_id || p.id == null) return;
 const i = studies.findIndex((s) => s.id === p.id);
 if (i === -1) studies.unshift(p);
 else studies[i] = p;
 sortStudies();
 return;
 }
 // expediente: alta, cambio o borrado de una entrada
 if (p.deleted) {
 const i = entries.findIndex((e) => e.id === p.id);
 if (i !== -1) entries.splice(i, 1);
 return;
 }
 if (p.id == null) return;
 if (p.member_id !== member.member_id) {
 takeById(entries, p.id); // se ha movido a otro expediente
 return;
 }
 const i = entries.findIndex((e) => e.id === p.id);
 if (i === -1) entries.unshift(p);
 else entries[i] = p;
 sortEntries();
 });
 return off;
 });

 function byDayThenId(a, b) {
 const x = a.day ?? '';
 const y = b.day ?? '';
 if (x !== y) return y.localeCompare(x);
 if (typeof a.id === 'number' && typeof b.id === 'number') return b.id - a.id;
 return 0;
 }

 function sortEntries() {
 entries.sort((a, b) =>
 a.kind === b.kind ? byDayThenId(a, b): String(a.kind ?? '').localeCompare(String(b.kind ?? ''))
 );
 }

 function sortStudies() {
 studies.sort(byDayThenId);
 }

 function fmtDate(iso) {
 return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`: '';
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
 return `${i === 0 ? 'M': 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
 })
.join(' ');
 });

 async function delEntry(entry) {
 if (!confirm(`¿Eliminar "${entry.title}"?`)) return;
 if (isTemp(entry.id)) {
 error = 'Espera a que se guarde la entrada.';
 return;
 }
 error = '';
 // Optimista: desaparece ya; vuelve si el servidor falla
 const gone = takeById(entries, entry.id);
 try {
 await api.del(`/api/medical/records/${entry.id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(entries, gone.index, gone.value);
 }
 }

 // Alta y edición desde el modal: el expediente cambia antes del await.
 async function saveEntry(body, existing) {
 error = '';
 if (existing?.id && isTemp(existing.id)) {
 error = 'Espera a que se guarde la entrada.';
 return;
 }
 const other = body.member_id !== member.member_id;
 const row = {
 ...body,
 created_by: existing?.created_by ?? session.member?.id ?? null,
 member_name: other ? (members.find((m) => m.id === body.member_id)?.name ?? '?') : member.name,
 member_color: other ? (members.find((m) => m.id === body.member_id)?.color ?? '#64748b') : member.color,
 kind_label: KIND_LABEL[body.kind] ?? '',
 active: body.kind === 'medicacion' ? body.end_date === null || body.end_date >= todayIso: null,
 };
 if (existing?.id) {
 // Pasa a otro expediente: sale de este y el WS avisará al otro
 const gone = other ? takeById(entries, existing.id): null;
 if (!other) {
 const i = entries.findIndex((e) => e.id === existing.id);
 if (i !== -1) entries[i] = { ...existing, ...row };
 }
 try {
 const saved = await api.patch(`/api/medical/records/${existing.id}`, body);
 if (!other) applyEntry(saved);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(entries, gone.index, gone.value);
 else applyEntry(existing);
 }
 return;
 }
 if (!other) {
 const tmp = { id: tempId('entry'), ...row };
 entries.unshift(tmp);
 sortEntries();
 try {
 const saved = await api.post('/api/medical/records', body);
 reconcile(entries, tmp.id, saved);
 sortEntries();
 } catch (err) {
 error = err.message;
 takeById(entries, tmp.id);
 }
 return;
 }
 // Entrada de otro miembro: se guarda sin tocar este expediente
 try {
 await api.post('/api/medical/records', body);
 } catch (err) {
 error = err.message;
 }
 }

 function applyEntry(data) {
 if (!data || data.id == null) return;
 const i = entries.findIndex((e) => e.id === data.id);
 if (i === -1) entries.unshift(data);
 else entries[i] = data;
 sortEntries();
 }

 // Estudio escaneado: la fila aparece mientras se sube a Papra.
 async function saveStudy(p) {
 error = '';
 const tmp = {
 id: tempId('study'),
 member_id: member.member_id,
 kind: p.kind,
 kind_label: STUDY_LABEL[p.kind] ?? 'Otro',
 icon: STUDY_ICON[p.kind] ?? 'file',
 title: p.title || p.file?.name || 'Estudio',
 day: p.day || todayIso,
 provider: p.provider,
 notes: p.notes,
 filename: p.file?.name ?? '',
 papra_id: null,
 url: '',
 private: !!p.private,
 show_on_wall: !!p.show_on_wall,
 created_by: session.member?.id ?? null,
 };
 studies.unshift(tmp);
 sortStudies();
 try {
 const saved = await api.postForm('/api/medical/studies', p.form);
 reconcile(studies, tmp.id, saved);
 sortStudies();
 } catch (err) {
 error = err.message;
 takeById(studies, tmp.id);
 }
 }

 async function delVital(v) {
 if (isTemp(v.id)) {
 error = 'Espera a que se guarde la medición.';
 return;
 }
 error = '';
 const gone = takeById(vitals, v.id);
 try {
 await api.del(`/api/medical/vitals/${v.id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(vitals, gone.index, gone.value);
 }
 }

 async function downloadStudy(s) {
 if (!s.papra_id) return;
 try {
 const res = await fetch(apiUrl(`/api/papra/documents/${s.papra_id}/file`), {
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
 if (isTemp(s.id)) {
 error = 'Espera a que termine de subirse el estudio.';
 return;
 }
 error = '';
 const gone = takeById(studies, s.id);
 try {
 await api.del(`/api/medical/studies/${s.id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(studies, gone.index, gone.value);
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
 {#if age !== null}{age} años{#if member.birthday} · {fmtDate(member.birthday)}{/if}{/if}
 </small>
 </div>
 </section>

 <div class="chips">
 <span class="chip red"><Icon name="alert-triangle" size={13} />  {member.allergies} alergia{member.allergies === 1 ? '': 's'}</span>
 <span class="chip"><Icon name="stethoscope" size={13} />  {member.conditions} condición{member.conditions === 1 ? '': 'es'}</span>
 <span class="chip blue"> {member.active_meds} medicación activa</span>
 <span class="chip"><Icon name="stethoscope" size={13} />  {member.vaccines} vacuna{member.vaccines === 1 ? '': 's'}</span>
 {#if member.studies}<span class="chip"><Icon name="stethoscope" size={13} />  {member.studies} estudio{member.studies === 1 ? '': 's'}</span>{/if}
 </div>

 {#if member.next_appointment}
 <section class="card appt">
 <strong> Próxima cita</strong>
 <span>{member.next_appointment.title}</span>
 <small class="muted">
 {fmtDate(member.next_appointment.at.slice(0, 10))}
 {member.next_appointment.at.length > 10 ? ` · ${member.next_appointment.at.slice(11, 16)}`: ''}
 {#if member.next_appointment.doctor} · {member.next_appointment.doctor}{/if}
 </small>
 </section>
 {/if}

 {#if Object.keys(latestByKind).length}
 <section class="card vitals-strip">
 {#each Object.values(latestByKind) as v (v.kind)}
 <div class="vital-chip">
 <small class="muted"><Icon name={v.icon} size={16} /> {v.kind_label}</small>
 <strong>{v.value}{v.value2 !== null && v.value2 !== undefined ? `/${v.value2}`: ''} <small>{v.unit}</small></strong>
 </div>
 {/each}
 </section>
 {/if}

 {#if weightSeries.length > 1}
 <section class="card chart-card">
 <h3> Evolución del peso</h3>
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
 <strong>{#if e.private}<span class="priv" title="Privada: solo la persona que la creó puede verla"><Icon name="lock" size={12} /></span>{/if}{e.title}</strong>
 {#if e.dose || e.frequency}
 <small class="muted">{e.dose}{e.dose && e.frequency ? ' · ': ''}{e.frequency}</small>
 {/if}
 {#if e.detail}<small class="muted">{e.detail}</small>{/if}
 {#if e.end_date}
 <small class="muted">
 {e.active === false ? 'Terminó': 'Hasta'} {fmtDate(e.end_date)}
 {#if e.active === false} · inactiva{/if}
 </small>
 {/if}
 </div>
 <small class="muted">{fmtDate(e.day)}</small>
 <button class="ghost" onclick={() => (editing = e)} title="Editar"></button>
 <button class="ghost danger" onclick={() => delEntry(e)} title="Eliminar">✕</button>
 </div>
 {:else}
 <p class="empty">Sin registros.</p>
 {/each}
 </section>
 {/each}

 <section class="card list">
 <header class="sec-head">
 <h3> Estudios</h3>
 <button class="ghost" onclick={() => (studying = true)}>+</button>
 </header>
 {#each studies as s (s.id)}
 <div class="entry">
 <div class="entry-main">
 <strong>{#if s.private}<span class="priv" title="Privado: solo la persona que lo creó puede verlo"><Icon name="lock" size={12} /></span>{/if}<Icon name={s.icon} size={16} /> {s.title}</strong>
 <small class="muted">{s.kind_label}{s.provider ? ` · ${s.provider}`: ''}</small>
 {#if s.notes}<small class="muted">{s.notes}</small>{/if}
 </div>
 <small class="muted">{fmtDate(s.day)}</small>
 {#if s.papra_id}
 <button class="ghost" onclick={() => downloadStudy(s)} title="Descargar"></button>
 {/if}
 <button class="ghost danger" onclick={() => delStudy(s)} title="Eliminar">✕</button>
 </div>
 {:else}
 <p class="empty">Sin estudios. Sube aquí análisis, radiografías o ecografías.</p>
 {/each}
 </section>

 {#if vitals.length}
 <section class="card list">
 <h3> Mediciones recientes</h3>
 {#each vitals.slice(0, 10) as v (v.id)}
 <div class="entry">
 <div class="entry-main">
 <strong>{#if v.private}<span class="priv" title="Privada: solo la persona que la creó puede verla"><Icon name="lock" size={12} /></span>{/if}<Icon name={v.icon} size={16} /> {v.kind_label}: {v.value}{v.value2 !== null && v.value2 !== undefined ? `/${v.value2}`: ''} {v.unit}</strong>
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
 entry={editing.id ? editing: null}
 memberId={editing.member_id}
 members={members}
 onsave={saveEntry}
 onremove={delEntry}
 onclose={() => (editing = null)}
 />
{/if}

{#if studying}
 <MedicalStudyModal
 memberId={member.member_id}
 onsave={saveStudy}
 onclose={() => (studying = false)}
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
 font-weight: 500;
 }

.spacer {
 flex: 1;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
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
 font-weight: 600;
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
.chip.blue { border-color: var(--primary); color: var(--primary); background: var(--primary-soft); }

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
.priv {
 display: inline-flex;
 vertical-align: -0.15em;
 margin-right: 0.3rem;
 color: var(--muted);
}
</style>
