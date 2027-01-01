<script>
  import Icon from './Icon.svelte';
 import { api, session, mediaUrl } from '../lib/api.svelte.js';
 import { Lock } from 'lucide-svelte';
 import PrivacyToggle from './PrivacyToggle.svelte';
 import { on } from '../lib/realtime.js';
 import { tempId, reconcile, takeById, insertAt, isTemp } from '../lib/optimistic.js';
 import { whenOverlaysClosed } from '../lib/overlay.js';
 import AppointmentModal from './AppointmentModal.svelte';
 import MemberHealth from './MemberHealth.svelte';
 import Seguimiento from './Seguimiento.svelte';
 import Dieta from './Dieta.svelte';
 import Pendientes from './Pendientes.svelte';
 import { openPhotos } from '../lib/photoZoom.svelte.js';
 import { mapsHref, mapsLabel } from '../lib/maps.js';

 let { members = [], initialTab = null, goto = null } = $props();

 const APPT_STATUS_LABELS = {
 scheduled: 'Programada',
 done: 'Asistida',
 missed: 'No asistida',
 rescheduled: 'Reagendada',
 cancelled: 'Cancelada',
 };

 function isActiveStatus(status) {
 return status === 'scheduled' || status === 'rescheduled';
 }

 const TABS = [
 { key: 'appointments', label: ' Citas médicas' },
 { key: 'records', label: ' Expediente' },
 { key: 'vitals', label: ' Signos vitales' },
 { key: 'followups', label: ' Seguimientos' },
 { key: 'diet', label: ' Dieta' },
 { key: 'pending', label: ' Pendientes' },
 ];
 function openApptPhotos(a, index = 0) {
 openPhotos(
 (a.photos ?? []).map((p) => ({
 src: mediaUrl(p.url),
 alt: p.caption || 'Foto de la cita',
 })),
 index
 );
 }

 const VITAL_KINDS = [
 { key: 'peso', label: 'Peso', unit: 'kg', icon: 'scale', two: false },
 { key: 'talla', label: 'Talla', unit: 'cm', icon: 'ruler', two: false },
 { key: 'presion', label: 'Presión', unit: 'mmHg', icon: 'heart-pulse', two: true },
 { key: 'glucosa', label: 'Glucosa', unit: 'mg/dL', icon: 'droplet', two: false },
 { key: 'temperatura', label: 'Temperatura', unit: '°C', icon: 'thermometer', two: false },
 { key: 'pulso', label: 'Pulso', unit: 'lpm', icon: 'heart-pulse', two: false },
 { key: 'saturacion', label: 'Saturación', unit: '%', icon: 'lungs', two: false },
 ];

 let tab = $state('appointments');
 let appts = $state([]);
 let overview = $state([]);
 let editingAppt = $state(null);
 let healthMember = $state(null); // mini-perfil abierto
 let error = $state('');
 let calendarNotice = $state('');
 let calendarNoticeTimer = null;

 function openCalendarEvent(eventId) {
 if (eventId) whenOverlaysClosed(() => goto?.('calendar', { eventId }));
 }

 function showCalendarNotice(saved, wasEdit) {
 if (!saved?.calendar_event_id) return;
 calendarNotice = wasEdit
 ? 'Cita actualizada y sincronizada con el calendario.'
 : 'Cita añadida; también está en el calendario.';
 clearTimeout(calendarNoticeTimer);
 calendarNoticeTimer = setTimeout(() => (calendarNotice = ''), 4000);
 }

 // signos vitales
 let vitalMember = $state('');
 let vitals = $state([]);
 let vitalKind = $state('peso');
 let vitalValue = $state('');
 let vitalValue2 = $state('');
 let vitalDay = $state(new Date().toISOString().slice(0, 10));
 let vitalNotes = $state('');
 let vitalPrivate = $state(false);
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

 function memberOf(id) {
 const m = members.find((x) => x.id === Number(id));
 if (!m) return { member_name: '?', member_color: '#64748b' };
 return {
 member_name: m.last_name ? `${m.name} ${m.last_name}`: m.name,
 member_color: m.color,
 };
 }

 function sortVitals() {
 vitals.sort((a, b) => ((b.day ?? '').localeCompare(a.day ?? '')));
 }

 // Inserta o sustituye una cita por id (WS y respuestas del API).
 function upsertAppt(data) {
 if (!data || data.id == null) return;
 const i = appts.findIndex((a) => a.id === data.id);
 if (i === -1) appts.push(data);
 else appts[i] = data;
 refreshAppointments();
 }

 // Próxima cita de cada miembro en el resumen del expediente.
 function refreshAppointments() {
 for (const m of overview) {
 m.next_appointment =
 appts
 .filter((a) => a.member_id === m.member_id && isActiveStatus(a.status) && a.at.slice(0, 10) >= todayIso)
 .sort((a, b) => a.at.localeCompare(b.at))[0] ?? null;
 }
 }

 // Contadores de la tarjeta del miembro a partir de sus entradas.
 function countEntries(m) {
 const list = m.entries ?? [];
 m.allergies = list.filter((e) => e.kind === 'alergia').length;
 m.conditions = list.filter((e) => e.kind === 'condicion').length;
 m.active_meds = list.filter((e) => e.kind === 'medicacion' && e.active !== false).length;
 m.vaccines = list.filter((e) => e.kind === 'vacuna').length;
 }

 // El WS se aplica en local (dedupe por id): nada de recargar el expediente.
 function applyMedical(type, p) {
 const m = overview.find((x) => x.member_id === p.member_id);
 if (type === 'medical.vital') {
 if (p.deleted) {
 takeById(vitals, p.id);
 return;
 }
 if (Number(vitalMember) === p.member_id) {
 const i = vitals.findIndex((v) => v.id === p.id);
 if (p.id != null) {
 if (i === -1) vitals.unshift(p);
 else vitals[i] = p;
 sortVitals();
 }
 }
 if (m && p.kind) {
 if (!m.latest_vitals) m.latest_vitals = {};
 const cur = m.latest_vitals[p.kind];
 if (!cur || (p.day ?? '') >= (cur.day ?? '')) m.latest_vitals[p.kind] = p;
 }
 return;
 }
 if (type === 'medical.study') {
 if (!m) {
 // un borrado llega solo con el id: se recarga el resumen
 if (p.deleted) load();
 return;
 }
 m.studies = Math.max(0, (m.studies ?? 0) + (p.deleted ? -1: 1));
 if (p.deleted) {
 if (m.last_study?.id === p.id) m.last_study = null;
 } else if (!m.last_study || (p.day ?? '') >= (m.last_study.day ?? '')) {
 m.last_study = p;
 }
 return;
 }
 // El borrado de una entrada también llega solo con el id: se busca su dueño
 const owner =
 m ?? (p.deleted ? overview.find((x) => (x.entries ?? []).some((e) => e.id === p.id)): undefined);
 if (!owner) return;
 if (!owner.entries) owner.entries = [];
 if (!p.deleted && p.id != null) {
 // si la entrada cambió de miembro, sale del expediente anterior
 for (const x of overview) {
 if (x === owner) continue;
 const j = (x.entries ?? []).findIndex((e) => e.id === p.id);
 if (j !== -1) {
 x.entries.splice(j, 1);
 countEntries(x);
 }
 }
 }
 if (p.deleted) {
 const i = owner.entries.findIndex((e) => e.id === p.id);
 if (i !== -1) owner.entries.splice(i, 1);
 } else if (p.id != null) {
 const i = owner.entries.findIndex((e) => e.id === p.id);
 if (i === -1) owner.entries.push(p);
 else owner.entries[i] = p;
 }
 countEntries(owner);
 }

 $effect(() => {
 load();
 const off = on('*', (m) => {
 const p = m.payload ?? {};
 if (m.type.startsWith('appointment.')) {
 if (m.type === 'appointment.deleted') {
 if (takeById(appts, p.id)) refreshAppointments();
 } else if (p.id != null) {
 upsertAppt(p);
 }
 return;
 }
 if (m.type.startsWith('medical.')) applyMedical(m.type, p);
 });
 return off;
 });

 $effect(() => {
 if (vitalMember) loadVitals();
 });

 function fmtDate(iso) {
 return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`: '';
 }

 function fmtWhen(iso) {
 const d = fmtDate(iso.slice(0, 10));
 return iso.length > 10 ? `${d} · ${iso.slice(11, 16)}`: d;
 }

 async function addVital(e) {
 e.preventDefault();
 error = '';
 const value = parseFloat(String(vitalValue).replace(',', '.'));
 if (!value) {
 error = 'Pon un valor válido.';
 return;
 }
 if (!vitalMember) {
 error = 'Elige el miembro del registro.';
 return;
 }
 const kindMeta = VITAL_KINDS.find((k) => k.key === vitalKind);
 const memberIdNum = Number(vitalMember);
 const kind = vitalKind;
 const value2 = kindMeta.two ? parseFloat(String(vitalValue2).replace(',', '.')) || null: null;
 const day = vitalDay || todayIso;
 const notes = vitalNotes.trim();
 const priv = !!vitalPrivate;
 // Optimista: la medición aparece ya y el formulario se limpia
 const tmp = {
 id: tempId('vital'),
 member_id: memberIdNum,
 kind,
 kind_label: kindMeta.label,
 unit: kindMeta.unit,
 icon: kindMeta.icon,
 value,
 value2,
 day,
 notes,
 private: priv,
 created_by: session.member?.id ?? null,
 };
 vitals.unshift(tmp);
 sortVitals();
 vitalValue = vitalValue2 = vitalNotes = '';
 vitalPrivate = false;
 busy = true;
 try {
 const saved = await api.post('/api/medical/vitals', {
 member_id: memberIdNum,
 kind,
 value,
 value2,
 day: vitalDay || null,
 notes,
 private: priv,
 });
 if (saved.member_id === Number(vitalMember)) reconcile(vitals, tmp.id, saved);
 else takeById(vitals, tmp.id);
 } catch (err) {
 error = err.message;
 takeById(vitals, tmp.id);
 } finally {
 busy = false;
 }
 }

 async function delVital(v) {
 if (isTemp(v.id)) {
 error = 'Espera a que se guarde la medición.';
 return;
 }
 error = '';
 // Optimista: desaparece ya
 const gone = takeById(vitals, v.id);
 try {
 await api.del(`/api/medical/vitals/${v.id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(vitals, gone.index, gone.value);
 }
 }

 // Alta y edición de citas desde el modal: la lista cambia al instante.
 async function saveAppt(body, existing, pendingPhotos = []) {
 error = '';
 if (existing?.id && isTemp(existing.id)) {
 error = 'Espera a que se guarde la cita.';
 return;
 }
 const who = memberOf(body.member_id);
 const status_label = APPT_STATUS_LABELS[body.status] ?? 'Programada';
 if (existing?.id) {
 const before = { ...existing, photos: existing.photos ?? [] };
 upsertAppt({ ...before, ...body, ...who, status_label });
 try {
 const saved = await api.patch(`/api/medical/appointments/${existing.id}`, body);
 upsertAppt(saved);
 showCalendarNotice(saved, true);
 } catch (err) {
 error = err.message;
 upsertAppt(before);
 }
 return;
 }
 const tmp = { id: tempId('appt'), ...body, ...who, status_label, photos: [] };
 upsertAppt(tmp);
 let saved;
 try {
 saved = await api.post('/api/medical/appointments', body);
 reconcile(appts, tmp.id, saved);
 refreshAppointments();
 showCalendarNotice(saved, false);
 } catch (err) {
 error = err.message;
 takeById(appts, tmp.id);
 refreshAppointments();
 return;
 }
 for (const p of pendingPhotos) {
 const form = new FormData();
 form.append('file', p.file);
 form.append('caption', p.caption ?? '');
 try {
 const updated = await api.postForm(`/api/medical/appointments/${saved.id}/photos`, form);
 if (!updated?.queued) upsertAppt(updated);
 } catch (err) {
 error = err.message || 'No se pudo subir alguna foto.';
 }
 }
 }

 function onApptUpdated(data) {
 if (!data || data.id == null) return;
 upsertAppt(data);
 if (editingAppt?.id === data.id) editingAppt = data;
 }

 function statusLabel(status) {
 return APPT_STATUS_LABELS[status] ?? '';
 }

 function serializeAppt(a, overrides = {}) {
 return {
 member_id: a.member_id,
 title: a.title,
 doctor: a.doctor ?? '',
 place: a.place ?? '',
 at: a.at,
 status: a.status ?? 'scheduled',
 notes: a.notes ?? '',
 private: !!a.private,
 show_on_wall: !!a.show_on_wall,
 ...overrides,
 };
 }

 // Marca si asistió o no desde la fila; reagendar abre el modal para cambiar fecha y hora.
 async function setApptStatus(a, status) {
 if (isTemp(a.id)) {
 error = 'Espera a que se guarde la cita.';
 return;
 }
 if (status === 'rescheduled') {
 editingAppt = { ...a, status: 'rescheduled' };
 return;
 }
 error = '';
 const before = { ...a };
 upsertAppt({ ...a, status, status_label: APPT_STATUS_LABELS[status] ?? 'Programada' });
 try {
 const saved = await api.patch(`/api/medical/appointments/${a.id}`, serializeAppt(a, { status }));
 upsertAppt(saved);
 showCalendarNotice(saved, true);
 } catch (err) {
 error = err.message;
 upsertAppt(before);
 }
 }

 async function removeAppt(appt) {
 error = '';
 if (isTemp(appt.id)) {
 error = 'Espera a que se guarde la cita.';
 return;
 }
 // Optimista: sale de la lista ya
 const gone = takeById(appts, appt.id);
 refreshAppointments();
 try {
 await api.del(`/api/medical/appointments/${appt.id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(appts, gone.index, gone.value);
 refreshAppointments();
 }
 }

 const todayIso = new Date().toISOString().slice(0, 10);
 const upcoming = $derived(
 appts
.filter((a) => isActiveStatus(a.status) && a.at.slice(0, 10) >= todayIso)
.sort((a, b) => a.at.localeCompare(b.at))
);
 const past = $derived(
 appts
.filter((a) => !isActiveStatus(a.status) || a.at.slice(0, 10) < todayIso)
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
 return `${i === 0 ? 'M': 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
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
 {#if calendarNotice}<p class="cal-notice" role="status">{calendarNotice}</p>{/if}

 {#if tab === 'appointments'}
 <section class="card">
 <h3>Próximas</h3>
 {#each upcoming as a (a.id)}
 <div class="row appt-row">
 <span class="dot" style={`background:${a.member_color}`}></span>
 {#if a.photos?.length}
 <button type="button" class="thumb-wrap" onclick={() => openApptPhotos(a)} title="Ver foto" aria-label={`Ver fotos de ${a.title}`}>
 <img class="thumb" src={mediaUrl(a.photos[0].url)} alt={a.photos[0].caption || 'Foto de la cita'} />
 {#if a.photos.length > 1}<span class="thumb-more">+{a.photos.length - 1}</span>{/if}
 </button>
 {/if}
 <div class="row-content">
 <button type="button" class="row-main" onclick={() => (editingAppt = a)}>
 <span class="txt">
 <span class="title-line">
 <strong>{#if a.private}<span class="priv" title="Cita privada: solo tú la ves"><Lock size={12} strokeWidth={1.5} /></span>{/if}{a.title}</strong>
 <span class="status-badge {a.status}">{a.status_label || statusLabel(a.status)}</span>
 </span>
 <small class="muted">{a.member_name}{a.doctor ? ` · ${a.doctor}`: ''}{a.place ? ` · ${a.place}`: ''}</small>
 </span>
 <span class="when">{fmtWhen(a.at)}</span>
 </button>
 <div class="row-actions">
 <button type="button" class="status-btn" class:active={a.status === 'done'} onclick={() => setApptStatus(a, 'done')} aria-label={`Marcar ${a.title} como asistida`}>
 <Icon name="check" size={13} /> Asistí
 </button>
 <button type="button" class="status-btn" class:active={a.status === 'missed'} onclick={() => setApptStatus(a, 'missed')} aria-label={`Marcar ${a.title} como no asistida`}>
 <Icon name="x" size={13} /> No asistí
 </button>
 <button type="button" class="status-btn" class:active={a.status === 'rescheduled'} onclick={() => setApptStatus(a, 'rescheduled')} aria-label={`Reagendar ${a.title}`}>
 <Icon name="calendar" size={13} /> Reagendar
 </button>
 {#if a.place}
 <a class="cal-link map-link" href={mapsHref(a.place)} target="_blank" rel="noopener noreferrer" title={`Abrir ${mapsLabel(a.place)} en Google Maps`} aria-label={`Abrir ${mapsLabel(a.place)} en Google Maps`}>
 <Icon name="pin" size={15} />
 </a>
 {/if}
 {#if a.calendar_event_id}
 <button
 type="button"
 class="cal-link"
 onclick={() => openCalendarEvent(a.calendar_event_id)}
 title="Ver en el calendario"
 aria-label={`Ver ${a.title} en el calendario`}
 ><Icon name="calendar" size={15} /></button>
 {/if}
 </div>
 </div>
 </div>
 {:else}
 <p class="empty">Sin citas programadas</p>
 {/each}
 </section>

 {#if past.length}
 <section class="card">
 <h3>Historial</h3>
 {#each past as a (a.id)}
 <div class="row appt-row muted-row">
 <span class="dot" style={`background:${a.member_color}`}></span>
 {#if a.photos?.length}
 <button type="button" class="thumb-wrap" onclick={() => openApptPhotos(a)} title="Ver foto" aria-label={`Ver fotos de ${a.title}`}>
 <img class="thumb" src={mediaUrl(a.photos[0].url)} alt={a.photos[0].caption || 'Foto de la cita'} />
 {#if a.photos.length > 1}<span class="thumb-more">+{a.photos.length - 1}</span>{/if}
 </button>
 {/if}
 <div class="row-content">
 <button type="button" class="row-main" onclick={() => (editingAppt = a)}>
 <span class="txt">
 <span class="title-line">
 <strong>{#if a.private}<span class="priv" title="Cita privada: solo tú la ves"><Lock size={12} strokeWidth={1.5} /></span>{/if}{a.title}</strong>
 <span class="status-badge {a.status}">{a.status_label || statusLabel(a.status)}</span>
 </span>
 <small class="muted">{a.member_name}{a.doctor ? ` · ${a.doctor}`: ''}{a.place ? ` · ${a.place}`: ''}</small>
 </span>
 <span class="when">{fmtWhen(a.at)}</span>
 </button>
 <div class="row-actions">
 <button type="button" class="status-btn" class:active={a.status === 'done'} onclick={() => setApptStatus(a, 'done')} aria-label={`Marcar ${a.title} como asistida`}>
 <Icon name="check" size={13} /> Asistí
 </button>
 <button type="button" class="status-btn" class:active={a.status === 'missed'} onclick={() => setApptStatus(a, 'missed')} aria-label={`Marcar ${a.title} como no asistida`}>
 <Icon name="x" size={13} /> No asistí
 </button>
 <button type="button" class="status-btn" class:active={a.status === 'rescheduled'} onclick={() => setApptStatus(a, 'rescheduled')} aria-label={`Reagendar ${a.title}`}>
 <Icon name="calendar" size={13} /> Reagendar
 </button>
 {#if a.place}
 <a class="cal-link map-link" href={mapsHref(a.place)} target="_blank" rel="noopener noreferrer" title={`Abrir ${mapsLabel(a.place)} en Google Maps`} aria-label={`Abrir ${mapsLabel(a.place)} en Google Maps`}>
 <Icon name="pin" size={15} />
 </a>
 {/if}
 {#if a.calendar_event_id}
 <button
 type="button"
 class="cal-link"
 onclick={() => openCalendarEvent(a.calendar_event_id)}
 title="Ver en el calendario"
 aria-label={`Ver ${a.title} en el calendario`}
 ><Icon name="calendar" size={15} /></button>
 {/if}
 </div>
 </div>
 </div>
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
 {#if m.allergies}<span class="chip red"> {m.allergies}</span>{/if}
 {#if m.conditions}<span class="chip"> {m.conditions}</span>{/if}
 {#if m.active_meds}<span class="chip blue"> {m.active_meds}</span>{/if}
 {#if m.vaccines}<span class="chip"> {m.vaccines}</span>{/if}
 {#if m.studies}<span class="chip"> {m.studies}</span>{/if}
 {#if m.diet}<span class="chip">{m.diet.diet_label}</span>{/if}
 {#if !m.allergies && !m.conditions && !m.active_meds && !m.vaccines && !m.studies && !m.diet}
 <span class="muted">Sin datos todavía</span>
 {/if}
 </div>
 {#if m.next_appointment}
 <small class="muted"> {m.next_appointment.title} · {fmtDate(m.next_appointment.at.slice(0, 10))}</small>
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
 placeholder={vitalKindMeta.two ? 'Sistólica': `Valor (${vitalKindMeta.unit})`}
 bind:value={vitalValue}
 required
 />
 {#if vitalKindMeta.two}
 <input type="text" inputmode="decimal" placeholder="Diastólica" aria-label="Diastólica" bind:value={vitalValue2} />
 {/if}
 <input type="date" bind:value={vitalDay} />
 </div>
 <input type="text" placeholder="Nota (opcional)" aria-label="Nota (opcional)" bind:value={vitalNotes} />
 <div class="vital-privacy">
 <span>Privacidad</span>
 <PrivacyToggle value={vitalPrivate} onchange={(v) => (vitalPrivate = v)} ariaLabel="Privacidad de la medición" />
 </div>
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
 <strong>{#if v.private}<span class="priv" title="Medición privada: solo tú la ves"><Lock size={12} strokeWidth={1.5} /></span>{/if}<Icon name={v.icon} size={15} /> {v.value}{v.value2 !== null && v.value2 !== undefined ? `/${v.value2}`: ''} {v.unit}</strong>
 {#if v.notes}<small class="muted">{v.notes}</small>{/if}
 </span>
 <span class="when">{fmtDate(v.day)}</span>
 <button class="ghost danger" onclick={() => delVital(v)}>✕</button>
 </div>
 {:else}
 <p class="empty">Sin mediciones de {vitalKindMeta.label.toLowerCase()} todavía.</p>
 {/each}
 </section>
 {:else if tab === 'followups'}
 <Seguimiento {members} {goto} embedded />
 {:else if tab === 'diet'}
 <Dieta {members} embedded />
 {:else if tab === 'pending'}
 <Pendientes {members} embedded />
 {/if}
 </div>
{/if}

{#if editingAppt}
 <AppointmentModal
 appt={editingAppt}
 {members}
 onsave={saveAppt}
 onremove={removeAppt}
 onupdated={onApptUpdated}
 onopencalendar={(eventId) => {
 editingAppt = null;
 openCalendarEvent(eventId);
 }}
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
 color: var(--on-primary);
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
 width: 100%;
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

.row.static {
 cursor: default;
 }

.muted-row {
 opacity: 0.85;
}

.appt-row {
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
 font-weight: 600;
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
.chip.blue { border-color: var(--primary); color: var(--primary); background: var(--primary-soft); }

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
.vital-privacy {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.5rem;
 font-size: 0.82rem;
 margin: 0.1rem 0;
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
