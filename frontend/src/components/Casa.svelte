<script>
  import Icon from './Icon.svelte';
 import { api, money } from '../lib/api.svelte.js';
 import { on } from '../lib/realtime.js';
 import { isTemp, reconcile, takeById, insertAt } from '../lib/optimistic.js';
 import HomeItemModal from './HomeItemModal.svelte';
 import HomeDetail from './HomeDetail.svelte';

 const CATEGORIES = [
 { key: 'vehiculo', icon: 'car', label: 'Vehículos' },
 { key: 'electrodomestico', icon: 'plug', label: 'Inventario' },
 { key: 'juegos', icon: 'dices', label: 'Juegos' },
 { key: 'suscripcion', icon: 'credit-card', label: 'Suscripciones' },
 { key: 'poliza', icon: 'shield', label: 'Pólizas' },
 { key: 'mascota', icon: 'paw-print', label: 'Mascotas' },
 ];
 const CAT_BY_KEY = Object.fromEntries(CATEGORIES.map((c) => [c.key, c])); const EXPIRY_LABELS = {
 vehiculo: 'Vence el seguro',
 electrodomestico: 'Fin de garantía',
 suscripcion: 'Próxima renovación',
 poliza: 'Vence la póliza',
 };

 let items = $state([]);
 let games = $state([]); // juegos de mesa (pestaña Juegos del inventario)
 let filter = $state('todos');
 let editing = $state(null); // item or {}
 let detail = $state(null); // mini-perfil de vehículo/mascota
 let error = $state('');

 let { members = [], category = null, goto = null } = $props();

 // Menu shortcut: sync the category filter when arriving from the submenu.
 $effect(() => {
 filter = category?.cat ?? 'todos';
 });

 async function load() {
 try {
 items = await api.get('/api/home');
 } catch { /* 401 handled globally */ }
 }

 async function loadGames() {
 try {
 games = await api.get('/api/games');
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 load();
 loadGames();
 const off = on('*', (m) => {
 if (m.type.startsWith('game.')) {
 loadGames();
 return;
 }
 if (!m.type.startsWith('home.')) return;
 if (m.type === 'home.deleted') {
 const id = m.payload.id;
 items = items.filter((x) => x.id !== id);
 if (detail?.id === id) detail = null;
 return;
 }
 // home.created / home.updated: insertar o reemplazar por id (sin GET)
 const row = m.payload;
 if (detail?.id === row.id) detail = row;
 const i = items.findIndex((x) => x.id === row.id);
 if (i === -1) items = [...items, row];
 else items[i] = row;
 });
 return off;
 });

 async function remove(item) {
 if (!confirm(`¿Eliminar "${item.title}"?`)) return;
 if (isTemp(item.id)) {
 error = 'Espera un momento: guardando el registro…';
 return;
 }
 error = '';
 // Optimista: desaparece ya; si falla vuelve a su sitio
 const gone = takeById(items, item.id);
 if (detail?.id === item.id) detail = null;
 try {
 await api.del(`/api/home/${item.id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(items, gone.index, gone.value);
 }
 }

 // El modal avisa al instante con la fila optimista; la petición viaja detrás.
 function onItemClose(saved, meta = {}) {
 editing = null;
 if (meta.deletedId != null) {
 const id = meta.deletedId;
 const gone = takeById(items, id);
 if (detail?.id === id) detail = null;
 meta.pending?.catch((err) => {
 error = err.message;
 if (gone) insertAt(items, gone.index, gone.value);
 });
 return;
 }
 if (!saved || saved.id == null) return;
 error = '';
 const before = meta.created ? null : items.find((x) => x.id === saved.id);
 if (meta.created) {
 items = [saved, ...items];
 } else {
 const i = items.findIndex((x) => x.id === saved.id);
 if (i === -1) items = [saved, ...items];
 else items[i] = saved;
 }
 if (detail?.id === saved.id) detail = saved;

 if (!meta.pending) return;
 meta.pending
 .then((row) => {
 if (detail?.id === row.id) detail = row;
 if (meta.created) {
 reconcile(items, saved.id, row);
 } else {
 const i = items.findIndex((x) => x.id === row.id);
 if (i === -1) items = [...items, row];
 else items[i] = row;
 }
 })
 .catch((err) => {
 error = err.message;
 if (before) {
 const i = items.findIndex((x) => x.id === saved.id);
 if (i === -1) items = [before, ...items];
 else items[i] = before;
 if (detail?.id === before.id) detail = before;
 } else {
 takeById(items, saved.id);
 }
 });
 }

 function expiryInfo(item) {
 if (!item.day_expires) return null;
 const label = EXPIRY_LABELS[item.category];
 if (!label) return null;
 const days = Math.round((new Date(item.day_expires).getTime() - Date.now()) / 86400000);
 if (days < 0) return { cls: 'red', text: `${label}: vencido` };
 if (days <= 30) return { cls: 'amber', text: `${label}: en ${days} día${days === 1 ? '': 's'}` };
 return { cls: '', text: `${label}: ${fmtDate(item.day_expires)}` };
 }

 function fmtDate(iso) {
 return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
 }

 // Líneas de detalle específicas por categoría
 function sublines(item) {
 const out = [];
 if (item.category === 'vehiculo') {
 if (item.last_service_at) out.push(` Últ. servicio: ${fmtDate(item.last_service_at)}${item.last_service_note ? ` — ${item.last_service_note}`: ''}`);
 const extras = (item.records ?? []).filter((r) => ['multa', 'pago'].includes(r.kind));
 if (extras.length) out.push(` ${extras.length} multa${extras.length === 1 ? '': 's'}/pago${extras.length === 1 ? '': 's'} registrados`);
 }
 if (item.category === 'electrodomestico' || item.category === 'mueble') {
 if (item.location) out.push(` ${item.location}`);
 if (item.loaned_to) out.push(` Prestado a ${item.loaned_to}${item.loaned_at ? ` (desde ${fmtDate(item.loaned_at)})`: ''}`);
 }
 if (item.category === 'suscripcion' && item.cycle_end) {
 out.push(` Renueva el ${fmtDate(item.cycle_end)}`);
 }
 if (item.category === 'poliza' && item.warranty_end) {
 out.push(` Termina el ${fmtDate(item.warranty_end)}`);
 }
 if (item.category === 'mascota' && item.day_start) {
 out.push(` Nació el ${fmtDate(item.day_start)}`);
 }
 return out;
 }

 // Chips → categorías reales: "Inventario" agrupa electrodomésticos Y muebles
 const FILTER_CATS = {
 vehiculo: ['vehiculo'],
 electrodomestico: ['electrodomestico', 'mueble'],
 suscripcion: ['suscripcion'],
 poliza: ['poliza'],
 mascota: ['mascota'],
 };

 const visible = $derived(
 filter === 'todos'
 ? items
: items.filter((i) => (FILTER_CATS[filter] ?? [filter]).includes(i.category))
);

 const sortedGames = $derived(
 [...games].sort((a, b) => String(a.title ?? '').localeCompare(String(b.title ?? ''), 'es'))
 );
 const ownedGames = $derived(games.filter((g) => (g.collection ?? 'owned') === 'owned'));
 const collectionValue = $derived(
 ownedGames.reduce((sum, g) => sum + (Number(g.new_value) || 0), 0)
 );
 const collectionCost = $derived(
 ownedGames.reduce((sum, g) => sum + (Number(g.cost) || 0), 0)
 );
</script>

<div class="wrap">
 <div class="toolbar">
 <h2>Registro del hogar</h2>
 <span class="spacer"></span>
 {#if filter === 'juegos'}
 <button
 class="primary"
 onclick={() => goto?.('games')}
 >Abrir Juegos</button>
 {:else}
 <button
 class="primary"
 onclick={() => (editing = filter === 'todos' ? {}: { category: filter })}
 >+ Registro</button>
 {/if}
 </div>

 {#if !detail}
 <div class="chips">
 <button class:active={filter === 'todos'} onclick={() => (filter = 'todos')}>Todos</button>
 {#each CATEGORIES as c (c.key)}
 <button class:active={filter === c.key} onclick={() => (filter = c.key)}>
 <Icon name={c.icon} size={16} /> {c.label}
 </button>
 {/each}
 </div>
 {/if}

 {#if error}<p class="error">{error}</p>{/if}

 {#if detail}
 <HomeDetail item={detail} onclose={() => (detail = null)} onedit={(i) => (editing = i)} />
 {:else if filter === 'juegos'}
 {#if sortedGames.length}
 <div class="card games-summary">
 <span class="muted">
 {sortedGames.length} {sortedGames.length === 1 ? 'juego' : 'juegos'} · {ownedGames.length} en propiedad
 </span>
 <span class="spacer"></span>
 <span class="value-line">¿Cuánto cuesta mi colección? <strong>{money(collectionValue)}</strong></span>
 {#if collectionCost > 0}
 <span class="muted">Costó {money(collectionCost)}</span>
 {/if}
 </div>
 <div class="grid">
 {#each sortedGames as g (g.id)}
 <div class="card">
 <div class="head">
 {#if g.thumbnail || g.image}
 <img src={g.thumbnail || g.image} alt={g.title} class="photo" />
 {:else}
 <span class="icon"><Icon name="dices" size={16} /></span>
 {/if}
 <div class="info">
 <strong>{g.title}</strong>
 <small class="muted">
 {[g.year, g.collection_label, g.min_players ? `${g.min_players}–${g.max_players || g.min_players} jug.` : '']
 .filter(Boolean)
 .join(' · ')}
 </small>
 </div>
 </div>
 <div class="meta">
 {#if g.cost != null}<small class="muted">Costó {money(g.cost)}</small>{/if}
 {#if g.new_value != null}<small class="muted">· Nuevo {money(g.new_value)}</small>{/if}
 {#if g.playing_time > 0}<small class="muted">· {g.playing_time} min</small>{/if}
 </div>
 <footer>
 <button class="ghost open" onclick={() => goto?.('games')}>Abrir en Juegos</button>
 </footer>
 </div>
 {/each}
 </div>
 {:else}
 <p class="empty">Aún no hay juegos de mesa. Añádelos en la sección Juegos.</p>
 {/if}
 {:else}
 <div class="grid">
 {#each visible as item (item.id)}
 {@const exp = expiryInfo(item)}
 <div class="card" class:alert={exp?.cls === 'red'} class:warn={exp?.cls === 'amber'}>
 <div class="head">
 {#if item.image}
 <img src={item.image} alt={item.title} class="photo" />
 {:else}
 <span class="icon"><Icon name={item.icon} size={16} /></span>
 {/if}
 <div class="info">
 <strong>{item.title}</strong>
 <small class="muted">{item.category_label}{item.provider ? ` · ${item.provider}`: ''}</small>
 </div>
 {#if exp}<span class="pill {exp.cls}">{exp.text}</span>{/if}
 </div>
 {#each sublines(item) as s (s)}
 <small class="subline">{s}</small>
 {/each}
 {#if item.detail}<small class="muted detail"> {item.detail}</small>{/if}
 <div class="meta">
 {#if item.cost}<small class="muted"> {money(item.cost)}</small>{/if}
 {#if item.day_start && item.category !== 'mascota'}<small class="muted">· Desde {fmtDate(item.day_start)}</small>{/if}
 {#if item.member_name}<small class="muted">· {item.member_name}</small>{/if}
 {#if item.day_expires && !exp}<small class="muted">· Vence {fmtDate(item.day_expires)}</small>{/if}
 </div>
 <footer>
 {#if item.category === 'vehiculo' || item.category === 'mascota'}
 <button class="ghost open" onclick={() => (detail = item)}>
 Abrir perfil{item.category === 'mascota' ? ' ': ' '}
 </button>
 {:else}
 <button class="ghost" onclick={() => (editing = item)}> Editar</button>
 {/if}
 <button class="ghost danger" onclick={() => remove(item)} title="Eliminar elemento" aria-label={`Eliminar ${item.title}`}><Icon name="trash" size={15} /></button>
 </footer>
 </div>
 {:else}
 <p class="empty">
 Registra aquí los coches, la lavadora y su garantía, las suscripciones, los seguros y tus mascotas — con fechas de vencimiento y avisos.
 </p>
 {/each}
 </div>
 {/if}
</div>

{#if editing}
 <HomeItemModal item={editing} {members} onclose={onItemClose} />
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

.chips {
 display: flex;
 gap: 0.35rem;
 flex-wrap: wrap;
 }

.chips button.active {
 background: var(--primary);
 border-color: var(--primary);
 color: var(--on-primary);
 }

.grid {
 display: grid;
 grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
 gap: 0.7rem;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 padding: 0.8rem 0.9rem;
 display: flex;
 flex-direction: column;
 gap: 0.35rem;
 }

.card.alert { border-color: rgb(239 68 68 / 0.55); }
.card.warn { border-color: rgb(250 204 21 / 0.5); }

.games-summary {
 flex-direction: row;
 align-items: center;
 flex-wrap: wrap;
 gap: 0.25rem 0.75rem;
}

.value-line {
 font-size: 0.86rem;
}

.value-line strong {
 font-size: 1rem;
}

.head {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 }

.icon {
 font-size: 1.4rem;
 }

.photo {
 width: 2.6rem;
 height: 2.6rem;
 border-radius: var(--radius);
 object-fit: cover;
 border: 1px solid var(--border);
 flex-shrink: 0;
 }

.subline {
 color: var(--text);
 opacity: 0.85;
 font-size: 0.78rem;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.open {
 color: var(--primary);
 font-weight: 600;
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

.muted {
 color: var(--muted);
 font-size: 0.78rem;
 }

.detail {
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.pill {
 font-size: 0.68rem;
 font-weight: 600;
 padding: 0.18rem 0.5rem;
 border-radius: 999px;
 white-space: nowrap;
 flex-shrink: 0;
 }

.pill.red { background: rgb(239 68 68 / 0.9); color: #fff; }
.pill.amber { background: rgb(232 163 61 / 0.16); color: var(--warn); }

.meta {
 display: flex;
 gap: 0.3rem;
 flex-wrap: wrap;
 }

 footer {
 display: flex;
 gap: 0.3rem;
 margin-top: 0.2rem;
 }

.empty {
 color: var(--muted);
 text-align: center;
 margin: 2rem 0;
 }
</style>
