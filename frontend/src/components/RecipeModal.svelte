<script>
  import { api } from '../lib/api.svelte.js';

  let { recipe, onclose } = $props();

  let title = $state(recipe?.title ?? '');
  let ingredients = $state((recipe?.ingredients ?? []).join('\n'));
  let steps = $state(recipe?.steps ?? '');
  let error = $state('');
  let busy = $state(false);

  async function save(e) {
    e.preventDefault();
    error = '';
    if (!title.trim()) {
      error = 'Ponle un título a la receta.';
      return;
    }
    busy = true;
    try {
      const body = {
        title: title.trim(),
        ingredients: ingredients.split('\n').map((l) => l.trim()).filter(Boolean),
        steps,
      };
      if (recipe?.id) {
        await api.patch(`/api/recipes/${recipe.id}`, body);
      } else {
        await api.post('/api/recipes', body);
      }
      onclose();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function remove() {
    busy = true;
    try {
      await api.del(`/api/recipes/${recipe.id}`);
      onclose();
    } catch (err) {
      error = err.message;
      busy = false;
    }
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{recipe?.id ? 'Editar receta' : 'Nueva receta'}</h3>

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
      {#if recipe?.id}
        <button type="button" class="danger" onclick={remove} disabled={busy}>🗑️</button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{recipe?.id ? 'Guardar' : 'Crear'}</button>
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
