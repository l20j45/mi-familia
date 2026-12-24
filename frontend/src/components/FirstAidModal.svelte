<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
  import { api } from '../lib/api.svelte.js';
  import { isTemp } from '../lib/optimistic.js';
  import { prepareImage } from '../lib/image.js';
  import { openPhoto } from '../lib/photoZoom.svelte.js';

  let { item = null, onclose, onsave = null, onremove = null, onupdated = null } = $props();

  const existing = $derived(!!item?.id && !isTemp(item.id));

  const CATEGORIES = [
    { key: 'medicamento', label: 'Medicamento' },
    { key: 'material', label: 'Material de curación' },
    { key: 'instrumental', label: 'Instrumental' },
    { key: 'otro', label: 'Otro' },
  ];

  // svelte-ignore state_referenced_locally
  let name = $state(item?.name ?? '');
  // svelte-ignore state_referenced_locally
  let category = $state(item?.category ?? 'medicamento');
  // svelte-ignore state_referenced_locally
  let uses = $state(item?.uses ?? '');
  // svelte-ignore state_referenced_locally
  let quantity = $state(item?.quantity ?? '');
  // svelte-ignore state_referenced_locally
  let location = $state(item?.location ?? '');
  // svelte-ignore state_referenced_locally
  let expiresAt = $state(item?.expires_at ?? '');
  // svelte-ignore state_referenced_locally
  let notes = $state(item?.notes ?? '');
  // svelte-ignore state_referenced_locally
  let photoUrl = $state(item?.image_url ?? '');
  let pendingFile = $state(null);
  let pendingPreview = $state('');
  let busy = $state(false);
  let error = $state('');
  let cameraInput = $state(null);
  let galleryInput = $state(null);

  // Autocompletado de «para qué sirve» con un LLM configurado en el servidor.
  let aiReady = $state(false);
  let aiBusy = $state(false);
  let aiHint = $state('');
  let autoUses = $state('');
  let lastAutoName = '';
  let lookupTimer = null;

  $effect(() => {
    return () => {
      clearTimeout(lookupTimer);
      if (pendingPreview) URL.revokeObjectURL(pendingPreview);
    };
  });

  $effect(() => {
    let alive = true;
    api
      .get('/api/medical/firstaid/lookup/status')
      .then((s) => {
        if (alive) aiReady = !!s.configured;
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  });

  async function lookupUses(force = false) {
    if (!aiReady || aiBusy) return;
    if (category !== 'medicamento') return;
    const n = name.trim();
    if (n.length < 3) return;
    if (!force && (uses.trim() || n.toLowerCase() === lastAutoName)) return;
    clearTimeout(lookupTimer);
    const requestName = n.toLowerCase();
    lastAutoName = requestName;
    aiBusy = true;
    aiHint = '';
    try {
      const data = await api.get(`/api/medical/firstaid/lookup?name=${encodeURIComponent(n)}`);
      if (name.trim().toLowerCase() !== requestName) return;
      if (data.uses) {
        uses = data.uses;
        autoUses = data.uses;
        aiHint = 'Sugerido por IA. Revisa que coincida con tu caja.';
      } else if (force) {
        aiHint = 'No reconocí ese medicamento. Escribe para qué sirve a mano.';
      }
    } catch (err) {
      lastAutoName = '';
      if (force) aiHint = err.message;
    } finally {
      aiBusy = false;
      if (name.trim().toLowerCase() !== requestName && !uses.trim()) scheduleLookup();
    }
  }

  function scheduleLookup() {
    clearTimeout(lookupTimer);
    if (!aiReady || category !== 'medicamento' || uses.trim()) return;
    if (name.trim().length < 3) return;
    lookupTimer = setTimeout(() => lookupUses(false), 800);
  }

  function onNameInput(e) {
    name = e.currentTarget.value;
    if (autoUses && uses === autoUses) {
      uses = '';
      autoUses = '';
      aiHint = '';
    }
    scheduleLookup();
  }

  function onUsesInput(e) {
    uses = e.currentTarget.value;
    if (uses !== autoUses) {
      autoUses = '';
      aiHint = '';
    }
  }

  function pickCategory(key) {
    category = key;
    aiHint = '';
    if (key === 'medicamento') scheduleLookup();
    else clearTimeout(lookupTimer);
  }

  function syncParent(data) {
    if (data && data.id != null) onupdated?.(data);
  }

  async function onPhotoPicked(e) {
    const input = e.currentTarget;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    error = '';
    if (!file.type.startsWith('image/') && !/\.(jpe?g|png|webp|gif|bmp|avif|heic|heif)$/i.test(file.name || '')) {
      error = 'El archivo elegido no es una imagen.';
      return;
    }
    if (!existing) {
      if (pendingPreview) URL.revokeObjectURL(pendingPreview);
      pendingFile = await prepareImage(file, { maxSide: 1600 });
      pendingPreview = URL.createObjectURL(pendingFile);
      return;
    }
    busy = true;
    try {
      const ready = await prepareImage(file, { maxSide: 1600 });
      const form = new FormData();
      form.append('file', ready);
      const data = await api.postForm(`/api/medical/firstaid/${item.id}/photo`, form);
      if (!data?.queued) {
        photoUrl = data.image_url ?? '';
        syncParent(data);
      }
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function removePhoto() {
    error = '';
    if (!existing) {
      if (pendingPreview) URL.revokeObjectURL(pendingPreview);
      pendingFile = null;
      pendingPreview = '';
      return;
    }
    if (!photoUrl) return;
    const before = photoUrl;
    photoUrl = '';
    busy = true;
    try {
      const data = await api.del(`/api/medical/firstaid/${item.id}/photo`);
      photoUrl = data.image_url ?? '';
      syncParent(data);
    } catch (err) {
      photoUrl = before;
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function save(e) {
    e.preventDefault();
    error = '';
    if (!name.trim()) {
      error = 'Escribe el nombre del elemento.';
      return;
    }
    const body = {
      name: name.trim(),
      category,
      uses: uses.trim(),
      quantity: quantity.trim(),
      location: location.trim(),
      expires_at: expiresAt || null,
      notes: notes.trim(),
    };
    if (onsave) {
      onsave(body, existing ? item : null, pendingFile);
      onclose();
      return;
    }
    busy = true;
    try {
      let saved;
      if (existing) {
        saved = await api.patch(`/api/medical/firstaid/${item.id}`, body);
      } else {
        saved = await api.post('/api/medical/firstaid', body);
        if (pendingFile) {
          const form = new FormData();
          form.append('file', pendingFile);
          const withPhoto = await api.postForm(`/api/medical/firstaid/${saved.id}/photo`, form);
          if (!withPhoto?.queued) saved = withPhoto;
        }
      }
      syncParent(saved);
      onclose();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function remove() {
    if (onremove) {
      onremove(item);
      onclose();
      return;
    }
    busy = true;
    try {
      await api.del(`/api/medical/firstaid/${item.id}`);
      onclose();
    } catch (err) {
      error = err.message;
      busy = false;
    }
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{existing ? 'Editar elemento' : 'Nuevo elemento del botiquín'}</h3>

    <div class="photo-row">
      {#if pendingPreview || photoUrl}
        <div class="photo-preview">
          <button type="button" class="preview-zoom" onclick={() => openPhoto(pendingPreview || photoUrl, 'Foto del elemento')} title="Ver foto ampliada" aria-label="Ver foto ampliada">
            <img src={pendingPreview || photoUrl} alt="Foto del elemento" />
          </button>
          <button type="button" class="remove-photo" onclick={removePhoto} title="Quitar foto" aria-label="Quitar foto" disabled={busy}>
            <Icon name="trash" size={13} />
          </button>
        </div>
      {:else}
        <div class="photo-empty"><Icon name="camera" size={22} /></div>
      {/if}
      <div class="photo-actions">
        <span class="photos-title">Foto</span>
        <div class="photo-buttons">
          <button type="button" onclick={() => cameraInput?.click()} disabled={busy}>
            <Icon name="camera" size={15} /> Tomar foto
          </button>
          <button type="button" onclick={() => galleryInput?.click()} disabled={busy}>
            <Icon name="images" size={15} /> Elegir
          </button>
        </div>
        {#if busy}<p class="hint">Subiendo foto…</p>{/if}
        <input type="file" accept="image/*" capture="environment" hidden bind:this={cameraInput} onchange={onPhotoPicked} />
        <input type="file" accept="image/*" hidden bind:this={galleryInput} onchange={onPhotoPicked} />
      </div>
    </div>

    <input type="text" placeholder="Nombre (Ej. Ibuprofeno 400 mg, gasas)" aria-label="Nombre del elemento" value={name} oninput={onNameInput} onblur={() => lookupUses(false)} required />

    <div class="kind-row" role="group" aria-label="Categoría">
      {#each CATEGORIES as c (c.key)}
        <button
          type="button"
          class="kind-chip"
          class:active={category === c.key}
          onclick={() => pickCategory(c.key)}
          aria-pressed={category === c.key}
        >{c.label}</button>
      {/each}
    </div>

    <div class="uses-field">
      <div class="uses-head">
        <span>¿Para qué sirve?</span>
        {#if aiReady && category === 'medicamento'}
          <button type="button" class="ai-btn" onclick={() => lookupUses(true)} disabled={aiBusy || name.trim().length < 3}>
            {aiBusy ? 'Buscando…' : 'Rellenar con IA'}
          </button>
        {/if}
      </div>
      <textarea rows="2" placeholder="¿Para qué sirve? (Ej. dolor, fiebre, cortes)" aria-label="¿Para qué sirve?" value={uses} oninput={onUsesInput}></textarea>
      {#if aiHint}<p class="hint">{aiHint}</p>{/if}
    </div>

    <div class="row">
      <label>Cantidad <input type="text" placeholder="Ej. 1 caja" bind:value={quantity} /></label>
      <label>Caduca <input type="date" bind:value={expiresAt} /></label>
    </div>

    <input type="text" placeholder="Dónde está (Ej. Baño, cocina)" aria-label="Dónde está" bind:value={location} />
    <textarea rows="2" placeholder="Notas (opcional)" aria-label="Notas (opcional)" bind:value={notes}></textarea>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if existing}
        <button type="button" class="danger" onclick={remove} disabled={busy} aria-label="Eliminar elemento"><Icon name="trash" size={15} /></button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{existing ? 'Guardar' : 'Añadir al botiquín'}</button>
    </div>
  </form>
</div>

<style>
.uses-field {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
}

.uses-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  font-size: 0.85rem;
  color: var(--muted);
}

.ai-btn {
  border: 1px solid var(--border);
  background: var(--surface-2);
  color: var(--text);
  border-radius: 999px;
  padding: 0.25rem 0.6rem;
  font-size: 0.78rem;
  cursor: pointer;
}

.ai-btn:disabled {
  opacity: 0.6;
  cursor: default;
}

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
  width: min(480px, 100%);
  max-height: 90dvh;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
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

.kind-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
}

.kind-chip {
  border: 1px solid var(--border);
  background: var(--surface-2);
  color: var(--muted);
  border-radius: 999px;
  padding: 0.3rem 0.7rem;
  font-size: 0.8rem;
  cursor: pointer;
}

.kind-chip.active {
  background: var(--primary);
  border-color: var(--primary);
  color: var(--on-primary);
}

.photo-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  border-bottom: 1px solid var(--border);
  padding-bottom: 0.7rem;
}

.photo-preview,
.photo-empty {
  position: relative;
  width: 92px;
  height: 92px;
  border-radius: var(--radius);
  border: 1px dashed var(--border);
  background: var(--bg);
  flex-shrink: 0;
  display: grid;
  place-items: center;
  color: var(--muted);
  overflow: hidden;
}

.photo-preview {
  border-style: solid;
}

.preview-zoom {
  width: 100%;
  height: 100%;
  padding: 0;
  border: 0;
  background: none;
  cursor: zoom-in;
}

.preview-zoom img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.remove-photo {
  position: absolute;
  top: 0.3rem;
  right: 0.3rem;
  width: 24px;
  height: 24px;
  padding: 0;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.photo-actions {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
  min-width: 0;
}

.photos-title {
  font-size: 0.85rem;
  font-weight: 600;
}

.photo-buttons {
  display: flex;
  gap: 0.4rem;
  flex-wrap: wrap;
}

.photo-buttons button {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  font-size: 0.82rem;
  padding: 0.35rem 0.6rem;
}

.hint {
  margin: 0;
  font-size: 0.8rem;
  color: var(--muted);
}

.error {
  margin: 0;
  color: #ef4444;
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

@media (max-width: 480px) {
  .overlay {
    padding: 0.5rem;
  }

  .modal {
    padding: 1rem;
    max-height: 92dvh;
  }
}
</style>
