<script>
  import { api } from '../lib/api.svelte.js';

  let { appt, members = [], onclose } = $props();

  let memberId = $state(appt?.member_id ?? (members[0]?.id ?? ''));
  let title = $state(appt?.title ?? '');
  let doctor = $state(appt?.doctor ?? '');
  let place = $state(appt?.place ?? '');
  let day = $state(appt ? appt.at.slice(0, 10) : new Date().toISOString().slice(0, 10));
  let time = $state(appt ? appt.at.slice(11, 16) : '10:00');
  let notes = $state(appt?.notes ?? '');
  let error = $state('');
  let busy = $state(false);

  async function save(e) {
    e.preventDefault();
    error = '';
    if (!title.trim() || !memberId) {
      error = 'Elige la persona y el motivo de la cita.';
      return;
    }
    busy = true;
    try {
      const body = {
        member_id: Number(memberId),
        title: title.trim(),
        doctor: doctor.trim(),
        place: place.trim(),
        at: `${day}T${time}`,
        status: appt?.status ?? 'scheduled',
        notes: notes.trim(),
      };
      if (appt?.id) {
        await api.patch(`/api/medical/appointments/${appt.id}`, body);
      } else {
        await api.post('/api/medical/appointments', body);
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
      await api.del(`/api/medical/appointments/${appt.id}`);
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
    <h3>{appt?.id ? 'Editar cita' : 'Nueva cita médica'}</h3>

    <label>
      ¿Quién va?
      <select bind:value={memberId}>
        {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
      </select>
    </label>

    <input type="text" placeholder="Motivo (Ej. Pediatría, Analítica, Dentista)" aria-label="Motivo (Ej. Pediatría, Analítica, Dentista)" bind:value={title} required />

    <div class="row">
      <label>Fecha <input type="date" bind:value={day} required /></label>
      <label>Hora <input type="time" bind:value={time} required /></label>
    </div>

    <input type="text" placeholder="Doctor/a (opcional)" aria-label="Doctor/a (opcional)" bind:value={doctor} />
    <input type="text" placeholder="Lugar (opcional)" aria-label="Lugar (opcional)" bind:value={place} />
    <textarea rows="2" placeholder="Notas (síntomas, indicaciones…)" aria-label="Notas (síntomas, indicaciones…)" bind:value={notes}></textarea>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if appt?.id}
        <button type="button" class="danger" onclick={remove} disabled={busy}>🗑️</button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{appt?.id ? 'Guardar' : 'Crear cita'}</button>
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
    width: min(440px, 100%);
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

  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .spacer {
    flex: 1;
  }
</style>
