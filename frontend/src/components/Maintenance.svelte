<script>
  import Icon from './Icon.svelte';
 import { api, money } from '../lib/api.svelte.js';
 import { on } from '../lib/realtime.js';
 import { tempId, reconcile, takeById, isTemp } from '../lib/optimistic.js';
 import MaintenanceModal from './MaintenanceModal.svelte';
 import MaintenanceDetail from './MaintenanceDetail.svelte';

 let { members = [] } = $props();

 const CATEGORIES = [
 { key: 'todas', label: 'Todas' },
 { key: 'casa', icon: 'house', label: 'Casa' },
 { key: 'coche', icon: 'car', label: 'Coche' },
 { key: 'jardin', icon: 'sprout', label: 'Jardín' },
 { key: 'clima', icon: 'snowflake', label: 'Clima' },
 { key: 'otro', icon: 'wrench', label: 'Otro' },
 ];

 // Etiquetas e iconos que el servidor añade a cada tarea.
 const META = Object.fromEntries(
 CATEGORIES.filter((c) => c.key !== 'todas').map((c) => [c.key, { label: c.label, icon: c.icon }])
 );

 let items = $state([]);
 let filter = $state('todas');
 let editing = $state(null);
 let detail = $state(null);
 let error = $state('');
 let busyId = $state(null);

 function todayIso() {
 const d = new Date();
 return isoDay(d);
 }

 function isoDay(d) {
 const pad = (n) => String(n).padStart(2, '0');
 return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
 }

 // Próxima fecha y días restantes, como los calcula el backend.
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

 function memberOf(id) {
 const m = members.find((x) => x.id === Number(id));
 if (!m) return { member_name: null, member_color: null };
 return {
 member_name: m.last_name ? `${m.name} ${m.last_name}`: m.name,
 member_color: m.color,
 };
 }

 // Fila tal y como la devolvería el servidor, con los datos del formulario.
 function optimistic(body) {
 const meta = META[body.category] ?? META.otro;
 return {
 ...body,
 category_label: meta.label,
 icon: meta.icon,
 ...dueFrom(body.last_done, body.interval_days),
 ...memberOf(body.member_id),
 };
 }

 function sortItems() {
 items.sort((a, b) => {
 const x = a.next_due || '9999-12-31';
 const y = b.next_due || '9999-12-31';
 return x === y ? (a.title ?? '').localeCompare(b.title ?? ''): x.localeCompare(y);
 });
 }

 // Inserta o sustituye una tarea por id (respuestas del API y eventos del WS).
 function upsert(data, replace = false) {
 if (!data || data.id == null) return;
 const i = items.findIndex((x) => x.id === data.id);
 if (i === -1) items.push(data);
 else if (replace) items[i] = data;
 if (detail && detail.id === data.id) detail = items.find((x) => x.id === data.id) ?? null;
 sortItems();
 }

 async function load() {
 try {
 items = await api.get('/api/maintenance');
 if (detail) detail = items.find((i) => i.id === detail.id) ?? null;
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 load();
 const off = on('*', (m) => {
 if (!m.type.startsWith('maintenance.')) return;
 const p = m.payload ?? {};
 if (m.type === 'maintenance.deleted') {
 if (detail && detail.id === p.id) detail = null;
 takeById(items, p.id);
 return;
 }
 if (p.id != null) upsert(p, true);
 });
 return off;
 });

 function fmtDate(iso) {
 return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`: '';
 }

 async function quickDone(item) {
 if (isTemp(item.id)) {
 error = 'Espera a que se guarde la tarea.';
 return;
 }
 busyId = item.id;
 error = '';
 const before = { ...item, logs: [...(item.logs ?? [])] };
 const day = todayIso();
 const at = items.findIndex((x) => x.id === item.id);
 if (at !== -1) {
 const log = { id: tempId('log'), day, cost: null, notes: '' };
 items[at] = {
 ...item,
 last_done: day,
 ...dueFrom(day, item.interval_days),
 logs: [log, ...(item.logs ?? [])],
 };
 }
 try {
 const saved = await api.post(`/api/maintenance/${item.id}/done`, {});
 upsert(saved, true);
 } catch (err) {
 error = err.message;
 upsert(before, true);
 } finally {
 busyId = null;
 }
 }

 // Alta y edición desde el modal: se pinta antes de que conteste el servidor.
 async function saveTask(body, existing) {
 error = '';
 if (existing?.id && isTemp(existing.id)) {
 error = 'Espera a que se guarde la tarea.';
 return;
 }
 if (existing?.id) {
 const before = { ...existing, logs: [...(existing.logs ?? [])] };
 upsert({ ...existing, ...optimistic(body) }, true);
 try {
 const saved = await api.patch(`/api/maintenance/${existing.id}`, body);
 upsert(saved, true);
 } catch (err) {
 error = err.message;
 upsert(before, true);
 }
 return;
 }
 const tmp = {
 id: tempId('maint'),
 ...optimistic(body),
 logs: body.last_done
 ? [{ id: tempId('log'), day: body.last_done, cost: body.cost ?? null, notes: 'Registro inicial' }]
 : [],
 total_cost: body.last_done ? Math.round((body.cost ?? 0) * 100) / 100: 0,
 image: '',
 };
 upsert(tmp);
 try {
 const saved = await api.post('/api/maintenance', body);
 reconcile(items, tmp.id, saved);
 sortItems();
 } catch (err) {
 error = err.message;
 takeById(items, tmp.id);
 }
 }

 async function removeTask(item) {
 error = '';
 if (isTemp(item.id)) {
 error = 'Espera a que se guarde la tarea.';
 return;
 }
 const gone = takeById(items, item.id);
 if (detail && detail.id === item.id) detail = null;
 try {
 await api.del(`/api/maintenance/${item.id}`);
 } catch (err) {
 error = err.message;
 if (gone) items.splice(gone.index, 0, gone.value);
 }
 }

 const visible = $derived(
 filter === 'todas' ? items: items.filter((i) => i.category === filter)
);
 const overdueCount = $derived(items.filter((i) => i.overdue).length);
 const soonCount = $derived(items.filter((i) => i.soon).length);
 const yearCost = $derived(
 items.reduce(
 (acc, i) =>
 acc +
 (i.logs ?? [])
.filter((l) => (l.day ?? '').startsWith(String(new Date().getFullYear())))
.reduce((a, l) => a + (l.cost ?? 0), 0),
 0
)
);
</script>

{#if detail}
 <MaintenanceDetail
 item={detail}
 onclose={() => (detail = null)}
 onedit={(i) => (editing = i)}
 onsaved={(d) => upsert(d, true)}
 />
{:else}
 <div class="maint">
 <div class="toolbar">
 <h2>Mantenimiento</h2>
 <span class="spacer"></span>
 <button class="primary" onclick={() => (editing = {})}>+ Tarea</button>
 </div>

 <div class="summary">
 <div class="card stat">
 <span class="label">Tareas</span>
 <strong>{items.length}</strong>
 </div>
 <div class="card stat">
 <span class="label">Vencidas</span>
 <strong class:bad={overdueCount > 0}>{overdueCount}</strong>
 </div>
 <div class="card stat">
 <span class="label">Esta semana</span>
 <strong class:amber={soonCount > 0}>{soonCount}</strong>
 </div>
 <div class="card stat">
 <span class="label">Coste {new Date().getFullYear()}</span>
 <strong>{money(yearCost)}</strong>
 </div>
 </div>

 <div class="chips">
 {#each CATEGORIES as c (c.key)}
 <button class:active={filter === c.key} onclick={() => (filter = c.key)}><Icon name={c.icon} size={15} /> {c.label}</button>
 {/each}
 </div>

 {#if error}<p class="error">{error}</p>{/if}

 <div class="grid">
 {#each visible as item (item.id)}
 <div class="card task" class:alert={item.overdue} class:warn={item.soon}>
 <button class="open" onclick={() => (detail = item)}>
 <span class="icon"><Icon name={item.icon} size={16} /></span>
 <div class="info">
 <strong>{item.title}</strong>
 <small class="muted">
 Cada {item.interval_days} días{item.provider ? ` · ${item.provider}`: ''}
 </small>
 {#if item.member_name}<small class="muted"> {item.member_name}</small>{/if}
 </div>
 {#if item.next_due}
 <span class="pill" class:red={item.overdue} class:amber={item.soon}>
 {item.overdue
 ? ` ${Math.abs(item.days_left)}d`
: item.days_left === 0
 ? 'Hoy'
: fmtDate(item.next_due)}
 </span>
 {:else}
 <span class="pill">—</span>
 {/if}
 </button>
 <div class="foot">
 <small class="muted">
 {#if item.last_done}Última: {fmtDate(item.last_done)}{:else}Nunca registrado{/if}
 {#if item.total_cost} · {money(item.total_cost)} en total{/if}
 </small>
 <span class="spacer"></span>
 <button class="ghost done" onclick={() => quickDone(item)} disabled={busyId === item.id}>
 {busyId === item.id ? '…': ' Hecho'}
 </button>
 </div>
 </div>
 {:else}
 <p class="empty">
 Añade tareas recurrentes: cambiar el aceite, limpiar filtros, revisar la caldera…
 </p>
 {/each}
 </div>
 </div>
{/if}

{#if editing}
 <MaintenanceModal
 item={editing}
 {members}
 onsave={saveTask}
 onremove={removeTask}
 onclose={() => (editing = null)}
 />
{/if}

<style>
.maint {
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 max-width: 900px;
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

.summary {
 display: grid;
 grid-template-columns: repeat(4, 1fr);
 gap: 0.6rem;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: 14px;
 padding: 0.8rem 0.9rem;
 }

.stat {
 display: flex;
 flex-direction: column;
 gap: 0.15rem;
 }

.stat.label {
 font-size: 0.75rem;
 color: var(--muted);
 }

.stat strong {
 font-size: 1.2rem;
 }

.bad { color: #ef4444; }
.amber { color: #facc15; }

.chips {
 display: flex;
 gap: 0.35rem;
 flex-wrap: wrap;
 }

.chips button.active {
 background: var(--primary);
 border-color: var(--primary);
 color: #fff;
 }

.grid {
 display: grid;
 grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
 gap: 0.6rem;
 }

.task {
 display: flex;
 flex-direction: column;
 gap: 0.5rem;
 }

.task.alert { border-color: rgb(239 68 68 / 0.55); }
.task.warn { border-color: rgb(250 204 21 / 0.5); }

.open {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 background: none;
 border: none;
 padding: 0;
 text-align: left;
 cursor: pointer;
 color: var(--text);
 }

.icon {
 font-size: 1.5rem;
 }

.info {
 flex: 1;
 display: flex;
 flex-direction: column;
 min-width: 0;
 }

.info strong {
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.pill {
 border: 1px solid var(--border);
 background: var(--surface-2);
 border-radius: 999px;
 padding: 0.15rem 0.55rem;
 font-size: 0.72rem;
 white-space: nowrap;
 }

.pill.red { background: rgb(239 68 68 / 0.15); border-color: #ef4444; color: #ef4444; }
.pill.amber { background: rgb(250 204 21 / 0.15); border-color: #facc15; color: #facc15; }

.foot {
 display: flex;
 align-items: center;
 gap: 0.4rem;
 border-top: 1px solid var(--border);
 padding-top: 0.45rem;
 }

.done {
 font-size: 0.78rem;
 }

.muted {
 color: var(--muted);
 font-size: 0.78rem;
 }

.empty {
 color: var(--muted);
 font-size: 0.9rem;
 grid-column: 1 / -1;
 text-align: center;
 margin: 1.5rem 0;
 }

.error {
 color: #ef4444;
 font-size: 0.88rem;
 }

 @media (max-width: 720px) {
.summary {
 grid-template-columns: repeat(2, 1fr);
 }
 }
</style>
