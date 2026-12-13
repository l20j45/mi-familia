<script>
  import Icon from './Icon.svelte';
 import { api } from '../lib/api.svelte.js';
 import { on } from '../lib/realtime.js';
 import { isTemp, reconcile, takeById, insertAt } from '../lib/optimistic.js';
 import PantryModal from './PantryModal.svelte';

 const LOCATIONS = ['Despensa', 'Nevera', 'Congelador'];
 const LOCATION_ICONS = { Despensa: 'package', Nevera: 'snowflake', Congelador: 'snowflake' };

 let items = $state([]);
 let editing = $state(null); // item or {}
 let filter = $state('Todas');
 let error = $state('');

 async function load() {
 try {
 items = await api.get('/api/pantry');
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 load();
 const off = on('*', (m) => {
 if (!m.type.startsWith('pantry.')) return;
 if (m.type === 'pantry.deleted') {
 items = items.filter((i) => i.id !== m.payload.id);
 return;
 }
 // pantry.created / pantry.updated: insertar o reemplazar por id (sin GET)
 const row = m.payload;
 const i = items.findIndex((x) => x.id === row.id);
 if (i === -1) items = sortItems([...items, row]);
 else items = sortItems(items.map((x) => (x.id === row.id ? row : x)));
 });
 return off;
 });

 // Orden del backend: ubicación y después nombre
 function sortItems(list) {
 return [...list].sort(
 (a, b) =>
 (a.location ?? '').localeCompare(b.location ?? '', 'es') ||
 (a.name ?? '').localeCompare(b.name ?? '', 'es')
 );
 }

 // El modal avisa al instante con la fila optimista; la petición viaja detrás.
 function handleSaved(saved, meta = {}) {
 editing = null;
 if (!saved || saved.id == null) return;
 error = '';
 const before = meta.created ? null : items.find((x) => x.id === saved.id);
 if (meta.created) {
 items = sortItems([saved, ...items]);
 } else {
 const i = items.findIndex((x) => x.id === saved.id);
 items =
 i === -1
 ? sortItems([saved, ...items])
 : sortItems(items.map((x) => (x.id === saved.id ? saved : x)));
 }
 if (!meta.pending) return;
 meta.pending
 .then((row) => {
 if (meta.created) {
 reconcile(items, saved.id, row);
 } else {
 const i = items.findIndex((x) => x.id === row.id);
 if (i === -1) items = [...items, row];
 else items[i] = row;
 }
 items = sortItems(items);
 })
 .catch((err) => {
 error = err.message;
 if (before) {
 const i = items.findIndex((x) => x.id === saved.id);
 if (i === -1) items = sortItems([before, ...items]);
 else items[i] = before;
 } else {
 takeById(items, saved.id);
 }
 });
 }

 async function remove(item) {
 if (!confirm(`¿Quitar "${item.name}" de la despensa?`)) return;
 if (isTemp(item.id)) {
 error = 'Espera un momento: guardando el producto…';
 return;
 }
 error = '';
 // Optimista: desaparece ya; si falla vuelve a su sitio
 const gone = takeById(items, item.id);
 try {
 await api.del(`/api/pantry/${item.id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(items, gone.index, gone.value);
 }
 }

 function fmtDate(iso) {
 return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
 }

 function expiryState(item) {
 if (!item.expires) return null;
 const days = Math.round((new Date(item.expires).getTime() - Date.now()) / 86400000);
 if (days < 0) return { cls: 'expired', label: 'Caducado' };
 if (days <= 3) return { cls: 'soon', label: days === 0 ? 'Hoy': `${days}d` };
 return null;
 }

 const visible = $derived(items.filter((i) => filter === 'Todas' || i.location === filter));
</script>

<div class="wrap">
 <div class="toolbar">
 <h2> Despensa</h2>
 <span class="spacer"></span>
 <button class="primary" onclick={() => (editing = {})}>+ Producto</button>
 </div>

 <div class="tabs">
 {#each ['Todas',...LOCATIONS] as loc (loc)}
 <button class:active={filter === loc} onclick={() => (filter = loc)}>
 {loc === 'Todas' ? 'Todas': `${LOCATION_ICONS[loc]} ${loc}`}
 </button>
 {/each}
 </div>

 {#if error}<p class="error">{error}</p>{/if}

 {#each LOCATIONS as loc (loc)}
 {#if visible.filter((i) => i.location === loc).length}
 <h3 class="group"><Icon name={LOCATION_ICONS[loc]} size={16} /> {loc}</h3>
 <div class="grid">
 {#each visible.filter((i) => i.location === loc) as item (item.id)}
 {@const exp = expiryState(item)}
 <div class="card" class:expired={exp?.cls === 'expired'}>
 <div class="head">
 <strong class="name">{item.name}</strong>
 {#if exp}<span class="exp-badge {exp.cls}">{exp.label}</span>{/if}
 </div>
 {#if item.quantity}<span class="qty">{item.quantity}</span>{/if}
 {#if item.expires}
 <small class="muted">Caduca: {fmtDate(item.expires)}</small>
 {/if}
 <footer>
 <button class="ghost" onclick={() => (editing = item)}></button>
 <button class="ghost danger" onclick={() => remove(item)}></button>
 </footer>
 </div>
 {/each}
 </div>
 {/if}
 {/each}

 {#if visible.length === 0}
 <p class="empty">
 {filter === 'Todas' ? 'La despensa está vacía. Añade lo que tengas en casa ': 'Sin productos aquí.'}
 </p>
 {/if}
</div>

{#if editing}
 <PantryModal item={editing} onclose={handleSaved} />
{/if}

<style>
.wrap {
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 }

.toolbar {
 display: flex;
 align-items: center;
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
 flex-wrap: wrap;
 }

.tabs button.active {
 background: var(--primary);
 border-color: var(--primary);
 color: #fff;
 }

.group {
 margin: 0.6rem 0 0.3rem;
 font-size: 0.95rem;
 }

.grid {
 display: grid;
 grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
 gap: 0.6rem;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: 12px;
 padding: 0.7rem 0.85rem;
 display: flex;
 flex-direction: column;
 gap: 0.25rem;
 }

.card.expired {
 border-color: rgb(239 68 68 / 0.5);
 }

.head {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 }

.name {
 flex: 1;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.exp-badge {
 font-size: 0.7rem;
 font-weight: 700;
 padding: 0.12rem 0.45rem;
 border-radius: 999px;
 background: #fde68a;
 color: #92400e;
 }

.exp-badge.expired {
 background: rgb(239 68 68 / 0.9);
 color: #fff;
 }

.qty {
 color: var(--muted);
 font-size: 0.85rem;
 }

.muted {
 color: var(--muted);
 font-size: 0.78rem;
 }

 footer {
 display: flex;
 gap: 0.3rem;
 margin-top: 0.25rem;
 }

.empty {
 color: var(--muted);
 text-align: center;
 margin-top: 2rem;
 }
</style>
