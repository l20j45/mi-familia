<script>
  import { backguard } from '../lib/backguard.js';
  import { tempId, isTemp } from '../lib/optimistic.js';

  let { date, slot, entry, recipes = [], onclose } = $props();

  const SLOT_NAMES = { breakfast: 'Desayuno', lunch: 'Comida', dinner: 'Cena' };

  // Una celda recién guardada puede seguir con id temporal.
  const canRemove = $derived(!!entry && !isTemp(entry.id));
  // Las recetas aún sin id del servidor no se pueden elegir.
  const pickable = $derived(recipes.filter((r) => !isTemp(r.id)));

  let mode = $state(
 // svelte-ignore state_referenced_locally
 entry?.recipe_id ? 'recipe': entry?.note ? 'note': 'recipe'
);
  // svelte-ignore state_referenced_locally
  let recipeId = $state(entry?.recipe_id ?? '');
  // svelte-ignore state_referenced_locally
  let note = $state(entry?.note ?? '');
  let error = $state('');

  const [y, m, d] = $derived(date.split('-').map(Number));

  // Cierra al instante y entrega la celda al padre, que pinta y pide.
  function save(e) {
 e.preventDefault();
 error = '';
 const rid = mode === 'recipe' && recipeId ? Number(recipeId): null;
 const text = mode === 'note' ? note.trim(): '';
 if (mode === 'recipe' && !rid) {
 error = 'Elige una receta o cambia a "Texto libre".';
 return;
 }
 if (mode === 'note' && !text) {
 error = 'Escribe qué se va a comer.';
 return;
 }
 const recipe = rid ? pickable.find((r) => r.id === rid) : null;
 onclose({
 id: tempId(),
 date,
 slot,
 recipe_id: rid,
 recipe_title: recipe?.title ?? null,
 note: text,
 label: recipe?.title ?? text,
 });
  }

  function remove() {
 if (!canRemove) return onclose();
 onclose(entry, { deleted: true });
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
 <form class="modal" onsubmit={save}>
 <h3>{SLOT_NAMES[slot]} · {d}/{m}</h3>

 {#if entry}
 <p class="current">Ahora: <strong>{entry.label || '(vacío)'}</strong></p>
 {/if}

 <div class="modes">
 <button
 type="button"
 class:active={mode === 'recipe'}
 onclick={() => (mode = 'recipe')}
 >De una receta</button>
 <button
 type="button"
 class:active={mode === 'note'}
 onclick={() => (mode = 'note')}
 >Texto libre</button>
 </div>

 {#if mode === 'recipe'}
 {#if pickable.length === 0}
 <p class="empty">No hay recetas todavía — usa "Texto libre" o crea recetas en el recetario.</p>
 {:else}
 <label>
 Receta
 <select bind:value={recipeId}>
 <option value="">Elige una receta…</option>
 {#each pickable as r (r.id)}
 <option value={r.id}>{r.title}</option>
 {/each}
 </select>
 </label>
 {/if}
 {:else}
 <input type="text" placeholder="Ej. Sobras de guiso / Pizza" aria-label="Ej. Sobras de guiso / Pizza" bind:value={note} />
 {/if}

 {#if error}<p class="error">{error}</p>{/if}

 <div class="actions">
 {#if canRemove}
 <button type="button" class="danger" onclick={remove}> Quitar</button>
 {/if}
 <span class="spacer"></span>
 <button type="button" onclick={onclose}>Cancelar</button>
 <button type="submit" class="primary">Guardar</button>
 </div>
 </form>
</div>

<style>
.overlay {
 position: fixed;
 inset: 0;
 background: rgb(15 23 42 / 0.45);
 display: grid;
 place-items: center;
 padding: 1rem;
 z-index: 50;
 }

.modal {
 background: var(--surface);
 border-radius: var(--radius);
 box-shadow: var(--shadow);
 padding: 1.25rem;
 width: min(400px, 100%);
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 }

 h3 {
 margin: 0;
 text-transform: capitalize;
 }

.current {
 margin: 0;
 font-size: 0.9rem;
 color: var(--muted);
 }

.modes {
 display: flex;
 gap: 0.4rem;
 }

.modes button.active {
 background: var(--primary);
 border-color: var(--primary);
 color: var(--on-primary);
 }

 label {
 display: flex;
 flex-direction: column;
 gap: 0.3rem;
 font-size: 0.85rem;
 }

.empty {
 color: var(--muted);
 font-size: 0.85rem;
 margin: 0;
 }

.actions {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 }

.spacer {
 flex: 1;
 }
</style>
