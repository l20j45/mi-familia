<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
  import { api, session, mediaUrl } from '../lib/api.svelte.js';
  import { tempId, isTemp } from '../lib/optimistic.js';
  import { prepareImage } from '../lib/image.js';
  import PrivacyToggle from './PrivacyToggle.svelte';
  import DoctorField from './DoctorField.svelte';
  import { openPhotos } from '../lib/photoZoom.svelte.js';

  let {
    followup = null,
    members = [],
    defaultMemberId = null,
    onclose,
    onsave = null,
    onremove = null,
    onupdated = null,
    onopencalendar = null,
  } = $props();

  // Un seguimiento recién creado puede seguir con id temporal.
  const existing = $derived(!!followup?.id && !isTemp(followup.id));
  const canChangePrivacy = $derived(
    !existing || followup?.created_by == null || followup.created_by === session.member?.id
  );
  const today = new Date().toISOString().slice(0, 10);

  const KIND_OPTIONS = [
    { key: 'consulta', label: 'Consulta' },
    { key: 'receta', label: 'Receta' },
    { key: 'tratamiento', label: 'Tratamiento' },
    { key: 'control', label: 'Control' },
    { key: 'otro', label: 'Otro' },
  ];

  const STATUS_OPTIONS = [
    { key: 'pending', label: 'Pendiente' },
    { key: 'done', label: 'Asistido' },
    { key: 'missed', label: 'No asistido' },
    { key: 'rescheduled', label: 'Reagendado' },
    { key: 'cancelled', label: 'Cancelado' },
  ];

  // svelte-ignore state_referenced_locally
  let memberId = $state(followup?.member_id ?? defaultMemberId ?? members[0]?.id ?? '');
  // svelte-ignore state_referenced_locally
  let kind = $state(followup?.kind ?? 'consulta');
  // svelte-ignore state_referenced_locally
  let title = $state(followup?.title ?? '');
  // svelte-ignore state_referenced_locally
  let doctor = $state(followup?.doctor ?? '');
  // svelte-ignore state_referenced_locally
  let place = $state(followup?.place ?? '');
  // svelte-ignore state_referenced_locally
  let day = $state(followup?.day ?? today);
  // svelte-ignore state_referenced_locally
  let nextDate = $state(followup?.next_date ?? '');
  // svelte-ignore state_referenced_locally
  let status = $state(followup?.status ?? 'pending');
  // svelte-ignore state_referenced_locally
  let notes = $state(followup?.notes ?? '');
  // svelte-ignore state_referenced_locally
  let priv = $state(!!followup?.private);
  // svelte-ignore state_referenced_locally
  let showOnWall = $state(!!followup?.show_on_wall);
  let error = $state('');
  let busy = $state(false);
  // svelte-ignore state_referenced_locally
  let photos = $state([...(followup?.photos ?? [])]);
  let pendingPhotos = $state([]);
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

  function syncParent(data) {
    if (data && data.id != null) onupdated?.(data);
  }

  function openFollowupPhotos(list, index = 0) {
    openPhotos(
      list.map((p) => ({
        src: typeof p.url === 'string' ? mediaUrl(p.url) : p.preview || p.url || '',
        alt: p.caption || 'Foto del seguimiento',
      })),
      index
    );
  }

  async function onFilesChange(e) {
    const files = Array.from(e.target.files ?? []);
    e.target.value = '';
    if (!files.length) return;
    error = '';
    if (!existing) {
      for (const file of files) {
        const ready = await prepareImage(file, { maxSide: 1600 });
        pendingPhotos.push({
          key: tempId('photo'),
          file: ready,
          preview: URL.createObjectURL(ready),
          caption: '',
        });
      }
      return;
    }
    busy = true;
    try {
      for (const file of files) {
        const ready = await prepareImage(file, { maxSide: 1600 });
        const form = new FormData();
        form.append('file', ready);
        form.append('caption', '');
        const data = await api.postForm(`/api/medical/followups/${followup.id}/photos`, form);
        if (!data?.queued) {
          photos = data.photos ?? [];
          syncParent(data);
        }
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
      const data = await api.patch(`/api/medical/followup-photos/${photo.id}`, { caption: trimmed });
      photos = data.photos ?? photos;
      syncParent(data);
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
      const data = await api.del(`/api/medical/followup-photos/${photo.id}`);
      photos = data.photos ?? photos;
      syncParent(data);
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

  async function save(e) {
    e.preventDefault();
    error = '';
    if (!title.trim() || !memberId) {
      error = 'Elige la persona y escribe un título.';
      return;
    }
    if (status === 'rescheduled' && !nextDate) {
      error = 'Añade la nueva fecha de la cita reagendada.';
      return;
    }
    const body = {
      member_id: Number(memberId),
      kind,
      title: title.trim(),
      doctor: doctor.trim(),
      place: place.trim(),
      day: day || today,
      notes: notes.trim(),
      next_date: nextDate || null,
      status,
      private: priv,
      show_on_wall: showOnWall && !priv,
    };
    const pending = pendingPhotos.map((p) => ({ file: p.file, caption: (p.caption ?? '').trim() }));
    // Con el padre al mando el modal se cierra ya; la petición viaja por detrás.
    if (onsave) {
      onsave(body, existing ? followup : null, pending);
      onclose();
      return;
    }
    busy = true;
    try {
      let saved;
      if (existing) {
        saved = await api.patch(`/api/medical/followups/${followup.id}`, body);
      } else {
        saved = await api.post('/api/medical/followups', body);
        for (const p of pending) {
          const form = new FormData();
          form.append('file', p.file);
          form.append('caption', p.caption);
          const updated = await api.postForm(`/api/medical/followups/${saved.id}/photos`, form);
          if (!updated?.queued) saved = updated;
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
      onremove(followup);
      onclose();
      return;
    }
    busy = true;
    try {
      await api.del(`/api/medical/followups/${followup.id}`);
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
    <h3>{existing ? 'Editar seguimiento' : 'Nuevo seguimiento'}</h3>

    <label>
      ¿Quién?
      <select bind:value={memberId}>
        {#each members as m (m.id)}<option value={m.id}>{m.name}{m.last_name ? ` ${m.last_name}` : ''}</option>{/each}
      </select>
    </label>

    <div class="kind-row" role="group" aria-label="Tipo de seguimiento">
      {#each KIND_OPTIONS as k (k.key)}
        <button
          type="button"
          class="kind-chip"
          class:active={kind === k.key}
          onclick={() => (kind = k.key)}
          aria-pressed={kind === k.key}
        >{k.label}</button>
      {/each}
    </div>

    <input
      type="text"
      placeholder="Título (Ej. Receta bariatra, Consulta nutriólogo)"
      aria-label="Título del seguimiento"
      bind:value={title}
      required
    />

    <DoctorField
      bind:value={doctor}
      bind:place={place}
      label="Profesional / centro (opcional)"
      placeholder="Profesional / centro (opcional)"
      ariaLabel="Profesional o centro (opcional)"
    />
    <input type="text" placeholder="Lugar (opcional)" aria-label="Lugar (opcional)" bind:value={place} />

    <div class="row">
      <label>Fecha de la consulta <input type="date" bind:value={day} required /></label>
      <label>Siguiente cita <input type="date" bind:value={nextDate} /></label>
    </div>

    <div class="status-field">
      <span class="field-label">¿Asististe?</span>
      <div class="status-row" role="group" aria-label="Estado del seguimiento">
        {#each STATUS_OPTIONS as st (st.key)}
          <button
            type="button"
            class="status-chip"
            class:active={status === st.key}
            onclick={() => (status = st.key)}
            aria-pressed={status === st.key}
          >{st.label}</button>
        {/each}
      </div>
      {#if status === 'rescheduled'}
        <small class="hint">Pon la nueva fecha en «Siguiente cita» para reagendar y actualizar el calendario.</small>
      {/if}
    </div>

    <textarea
      rows="3"
      placeholder="Notas de la consulta: indicaciones, dosis, qué te dijo…"
      aria-label="Notas de la consulta"
      bind:value={notes}
    ></textarea>

    <section class="visibility-box" aria-label="Privacidad y muro">
      <h4>Privacidad y muro</h4>
      <div class="visibility-row">
        <div>
          <strong>Privacidad</strong>
          <small>{priv ? 'Solo tú ves este seguimiento y sus fotos.' : 'Visible para toda la familia.'}</small>
        </div>
        <PrivacyToggle value={priv} onchange={(v) => (priv = v)} disabled={!canChangePrivacy} ariaLabel="Privacidad del seguimiento" />
      </div>
      {#if !canChangePrivacy}<p class="hint visibility-note">Solo quien lo creó puede cambiar su privacidad.</p>{/if}
      <div class="visibility-row" class:is-disabled={priv}>
        <div>
          <strong>Mostrar en el muro</strong>
          <small>{priv ? 'No disponible en elementos privados.' : showOnWall ? 'Aparecerá en el muro de Inicio para la familia.' : 'No aparece en el muro de Inicio.'}</small>
        </div>
        <input type="checkbox" bind:checked={showOnWall} disabled={priv} aria-label="Mostrar en el muro" />
      </div>
    </section>

    <div class="photos-section">
      <div class="photos-head">
        <span class="photos-title">Fotos de la receta o indicaciones</span>
        <button type="button" class="add-photo" onclick={pickFiles} disabled={busy}>
          <Icon name="camera" size={15} /> {busy ? 'Subiendo…' : 'Añadir foto'}
        </button>
        <input type="file" accept="image/*" multiple hidden bind:this={fileInput} onchange={onFilesChange} />
      </div>

      {#if existing}
        {#if photos.length === 0}
          <p class="hint">Añade fotos de la receta, indicaciones o resultados.</p>
        {:else}
          <div class="photo-grid">
            {#each photos as photo, i (photo.id)}
              <div class="photo-card">
                <button type="button" class="photo-zoom" onclick={() => openFollowupPhotos(photos, i)} title="Ver foto ampliada" aria-label="Ver foto ampliada">
                  <img src={mediaUrl(photo.url)} alt={photo.caption || 'Foto del seguimiento'} />
                </button>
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
          <p class="hint">Las fotos se subirán al crear el seguimiento.</p>
        {:else}
          <div class="photo-grid">
            {#each pendingPhotos as p, i (p.key)}
              <div class="photo-card">
                <button type="button" class="photo-zoom" onclick={() => openFollowupPhotos(pendingPhotos, i)} title="Ver foto ampliada" aria-label="Ver foto ampliada">
                  <img src={p.preview} alt="Vista previa de la foto" />
                </button>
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

    {#if followup?.calendar_event_id && onopencalendar}
      <p class="hint cal-hint">
        <Icon name="calendar" size={14} />
        Este seguimiento también está en el calendario.
        <button
          type="button"
          class="link"
          onclick={() => {
            const eventId = followup.calendar_event_id;
            onclose();
            onopencalendar(eventId);
          }}
        >Ver en calendario</button>
      </p>
    {/if}

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if existing}
        <button type="button" class="danger" onclick={remove} disabled={busy} aria-label="Eliminar seguimiento"><Icon name="trash" size={15} /></button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{existing ? 'Guardar' : 'Crear seguimiento'}</button>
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
  width: min(480px, 100%);
  max-height: 90dvh;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
}

.modal > * {
  flex-shrink: 0;
}

.modal textarea {
  min-height: 4.5rem;
  resize: vertical;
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

.status-field {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.field-label {
  font-size: 0.85rem;
}

.status-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
}

.status-chip {
  border: 1px solid var(--border);
  background: var(--surface-2);
  color: var(--muted);
  border-radius: 999px;
  padding: 0.35rem 0.75rem;
  font-size: 0.8rem;
  cursor: pointer;
}

.status-chip.active {
  background: var(--primary);
  border-color: var(--primary);
  color: var(--on-primary);
  font-weight: 600;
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

.cal-hint {
  display: flex;
  align-items: center;
  gap: 0.35rem;
  flex-wrap: wrap;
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

.photo-zoom {
  display: block;
  width: 100%;
  padding: 0;
  border: 0;
  background: none;
  cursor: zoom-in;
  border-radius: 6px;
}

.photo-zoom:hover img {
  box-shadow: 0 0 0 2px var(--primary);
}

.photo-card img {
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  border-radius: 6px;
  display: block;
  background: var(--bg);
  transition: box-shadow 0.15s ease;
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

  .photo-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
