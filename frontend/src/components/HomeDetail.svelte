<script>
  import Icon from './Icon.svelte';
 import { api, money, session } from '../lib/api.svelte.js';
 import { tempId, isTemp, reconcile, takeById, insertAt } from '../lib/optimistic.js';

 let { item, onclose, onedit } = $props();

 const TABS = {
 vehiculo: [
 { key: 'servicio', label: ' Servicios' },
 { key: 'pago', label: ' Gastos' },
 { key: 'multa', label: ' Multas' },
 { key: 'seguro', label: ' Seguros' },
 { key: 'otro', label: ' Otros' },
 ],
 mascota: [
 { key: 'vacuna', label: ' Vacunas' },
 { key: 'desparasitación', label: ' Desparasitación' },
 { key: 'visita', label: ' Visitas al vet' },
 { key: 'seguimiento', label: ' Seguimientos' },
 { key: 'otro', label: ' Otros' },
 ],
 };

 // svelte-ignore state_referenced_locally
 let records = $state(item?.records ?? []);
 // svelte-ignore state_referenced_locally
 let tab = $state(TABS[item.category]?.[0].key ?? 'otro');
 let error = $state('');
 let busy = $state(false);

 let rTitle = $state('');
 let rDay = $state(new Date().toISOString().slice(0, 10));
 let rAmount = $state('');
 let rNotes = $state('');

 const kindLabel = Object.fromEntries(
 Object.values(TABS).flat().map((t) => [t.key, t.label])
);
 const tabRecords = $derived(
 records.filter((r) => r.kind === tab).sort((a, b) => (b.day ?? '').localeCompare(a.day ?? ''))
);
 const tabTotal = $derived(
 tabRecords.reduce((acc, r) => acc + (r.amount ?? 0), 0)
);

 // Inserta por día descendente, como el backend
 function insertByDay(row) {
 const at = records.findIndex((r) => (r.day ?? '') < (row.day ?? ''));
 records.splice(at === -1 ? records.length : at, 0, row);
 }

 async function add(e) {
 e.preventDefault();
 const title = rTitle.trim();
 if (!title) return;
 if (isTemp(item.id)) {
 error = 'Espera un momento: guardando la ficha…';
 return;
 }
 error = '';
 // Optimista: la fila aparece ya, el formulario se limpia y la petición va detrás
 const row = {
 id: tempId('rec'),
 kind: tab,
 title,
 day: rDay || null,
 amount: rAmount === '' ? null: parseFloat(String(rAmount).replace(',', '.')),
 notes: rNotes.trim(),
 };
 insertByDay(row);
 rTitle = '';
 rAmount = '';
 rNotes = '';
 busy = true;
 try {
 const res = await api.post(`/api/home/${item.id}/records`, {
 kind: row.kind,
 title: row.title,
 day: row.day,
 amount: row.amount,
 notes: row.notes,
 });
 const saved =
 (res.records ?? []).find((r) => !records.some((x) => x.id === r.id)) ?? row;
 reconcile(records, row.id, saved);
 } catch (err) {
 error = err.message;
 takeById(records, row.id);
 rTitle = title;
 } finally {
 busy = false;
 }
 }

 async function del(id) {
 error = '';
 if (isTemp(id)) {
 takeById(records, id);
 return;
 }
 // Optimista: desaparece ya; si falla vuelve a su sitio
 const gone = takeById(records, id);
 try {
 await api.del(`/api/home/records/${id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(records, gone.index, gone.value);
 }
 }

 function fmtDate(iso) {
 return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`: '';
 }
</script>

<div class="detail">
 <header>
 <button class="ghost back" onclick={onclose}>← Casa</button>
 <span class="spacer"></span>
 <button class="ghost" onclick={() => onedit(item)}> Editar ficha</button>
 </header>

 <div class="profile card">
 {#if item.image}
 <img src={item.image} alt={item.title} class="photo" />
 {:else}
 <div class="photo empty"><Icon name={item.icon} size={16} /></div>
 {/if}
 <div class="data">
 <h2>{item.title} <span class="muted"><Icon name={item.icon} size={16} /></span></h2>
 <small class="muted">
 {item.category_label}{item.provider ? ` · ${item.provider}`: ''}{item.cost !== null && item.cost !== undefined ? ` · ${money(item.cost)}`: ''}
 </small>
 {#if item.category === 'mascota' && item.day_start}
 <small class="muted"> Nació el {fmtDate(item.day_start)}</small>
 {/if}
 {#if item.category === 'vehiculo' && item.last_service_at}
 <small class="muted"> Último servicio: {fmtDate(item.last_service_at)}{item.last_service_note ? ` — ${item.last_service_note}`: ''}</small>
 {/if}
 {#if item.day_expires}
 <small class="muted"> Vence el {fmtDate(item.day_expires)}{item.expires_soon ? ' — en menos de 30 días': item.expired ? ' — vencido': ''}</small>
 {/if}
 {#if item.detail}<small class="muted"> {item.detail}</small>{/if}
 </div>
 </div>

 <nav class="tabs">
 {#each TABS[item.category] as t (t.key)}
 <button class:active={tab === t.key} onclick={() => (tab = t.key)}>{t.label}</button>
 {/each}
 </nav>

 <form class="card add" onsubmit={add}>
 <input aria-label="Descripción del registro" type="text" placeholder={tab === 'servicio' ? 'Cambio de aceite, llantas…': tab === 'multa' ? 'Multa y folio…': tab === 'vacuna' ? 'Rabia, sextuple…': 'Descripción…'} bind:value={rTitle} required />
 <div class="row">
 <input type="date" bind:value={rDay} />
 <input type="text" inputmode="decimal" placeholder="Costo (opcional)" aria-label="Costo (opcional)" bind:value={rAmount} />
 </div>
 <input type="text" placeholder="Notas (taller, médico, lote…)" aria-label="Notas (taller, médico, lote…)" bind:value={rNotes} />
 <button class="primary" type="submit" disabled={busy}>+ Agregar a {kindLabel[tab]}</button>
 </form>

 {#if error}<p class="error">{error}</p>{/if}

 <section class="card list">
 {#each tabRecords as r (r.id)}
 <div class="rec">
 <div class="rec-main">
 <strong>{r.title}</strong>
 {#if r.notes}<small class="muted">{r.notes}</small>{/if}
 </div>
 <div class="rec-side">
 {#if r.amount !== null && r.amount !== undefined}
 <small class="amount">{money(r.amount)}</small>
 {/if}
 <small class="muted">{fmtDate(r.day)}</small>
 <button class="ghost danger" onclick={() => del(r.id)} title="Quitar">✕</button>
 </div>
 </div>
 {:else}
 <p class="empty">Nada registrado en {kindLabel[tab].toLowerCase()}.</p>
 {/each}
 {#if tabTotal > 0}
 <div class="total">Total en {kindLabel[tab].toLowerCase()}: <b>{money(tabTotal)}</b></div>
 {/if}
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
 }

.profile {
 display: flex;
 gap: 1rem;
 padding: 0.9rem 1rem;
 align-items: center;
 }

.photo {
 width: 4.5rem;
 height: 4.5rem;
 border-radius: var(--radius);
 object-fit: cover;
 border: 1px solid var(--border);
 flex-shrink: 0;
 }

.photo.empty {
 display: grid;
 place-items: center;
 font-size: 2rem;
 background: var(--surface-2);
 }

.data {
 display: flex;
 flex-direction: column;
 gap: 0.15rem;
 min-width: 0;
 }

.data h2 {
 margin: 0;
 font-size: 1.15rem;
 }

.muted {
 color: var(--muted);
 font-size: 0.8rem;
 }

.tabs {
 display: flex;
 gap: 0.35rem;
 flex-wrap: wrap;
 }

.tabs button.active {
 background: var(--primary);
 border-color: var(--primary);
 color: var(--on-primary);
 }

.add {
 display: flex;
 flex-direction: column;
 gap: 0.45rem;
 padding: 0.8rem 0.9rem;
 }

.row {
 display: grid;
 grid-template-columns: 1fr 1fr;
 gap: 0.45rem;
 }

.add input,
.add button {
 font-size: 0.9rem;
 }

.list {
 padding: 0.4rem 0.9rem;
 }

.rec {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 padding: 0.5rem 0;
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

.rec-side {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 }

.amount {
 color: var(--text);
 font-size: 0.82rem;
 font-weight: 600;
 }

.total {
 padding: 0.5rem 0;
 font-size: 0.9rem;
 text-align: right;
 }

.error {
 color: #ef4444;
 font-size: 0.88rem;
 }

.empty {
 color: var(--muted);
 text-align: center;
 padding: 0.75rem 0;
 font-size: 0.9rem;
 }
</style>
