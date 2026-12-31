<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
  import { tempId, isTemp } from '../lib/optimistic.js';
  import { api } from '../lib/api.svelte.js';

  let { recipe, onclose } = $props();

  // Una receta recién creada puede seguir con id temporal.
  const existing = $derived(!!recipe?.id && !isTemp(recipe.id));

  // svelte-ignore state_referenced_locally
  let title = $state(recipe?.title ?? '');
  // svelte-ignore state_referenced_locally
  let ingredients = $state((recipe?.ingredients ?? []).join('\n'));
  // svelte-ignore state_referenced_locally
  let steps = $state(recipe?.steps ?? '');
  let error = $state('');
  // svelte-ignore state_referenced_locally
  let photos = $state([...(recipe?.photos ?? [])]);
  let pendingPhotos = $state([]);
  let busy = $state(false);
  let fileInput = $state(null);

  // Libera las vistas previas temporales al cerrar el modal.
  $effect(() => {
    return () => {
      for (const p of pendingPhotos) URL.revokeObjectURL(p.preview);
    };
  });

  function pickFiles() {
    fileInput?.click();
  }

  async function onFilesChange(e) {
    const files = Array.from(e.target.files ?? []);
    e.target.value = '';
    if (!files.length) return;
    error = '';
    if (!existing) {
      for (const file of files) {
        pendingPhotos.push({
          key: tempId('photo'),
          file,
          preview: URL.createObjectURL(file),
          caption: '',
        });
      }
      return;
    }
    busy = true;
    try {
      for (const file of files) {
        const form = new FormData();
        form.append('file', file);
        form.append('caption', '');
        const data = await api.postForm(`/api/recipes/${recipe.id}/photos`, form);
        if (!data?.queued) photos = data.photos ?? [];
      }
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function updateCaption(photo, value) {
    const trimmed = value.trim();
    if (trimmed === photo.caption) return;
    const previous = photo.caption;
    photo.caption = trimmed;
    error = '';
    try {
      const data = await api.patch(`/api/recipes/photos/${photo.id}`, { caption: trimmed });
      photos = data.photos ?? photos;
    } catch (err) {
      const current = photos.find((p) => p.id === photo.id);
      if (current) current.caption = previous;
      error = err.message;
    }
  }

  async function removePhoto(photo) {
    const index = photos.findIndex((p) => p.id === photo.id);
    if (index === -1) return;
    const removed = photos.splice(index, 1)[0];
    error = '';
    try {
      const data = await api.del(`/api/recipes/photos/${photo.id}`);
      photos = data.photos ?? photos;
    } catch (err) {
      photos.splice(index, 0, removed);
      error = err.message;
    }
  }

  function removePending(key) {
    const i = pendingPhotos.findIndex((p) => p.key === key);
    if (i === -1) return;
    URL.revokeObjectURL(pendingPhotos[i].preview);
    pendingPhotos.splice(i, 1);
  }

  // Cierra al instante y entrega la receta al padre, que pinta y pide.
  function save(e) {
    e.preventDefault();
    error = '';
    if (!title.trim()) {
      error = 'Ponle un título a la receta.';
      return;
    }
    const payload = {
      id: existing ? recipe.id : tempId(),
      title: title.trim(),
      ingredients: ingredients.split('\n').map((l) => l.trim()).filter(Boolean),
      steps,
    };
    if (!existing && pendingPhotos.length) {
      payload.pendingPhotos = pendingPhotos.map((p) => ({
        file: p.file,
        caption: p.caption.trim(),
      }));
    }
    onclose(payload);
  }

  function remove() {
    if (!existing) return onclose();
    onclose(recipe, { deleted: true });
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
 <form class="modal" onsubmit={save}>
 <h3>{existing ? 'Editar receta' : 'Nueva receta'}</h3>

 <input type="text" placeholder="Título (Ej. Pasta boloñesa)" aria-label="Título (Ej. Pasta boloñesa)" bind:value={title} required />

 <label>
 Ingredientes (uno por línea)
 <textarea rows="5" placeholder={'Pasta 400 g\nTomate triturado\nCarne picada'} bind:value={ingredients}></textarea>
 </label>

 <label>
 Preparación
 <textarea rows="4" placeholder="Pasos de la receta…" aria-label="Pasos de la receta…" bind:value={steps}></textarea>
 </label>

 <div class="photos-section">
 <div class="photos-head">
 <span class="photos-title">Fotos</span>
 <button type="button" class="add-photo" onclick={pickFiles} disabled={busy}>
 <Icon name="camera" size={15} /> {busy ? 'Subiendo…' : 'Añadir foto'}
 </button>
 <input
 type="file"
 accept="image/*"
 multiple
 hidden
 bind:this={fileInput}
 onchange={onFilesChange}
 />
 </div>

 {#if existing}
 {#if photos.length === 0}
 <p class="hint">Añade fotos de cómo debe quedar el platillo o de algún paso importante.</p>
 {:else}
 <div class="photo-grid">
 {#each photos as photo (photo.id)}
 <div class="photo-card">
 <img src={photo.url} alt={photo.caption || 'Foto de la receta'} loading="lazy" />
 <button type="button" class="remove-photo" onclick={() => removePhoto(photo)} title="Quitar foto" aria-label="Quitar foto">
 <Icon name="trash" size={13} />
 </button>
 <input
 type="text"
 class="caption-input"
 placeholder="Pie de foto"
 aria-label="Pie de foto"
 maxlength="200"
 value={photo.caption}
 onchange={(e) => updateCaption(photo, e.currentTarget.value)}
 />
 </div>
 {/each}
 </div>
 {/if}
 {:else}
 {#if pendingPhotos.length === 0}
 <p class="hint">Las fotos se subirán al crear la receta.</p>
 {:else}
 <div class="photo-grid">
 {#each pendingPhotos as p (p.key)}
 <div class="photo-card">
 <img src={p.preview} alt="Vista previa de la foto" />
 <button type="button" class="remove-photo" onclick={() => removePending(p.key)} title="Quitar foto" aria-label="Quitar foto">
 <Icon name="trash" size={13} />
 </button>
 <input
 type="text"
 class="caption-input"
 placeholder="Pie de foto"
 aria-label="Pie de foto"
 maxlength="200"
 bind:value={p.caption}
 />
 </div>
 {/each}
 </div>
 {/if}
 {/if}
 </div>

 {#if error}<p class="error">{error}</p>{/if}

 <div class="actions">
 {#if existing}
 <button type="button" class="danger" onclick={remove} aria-label="Eliminar receta"><Icon name="trash" size={15} /></button>
 {/if}
 <span class="spacer"></span>
 <button type="button" onclick={onclose}>Cancelar</button>
 <button type="submit" class="primary" disabled={busy}>{existing ? 'Guardar': 'Crear'}</button>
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
 width: min(560px, 100%);
 max-height: 90dvh;
 overflow-y: auto;
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 }

.modal > * {
  flex-shrink: 0;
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

 .photos-section {
 display: flex;
 flex-direction: column;
 gap: 0.5rem;
 border-top: 1px solid var(--border);
 padding-top: 0.75rem;
 }

 .photos-head {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.5rem;
 }

 .photos-title {
 font-size: 0.85rem;
 font-weight: 600;
 }

 .add-photo {
 display: inline-flex;
 align-items: center;
 gap: 0.35rem;
 font-size: 0.85rem;
 padding: 0.35rem 0.65rem;
 }

 .hint {
 margin: 0;
 font-size: 0.82rem;
 color: var(--muted);
 }

 .photo-grid {
 display: grid;
 grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
 gap: 0.6rem;
 }

 .photo-card {
 position: relative;
 display: flex;
 flex-direction: column;
 gap: 0.35rem;
 border: 1px solid var(--border);
 border-radius: 8px;
 padding: 0.35rem;
 background: var(--surface);
 }

 .photo-card img {
 width: 100%;
 aspect-ratio: 4 / 3;
 object-fit: cover;
 border-radius: 6px;
 display: block;
 background: var(--bg);
 }

 .remove-photo {
 position: absolute;
 top: 0.55rem;
 right: 0.55rem;
 display: inline-flex;
 align-items: center;
 justify-content: center;
 width: 26px;
 height: 26px;
 padding: 0;
 border-radius: 999px;
 border: 1px solid var(--border);
 background: var(--surface);
 color: var(--text);
 opacity: 0.9;
 }

 .remove-photo:hover {
 border-color: var(--danger, #dc2626);
 color: var(--danger, #dc2626);
 }

 .caption-input {
 width: 100%;
 font-size: 0.8rem;
 padding: 0.3rem 0.4rem;
 }

 .actions {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 }

 .spacer {
 flex: 1;
 }

 @media (max-width: 480px) {
 .overlay {
  padding: 0.5rem;
 }

 .modal {
  padding: 1rem;
  max-height: 92dvh;
 }

 .photo-grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
 }
 }
</style>
