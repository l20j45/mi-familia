<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
  import { api } from '../lib/api.svelte.js';
  import { isTemp } from '../lib/optimistic.js';
  import DoctorField from './DoctorField.svelte';

  let {
    pending = null,
    members = [],
    defaultMemberId = null,
    defaultKind = 'tema',
    onclose,
    onsave = null,
    onremove = null,
  } = $props();

  const existing = $derived(!!pending?.id && !isTemp(pending.id));

  // svelte-ignore state_referenced_locally
  let kind = $state(pending?.kind ?? defaultKind ?? 'tema');
  // svelte-ignore state_referenced_locally
  let memberId = $state(pending?.member_id ?? defaultMemberId ?? members[0]?.id ?? '');
  // svelte-ignore state_referenced_locally
  let title = $state(pending?.title ?? '');
  // svelte-ignore state_referenced_locally
  let doctor = $state(pending?.doctor ?? '');
  // svelte-ignore state_referenced_locally
  let place = $state(pending?.place ?? '');
  // svelte-ignore state_referenced_locally
  let notes = $state(pending?.notes ?? '');
  // svelte-ignore state_referenced_locally
  let done = $state(!!pending?.done);
  let error = $state('');
  let busy = $state(false);

  async function save(e) {
    e.preventDefault();
    error = '';
    if (!title.trim()) {
      error = 'Escribe el título o la pregunta.';
      return;
    }
    if (!memberId) {
      error = 'Elige la persona.';
      return;
    }
    const body = {
      member_id: Number(memberId),
      kind,
      title: title.trim(),
      doctor: kind === 'cita' ? doctor.trim() : '',
      place: kind === 'cita' ? place.trim() : '',
      notes: notes.trim(),
      done,
    };
    if (onsave) {
      onsave(body, existing ? pending : null);
      onclose();
      return;
    }
    busy = true;
    try {
      if (existing) await api.patch(`/api/medical/pending/${pending.id}`, body);
      else await api.post('/api/medical/pending', body);
      onclose();
    } catch (err) {
      error = err.message;
      busy = false;
    }
  }

  function remove() {
    if (!existing) return;
    onremove?.(pending);
    onclose();
  }

  function autofocus(node) {
    node.focus();
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{existing ? 'Editar pendiente' : 'Nuevo pendiente médico'}</h3>

    <div class="kind-row" role="group" aria-label="Tipo de pendiente">
      <button type="button" class="kind-chip" class:active={kind === 'cita'} onclick={() => (kind = 'cita')}>
        <Icon name="calendar" size={14} /> Cita pendiente sin fecha
      </button>
      <button type="button" class="kind-chip" class:active={kind === 'tema'} onclick={() => (kind = 'tema')}>
        <Icon name="stethoscope" size={14} /> Tema médico
      </button>
    </div>

    <label>
      ¿Quién?
      <select bind:value={memberId}>
        {#each members as m (m.id)}<option value={m.id}>{m.name}{m.last_name ? ` ${m.last_name}` : ''}</option>{/each}
      </select>
    </label>

    <label>
      {kind === 'cita' ? 'Cita pendiente' : 'Tema o pregunta'}
      <input
        type="text"
        placeholder={kind === 'cita' ? 'Ej. Pedir cita con el dermatólogo' : 'Ej. ¿Es normal este dolor al caminar?'}
        aria-label={kind === 'cita' ? 'Título de la cita pendiente' : 'Tema médico pendiente'}
        bind:value={title}
        use:autofocus
        required
      />
    </label>

    {#if kind === 'cita'}
      <div class="row">
        <DoctorField
          bind:value={doctor}
          bind:place={place}
          placeholder="Ej. Dra. Pérez"
          ariaLabel="Doctor/a (opcional)"
        />
        <label>
          Lugar (opcional)
          <input type="text" placeholder="Ej. Clínica" aria-label="Lugar (opcional)" bind:value={place} />
        </label>
      </div>
    {/if}

    <label>
      {kind === 'cita' ? 'Notas (opcional)' : 'Detalles o lo que queremos preguntar'}
      <textarea rows="3" placeholder={kind === 'cita' ? 'Motivo, teléfono, a quién preguntar…' : 'Qué síntomas, desde cuándo, qué dudas queremos resolver…'} aria-label="Notas" bind:value={notes}></textarea>
    </label>

    <label class="done-row">
      <input type="checkbox" bind:checked={done} />
      <span>Ya resuelto / atendido</span>
    </label>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if existing}
        <button type="button" class="danger" onclick={remove} disabled={busy} aria-label="Eliminar pendiente"><Icon name="trash" size={15} /></button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{existing ? 'Guardar' : 'Añadir pendiente'}</button>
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

  .kind-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .kind-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--muted);
    border-radius: 999px;
    padding: 0.35rem 0.7rem;
    font-size: 0.8rem;
  }

  .kind-chip.active {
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

  .done-row {
    flex-direction: row;
    align-items: center;
    gap: 0.45rem;
    cursor: pointer;
  }

  .done-row input {
    width: 18px;
    height: 18px;
    min-width: 18px;
    margin: 0;
    accent-color: var(--primary);
  }

  .row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.6rem;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .spacer {
    flex: 1;
  }

  .error {
    margin: 0;
    color: #ef4444;
    font-size: 0.85rem;
  }

  @media (max-width: 420px) {
    .row {
      grid-template-columns: 1fr;
    }
  }
</style>
