<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
  import { tempId, isTemp } from '../lib/optimistic.js';

  let { recipe, onclose } = $props();

  // Una receta recién creada puede seguir con id temporal.
  const existing = $derived(!!recipe?.id && !isTemp(recipe.id));

  let title = $state(recipe?.title ?? '');
  let ingredients = $state((recipe?.ingredients ?? []).join('\n'));
  let steps = $state(recipe?.steps ?? '');
  let error = $state('');

  // Cierra al instante y entrega la receta al padre, que pinta y pide.
  function save(e) {
 e.preventDefault();
 error = '';
 if (!title.trim()) {
 error = 'Ponle un título a la receta.';
 return;
 }
 onclose({
 id: existing ? recipe.id : tempId(),
 title: title.trim(),
 ingredients: ingredients.split('\n').map((l) => l.trim()).filter(Boolean),
 steps,
 });
  }

  function remove() {
 if (!existing) return onclose();
 onclose(recipe, { deleted: true });
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
 <form class="modal" onsubmit={save}>
 <h3>{existing ? 'Editar receta': 'Nueva receta'}</h3>

 <input type="text" placeholder="Título (Ej. Pasta boloñesa)" aria-label="Título (Ej. Pasta boloñesa)" bind:value={title} required />

 <label>
 Ingredientes (uno por línea)
 <textarea rows="5" placeholder={'Pasta 400 g\nTomate triturado\nCarne picada'} bind:value={ingredients}></textarea>
 </label>

 <label>
 Preparación
 <textarea rows="4" placeholder="Pasos de la receta…" aria-label="Pasos de la receta…" bind:value={steps}></textarea>
 </label>

 {#if error}<p class="error">{error}</p>{/if}

 <div class="actions">
 {#if existing}
 <button type="button" class="danger" onclick={remove}><Icon name="trash" size={15} /></button>
 {/if}
 <span class="spacer"></span>
 <button type="button" onclick={onclose}>Cancelar</button>
 <button type="submit" class="primary">{existing ? 'Guardar': 'Crear'}</button>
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
 width: min(460px, 100%);
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 }

 h3 {
 margin: 0;
 }

 label {
 display: flex;
 flex-direction: column;
 gap: 0.3rem;
 font-size: 0.85rem;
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
