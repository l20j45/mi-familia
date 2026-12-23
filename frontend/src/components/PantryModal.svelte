<script>
  import { onDestroy } from 'svelte';
  import { ImagePlus, X } from 'lucide-svelte';
  import { backguard } from '../lib/backguard.js';
  import { api } from '../lib/api.svelte.js';
  import { tempId, isTemp } from '../lib/optimistic.js';

  const LOCATIONS = ['Despensa', 'Nevera', 'Congelador'];

  let { item, onclose } = $props();

  // svelte-ignore state_referenced_locally
  let name = $state(item?.name ?? '');
  // svelte-ignore state_referenced_locally
  let location = $state(item?.location ?? 'Despensa');
  // svelte-ignore state_referenced_locally
  let quantity = $state(item?.quantity ?? '');
  // svelte-ignore state_referenced_locally
  let expires = $state(item?.expires ?? '');
  // svelte-ignore state_referenced_locally
  let image = $state(item?.image ?? '');
  let pendingPhoto = $state(null);
  let error = $state('');
  let busy = $state(false);
  let fileInput = $state(null);

  // objectURL de la vista previa local; se libera al cambiar, quitar o cerrar
  // sin guardar. Si se guarda con foto pendiente, la propiedad pasa a Pantry.
  let previewUrl = null;
  let handedOff = false;

  onDestroy(() => {
    if (previewUrl && !handedOff) URL.revokeObjectURL(previewUrl);
  });

  function pickPhoto(e) {
    const file = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!file) return;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(file);
    image = previewUrl;
    pendingPhoto = file;
    handedOff = false;
  }

  function clearPhoto() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    pendingPhoto = null;
    image = item?.image ?? '';
    handedOff = false;
  }

  function close() {
    onclose();
  }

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
    const optimistic = { ...(item ?? {}), id: item?.id ?? tempId('pantry'), ...body, image };
    const pending = created
      ? api.post('/api/pantry', body)
      : api.patch(`/api/pantry/${item.id}`, body);
    if (pendingPhoto) handedOff = true;
    onclose(optimistic, { created, pending, pendingPhoto });
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={close} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && close()} onkeydown={(e) => e.key === 'Escape' && close()}>
  <form class="modal" onsubmit={save}>
    <h3>{item?.id ? 'Editar producto' : 'Nuevo producto'}</h3>

    <div class="photo-row">
      {#if image}
        <img class="thumb" src={image} alt={`Foto de ${name || 'producto'}`} />
      {:else}
        <div class="thumb placeholder" aria-hidden="true"><ImagePlus size={22} strokeWidth={1.5} /></div>
      {/if}
      <div class="photo-actions">
        <button type="button" class="photo-btn" onclick={() => fileInput?.click()}>
          <ImagePlus size={15} strokeWidth={1.5} />
          {item?.image ? 'Cambiar foto' : 'Añadir foto'}
        </button>
        {#if pendingPhoto}
          <button type="button" class="ghost photo-remove" onclick={clearPhoto}>
            <X size={15} strokeWidth={1.5} /> Quitar selección
          </button>
        {/if}
      </div>
      <input
        bind:this={fileInput}
        type="file"
        accept="image/*"
        hidden
        onchange={pickPhoto}
      />
    </div>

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
      <button type="button" onclick={close}>Cancelar</button>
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
    border-radius: var(--radius);
    padding: 1.25rem;
    width: min(420px, 100%);
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }

  h3 {
    margin: 0;
  }

  .photo-row {
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .thumb {
    width: 72px;
    height: 72px;
    border-radius: var(--radius);
    object-fit: cover;
    border: 1px solid var(--border);
    flex-shrink: 0;
  }

  .thumb.placeholder {
    display: grid;
    place-items: center;
    background: var(--surface-2);
    color: var(--muted);
  }

  .photo-actions {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.35rem;
    min-width: 0;
  }

  .photo-btn,
  .photo-remove {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.85rem;
  }

  .photo-remove {
    border-color: transparent;
    background: transparent;
    color: var(--muted);
    padding-inline: 0.25rem;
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

  @media (max-width: 420px) {
    .row {
      grid-template-columns: 1fr;
    }

    .actions {
      flex-wrap: wrap;
    }
  }
</style>
