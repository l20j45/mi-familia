<script>
  import { backguard } from '../lib/backguard.js';
  import { api } from '../lib/api.svelte.js';
  import { tempId, isTemp } from '../lib/optimistic.js';

  import { on } from '../lib/realtime.js';

  const LOCATIONS = ['Despensa', 'Nevera', 'Congelador'];

  let { item, onclose } = $props();

  let name = $state(item?.name ?? '');
  let location = $state(item?.location ?? 'Despensa');
  let quantity = $state(item?.quantity ?? '');
  let expires = $state(item?.expires ?? '');
  let error = $state('');
  let busy = $state(false);

  function save(e) {
    e.preventDefault();
    if (!name.trim()) return;
    error = '';
    if (item?.id && isTemp(item.id)) {
      error = 'Espera un momento: guardando el producto…';
      return;
    }
    const body = {
      name: name.trim(),
      location,
      quantity: quantity.trim(),
      expires: expires || null,
    };
    const created = !item?.id;
    // Optimista: la fila aparece ya y el modal se cierra sin esperar al servidor
    const optimistic = { ...(item ?? {}), id: item?.id ?? tempId('pantry'), ...body };
    const pending = created
      ? api.post('/api/pantry', body)
      : api.patch(`/api/pantry/${item.id}`, body);
    onclose(optimistic, { created, pending });
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{item?.id ? 'Editar producto' : 'Nuevo producto'}</h3>

    <input type="text" placeholder="Nombre (Ej. Guisantes congelados)" aria-label="Nombre (Ej. Guisantes congelados)" bind:value={name} required />

    <div class="row">
      <label>
        Ubicación
        <select bind:value={location}>
          {#each LOCATIONS as loc}<option value={loc}>{loc}</option>{/each}
        </select>
      </label>
      <label>
        Cantidad
        <input type="text" placeholder="2 bolsas" aria-label="2 bolsas" bind:value={quantity} />
      </label>
    </div>

    <label>
      Fecha de caducidad (opcional)
      <input type="date" bind:value={expires} />
    </label>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{item?.id ? 'Guardar' : 'Añadir'}</button>
    </div>
  </form>
</div>

<style>
  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.5);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 60;
  }

  .modal {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 1.25rem;
    width: min(420px, 100%);
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }

  h3 {
    margin: 0;
  }

  .row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.6rem;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.85rem;
  }

  .actions {
    display: flex;
    gap: 0.5rem;
  }

  .spacer {
    flex: 1;
  }
</style>
