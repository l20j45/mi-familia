<script>
 import { api } from '../lib/api.svelte.js';
 import { tempId, reconcile, takeById, isTemp } from '../lib/optimistic.js';
 import { Trash2, CalendarPlus, ListChecks, ChevronLeft, ChevronRight } from 'lucide-svelte';
 import { onDestroy } from 'svelte';

 let { lists, members, kind = null } = $props();

 let tab = $state(null); // categoría activa (kind)
 let activeListId = $state(null);
 let newText = $state('');
 let newListName = $state('');
 let newListKindChoice = $state(null); // kind existente o '__new__'
 let newListKindCustom = $state('');
 let creating = $state(false);
 let error = $state('');
 let toast = $state('');
 let canUndo = $state(false);
 let search = $state('');
 let sideEl = $state(null);
 let pendingCommit = null; // borrado en espera (5 s para deshacer)
 let toastTimer = null;

 function showToast(text, undoable = false) {
 clearTimeout(toastTimer);
 toast = text;
 canUndo = undoable;
 toastTimer = setTimeout(() => {
 toast = '';
 canUndo = false;
 }, undoable ? 5000 : 3000);
 }

 // El borrado se manda a los 5 s: mientras tanto se puede deshacer.
 function commitPending() {
 if (!pendingCommit) return;
 const { timer, run, undo } = pendingCommit;
 clearTimeout(timer);
 pendingCommit = null;
 canUndo = false;
 toast = '';
 run().catch((err) => {
 error = err.message;
 undo();
 });
 }

 function stashDelete(label, run, undo) {
 commitPending();
 pendingCommit = { run, undo, timer: setTimeout(commitPending, 5000) };
 showToast(label, true);
 }

 function undoDelete() {
 if (!pendingCommit) return;
 clearTimeout(pendingCommit.timer);
 pendingCommit.undo();
 pendingCommit = null;
 canUndo = false;
 toast = '';
 }

 onDestroy(commitPending);

 const KIND_LABELS = { shopping: ' Compras', todo: ' Tareas' };

 // Menu shortcut: open directly on Compras / Tareas / categoría pasada.
 $effect(() => {
 if (kind) tab = kind;
 });

 // primera visita: muestra la primera categoría disponible
 $effect(() => {
 if (!tab && kinds.length) tab = kinds[0].kind;
 });

 // Las filas sin datos (p. ej. de una respuesta vieja) no deben romper la vista
 const safeLists = $derived(lists.filter((l) => l && l.kind));

 const kinds = $derived.by(() => {
 const out = [];
 for (const k of ['shopping', 'todo',...new Set(safeLists.map((l) => l.kind))]) {
 if (!out.some((x) => x.kind === k)) {
 out.push({
 kind: k,
 label: KIND_LABELS[k] ?? ` ${k.charAt(0).toUpperCase() + k.slice(1)}`,
 });
 }
 }
 return out;
 });

 const visibleLists = $derived(
 safeLists.filter(
 (l) =>
 l.kind === tab &&
 (!search.trim() || l.name.toLowerCase().includes(search.trim().toLowerCase())),
 ),
 );

 function canMove(dir) {
 if (!activeList) return false;
 const arr = safeLists;
 const i = arr.findIndex((l) => l.id === activeList.id);
 if (i === -1) return false;
 let j = i + dir;
 while (j >= 0 && j < arr.length && arr[j].kind !== activeList.kind) j += dir;
 return j >= 0 && j < arr.length;
 }

 async function moveList(dir) {
 if (!activeList) return;
 const arr = safeLists;
 const i = arr.findIndex((l) => l.id === activeList.id);
 if (i === -1) return;
 let j = i + dir;
 while (j >= 0 && j < arr.length && arr[j].kind !== activeList.kind) j += dir;
 if (j < 0 || j >= arr.length) return;
 error = '';
 const before = [...lists];
 const next = [...arr];
 [next[i], next[j]] = [next[j], next[i]];
 // Se reordena en local y se guarda el orden completo por detrás
 lists.splice(0, lists.length, ...next);
 next.forEach((l, k) => (l.position = k));
 try {
 await api.patch('/api/lists/order', { ids: next.map((l) => l.id) });
 } catch (err) {
 error = err.message;
 lists.splice(0, lists.length, ...before);
 }
 }

 // La lista activa siempre a la vista (también cuando la fila va en horizontal)
 $effect(() => {
 if (!activeListId || !sideEl) return;
 const el = sideEl.querySelector('.list-btn.active');
 el?.scrollIntoView({ block: 'nearest', inline: 'center' });
 });
 const activeList = $derived(
 visibleLists.find((l) => l.id === activeListId) ?? visibleLists[0] ?? null
);

 function pickTab(k) {
 tab = k;
 activeListId = null;
 }

 async function createList() {
 const name = newListName.trim();
 if (!name) return;
 error = '';
 let cat;
 if (newListKindChoice === '__new__') {
 cat = newListKindCustom.trim().toLowerCase();
 if (!cat) {
 error = 'Escribe el nombre de la nueva categoría';
 return;
 }
 } else {
 cat = newListKindChoice || tab || 'shopping';
 }

 // Optimista: la lista aparece antes de que conteste el servidor
 const nextPos = safeLists.reduce((m, l) => Math.max(m, l.position ?? 0), 0) + 1;
 const tmp = { id: tempId('list'), name, kind: cat, rotates: false, position: nextPos, items: [] };
 lists.push(tmp);
 newListName = '';
 newListKindCustom = '';
 creating = false;
 tab = cat;
 activeListId = tmp.id;
 showToast(`Lista "${name}" creada en la categoría ${cat.charAt(0).toUpperCase() + cat.slice(1)}`);

 try {
 const data = await api.post('/api/lists', { name, kind: cat, rotates: false });
 reconcile(lists, tmp.id, data);
 if (activeListId === tmp.id) activeListId = data.id;
 } catch (err) {
 error = err.message;
 takeById(lists, tmp.id);
 newListName = name;
 creating = true;
 }
 }

 async function rotate(lst) {
 error = toast = '';
 try {
 const res = await api.post(`/api/lists/${lst.id}/rotate`);
 showToast(`Turno asignado a ${res.assigned_to} (${res.count} tareas)`);
 } catch (err) {
 error = err.message;
 }
 }

 function deleteList(lst) {
 error = '';
 const gone = takeById(lists, lst.id);
 if (activeListId === lst.id) activeListId = null;
 stashDelete(`Lista "${lst.name}" eliminada`, () => api.del(`/api/lists/${lst.id}`), () => {
 if (gone) lists.splice(gone.index, 0, gone.value);
 });
 }

 async function addItem() {
 if (!newText.trim() || !activeList) return;
 if (isTemp(activeList.id)) {
 error = 'Creando la lista… prueba en un segundo.';
 return;
 }
 error = '';
 const text = newText.trim();
 newText = '';
 // Optimista: la fila aparece con un id temporal
 const tmp = {
 id: tempId('item'),
 list_id: activeList.id,
 text,
 done: false,
 member_id: null,
 member_color: null,
 };
 activeList.items.push(tmp);
 try {
 const data = await api.post(`/api/lists/${activeList.id}/items`, { text });
 reconcile(activeList.items, tmp.id, data);
 } catch (err) {
 error = err.message;
 takeById(activeList.items, tmp.id);
 newText = text;
 }
 }

 // --- conversiones ---
 const todoList = $derived(safeLists.find((l) => l.kind === 'todo'));

 async function toTask(item) {
 error = toast = '';
 const from = activeList;
 if (!from) return;
 const at = from.items.findIndex((x) => x.id === item.id);
 if (at === -1) return;

 // Sin lista de Tareas todavía: se crea antes (solo pasa una vez)
 let target = todoList;
 if (target && isTemp(target.id)) {
 error = 'Creando la lista de tareas… prueba en un segundo.';
 return;
 }
 if (!target) {
 try {
 target = await api.post('/api/lists', { name: 'Tareas', kind: 'todo' });
 if (!lists.some((l) => l.id === target.id)) lists.push(target);
 } catch (err) {
 error = err.message;
 return;
 }
 }

 // Optimista: sale de esta lista y aparece en Tareas al instante
 const [moved] = from.items.splice(at, 1);
 const tmp = { ...moved, id: tempId('item'), done: false };
 target.items.push(tmp);
 showToast(`"${item.text}" ahora es una tarea`);

 try {
 const created = await api.post(`/api/lists/${target.id}/items`, {
 text: moved.text,
 member_id: moved.member_id ?? null,
 });
 reconcile(target.items, tmp.id, created);
 await api.del(`/api/lists/items/${moved.id}`);
 } catch (err) {
 error = err.message;
 takeById(target.items, tmp.id);
 from.items.splice(at, 0, moved);
 }
 }

 async function toCalendar(item) {
 error = toast = '';
 const today = new Date().toISOString().slice(0, 10);
 try {
 await api.post('/api/events', {
 title: item.text,
 all_day: true,
 start: today,
 end: today,
 member_id: null,
 });
 showToast('Recordatorio creado hoy en el calendario');
 } catch (err) {
 error = err.message;
 }
 }

 async function toggle(item) {
 const before = item.done;
 item.done = !item.done; // optimista
 try {
 await api.patch(`/api/lists/items/${item.id}`, { done: item.done });
 } catch (err) {
 item.done = before;
 error = err.message;
 }
 }

 async function assign(item, memberId) {
 const beforeId = item.member_id;
 const beforeColor = item.member_color;
 const id = memberId ? Number(memberId) : null;
 const member = members.find((m) => m.id === id);
 item.member_id = id;
 item.member_color = member?.color ?? null;
 try {
 await api.patch(`/api/lists/items/${item.id}`, { member_id: id });
 } catch (err) {
 item.member_id = beforeId;
 item.member_color = beforeColor;
 error = err.message;
 }
 }

 function removeItem(item) {
 if (!activeList) return;
 error = '';
 const list = activeList;
 const at = list.items.findIndex((x) => x.id === item.id);
 if (at === -1) return;
 const gone = list.items.splice(at, 1)[0];
 stashDelete(`"${item.text}" eliminado`, () => api.del(`/api/lists/items/${item.id}`), () => {
 list.items.splice(at, 0, gone);
 });
 }

 function clearDone() {
 if (!activeList || !doneItems.length) return;
 error = '';
 const list = activeList;
 const snapshot = [...list.items];
 const done = list.items.filter((i) => i.done);
 list.items = list.items.filter((i) => !i.done);
 stashDelete(
 `${done.length} ${done.length === 1 ? 'hecho eliminado': 'hechos eliminados'}`,
 () => Promise.all(done.map((i) => api.del(`/api/lists/items/${i.id}`))),
 () => (list.items = snapshot),
 );
 }

 const pending = $derived(
 activeList ? (activeList.items ?? []).filter((i) => !i.done): []
);
 const doneItems = $derived(
 activeList ? (activeList.items ?? []).filter((i) => i.done): []
);
</script>

<div class="lists">
 <div class="tabs">
 {#each kinds as k (k.kind)}
 <button class:active={tab === k.kind} onclick={() => pickTab(k.kind)}>{k.label}</button>
 {/each}
 <span class="spacer"></span>
 <button
 class="primary"
 onclick={() => {
 newListKindChoice = tab ?? kinds[0]?.kind ?? 'shopping';
 creating = true;
 }}
 >+ Lista</button>
 </div>

 {#if creating}
 <div class="new-list">
 <input aria-label="Añadir elemento"
 type="text"
 placeholder="Nombre de la lista (Ej. Supermercado)"
 bind:value={newListName}
 onkeydown={(e) => e.key === 'Enter' && createList()}
 />
 <select bind:value={newListKindChoice} title="Categoría de la lista">
 {#each kinds as k (k.kind)}
 <option value={k.kind}>{k.label}</option>
 {/each}
 <option value="__new__"> Nueva categoría…</option>
 </select>
 {#if newListKindChoice === '__new__'}
 <input aria-label="Nombre de la lista"
 type="text"
 class="new-cat"
 placeholder="Nombre de la nueva categoría (Ej. Ferretería)"
 bind:value={newListKindCustom}
 onkeydown={(e) => e.key === 'Enter' && createList()}
 />
 {/if}
 <button class="primary" onclick={createList}>Crear</button>
 <button class="ghost" onclick={() => (creating = false)}>✕</button>
 </div>
 {/if}

 <div class="search-row">
 <input type="search" placeholder="Buscar lista…" aria-label="Buscar lista" bind:value={search} />
 </div>

 {#if error}<p class="error">{error}</p>{/if}

 <div class="board">
 <nav class="sidebar" bind:this={sideEl}>
 {#each visibleLists as lst (lst.id)}
 <button
 class="list-btn"
 class:active={activeList && activeList.id === lst.id}
 onclick={() => (activeListId = lst.id)}
 >
 {lst.name}
 <span class="count">{(lst.items ?? []).filter((i) => !i.done).length}</span>
 </button>
 {:else}
 <p class="empty">No hay listas en esta categoría.<br />Usa “+ Lista” para crear una.</p>
 {/each}
 </nav>

 {#if activeList}
 <section class="panel">
 <header>
 <h3>{activeList.name}{activeList.rotates ? ' ': ''}</h3>
 <div class="head-actions">
 {#if activeList.rotates}
 <button onclick={() => rotate(activeList)} title="Asignar pendientes al siguiente miembro">
 Rotar turno
 </button>
 {/if}
 <button class="ghost" onclick={() => moveList(-1)} disabled={!canMove(-1)} title="Mover antes" aria-label="Mover la lista antes">
 <ChevronLeft size={16} strokeWidth={1.5} />
 </button>
 <button class="ghost" onclick={() => moveList(1)} disabled={!canMove(1)} title="Mover después" aria-label="Mover la lista después">
 <ChevronRight size={16} strokeWidth={1.5} />
 </button>
 <button class="ghost danger" onclick={() => deleteList(activeList)} title="Eliminar la lista" aria-label={`Eliminar la lista ${activeList.name}`}>
 <Trash2 size={16} strokeWidth={1.5} />
 </button>
 </div>
 </header>

 <form class="add-item" onsubmit={(e) => { e.preventDefault(); addItem(); }}>
 <input type="text" placeholder="Añadir elemento…" aria-label="Añadir elemento…" bind:value={newText} />
 <button class="primary" type="submit">+</button>
 </form>

 {#each pending as item (item.id)}
 <div class="item">
 <input type="checkbox" checked={item.done} onchange={() => toggle(item)} />
 <span class="text">{item.text}</span>
 <button
 class="ghost"
 onclick={() => toCalendar(item)}
 title="Convertir en recordatorio para el calendario (hoy)"
 aria-label={`Convertir ${item.text} en recordatorio`}
 ><CalendarPlus size={15} strokeWidth={1.5} /></button>
 {#if activeList.kind !== 'todo'}
 <button
 class="ghost"
 onclick={() => toTask(item)}
 title="Convertir en tarea (se mueve a Tareas)"
 aria-label={`Convertir ${item.text} en tarea`}
 ><ListChecks size={15} strokeWidth={1.5} /></button>
 {/if}
 <select
 class="assign"
 value={item.member_id ?? ''}
 onchange={(e) => assign(item, e.currentTarget.value)}
 title="Asignar a"
 >
 <option value="">—</option>
 {#each members as m (m.id)}
 <option value={m.id}>{m.name}</option>
 {/each}
 </select>
 {#if item.member_color}
 <span class="dot" style={`background:${item.member_color}`}></span>
 {/if}
 <button class="ghost" onclick={() => removeItem(item)} title="Quitar elemento" aria-label={`Quitar ${item.text}`}>
 <Trash2 size={15} strokeWidth={1.5} />
 </button>
 </div>
 {:else}
 <p class="empty">Nada pendiente</p>
 {/each}

 {#if doneItems.length}
 <div class="done-head">
 <h4>Comprado / hecho</h4>
 <button class="ghost" onclick={clearDone}>Vaciar</button>
 </div>
 {#each doneItems as item (item.id)}
 <div class="item done">
 <input type="checkbox" checked onchange={() => toggle(item)} />
 <span class="text">{item.text}</span>
 <button class="ghost" onclick={() => removeItem(item)} title="Quitar elemento" aria-label={`Quitar ${item.text}`}>
 <Trash2 size={15} strokeWidth={1.5} />
 </button>
 </div>
 {/each}
 {/if}
 </section>
 {:else}
 <section class="panel">
 <p class="empty">Crea o elige una lista para ver sus elementos.</p>
 </section>
 {/if}
 </div>

 {#if toast}
 <div class="toast">
 <span>{toast}</span>
 {#if canUndo}
 <button class="ghost" onclick={undoDelete}>Deshacer</button>
 {/if}
 </div>
 {/if}
</div>

<style>
.lists {
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 }

.tabs {
 display: flex;
 gap: 0.4rem;
 margin-bottom: 0.75rem;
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

.new-list {
 display: flex;
 gap: 0.4rem;
 margin-bottom: 0.75rem;
 align-items: center;
 flex-wrap: wrap;
 }

.new-list input,
.new-list select {
 flex: 1;
 min-width: 8rem;
 }

.new-list.new-cat {
 flex: 1.4;
 }

.error {
 color: #ef4444;
 font-size: 0.88rem;
 }

.board {
 display: grid;
 grid-template-columns: 220px 1fr;
 gap: 0.75rem;
 align-items: start;
 }

.sidebar {
 display: flex;
 flex-direction: column;
 gap: 0.3rem;
 }

.list-btn {
 display: flex;
 justify-content: space-between;
 align-items: center;
 gap: 0.5rem;
 border: 1px solid var(--border);
 background: var(--surface);
 border-radius: 10px;
 padding: 0.5rem 0.7rem;
 text-align: left;
 cursor: pointer;
 }

.list-btn.active {
 border-color: var(--primary);
 background: rgb(79 106 245 / 0.12);
 }

.count {
 background: var(--surface-2);
 border-radius: 999px;
 font-size: 0.72rem;
 padding: 0.05rem 0.45rem;
 }

.panel {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: 14px;
 padding: 0.8rem 0.9rem;
 display: flex;
 flex-direction: column;
 gap: 0.4rem;
 }

.panel header {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.5rem;
 }

.panel h3 {
 margin: 0;
 font-size: 1.05rem;
 }

.head-actions {
 display: flex;
 gap: 0.35rem;
 }

.add-item {
 display: flex;
 gap: 0.4rem;
 margin: 0.2rem 0 0.5rem;
 }

.item {
 display: flex;
 align-items: center;
 gap: 0.4rem;
 padding: 0.35rem 0.1rem;
 border-bottom: 1px solid var(--border);
 flex-wrap: wrap;
 }

.item .text {
 flex: 1 1 7rem;
 min-width: 0;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.item.done .text {
 text-decoration: line-through;
 color: var(--muted);
 }

.item button.ghost {
 padding: 0.3rem;
 min-width: 2rem;
 min-height: 2rem;
 display: inline-flex;
 align-items: center;
 justify-content: center;
 }

.assign {
 max-width: 8.5rem;
 min-width: 0;
 font-size: 0.8rem;
 padding: 0.2rem 0.3rem;
 }

.dot {
 width: 0.6rem;
 height: 0.6rem;
 border-radius: 50%;
 flex-shrink: 0;
 }

 h4 {
 margin: 0.6rem 0 0.2rem;
 font-size: 0.85rem;
 color: var(--muted);
 }

.empty {
 color: var(--muted);
 font-size: 0.9rem;
 }

.toast {
 position: fixed;
 bottom: 1.2rem;
 left: 50%;
 transform: translateX(-50%);
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: 999px;
 padding: 0.5rem 1.1rem;
 font-size: 0.88rem;
 box-shadow: 0 8px 30px rgb(15 23 42 / 0.25);
 z-index: 70;
 display: flex;
 align-items: center;
 gap: 0.6rem;
 max-width: calc(100vw - 2rem);
 }

.toast button {
 color: var(--primary);
 font-weight: 600;
 padding: 0.15rem 0.45rem;
 border: none;
 background: var(--primary-soft);
 }

.done-head {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.5rem;
 margin-top: 0.6rem;
 }

.done-head h4 {
 margin: 0;
 }

.done-head button {
 font-size: 0.78rem;
 padding: 0.2rem 0.5rem;
 }

.search-row {
 margin-bottom: 0.4rem;
 }

.search-row input {
 max-width: 18rem;
 }

.head-actions button:disabled {
 opacity: 0.35;
 }
/* En el móvil la lista ocupa el ancho completo y las listas van en fila */
@media (max-width: 760px) {
 .board {
 grid-template-columns: 1fr;
 }

 .sidebar {
 flex-direction: row;
 overflow-x: auto;
 gap: 0.4rem;
 padding-bottom: 0.35rem;
 scrollbar-width: thin;
 }

 .list-btn {
 flex: 0 0 auto;
 white-space: nowrap;
 max-width: 70vw;
 }

 .toast {
 bottom: calc(4.6rem + env(safe-area-inset-bottom));
 }
}
</style>
