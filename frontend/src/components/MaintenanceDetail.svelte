<script>
  import Icon from './Icon.svelte';
 import { api, money } from '../lib/api.svelte.js';
 import { tempId, isTemp } from '../lib/optimistic.js';

 let { item, onclose, onedit, onsaved = null } = $props();

 let error = $state('');
 let busy = $state(false);
 let doneDay = $state(new Date().toISOString().slice(0, 10));
 let doneCost = $state('');
 let doneNotes = $state('');
 let fileInput = $state(null);

 function fmtDate(iso) {
 return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`: '';
 }

 function todayIso() {
 return isoDay(new Date());
 }

 function isoDay(d) {
 const pad = (n) => String(n).padStart(2, '0');
 return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
 }

 // Próxima fecha y días restantes, igual que los calcula el backend.
 function dueFrom(day, interval) {
 if (!day) return { next_due: null, days_left: null, overdue: false, soon: false };
 const due = new Date(`${day}T00:00:00`);
 due.setDate(due.getDate() + (Number(interval) || 30));
 const left = Math.round((due.getTime() - new Date(`${todayIso()}T00:00:00`).getTime()) / 86400000);
 return {
 next_due: isoDay(due),
 days_left: left,
 overdue: left < 0,
 soon: left >= 0 && left <= 7,
 };
 }

 function totalOf(logs) {
 return Math.round(logs.reduce((acc, l) => acc + (l.cost ?? 0), 0) * 100) / 100;
 }

 // La respuesta del servidor manda: se vuelca en la fila y en la lista.
 function applySaved(saved) {
 if (!saved || saved.id == null) return;
 Object.assign(item, saved);
 onsaved?.(saved);
 }

 async function markDone(e) {
 e.preventDefault();
 error = '';
 if (isTemp(item.id)) {
 error = 'Espera a que se guarde la tarea.';
 return;
 }
 const day = doneDay || todayIso();
 const cost = doneCost === '' ? null: parseFloat(String(doneCost).replace(',', '.'));
 const notes = doneNotes.trim();
 const before = { ...item, logs: [...(item.logs ?? [])] };
 // Optimista: el registro entra en el historial y la tarea se reprograma
 Object.assign(item, {
 last_done: day,
 ...dueFrom(day, item.interval_days),
 cost: cost ?? item.cost,
 logs: [{ id: tempId('log'), day, cost, notes }, ...(item.logs ?? [])],
 total_cost: Math.round(((item.total_cost ?? 0) + (cost ?? 0)) * 100) / 100,
 });
 doneCost = '';
 doneNotes = '';
 busy = true;
 try {
 const saved = await api.post(`/api/maintenance/${item.id}/done`, { day, cost, notes });
 applySaved(saved);
 } catch (err) {
 error = err.message;
 Object.assign(item, before);
 } finally {
 busy = false;
 }
 }

 async function delLog(id) {
 if (isTemp(id)) {
 error = 'Espera a que se guarde el registro.';
 return;
 }
 error = '';
 const before = { ...item, logs: [...(item.logs ?? [])] };
 const logs = item.logs ?? [];
 const at = logs.findIndex((l) => l.id === id);
 if (at === -1) return;
 logs.splice(at, 1);
 // La última realización pasa a ser la más reciente que quede
 const last = logs[0]?.day ?? null;
 Object.assign(item, {
 last_done: last,
 ...dueFrom(last, item.interval_days),
 total_cost: totalOf(logs),
 });
 try {
 const saved = await api.del(`/api/maintenance/logs/${id}`);
 if (saved && saved.id != null) applySaved(saved);
 } catch (err) {
 error = err.message;
 Object.assign(item, before);
 }
 }

 async function uploadPhoto(e) {
 const file = e.currentTarget.files?.[0];
 e.currentTarget.value = '';
 if (!file) return;
 error = '';
 if (isTemp(item.id)) {
 error = 'Espera a que se guarde la tarea.';
 return;
 }
 // Optimista: se ve la foto elegida mientras se sube
 const preview = URL.createObjectURL(file);
 const previous = item.image;
 let queued = false;
 item.image = preview;
 try {
 const form = new FormData();
 form.append('file', file);
 const saved = await api.postForm(`/api/maintenance/${item.id}/photo`, form);
 if (saved?.queued) queued = true;
 else applySaved(saved);
 } catch (err) {
 error = err.message;
 item.image = previous;
 } finally {
 if (!queued) URL.revokeObjectURL(preview);
 }
 }
</script>

<div class="detail">
 <header>
 <button class="ghost back" onclick={onclose}>← Mantenimiento</button>
 <span class="spacer"></span>
 <button class="ghost" onclick={() => onedit(item)}> Editar</button>
 </header>

 <section class="card profile">
 <div class="title-row">
 {#if item.image}
 <img src={item.image} alt={item.title} class="photo" />
 {:else}
 <span class="icon"><Icon name={item.icon} size={16} /></span>
 {/if}
 <div class="info">
 <strong>{item.title}</strong>
 <small class="muted">{item.category_label} · cada {item.interval_days} días{item.provider ? ` · ${item.provider}`: ''}</small>
 {#if item.member_name}<small class="muted"> {item.member_name}</small>{/if}
 </div>
 {#if item.next_due}
 <span class="pill" class:red={item.overdue} class:amber={item.soon}>
 {item.overdue
 ? ` ${Math.abs(item.days_left)} días tarde`
: item.days_left === 0
 ? 'Hoy'
: ` ${fmtDate(item.next_due)}`}
 </span>
 {:else}
 <span class="pill">Sin fecha</span>
 {/if}
 </div>
 {#if item.notes}<p class="muted notes"> {item.notes}</p>{/if}
 <div class="actions">
 <button class="ghost" onclick={() => fileInput.click()}>
 {item.image ? 'Cambiar recibo': 'Añadir foto del recibo'}
 </button>
 <input type="file" accept="image/*" hidden bind:this={fileInput} onchange={uploadPhoto} />
 <span class="spacer"></span>
 {#if item.total_cost}<small class="muted">Total histórico: {money(item.total_cost)}</small>{/if}
 </div>
 </section>

 <form class="card add" onsubmit={markDone}>
 <h3> Registrar que se hizo</h3>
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
 font-weight: 500;
 }

.spacer {
 flex: 1;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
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
 border-radius: var(--radius);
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
