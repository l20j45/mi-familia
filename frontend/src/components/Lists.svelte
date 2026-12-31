<script>
 import { api, session, settings } from '../lib/api.svelte.js';
 import { tempId, reconcile, takeById, isTemp } from '../lib/optimistic.js';
 import { on } from '../lib/realtime.js';
 import {
  Trash2,
  CalendarPlus,
  ListChecks,
  ChevronLeft,
  ChevronRight,
  Pencil,
  Save,
  SquareKanban,
  CirclePlay,
  GripVertical,
  MessageSquare,
  Send,
  X,
  Lock,
  Archive,
  RotateCcw,
  Award,
 } from 'lucide-svelte';
 import { onDestroy } from 'svelte';
 import EventModal from './EventModal.svelte';
 import PrivacyToggle from './PrivacyToggle.svelte';

 let { lists, members, kind = null, focusListId = null, goto = null } = $props();

 let tab = $state(null); // categoría activa (kind)
 let activeListId = $state(null);
 let newText = $state('');
 let newListName = $state('');
 let newListKindChoice = $state(null); // kind existente o '__new__'
 let newListKindCustom = $state('');
 let newListPrivate = $state(false);
 let newListPoints = $state(false);
 let creating = $state(false);
 let view = $state('lists'); // 'lists' | 'board'
 let editing = $state(false); // edición del nombre y los elementos de la lista
 let editName = $state('');
 let editPrivate = $state(false);
 let editPoints = $state(false);
 let editTexts = $state({});
 let editPointsMap = $state({});
 let newPoints = $state(5);
 let lastListId = null;
 let editingItemId = $state(null); // edición rápida de un elemento
 let editingItemText = $state('');
 let drag = $state(null); // tarjeta que se arrastra en el tablero
 let dragOver = $state(null); // columna bajo el puntero
 let reminderFor = $state(null); // elemento que se convierte en recordatorio
 let openNotes = $state({}); // elementos con los seguimientos desplegados
 let noteDraft = $state({}); // texto en curso de cada elemento
 let busyNote = $state({}); // seguimiento enviándose
 let error = $state('');
 let toast = $state('');
 let canUndo = $state(false);
 let search = $state('');
 let sideEl = $state(null);
 let pendingCommit = null; // borrado en espera (5 s para deshacer)
 let toastTimer = null;
 let showArchive = $state(false);
 let archived = $state([]);
 let archiveLoading = $state(false);
 let archiveError = $state('');
 const archiveDays = $derived(settings.list_archive_days ?? 7);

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

 // Llegada desde un pin del Tablero: abre esa lista concreta.
 let appliedFocus = null;
 $effect(() => {
 if (!focusListId) {
 appliedFocus = null;
 return;
 }
 if (appliedFocus === focusListId) return;
 const target = lists.find((l) => l.id === focusListId);
 if (!target) return;
 appliedFocus = focusListId;
 tab = target.kind ?? 'todo';
 activeListId = target.id;
 showArchive = false;
 archived = [];
 cancelEdit();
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

 $effect(() => {
 const id = activeList?.id ?? null;
 if (id && id !== lastListId) {
 lastListId = id;
 newPoints = activeList.points_enabled ? 5 : 0;
 }
 });

 const STATUSES = [
 { key: 'todo', label: 'Pendiente' },
 { key: 'doing', label: 'Haciendo' },
 { key: 'done', label: 'Hecho' },
 ];
 const STATUS_LABEL = { todo: 'Pendiente', doing: 'Haciendo', done: 'Hecho' };

 function statusOf(item) {
 if (item.done) return 'done';
 return item.status === 'doing' ? 'doing' : 'todo';
 }

 // Tablero por categoría: todos los elementos de las listas visibles,
 // repartidos en las tres columnas de estado.
 const columns = $derived.by(() => {
 const map = { todo: [], doing: [], done: [] };
 for (const list of visibleLists) {
 for (const item of list.items ?? []) {
 const key = statusOf(item);
 (map[key] ?? map.todo).push({ item, list });
 }
 }
 return map;
 });

 async function setStatus(item, status) {
 const beforeStatus = item.status;
 const beforeDone = item.done;
 const beforeAwarded = item.awarded_points ?? 0;
 const beforeDoneBy = item.done_by ?? null;
 const wasDone = statusOf(item) === 'done';
 const willDone = status === 'done';
 item.status = status;
 item.done = willDone;
 if (willDone && !wasDone) {
 const reward = rewardFor(item, status);
 item.done_by = session.member?.id ?? null;
 item.awarded_points = reward;
 pointsToast(reward, item);
 } else if (!willDone && wasDone) {
 item.done_by = null;
 item.awarded_points = 0;
 }
 error = '';
 try {
 await api.patch(`/api/lists/items/${item.id}`, { status });
 } catch (err) {
 item.status = beforeStatus;
 item.done = beforeDone;
 item.awarded_points = beforeAwarded;
 item.done_by = beforeDoneBy;
 error = err.message;
 }
 }

 function listOfItem(item) {
 return safeLists.find((l) => l.id === item.list_id) ?? null;
 }

 function rewardFor(item, status) {
 const parent = listOfItem(item) || activeList;
 if (status !== 'done' || !parent?.points_enabled) return 0;
 return Math.max(0, Number(item.points ?? 0) || 0);
 }

 function pointsToast(reward, item) {
 if (!reward) return;
 const targetId = item.member_id ?? session.member?.id;
 const target = members.find((m) => m.id === targetId);
 showToast(`+${reward} pts${target?.name ? ` para ${target.name}` : ''}`);
 }

 function toggleDoing(item) {
 return setStatus(item, statusOf(item) === 'doing' ? 'todo' : 'doing');
 }

 function moveCard(item, dir) {
 const order = ['todo', 'doing', 'done'];
 const i = order.indexOf(statusOf(item));
 const next = order[i + dir];
 if (next) setStatus(item, next);
 }

 const canChangePrivacy = $derived(
 !activeList ||
 activeList.created_by == null ||
 activeList.created_by === session.member?.id
 );

 function startEdit() {
 if (!activeList) return;
 showArchive = false;
 archived = [];
 editing = true;
 editName = activeList.name;
 editPrivate = !!activeList.private;
 editPoints = !!activeList.points_enabled;
 editTexts = Object.fromEntries(
 (activeList.items ?? []).map((i) => [i.id, i.text])
 );
 editPointsMap = Object.fromEntries(
 (activeList.items ?? []).map((i) => [i.id, i.points ?? 0])
 );
 }

 function cancelEdit() {
 editing = false;
 editName = '';
 editPrivate = false;
 editPoints = false;
 editTexts = {};
 editPointsMap = {};
 }

 async function saveEdit() {
 if (!activeList) return;
 const list = activeList;
 const name = editName.trim();
 if (!name) {
 error = 'La lista necesita un nombre';
 return;
 }
 error = '';

 // Solo se envían los textos y puntos que cambiaron (los temporales aún no existen)
 const updates = [];
 for (const i of list.items ?? []) {
 if (isTemp(i.id)) continue;
 const nextText = (editTexts[i.id] ?? i.text).trim();
 const nextPts = Math.max(0, Math.min(500, Number(editPointsMap[i.id] ?? i.points ?? 0) || 0));
 const patch = {};
 if (nextText && nextText !== i.text) patch.text = nextText;
 if (nextPts !== (i.points ?? 0)) patch.points = nextPts;
 if (Object.keys(patch).length) updates.push({ item: i, nextText, nextPts, patch });
 }

 const before = {
 name: list.name,
 private: !!list.private,
 points_enabled: !!list.points_enabled,
 items: (list.items ?? []).map((i) => ({ id: i.id, text: i.text, points: i.points ?? 0 })),
 };
 const privacyChanged = editPrivate !== before.private;
 const pointsChanged = editPoints !== before.points_enabled;
 list.name = name;
 if (canChangePrivacy) list.private = editPrivate;
 list.points_enabled = editPoints;
 for (const u of updates) {
 if (u.patch.text !== undefined) u.item.text = u.nextText;
 if (u.patch.points !== undefined) u.item.points = u.nextPts;
 }
 editing = false;
 editTexts = {};
 editPointsMap = {};

 if (name === before.name && !privacyChanged && !pointsChanged && !updates.length) return; // nada que guardar

 const listBody = {};
 if (name !== before.name) listBody.name = name;
 if (privacyChanged && canChangePrivacy) listBody.private = editPrivate;
 if (pointsChanged) listBody.points_enabled = editPoints;

 try {
 await Promise.all([
 ...(Object.keys(listBody).length
 ? [api.patch(`/api/lists/${list.id}`, listBody)]
 : []),
 ...updates.map((u) => api.patch(`/api/lists/items/${u.item.id}`, u.patch)),
 ]);
 showToast('Cambios guardados');
 } catch (err) {
 // Rollback: la respuesta del servidor manda
 list.name = before.name;
 list.private = before.private;
 list.points_enabled = before.points_enabled;
 for (const o of before.items) {
 const it = (list.items ?? []).find((x) => x.id === o.id);
 if (it) {
 it.text = o.text;
 it.points = o.points;
 }
 }
 error = `No se pudo guardar: ${err.message}`;
 }
 }

 function askReminder(item) {
 reminderFor = item;
 }

 function todayIso() {
 const now = new Date();
 const pad = (n) => String(n).padStart(2, '0');
 return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
 }

 function fmtDay(iso) {
 if (!iso) return '';
 const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
 return d.toLocaleDateString('es-MX', { day: 'numeric', month: 'long' });
 }

 function fmtWhen(iso) {
 if (!iso) return '';
 const d = new Date(iso);
 if (Number.isNaN(d.getTime())) return '';
 const diff = Date.now() - d.getTime();
 if (diff < 60_000) return 'ahora';
 if (diff < 3_600_000) return `hace ${Math.floor(diff / 60_000)} min`;
 if (diff < 86_400_000) return `hace ${Math.floor(diff / 3_600_000)} h`;
 return d.toLocaleDateString('es-MX', { day: 'numeric', month: 'short' });
 }

 // --- seguimientos de un elemento ---
 function findItem(id) {
 for (const l of lists) {
 const hit = (l.items ?? []).find((i) => i.id === id);
 if (hit) return hit;
 }
 return null;
 }

 function applyItem(data) {
 if (!data || data.id == null) return;
 for (const l of lists) {
 if (!l.items) continue;
 const i = l.items.findIndex((x) => x.id === data.id);
 if (i >= 0) {
 l.items[i] = data;
 return;
 }
 }
 }

 function toggleNotes(item) {
 openNotes[item.id] = !openNotes[item.id];
 }

 function canDeleteNote(note) {
 const me = session.member;
 if (!me) return false;
 return note.member_id === me.id || !!me.is_admin;
 }

 async function addNote(item) {
 const text = (noteDraft[item.id] ?? '').trim();
 if (!text || isTemp(item.id) || busyNote[item.id]) return;
 noteDraft[item.id] = '';
 busyNote[item.id] = true;
 error = '';
 const me = session.member ?? {};
 const temp = {
 id: tempId('note'),
 item_id: item.id,
 member_id: me.id ?? null,
 member_name: me.name ?? '',
 member_color: me.color ?? null,
 member_avatar: me.avatar ?? '',
 text,
 created_at: new Date().toISOString(),
 };
 item.notes = [...(item.notes ?? []), temp];
 try {
 // La respuesta trae el elemento completo (con su autor y sus seguimientos)
 applyItem(await api.post(`/api/lists/items/${item.id}/notes`, { text }));
 } catch (err) {
 const live = findItem(item.id) ?? item;
 live.notes = (live.notes ?? []).filter((n) => n.id !== temp.id);
 noteDraft[item.id] = text;
 error = err.message;
 } finally {
 busyNote[item.id] = false;
 }
 }

 async function removeNote(item, note) {
 if (isTemp(note.id) || busyNote[item.id]) return;
 const live = findItem(item.id) ?? item;
 const before = live.notes ?? [];
 live.notes = before.filter((n) => n.id !== note.id);
 error = '';
 try {
 const data = await api.del(`/api/lists/notes/${note.id}`);
 if (data && data.id != null) applyItem(data);
 } catch (err) {
 live.notes = before;
 error = err.message;
 }
 }

 // --- edición rápida de un elemento ---
 function autofocus(node) {
 node.focus();
 if (node.select) node.select();
 }

 function startItemEdit(item) {
 if (isTemp(item.id) || editing) return;
 editingItemId = item.id;
 editingItemText = item.text;
 }

 function cancelItemEdit() {
 editingItemId = null;
 editingItemText = '';
 }

 async function saveItemText(item) {
 if (editingItemId !== item.id) return;
 const next = editingItemText.trim();
 editingItemId = null;
 editingItemText = '';
 if (!next || next === item.text) return;
 const before = item.text;
 item.text = next;
 error = '';
 try {
 await api.patch(`/api/lists/items/${item.id}`, { text: next });
 } catch (err) {
 item.text = before;
 error = err.message;
 }
 }

 // --- arrastrar y soltar en el tablero ---
 let dragRaf = 0;

 function startDrag(e, item) {
 if (e.pointerType === 'mouse' && e.button !== 0) return;
 if (isTemp(item.id)) return;
 e.preventDefault();
 try {
 e.currentTarget.setPointerCapture(e.pointerId);
 } catch { /* el puntero ya se soltó */ }
 drag = {
 item,
 startX: e.clientX,
 startY: e.clientY,
 x: e.clientX,
 y: e.clientY,
 active: false,
 };
 dragOver = null;
 }

 function onCardPointerDown(e, item) {
 // Con el ratón se arrastra la tarjeta entera; en táctil, el asa
 if (e.pointerType !== 'mouse' || e.target.closest('button')) return;
 startDrag(e, item);
 }

 function onGripPointerDown(e, item) {
 e.stopPropagation();
 startDrag(e, item);
 }

 function dropTargetAt(x, y) {
 const cols = [...document.querySelectorAll('.kanban [data-status]')];
 for (const col of cols) {
 const r = col.getBoundingClientRect();
 if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) {
 return col.getAttribute('data-status');
 }
 }
 // Entre columnas o justo debajo: la más cercana en horizontal
 const board = document.querySelector('.kanban');
 if (!board) return null;
 const b = board.getBoundingClientRect();
 if (x < b.left || x > b.right || y < b.top - 24 || y > b.bottom + 24) return null;
 let best = null;
 let bestDist = Infinity;
 for (const col of cols) {
 const r = col.getBoundingClientRect();
 const d = Math.abs(x - (r.left + r.right) / 2);
 if (d < bestDist) {
 bestDist = d;
 best = col.getAttribute('data-status');
 }
 }
 return best;
 }

 // Desplaza el tablero mientras el dedo está cerca del borde (móvil)
 function autoScroll() {
 if (!drag || !drag.active) {
 dragRaf = 0;
 return;
 }
 const board = document.querySelector('.kanban');
 if (board) {
 const r = board.getBoundingClientRect();
 if (drag.x > r.right - 48 && board.scrollLeft < board.scrollWidth - board.clientWidth - 1) {
 board.scrollLeft += 12;
 } else if (drag.x < r.left + 48 && board.scrollLeft > 0) {
 board.scrollLeft -= 12;
 }
 }
 dragRaf = requestAnimationFrame(autoScroll);
 }

 function onPointerMove(e) {
 if (!drag) return;
 drag.x = e.clientX;
 drag.y = e.clientY;
 if (!drag.active) {
 if (Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) < 6) return;
 drag.active = true;
 if (!dragRaf) dragRaf = requestAnimationFrame(autoScroll);
 }
 dragOver = dropTargetAt(e.clientX, e.clientY);
 }

 function endDrag() {
 if (!drag) return;
 if (dragRaf) {
 cancelAnimationFrame(dragRaf);
 dragRaf = 0;
 }
 const { item, active } = drag;
 const status = dragOver || dropTargetAt(drag.x, drag.y);
 drag = null;
 dragOver = null;
 if (active && status && status !== statusOf(item)) setStatus(item, status);
 }

 function pickTab(k) {
 tab = k;
 activeListId = null;
 showArchive = false;
 archived = [];
 cancelEdit();
 }

 function openList(id) {
 activeListId = id;
 showArchive = false;
 archived = [];
 cancelEdit();
 }

 function startNewList() {
 newListKindChoice = tab ?? kinds[0]?.kind ?? 'shopping';
 newListPrivate = false;
 newListPoints = newListKindChoice === 'todo';
 creating = true;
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
 const priv = !!newListPrivate;
 const pts = !!newListPoints;
 const tmp = {
 id: tempId('list'), name, kind: cat, rotates: false, private: priv,
 points_enabled: pts,
 created_by: session.member?.id ?? null, position: nextPos, items: [],
 };
 lists.push(tmp);
 newListName = '';
 newListKindCustom = '';
 newListPrivate = false;
 newListPoints = false;
 creating = false;
 tab = cat;
 activeListId = tmp.id;
 showToast(
 priv
 ? `Lista privada "${name}" creada (solo tú la ves)`
 : `Lista "${name}" creada en la categoría ${KIND_LABELS[cat] ?? cat}`,
 );

 try {
 const data = await api.post('/api/lists', { name, kind: cat, rotates: false, private: priv, points_enabled: pts });
 reconcile(lists, tmp.id, data);
 if (activeListId === tmp.id) activeListId = data.id;
 } catch (err) {
 error = err.message;
 takeById(lists, tmp.id);
 newListName = name;
 newListPrivate = priv;
 newListPoints = pts;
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
 showArchive = false;
 archived = [];
 const gone = takeById(lists, lst.id);
 if (activeListId === lst.id) activeListId = null;
 cancelEdit();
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
 const points = activeList.points_enabled
 ? Math.max(0, Math.min(500, Number(newPoints) || 0))
 : 0;
 newText = '';
 // Optimista: la fila aparece con un id temporal
 const tmp = {
 id: tempId('item'),
 list_id: activeList.id,
 text,
 done: false,
 member_id: null,
 member_color: null,
 points,
 awarded_points: 0,
 due_date: null,
 };
 activeList.items.push(tmp);
 try {
 const data = await api.post(`/api/lists/${activeList.id}/items`, { text, points });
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
 const tmp = { ...moved, id: tempId('item'), done: false, awarded_points: 0 };
 target.items.push(tmp);
 showToast(`"${item.text}" ahora es una tarea`);

 try {
 const created = await api.post(`/api/lists/${target.id}/items`, {
 text: moved.text,
 member_id: moved.member_id ?? null,
 due_date: moved.due_date ?? null,
 });
 reconcile(target.items, tmp.id, created);
 await api.del(`/api/lists/items/${moved.id}`);
 } catch (err) {
 error = err.message;
 takeById(target.items, tmp.id);
 from.items.splice(at, 0, moved);
 }
 }

 async function toggle(item) {
 const before = item.done;
 const beforeStatus = item.status;
 const beforeAwarded = item.awarded_points ?? 0;
 const beforeDoneBy = item.done_by ?? null;
 item.done = !before; // optimista
 item.status = item.done ? 'done' : 'todo';
 if (item.done) {
 const reward = rewardFor(item, 'done');
 item.done_by = session.member?.id ?? null;
 item.awarded_points = reward;
 pointsToast(reward, item);
 } else {
 item.done_by = null;
 item.awarded_points = 0;
 }
 try {
 await api.patch(`/api/lists/items/${item.id}`, { done: item.done });
 } catch (err) {
 item.done = before;
 item.status = beforeStatus;
 item.awarded_points = beforeAwarded;
 item.done_by = beforeDoneBy;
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

 async function setDueDate(item, value) {
 if (isTemp(item.id)) return;
 const before = item.due_date ?? null;
 const next = value || null;
 item.due_date = next;
 error = '';
 try {
 await api.patch(`/api/lists/items/${item.id}`, { due_date: next });
 } catch (err) {
 item.due_date = before;
 error = err.message;
 }
 }

 function dueInfo(iso) {
 if (!iso) return null;
 const today = new Date();
 today.setHours(0, 0, 0, 0);
 const target = new Date(`${iso.slice(0, 10)}T00:00:00`);
 if (Number.isNaN(target.getTime())) return null;
 const days = Math.round((target.getTime() - today.getTime()) / 86400000);
 if (days < 0) return { text: `Vencida hace ${Math.abs(days)} d`, cls: 'overdue' };
 if (days === 0) return { text: 'Vence hoy', cls: 'soon' };
 if (days <= 7) return { text: `Vence en ${days} d`, cls: 'soon' };
 return { text: fmtDay(iso), cls: '' };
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

 async function archiveDone() {
 if (!activeList || !doneItems.length) return;
 error = '';
 const list = activeList;
 const done = list.items.filter((i) => i.done);
 list.items = list.items.filter((i) => !i.done);
 showToast(
 `${done.length} ${done.length === 1 ? 'elemento archivado' : 'elementos archivados'}`,
 );
 try {
 await api.post(`/api/lists/${list.id}/archive-done`, {});
 } catch (err) {
 error = err.message;
 list.items = [...list.items, ...done];
 }
 }

 async function loadArchive(listId) {
 if (!listId || isTemp(listId)) return;
 archiveLoading = true;
 archiveError = '';
 try {
 archived = await api.get(`/api/lists/archive?list_id=${listId}`);
 } catch (err) {
 archiveError = err.message;
 } finally {
 archiveLoading = false;
 }
 }

 function toggleArchive() {
 if (!activeList) return;
 showArchive = !showArchive;
 archived = [];
 archiveError = '';
 if (showArchive) {
 cancelEdit();
 loadArchive(activeList.id);
 }
 }

 async function restoreArchived(item) {
 error = '';
 const before = archived;
 archived = archived.filter((x) => x.id !== item.id);
 try {
 const restored = await api.post(`/api/lists/items/${item.id}/restore`);
 const list = lists.find((l) => l.id === restored.list_id);
 if (list) {
 if (!list.items) list.items = [];
 if (!list.items.some((x) => x.id === restored.id)) list.items.push(restored);
 }
 showToast(`"${item.text}" restaurado a la lista`);
 } catch (err) {
 archived = before;
 error = err.message;
 }
 }

 async function purgeArchived(item) {
 error = '';
 const before = archived;
 archived = archived.filter((x) => x.id !== item.id);
 try {
 await api.del(`/api/lists/items/${item.id}`);
 showToast(`"${item.text}" eliminado definitivamente`);
 } catch (err) {
 archived = before;
 error = err.message;
 }
 }

 $effect(() => {
 if (!showArchive || !activeList || isTemp(activeList.id)) return;
 const listId = activeList.id;
 const off = on('*', (m) => {
 if (!m.type || (!m.type.startsWith('item.') && !m.type.startsWith('list.'))) return;
 loadArchive(listId);
 });
 return off;
 });

 const pending = $derived(
 activeList ? (activeList.items ?? []).filter((i) => !i.done): []
);
 const doneItems = $derived(
 activeList ? (activeList.items ?? []).filter((i) => i.done): []
);
</script>

<svelte:window onpointermove={onPointerMove} onpointerup={endDrag} onpointercancel={endDrag} />

{#snippet who(item)}
 {#if item.created_by_name}
 <span class="creator" title={`Añadido por ${item.created_by_name}`}>
 {#if item.created_by_avatar}
 <img class="creator-pic" src={item.created_by_avatar} alt={`Añadido por ${item.created_by_name}`} loading="lazy" />
 {:else}
 <span class="creator-name">{item.created_by_name}</span>
 {/if}
 </span>
 {/if}
{/snippet}

{#snippet followups(item)}
 {#if openNotes[item.id]}
 <div class="thread" role="group" aria-label="Seguimientos" onpointerdown={(e) => e.stopPropagation()}>
 {#each item.notes ?? [] as note (note.id)}
 <div class="note">
 <span
 class="note-pic"
 style={note.member_avatar ? '' : `background:${note.member_color || 'var(--surface-2)'}`}
 >
 {#if note.member_avatar}
 <img src={note.member_avatar} alt="" loading="lazy" />
 {:else}
 {(note.member_name || '?').trim().charAt(0).toUpperCase()}
 {/if}
 </span>
 <div class="note-main">
 <div class="note-head">
 <strong>{note.member_name || 'Alguien'}</strong>
 <time datetime={note.created_at ?? ''}>{fmtWhen(note.created_at)}</time>
 <span class="spacer"></span>
 {#if canDeleteNote(note) && !isTemp(note.id)}
 <button
 class="ghost note-del"
 onclick={() => removeNote(item, note)}
 title="Borrar seguimiento"
 aria-label={`Borrar el seguimiento de ${note.member_name || 'este elemento'}`}
 ><Trash2 size={13} strokeWidth={1.5} /></button>
 {/if}
 </div>
 <p class="note-text">{note.text}</p>
 </div>
 </div>
 {:else}
 <p class="empty small">Sin seguimientos todavía. Escribe el primero.</p>
 {/each}
 <form class="note-form" onsubmit={(e) => { e.preventDefault(); addNote(item); }}>
 <input
 type="text"
 placeholder="Añadir seguimiento…"
 aria-label={`Añadir seguimiento a ${item.text}`}
 maxlength="500"
 bind:value={noteDraft[item.id]}
 />
 <button
 class="primary"
 type="submit"
 disabled={busyNote[item.id] || !(noteDraft[item.id] ?? '').trim()}
 title="Enviar seguimiento"
 aria-label="Enviar seguimiento"
 ><Send size={15} strokeWidth={1.5} /></button>
 </form>
 </div>
 {/if}
{/snippet}

<div class="lists">
 <div class="tabs">
 {#each kinds as k (k.kind)}
 <button class:active={tab === k.kind} onclick={() => pickTab(k.kind)}>{k.label}</button>
 {/each}
 <span class="spacer"></span>
 <div class="view-switch" role="group" aria-label="Vista de las listas">
 <button class:active={view === 'lists'} onclick={() => (view = 'lists')} title="Vista de listas" aria-label="Vista de listas">
 <ListChecks size={15} strokeWidth={1.5} /> Listas
 </button>
 <button class:active={view === 'board'} onclick={() => (view = 'board')} title="Tablero por estado" aria-label="Tablero por estado">
 <SquareKanban size={15} strokeWidth={1.5} /> Tablero
 </button>
 </div>
 {#if goto}
 <button class="ghost points-link" onclick={() => goto('points')} title="Ver puntos y cupones" aria-label="Ver puntos y cupones">
 <Award size={15} strokeWidth={1.5} /> Puntos
 </button>
 {/if}
 <button class="primary" onclick={startNewList}>+ Lista</button>
 </div>

 {#if creating}
 <div class="new-list">
 <input aria-label="Añadir elemento"
 type="text"
 placeholder="Nombre de la lista (Ej. Supermercado)"
 bind:value={newListName}
 onkeydown={(e) => e.key === 'Enter' && createList()}
 />
 <select
 bind:value={newListKindChoice}
 onchange={(e) => (newListPoints = e.currentTarget.value === 'todo')}
 title="Categoría de la lista"
 >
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
 <PrivacyToggle
 value={newListPrivate}
 onchange={(v) => (newListPrivate = v)}
 ariaLabel="Privacidad de la nueva lista"
 />
 <label class="pts-toggle" title="Los elementos completados de esta lista dan puntos">
 <input type="checkbox" bind:checked={newListPoints} /> Da puntos
 </label>
 <button class="primary" onclick={createList}>Crear</button>
 <button class="ghost" onclick={() => { newListPrivate = false; newListPoints = false; creating = false; }} aria-label="Cerrar nueva lista"><X size={15} strokeWidth={1.5} /></button>
 </div>
 <p class="privacy-hint">
 {newListPrivate
 ? 'Privada: solo tú verás esta lista y sus elementos.'
 : 'Compartida: toda la familia puede ver y editar esta lista.'}
 </p>
 {/if}

 <div class="search-row">
 <input type="search" placeholder="Buscar lista…" aria-label="Buscar lista" bind:value={search} />
 </div>

 {#if error}<p class="error">{error}</p>{/if}

 {#if view === 'board'}
 <div class="kanban" aria-label="Tablero por estado">
 {#each STATUSES as col, ci (col.key)}
 <section class="kcol" data-status={col.key} class:drop-target={drag?.active && dragOver === col.key}>
 <header class="kcol-head">
 <h4>{col.label}</h4>
 <span class="kcount">{columns[col.key].length}</span>
 </header>
 {#each columns[col.key] as card (card.item.id)}
 <article
 class="kcard"
 class:done={col.key === 'done'}
 class:dragging={drag?.active && drag.item.id === card.item.id}
 onpointerdown={(e) => onCardPointerDown(e, card.item)}
 >
 <div class="kwho">{@render who(card.item)}</div>
 <p class="ktext">{card.item.text}</p>
 {#if card.item.due_date}
 {@const due = dueInfo(card.item.due_date)}
 <span class="due-tag" class:overdue={due?.cls === 'overdue'} class:soon={due?.cls === 'soon'} title={`Fecha límite: ${card.item.due_date}`}>
 {due?.text}
 </span>
 {/if}
 <div class="kmeta">
 <button
 class="ghost kgrip"
 onpointerdown={(e) => onGripPointerDown(e, card.item)}
 title="Arrastra para cambiar de estado"
 aria-label={`Arrastrar ${card.item.text}`}
 ><GripVertical size={15} strokeWidth={1.5} /></button>
 <span class="klist">{card.list.name}</span>
 {#if card.list.points_enabled && (card.item.points ?? 0) > 0}
 <span class="pts-badge" class:awarded={(card.item.awarded_points ?? 0) > 0} title="Puntos de la tarea">
 {(card.item.awarded_points ?? 0) > 0 ? `+${card.item.awarded_points} pts` : `${card.item.points} pts`}
 </span>
 {/if}
 {#if card.item.member_color}
 <span class="dot" style={`background:${card.item.member_color}`}></span>
 {/if}
 <span class="spacer"></span>
 <button
 class="ghost kmove"
 class:active={openNotes[card.item.id]}
 onclick={() => toggleNotes(card.item)}
 title="Seguimientos"
 aria-label={`Seguimientos de ${card.item.text}`}
 >
 <MessageSquare size={15} strokeWidth={1.5} />
 {#if (card.item.notes ?? []).length}
 <span class="ncount">{(card.item.notes ?? []).length}</span>
 {/if}
 </button>
 {#if ci > 0}
 <button
 class="ghost kmove"
 onclick={() => moveCard(card.item, -1)}
 title={`Mover a ${STATUS_LABEL[STATUSES[ci - 1].key]}`}
 aria-label={`Mover ${card.item.text} a ${STATUS_LABEL[STATUSES[ci - 1].key]}`}
 ><ChevronLeft size={15} strokeWidth={1.5} /></button>
 {/if}
 {#if ci < STATUSES.length - 1}
 <button
 class="ghost kmove"
 onclick={() => moveCard(card.item, 1)}
 title={`Mover a ${STATUS_LABEL[STATUSES[ci + 1].key]}`}
 aria-label={`Mover ${card.item.text} a ${STATUS_LABEL[STATUSES[ci + 1].key]}`}
 ><ChevronRight size={15} strokeWidth={1.5} /></button>
 {/if}
 </div>
 {@render followups(card.item)}
 </article>
 {:else}
 <p class="empty">Sin elementos</p>
 {/each}
 </section>
 {/each}
 </div>
 {:else}
 <div class="board">
 <nav class="sidebar" bind:this={sideEl}>
 {#each visibleLists as lst (lst.id)}
 <button
 class="list-btn"
 class:active={activeList && activeList.id === lst.id}
 onclick={() => openList(lst.id)}
 >
 {#if lst.private}<span class="lock" title="Lista privada"><Lock size={13} strokeWidth={1.5} /></span>{/if}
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
 {#if editing}
 <input
 class="edit-name"
 type="text"
 aria-label="Nombre de la lista"
 placeholder="Nombre de la lista"
 bind:value={editName}
 />
 {:else}
 <h3 class="list-title">
 {#if activeList.private}<span class="lock" title="Lista privada"><Lock size={14} strokeWidth={1.5} /></span>{/if}
 {activeList.name}
 {#if activeList.private}<span class="private-badge">Privada</span>{/if}
 </h3>
 {/if}
 <div class="head-actions">
 {#if editing}
 <button class="ghost" onclick={cancelEdit} title="Cancelar la edición" aria-label="Cancelar la edición">
 <X size={16} strokeWidth={1.5} />
 </button>
 {:else}
 {#if activeList.rotates}
 <button onclick={() => rotate(activeList)} title="Asignar pendientes al siguiente miembro">
 Rotar turno
 </button>
 {/if}
 <button
 class="ghost"
 class:active={showArchive}
 onclick={toggleArchive}
 title="Ver archivo de la lista"
 aria-label={`Ver archivo de ${activeList.name}`}
 ><Archive size={16} strokeWidth={1.5} /></button>
 <button
 class="ghost"
 onclick={startEdit}
 title="Editar el nombre y los elementos"
 aria-label={`Editar la lista ${activeList.name}`}
 ><Pencil size={16} strokeWidth={1.5} /></button>
 <button class="ghost" onclick={() => moveList(-1)} disabled={!canMove(-1)} title="Mover antes" aria-label="Mover la lista antes">
 <ChevronLeft size={16} strokeWidth={1.5} />
 </button>
 <button class="ghost" onclick={() => moveList(1)} disabled={!canMove(1)} title="Mover después" aria-label="Mover la lista después">
 <ChevronRight size={16} strokeWidth={1.5} />
 </button>
 <button class="ghost danger" onclick={() => deleteList(activeList)} title="Eliminar la lista" aria-label={`Eliminar la lista ${activeList.name}`}>
 <Trash2 size={16} strokeWidth={1.5} />
 </button>
 {/if}
 </div>
 </header>

 {#if showArchive}
 <section class="archive-panel">
 <div class="archive-head">
 <h4><Archive size={15} strokeWidth={1.5} /> Archivo</h4>
 <span class="muted small">
 Lo hecho o eliminado pasa aquí tras {archiveDays} {archiveDays === 1 ? 'día' : 'días'}. También con «Archivar».
 </span>
 </div>
 {#if archiveError}<p class="error">{archiveError}</p>{/if}
 {#if archiveLoading}
 <p class="empty">Cargando archivo…</p>
 {:else if archived.length}
 {#each archived as item (item.id)}
 <div class="archive-item">
 <span class="archive-tag" class:deleted={item.deleted}>{item.deleted ? 'Eliminado' : 'Hecho'}</span>
 <span class="text">{item.text}</span>
 <span class="muted small">{item.archived_at ? `Archivado ${fmtWhen(item.archived_at)}` : ''}</span>
 <span class="spacer"></span>
 <button class="ghost" onclick={() => restoreArchived(item)} title="Restaurar a la lista" aria-label={`Restaurar ${item.text}`}>
 <RotateCcw size={15} strokeWidth={1.5} />
 </button>
 <button class="ghost danger" onclick={() => purgeArchived(item)} title="Eliminar definitivamente" aria-label={`Eliminar definitivamente ${item.text}`}>
 <Trash2 size={15} strokeWidth={1.5} />
 </button>
 </div>
 {/each}
 {:else}
 <p class="empty">El archivo está vacío.</p>
 {/if}
 </section>
 {:else}
 {#if editing}
 <div class="edit-privacy">
 <span>Privacidad</span>
 <PrivacyToggle
 value={editPrivate}
 onchange={(v) => (editPrivate = v)}
 disabled={!canChangePrivacy}
 ariaLabel="Privacidad de la lista"
 />
 {#if !canChangePrivacy}<small class="muted">Solo quien creó la lista puede cambiarla</small>{/if}
 </div>
 <label class="pts-toggle edit-pts">
 <input type="checkbox" bind:checked={editPoints} />
 Da puntos a las tareas completadas
 </label>
 <div class="edit-actions">
 <button class="primary" onclick={saveEdit}>
 <Save size={15} strokeWidth={1.5} /> Guardar cambios
 </button>
 <button onclick={cancelEdit}>Cancelar</button>
 </div>
 {/if}

 {#if editing}
 {#each activeList.items ?? [] as item (item.id)}
 <div class="item" class:done={item.done}>
 <input type="checkbox" checked={item.done} onchange={() => toggle(item)} disabled={isTemp(item.id)} />
 {#if isTemp(item.id)}
 <span class="text">{item.text}</span>
 {:else}
 <input
 class="edit-text"
 type="text"
 aria-label={`Texto de ${item.text}`}
 value={editTexts[item.id] ?? item.text}
 oninput={(e) => (editTexts[item.id] = e.currentTarget.value)}
 />
 {/if}
 {#if editPoints && !isTemp(item.id)}
 <label class="edit-item-points" title="Puntos al completar la tarea">
 <input
 type="number"
 min="0"
 max="500"
 aria-label={`Puntos de ${item.text}`}
 value={editPointsMap[item.id] ?? item.points ?? 0}
 oninput={(e) => (editPointsMap[item.id] = e.currentTarget.value)}
 />
 <span>pts</span>
 </label>
 {/if}
 <button class="ghost" onclick={() => removeItem(item)} title="Quitar elemento" aria-label={`Quitar ${item.text}`}>
 <Trash2 size={15} strokeWidth={1.5} />
 </button>
 </div>
 {:else}
 <p class="empty">La lista está vacía</p>
 {/each}
 {:else}
 <form class="add-item" onsubmit={(e) => { e.preventDefault(); addItem(); }}>
 <input type="text" placeholder="Añadir elemento…" aria-label="Añadir elemento…" bind:value={newText} />
 <button class="primary" type="submit">+</button>
 </form>
 {#if activeList.points_enabled}
 <div class="points-pick" role="group" aria-label="Puntos de la nueva tarea">
 <span class="pts-label">Puntos</span>
 {#each [1, 3, 5, 10, 20] as p (p)}
 <button
 type="button"
 class="pts-chip"
 class:active={Number(newPoints) === p}
 onclick={() => (newPoints = p)}
 title={`${p} puntos al completarla`}
 >{p}</button>
 {/each}
 <label class="pts-custom">
 <span>Otro</span>
 <input
 type="number"
 min="0"
 max="500"
 aria-label="Puntos personalizados de la nueva tarea"
 bind:value={newPoints}
 />
 </label>
 </div>
 {/if}

 {#each pending as item (item.id)}
 <div class="item">
 <input type="checkbox" checked={item.done} onchange={() => toggle(item)} />
 {@render who(item)}
 {#if editingItemId === item.id}
 <input
 class="inline-edit"
 type="text"
 aria-label={`Editar ${item.text}`}
 bind:value={editingItemText}
 use:autofocus
 onkeydown={(e) => {
 if (e.key === 'Enter') {
 e.preventDefault();
 saveItemText(item);
 } else if (e.key === 'Escape') {
 cancelItemEdit();
 }
 }}
 onblur={() => saveItemText(item)}
 />
 {:else}
 <button
 class="text text-btn"
 onclick={() => startItemEdit(item)}
 title="Toca para editar el texto"
 >{item.text}</button>
 {/if}
 {#if statusOf(item) === 'doing'}
 <span class="status-tag">Haciendo</span>
 {/if}
 <input
 class="due-input"
 type="date"
 value={item.due_date ?? ''}
 onchange={(e) => setDueDate(item, e.currentTarget.value)}
 title="Fecha límite"
 aria-label={`Fecha límite de ${item.text}`}
 />
 {#if activeList.points_enabled && (item.points ?? 0) > 0}
 <span class="pts-badge" title="Puntos al completarla">{item.points} pts</span>
 {/if}
 <button
 class="ghost"
 class:active={openNotes[item.id]}
 onclick={() => toggleNotes(item)}
 title="Seguimientos"
 aria-label={`Seguimientos de ${item.text}`}
 >
 <MessageSquare size={15} strokeWidth={1.5} />
 {#if (item.notes ?? []).length}
 <span class="ncount">{(item.notes ?? []).length}</span>
 {/if}
 </button>
 <button
 class="ghost"
 class:active={statusOf(item) === 'doing'}
 onclick={() => toggleDoing(item)}
 title={statusOf(item) === 'doing' ? 'Volver a pendiente' : 'Marcar como en curso'}
 aria-label={statusOf(item) === 'doing' ? `Volver a pendiente ${item.text}` : `Marcar como en curso ${item.text}`}
 ><CirclePlay size={15} strokeWidth={1.5} /></button>
 <button
 class="ghost"
 onclick={() => askReminder(item)}
 title="Crear recordatorio en el calendario"
 aria-label={`Crear recordatorio de ${item.text} en el calendario`}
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
 {@render followups(item)}
 {:else}
 <p class="empty">Nada pendiente</p>
 {/each}

 {#if doneItems.length}
 <div class="done-head">
 <h4>Comprado / hecho</h4>
 <button class="ghost" onclick={archiveDone} title="Mandarlos al archivo ahora">Archivar</button>
 </div>
 {#each doneItems as item (item.id)}
 <div class="item done">
 <input type="checkbox" checked onchange={() => toggle(item)} />
 {@render who(item)}
 {#if editingItemId === item.id}
 <input
 class="inline-edit"
 type="text"
 aria-label={`Editar ${item.text}`}
 bind:value={editingItemText}
 use:autofocus
 onkeydown={(e) => {
 if (e.key === 'Enter') {
 e.preventDefault();
 saveItemText(item);
 } else if (e.key === 'Escape') {
 cancelItemEdit();
 }
 }}
 onblur={() => saveItemText(item)}
 />
 {:else}
 <button
 class="text text-btn"
 onclick={() => startItemEdit(item)}
 title="Toca para editar el texto"
 >{item.text}</button>
 {/if}
 {#if (item.awarded_points ?? 0) > 0}
 <span class="pts-badge awarded" title="Puntos abonados">+{item.awarded_points} pts</span>
 {:else if activeList.points_enabled && (item.points ?? 0) > 0}
 <span class="pts-badge" title="Puntos de la tarea">{item.points} pts</span>
 {/if}
 {#if item.due_date}
 {@const due = dueInfo(item.due_date)}
 <span class="due-tag" class:overdue={due?.cls === 'overdue'} class:soon={due?.cls === 'soon'}>{due?.text}</span>
 {/if}
 <button
 class="ghost"
 class:active={openNotes[item.id]}
 onclick={() => toggleNotes(item)}
 title="Seguimientos"
 aria-label={`Seguimientos de ${item.text}`}
 >
 <MessageSquare size={15} strokeWidth={1.5} />
 {#if (item.notes ?? []).length}
 <span class="ncount">{(item.notes ?? []).length}</span>
 {/if}
 </button>
 <button class="ghost" onclick={() => removeItem(item)} title="Quitar elemento" aria-label={`Quitar ${item.text}`}>
 <Trash2 size={15} strokeWidth={1.5} />
 </button>
 </div>
 {@render followups(item)}
 {/each}
 {/if}
 {/if}
 {/if}
 </section>
 {:else}
 <section class="panel">
 <p class="empty">Crea o elige una lista para ver sus elementos.</p>
 </section>
 {/if}
 </div>
 {/if}

 {#if drag?.active}
 <div class="drag-ghost" style={`left:${drag.x}px; top:${drag.y}px`}>{drag.item.text}</div>
 {/if}

 {#if reminderFor}
 <EventModal
 date={todayIso()}
 presetDate={todayIso()}
 presetTitle={reminderFor.text}
 presetMemberId={reminderFor.member_id ?? null}
 {members}
 onclose={() => (reminderFor = null)}
 onsaved={(entry) => {
 const day = entry?.start?.slice(0, 10) ?? todayIso();
 reminderFor = null;
 showToast(`Recordatorio para el ${fmtDay(day)} en el calendario`);
 }}
 />
 {/if}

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
 color: var(--on-primary);
 }

.spacer {
 flex: 1;
 }

.view-switch {
 display: inline-flex;
 gap: 0.15rem;
 padding: 0.15rem;
 border: 1px solid var(--border);
 border-radius: var(--radius);
 background: var(--surface);
 }

.view-switch button {
 display: inline-flex;
 align-items: center;
 gap: 0.3rem;
 border: none;
 background: transparent;
 padding: 0.35rem 0.6rem;
 font-size: 0.82rem;
 border-radius: 7px;
 color: var(--muted);
 }

.view-switch button:hover {
 background: var(--surface-2);
 }

.view-switch button.active {
 background: var(--primary-soft);
 color: var(--primary);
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

.board > * {
 min-width: 0;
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
 border-radius: var(--radius);
 padding: 0.5rem 0.7rem;
 text-align: left;
 cursor: pointer;
 }

.list-btn.active {
 border-color: var(--primary);
 background: var(--primary-soft);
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
 border-radius: var(--radius);
 padding: 0.8rem 0.9rem;
 display: flex;
 flex-direction: column;
 gap: 0.4rem;
 }

.panel header {
 display: flex;
 align-items: center;
 justify-content: space-between;
 flex-wrap: wrap;
 gap: 0.5rem;
 }

.panel h3 {
 margin: 0;
 font-size: 1.05rem;
 min-width: 0;
 overflow-wrap: anywhere;
 }

.head-actions {
 display: flex;
 gap: 0.35rem;
 margin-left: auto;
 }

.add-item {
 display: flex;
 gap: 0.4rem;
 margin: 0.2rem 0 0.5rem;
 }

.add-item input {
 min-width: 0;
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
 overflow-wrap: anywhere;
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

.item button.ghost.active {
 color: var(--primary);
 background: var(--primary-soft);
 }

.item button.text-btn {
 border: none;
 background: transparent;
 padding: 0.1rem 0.15rem;
 text-align: left;
 font: inherit;
 color: inherit;
 border-radius: 4px;
 cursor: text;
 }

.item button.text-btn:hover {
 background: var(--surface-2);
 }

.inline-edit {
 flex: 1 1 7rem;
 min-width: 0;
 }

.status-tag {
 font-size: 0.7rem;
 color: var(--primary);
 background: var(--primary-soft);
 border-radius: 999px;
 padding: 0.05rem 0.45rem;
 white-space: nowrap;
 }

.due-input {
 width: auto;
 max-width: 8.5rem;
 padding: 0.22rem 0.35rem;
 font-size: 0.72rem;
 border-radius: var(--radius-sm);
 background: var(--surface-2);
 color: var(--muted);
}

.due-tag {
 font-size: 0.7rem;
 border-radius: 999px;
 padding: 0.05rem 0.45rem;
 border: 1px solid var(--border);
 color: var(--muted);
 white-space: nowrap;
}

.due-tag.soon {
 color: var(--warn);
 border-color: rgb(232 163 61 / 0.4);
}

.due-tag.overdue {
 color: var(--danger);
 border-color: rgb(229 83 75 / 0.4);
}

/* Quién añadió el elemento */
.creator {
 display: inline-flex;
 align-items: center;
 gap: 0.28rem;
 min-width: 0;
 flex: 0 1 auto;
 }

.creator-pic {
 width: 1.25rem;
 height: 1.25rem;
 border-radius: 50%;
 object-fit: cover;
 flex-shrink: 0;
 }

.creator-name {
 font-size: 0.72rem;
 color: var(--muted);
 max-width: 5.5rem;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.creator-name::after {
 content: '·';
 margin-left: 0.3rem;
 color: var(--border);
 }

.kwho {
 display: flex;
 align-items: center;
 min-height: 1.25rem;
 }

/* Seguimientos */
.thread {
 margin: 0.1rem 0 0.8rem 1.9rem;
 padding-left: 0.6rem;
 border-left: 2px solid var(--border);
 display: flex;
 flex-direction: column;
 gap: 0.5rem;
 }

.kcard .thread {
 margin-left: 0;
 margin-bottom: 0.1rem;
 }

.note {
 display: flex;
 gap: 0.4rem;
 }

.note-pic {
 width: 1.4rem;
 height: 1.4rem;
 border-radius: 50%;
 flex-shrink: 0;
 display: inline-flex;
 align-items: center;
 justify-content: center;
 font-size: 0.62rem;
 font-weight: 600;
 color: #fff;
 overflow: hidden;
 }

.note-pic img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 }

.note-main {
 flex: 1;
 min-width: 0;
 }

.note-head {
 display: flex;
 align-items: center;
 gap: 0.4rem;
 font-size: 0.72rem;
 color: var(--muted);
 min-width: 0;
 }

.note-head strong {
 font-size: 0.76rem;
 font-weight: 500;
 color: var(--text);
 white-space: nowrap;
 overflow: hidden;
 text-overflow: ellipsis;
 }

.note-text {
 margin: 0.1rem 0 0;
 font-size: 0.85rem;
 overflow-wrap: anywhere;
 }

.note-del {
 padding: 0.1rem;
 min-width: 1.5rem;
 min-height: 1.5rem;
 display: inline-flex;
 align-items: center;
 justify-content: center;
 }

.note-form {
 display: flex;
 gap: 0.35rem;
 }

.note-form input {
 min-width: 0;
 }

.note-form .primary {
 display: inline-flex;
 align-items: center;
 justify-content: center;
 padding: 0.4rem 0.55rem;
 }

.ncount {
 font-size: 0.66rem;
 line-height: 1;
 background: var(--primary-soft);
 color: var(--primary);
 border-radius: 999px;
 padding: 0.12rem 0.28rem;
 font-variant-numeric: tabular-nums;
 }

.note-head .spacer {
 flex: 1;
 }

.empty.small {
 font-size: 0.8rem;
 margin: 0;
 }

.edit-name {
 flex: 1;
 min-width: 0;
 font-weight: 500;
 }

.item .edit-text {
 flex: 1 1 8rem;
 min-width: 0;
 }

.edit-actions {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 margin: 0.2rem 0 0.4rem;
 }

.edit-actions .primary {
 display: inline-flex;
 align-items: center;
 gap: 0.35rem;
 }

/* Tablero kanban */
.kanban {
 display: grid;
 grid-template-columns: repeat(3, minmax(0, 1fr));
 gap: 0.6rem;
 align-items: start;
 }

.kcol {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 padding: 0.6rem;
 display: flex;
 flex-direction: column;
 gap: 0.45rem;
 min-width: 0;
 }

.kcol-head {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.4rem;
 }

.kcol-head h4 {
 margin: 0;
 font-size: 0.82rem;
 color: var(--muted);
 }

.kcount {
 background: var(--surface-2);
 border-radius: 999px;
 font-size: 0.72rem;
 padding: 0.05rem 0.45rem;
 font-variant-numeric: tabular-nums;
 }

.kcard {
 background: var(--bg);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 padding: 0.5rem 0.55rem;
 display: flex;
 flex-direction: column;
 gap: 0.35rem;
 cursor: grab;
 }

.kcard.dragging {
 opacity: 0.45;
 }

.kcol.drop-target {
 border-color: var(--primary);
 background: var(--primary-soft);
 }

.kgrip {
 touch-action: none;
 cursor: grab;
 padding: 0.2rem;
 min-width: 1.7rem;
 min-height: 1.7rem;
 display: inline-flex;
 align-items: center;
 justify-content: center;
 color: var(--muted);
 }

.drag-ghost {
 position: fixed;
 z-index: 90;
 pointer-events: none;
 background: var(--surface);
 border: 1px solid var(--primary);
 border-radius: var(--radius);
 padding: 0.45rem 0.6rem;
 box-shadow: 0 10px 30px rgb(0 0 0 / 0.35);
 transform: translate(-50%, -120%);
 max-width: 70vw;
 font-size: 0.85rem;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.kcard.done .ktext {
 text-decoration: line-through;
 color: var(--muted);
 }

.ktext {
 margin: 0;
 font-size: 0.9rem;
 overflow-wrap: anywhere;
 }

.kmeta {
 display: flex;
 align-items: center;
 gap: 0.35rem;
 min-width: 0;
 }

.klist {
 font-size: 0.72rem;
 color: var(--muted);
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.kmove {
 padding: 0.25rem;
 min-width: 1.9rem;
 min-height: 1.9rem;
 display: inline-flex;
 align-items: center;
 justify-content: center;
 }

.assign {
 max-width: 8.5rem;
 min-width: 4.5rem;
 width: auto;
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
@media (max-width: 900px) {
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

 .search-row input {
 max-width: 100%;
 }

 .view-switch button {
 padding: 0.35rem 0.5rem;
 }

 /* Kanban: tres columnas que se deslizan en horizontal */
 .kanban {
 display: flex;
 overflow-x: auto;
 gap: 0.5rem;
 padding-bottom: 0.4rem;
 }

 .kcol {
 flex: 0 0 78vw;
 /* zona de soltado cómoda aunque la columna esté vacía */
 min-height: 46vh;
 }

 .toast {
 bottom: calc(4.6rem + env(safe-area-inset-bottom));
 }
}

  .new-list {
    flex-wrap: wrap;
  }

  .privacy-hint {
    margin: -0.35rem 0 0;
    color: var(--muted);
    font-size: 0.78rem;
  }

  .list-btn .lock,
  .list-title .lock {
    display: inline-flex;
    vertical-align: -0.15em;
    margin-right: 0.25rem;
    color: var(--muted);
  }

  .list-title {
    display: flex;
    align-items: center;
    gap: 0.35rem;
  }

  .private-badge {
    font-size: 0.68rem;
    font-weight: 500;
    color: var(--muted);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 0.1rem 0.45rem;
  }

  .edit-privacy {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
    font-size: 0.82rem;
    margin: 0.25rem 0;
  }


.archive-panel {
 display: flex;
 flex-direction: column;
 gap: 0.45rem;
 padding-top: 0.5rem;
 border-top: 1px solid var(--border);
}

.archive-head {
 display: flex;
 align-items: baseline;
 justify-content: space-between;
 gap: 0.5rem;
 flex-wrap: wrap;
}

.archive-head h4 {
 margin: 0;
 display: inline-flex;
 align-items: center;
 gap: 0.35rem;
 font-size: 0.9rem;
}

.archive-item {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 padding: 0.55rem 0.6rem;
 border: 1px solid var(--border);
 border-radius: var(--radius);
 flex-wrap: wrap;
}

.archive-tag {
 font-size: 0.72rem;
 border: 1px solid var(--border);
 border-radius: 999px;
 padding: 0.05rem 0.45rem;
 color: var(--muted);
 flex-shrink: 0;
}

.archive-tag.deleted {
 color: #e5534b;
 border-color: #e5534b55;
}

.archive-item .text {
 overflow-wrap: anywhere;
}


.points-link {
 display: inline-flex;
 align-items: center;
 gap: 0.3rem;
 font-size: 0.82rem;
 padding: 0.35rem 0.6rem;
}

.pts-toggle {
 display: inline-flex;
 align-items: center;
 gap: 0.35rem;
 font-size: 0.8rem;
 color: var(--muted);
 white-space: nowrap;
}

.pts-toggle input {
 width: auto;
 accent-color: var(--primary);
}

.edit-pts {
 margin: 0.1rem 0 0.25rem;
}

.pts-badge {
 font-size: 0.7rem;
 font-weight: 600;
 color: var(--primary);
 background: var(--primary-soft);
 border: 1px solid transparent;
 border-radius: 999px;
 padding: 0.05rem 0.42rem;
 white-space: nowrap;
 font-variant-numeric: tabular-nums;
}

.pts-badge.awarded {
 border-color: var(--primary);
}

.points-pick {
 display: flex;
 align-items: center;
 gap: 0.3rem;
 flex-wrap: wrap;
 margin: -0.15rem 0 0.6rem;
 font-size: 0.8rem;
 color: var(--muted);
}

.pts-label {
 font-size: 0.78rem;
}

.pts-chip {
 padding: 0.2rem 0.5rem;
 min-height: 1.8rem;
 min-width: 2rem;
 border-radius: 999px;
 font-size: 0.78rem;
 font-variant-numeric: tabular-nums;
}

.pts-chip.active {
 border-color: var(--primary);
 background: var(--primary-soft);
 color: var(--primary);
 font-weight: 600;
}

.pts-custom {
 display: inline-flex;
 align-items: center;
 gap: 0.25rem;
 margin-left: 0.15rem;
}

.pts-custom input {
 width: 4.4rem;
 padding: 0.2rem 0.35rem;
 min-height: 1.8rem;
 font-size: 0.8rem;
}

.edit-item-points {
 display: inline-flex;
 align-items: center;
 gap: 0.2rem;
 font-size: 0.75rem;
 color: var(--muted);
}

.edit-item-points input {
 width: 4.2rem;
 padding: 0.25rem 0.35rem;
 font-size: 0.82rem;
}

</style>
