<script>
 import { api } from '../lib/api.svelte.js';
 import { on } from '../lib/realtime.js';
 import { reconcile, takeById, insertAt, isTemp } from '../lib/optimistic.js';
 import RecipeModal from './RecipeModal.svelte';
 import MealModal from './MealModal.svelte';

 let { section = null } = $props();

 const SLOTS = [
 { key: 'breakfast', label: ' Desayuno' },
 { key: 'lunch', label: ' Comida' },
 { key: 'dinner', label: ' Cena' },
 ];
 const DAY_LABELS = ['lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom'];

 function mondayOf(d) {
 const monday = new Date(d);
 monday.setDate(d.getDate() - ((d.getDay() + 6) % 7));
 monday.setHours(0, 0, 0, 0);
 return monday;
 }

 let weekStart = $state(mondayOf(new Date()));
 let entries = $state([]);
 let recipes = $state([]);
 let editingRecipe = $state(null); // recipe object or {} for new
 let editingMeal = $state(null); // { date, slot, entry }
 let toast = $state('');
 let busy = $state(false);
 let recipeEl = $state(null);
 // Momento de la última escritura propia en el plan (evita recargar por su eco).
 let lastPlanWrite = 0;

 // Menu shortcut: scroll to the recipe box when arriving from "Recetario".
 $effect(() => {
 if (section === 'recetas') {
 recipeEl?.scrollIntoView({ behavior: 'smooth', block: 'start' });
 }
 });

 const weekDates = $derived.by(() => {
 const days = [];
 for (let i = 0; i < 7; i++) {
 const d = new Date(weekStart);
 d.setDate(weekStart.getDate() + i);
 days.push(d.toISOString().slice(0, 10));
 }
 return days;
 });

 const weekLabel = $derived.by(() => {
 const fmt = (iso) => {
 const [y, m, d] = iso.split('-').map(Number);
 return `${d} ${['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'][m - 1]}`;
 };
 return `${fmt(weekDates[0])} – ${fmt(weekDates[6])}`;
 });

 const byCell = $derived.by(() => {
 const map = new Map();
 for (const e of entries) map.set(`${e.date}|${e.slot}`, e);
 return map;
 });

 async function loadPlan() {
 try {
 entries = await api.get(`/api/plan?start=${weekDates[0]}&end=${weekDates[6]}`);
 } catch { /* 401 handled globally */ }
 }

 async function loadRecipes() {
 try {
 recipes = await api.get('/api/recipes');
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 loadPlan();
 loadRecipes();
 // weekDates changes => reload plan for the new week
 const off = on('*', (m) => {
 const p = m.payload;
 if (m.type === 'plan.updated') {
 if (p && p.id != null) {
 if (weekDates.includes(p.date)) putCell(p); // UPSERT de una celda: dedupe por (date, slot)
 } else if (Date.now() - lastPlanWrite > 1500) loadPlan(); // borrado remoto: el aviso no dice qué celda
 } else if (m.type.startsWith('recipe.')) {
 if (m.type === 'recipe.deleted') {
 if (p?.id != null) takeById(recipes, p.id);
 } else if (p?.id != null) {
 const i = recipes.findIndex((x) => x.id === p.id);
 if (i === -1) recipes.push(p);
 else recipes[i] = p;
 }
 }
 });
 return off;
 });

 function moveWeek(delta) {
 const d = new Date(weekStart);
 d.setDate(weekStart.getDate() + delta * 7);
 weekStart = mondayOf(d);
 }

 function goThisWeek() {
 weekStart = mondayOf(new Date());
 }

 function openMeal(date, slot) {
 const entry = byCell.get(`${date}|${slot}`) ?? null;
 editingMeal = { date, slot, entry };
 }

 function shortDay(iso) {
 const [y, m, d] = iso.split('-').map(Number);
 const wd = ['D', 'L', 'M', 'X', 'J', 'V', 'S'][new Date(y, m - 1, d).getDay()];
 return `${wd} ${d}`;
 }

 async function sendToList(recipe) {
 if (isTemp(recipe.id)) return; // aún sin id del servidor
 busy = true;
 try {
 const res = await api.post(`/api/recipes/${recipe.id}/to-list`, {});
 toast = ` ${res.added} ingredientes añadidos a "${res.list_name}"`;
 setTimeout(() => (toast = ''), 3500);
 } catch (err) {
 toast = '';
 alert(err.message);
 } finally {
 busy = false;
 }
 }

 function cellIndex(date, slot) {
 return entries.findIndex((e) => e.date === date && e.slot === slot);
 }

 // Saca la celda (date, slot) y guarda su posición para poder revertir.
 function takeCell(date, slot) {
 const i = cellIndex(date, slot);
 if (i === -1) return { index: entries.length, value: null };
 return { index: i, value: entries.splice(i, 1)[0] };
 }

 function putCell(row) {
 takeCell(row.date, row.slot);
 entries.push(row);
 }

 function showError(err) {
 toast = err.message;
 setTimeout(() => (toast = ''), 4000);
 }

 // MealModal cierra al instante y entrega la celda al padre.
 async function closeMeal(row, opts = {}) {
 editingMeal = null;
 if (!row) return;
 if (opts.deleted) return removeMeal(row);
 return saveMeal(row);
 }

 async function saveMeal(row) {
 toast = '';
 // Optimista: la celda cambia ya. /api/plan es UPSERT por date + slot.
 const prev = takeCell(row.date, row.slot);
 putCell(row);
 lastPlanWrite = Date.now();
 try {
 const data = await api.post('/api/plan', {
 date: row.date,
 slot: row.slot,
 recipe_id: row.recipe_id ?? null,
 note: row.note ?? '',
 });
 if (data && data.id != null) {
 // Si el WebSocket ya pintó la fila real, reconcile quita la temporal.
 if (entries.some((e) => e.id === row.id)) reconcile(entries, row.id, data);
 } else {
 takeCell(row.date, row.slot); // el servidor quitó la celda por quedar vacía
 }
 } catch (err) {
 takeCell(row.date, row.slot);
 if (prev.value) insertAt(entries, prev.index, prev.value);
 showError(err);
 } finally {
 lastPlanWrite = Date.now();
 }
 }

 async function removeMeal(row) {
 toast = '';
 if (isTemp(row.id)) {
 takeById(entries, row.id);
 return;
 }
 const gone = takeById(entries, row.id);
 lastPlanWrite = Date.now();
 try {
 await api.del(`/api/plan/${row.id}`);
 } catch (err) {
 showError(err);
 if (gone) insertAt(entries, gone.index, gone.value);
 } finally {
 lastPlanWrite = Date.now();
 }
 }

 // RecipeModal cierra al instante y entrega la receta al padre.
 async function closeRecipe(row, opts = {}) {
 editingRecipe = null;
 if (!row) return;
 if (opts.deleted) return removeRecipe(row);
 return saveRecipe(row);
 }

 async function saveRecipe(row) {
 toast = '';
 const { pendingPhotos = [], ...clean } = row;
 const isNew = isTemp(clean.id);
 const at = isNew ? -1 : recipes.findIndex((r) => r.id === clean.id);
 const before = at === -1 ? null : recipes[at];
 const body = { title: clean.title, ingredients: clean.ingredients, steps: clean.steps };
 // Optimista: la receta aparece o cambia antes de la petición
 if (isNew) recipes.push(clean);
 else if (at !== -1) recipes[at] = clean;
 let data;
 try {
 data = isNew
 ? await api.post('/api/recipes', body)
 : await api.patch(`/api/recipes/${clean.id}`, body);
 if (isNew) {
 if (recipes.some((r) => r.id === clean.id)) reconcile(recipes, clean.id, data);
 } else {
 const i = recipes.findIndex((r) => r.id === data.id);
 if (i !== -1) recipes[i] = data;
 }
 } catch (err) {
 showError(err);
 if (isNew) {
 takeById(recipes, clean.id);
 } else {
 const i = recipes.findIndex((r) => r.id === clean.id);
 if (i !== -1) recipes.splice(i, 1);
 if (before) insertAt(recipes, at, before);
 }
 return;
 }
 // Sube las fotos pendientes en orden; si una falla, la receta ya guardada se queda.
 for (const p of pendingPhotos) {
 const recipeId = data.id;
 const form = new FormData();
 form.append('file', p.file);
 form.append('caption', p.caption ?? '');
 try {
 const updated = await api.postForm(`/api/recipes/${recipeId}/photos`, form);
 if (updated?.queued) continue;
 data = updated;
 const i = recipes.findIndex((r) => r.id === recipeId);
 if (i !== -1) recipes[i] = data;
 } catch (err) {
 showError(err);
 break;
 }
 }
 }

 async function removeRecipe(row) {
 toast = '';
 if (isTemp(row.id)) {
 takeById(recipes, row.id);
 return;
 }
 const gone = takeById(recipes, row.id);
 try {
 await api.del(`/api/recipes/${row.id}`);
 } catch (err) {
 showError(err);
 if (gone) insertAt(recipes, gone.index, gone.value);
 }
 }
</script>

<div class="meals">
 <div class="toolbar">
 <button onclick={() => moveWeek(-1)} aria-label="Semana anterior">‹</button>
 <h2>{weekLabel}</h2>
 <button onclick={() => moveWeek(1)} aria-label="Semana siguiente">›</button>
 <button class="today" onclick={goThisWeek}>Esta semana</button>
 </div>

 <div class="plan">
 <div class="corner"></div>
 {#each weekDates as iso (iso)}
 <div class="day-head">{shortDay(iso)}</div>
 {/each}

 {#each SLOTS as slot (slot.key)}
 <div class="slot-label">{slot.label}</div>
 {#each weekDates as iso (iso + slot.key)}
 {@const entry = byCell.get(`${iso}|${slot.key}`)}
 <div
 class="cell"
 class:filled={entry}
 role="button"
 tabindex="0"
 onclick={() => openMeal(iso, slot.key)}
 onkeydown={(e) => e.key === 'Enter' && openMeal(iso, slot.key)}
 >
 {#if entry}
 <span class="meal-title">{entry.label || '(sin título)'}</span>
 {/if}
 </div>
 {/each}
 {/each}
 </div>

 <section class="recipe-box" bind:this={recipeEl}>
 <header>
 <h3> Recetario</h3>
 <button class="primary" onclick={() => (editingRecipe = {})}>+ Receta</button>
 </header>

 {#if recipes.length === 0}
 <p class="empty">Aún no hay recetas.</p>
 {:else}
 <div class="recipes">
 {#each recipes as r (r.id)}
 <div class="recipe">
 <button class="title" onclick={() => { if (!isTemp(r.id)) editingRecipe = r; }} title="Editar receta">
 {#if r.photos?.length}
 <img class="recipe-thumb" src={r.photos[0].url} alt="" />
 {/if}
 <span class="recipe-text">
 {r.title}
 <small>{r.ingredients.length} ingredientes</small>
 </span>
 </button>
 <button
 class="ghost"
 disabled={busy}
 onclick={() => sendToList(r)}
 title="Enviar ingredientes a la lista de compras"
 ></button>
 </div>
 {/each}
 </div>
 {/if}
 </section>

 {#if toast}<div class="toast">{toast}</div>{/if}
</div>

{#if editingRecipe}
 <RecipeModal recipe={editingRecipe} onclose={closeRecipe} />
{/if}

{#if editingMeal}
 <MealModal
 date={editingMeal.date}
 slot={editingMeal.slot}
 entry={editingMeal.entry}
 {recipes}
 onclose={closeMeal}
 />
{/if}

<style>
.meals {
 display: flex;
 flex-direction: column;
 gap: 1rem;
 }

.toolbar {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 }

.toolbar h2 {
 margin: 0;
 min-width: 11rem;
 text-align: center;
 font-size: 1.05rem;
 }

.today {
 margin-left: auto;
 }

.plan {
 display: grid;
 grid-template-columns: 7rem repeat(7, 1fr);
 gap: 4px;
 }

 @media (max-width: 800px) {
.plan {
 grid-template-columns: 4.5rem repeat(7, 1fr);
 font-size: 0.8rem;
 }
 }

.day-head {
 text-align: center;
 font-size: 0.8rem;
 font-weight: 600;
 color: var(--muted);
 padding: 0.2rem 0;
 }

.slot-label {
 display: grid;
 place-items: center start;
 font-size: 0.8rem;
 color: var(--muted);
 padding-left: 0.25rem;
 }

.cell {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: 8px;
 min-height: 3.2rem;
 padding: 4px 6px;
 cursor: pointer;
 overflow: hidden;
 font-size: 0.8rem;
 }

.cell:hover {
 border-color: var(--primary);
 }

.cell.filled {
 background: var(--primary-soft);
 border-color: var(--primary);
 font-weight: 600;
 }

.meal-title {
 display: block;
 white-space: nowrap;
 overflow: hidden;
 text-overflow: ellipsis;
 }

.recipe-box {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 padding: 1rem;
 }

.recipe-box header {
 display: flex;
 align-items: center;
 justify-content: space-between;
 margin-bottom: 0.6rem;
 }

.recipe-box h3 {
 margin: 0;
 }

.recipes {
 display: flex;
 flex-direction: column;
 }

.recipe {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 border-bottom: 1px solid var(--border);
 }

.recipe:last-child {
 border-bottom: none;
 }

.recipe .title {
 flex: 1;
 text-align: left;
 border: none;
 background: transparent;
 padding: 0.5rem 0.25rem;
 display: flex;
 gap: 0.5rem;
 align-items: center;
 min-width: 0;
 }

.recipe-thumb {
 width: 40px;
 height: 40px;
 object-fit: cover;
 border-radius: 6px;
 border: 1px solid var(--border);
 flex-shrink: 0;
 }

.recipe-text {
 display: flex;
 flex-wrap: wrap;
 gap: 0.5rem;
 align-items: baseline;
 min-width: 0;
 }

.recipe .title small {
 color: var(--muted);
 font-weight: 400;
 }

.empty {
 color: var(--muted);
 font-size: 0.9rem;
 }

.toast {
 position: fixed;
 bottom: 1.25rem;
 left: 50%;
 transform: translateX(-50%);
 background: var(--text);
 color: #fff;
 padding: 0.6rem 1rem;
 border-radius: 999px;
 font-size: 0.9rem;
 box-shadow: var(--shadow);
 z-index: 60;
 }
</style>
