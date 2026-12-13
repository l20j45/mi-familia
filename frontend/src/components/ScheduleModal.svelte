<script>
  import { backguard } from '../lib/backguard.js';
  import { api } from '../lib/api.svelte.js';

  let { entry = null, members = [], defaultDay = 0, onclose } = $props();

  const DAYS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'];
  const WEEKS = [
    { key: 'all', label: 'Todas las semanas' },
    { key: 'A', label: 'Semana A' },
    { key: 'B', label: 'Semana B' },
  ];

  let title = $state(entry?.title ?? '');
  let weekday = $state(entry?.weekday ?? defaultDay);
  let startTime = $state(entry?.start_time ?? '08:00');
  let endTime = $state(entry?.end_time ?? '');
  let week = $state(entry?.week ?? 'all');
  let memberId = $state(entry?.member_id ?? '');
  let place = $state(entry?.place ?? '');
  let notes = $state(entry?.notes ?? '');
  let error = $state('');
  let busy = $state(false);

  async function save(e) {
    e.preventDefault();
    error = '';
    if (!title.trim()) {
      error = 'Pon un título.';
      return;
    }
    busy = true;
    const body = {
      member_id: memberId ? Number(memberId) : null,
      week,
      weekday: Number(weekday),
      start_time: startTime || '08:00',
      end_time: endTime || '',
      title: title.trim(),
      place: place.trim(),
      notes: notes.trim(),
    };
    try {
      if (entry?.id) await api.patch(`/api/schedule/${entry.id}`, body);
      else await api.post('/api/schedule', body);
      onclose();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function remove() {
    if (!confirm(`¿Eliminar "${entry.title}" del horario?`)) return;
    busy = true;
    try {
      await api.del(`/api/schedule/${entry.id}`);
      onclose();
    } catch (err) {
      error = err.message;
      busy = false;
    }
  }
</script>

<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{entry?.id ? 'Editar bloque' : 'Nuevo bloque'}</h3>

    <input type="text" placeholder="Asignatura o actividad" bind:value={title} required />

    <div class="row">
      <label>
        Día
        <select bind:value={weekday}>
          {#each DAYS as d, i (d)}<option value={i}>{d}</option>{/each}
        </select>
      </label>
      <label>
        Semana
        <select bind:value={week}>
          {#each WEEKS as w (w.key)}<option value={w.key}>{w.label}</option>{/each}
        </select>
      </label>
    </div>

    <div class="row">
      <label>
        Empieza
        <input type="time" bind:value={startTime} />
      </label>
      <label>
        Termina
        <input type="time" bind:value={endTime} />
      </label>
    </div>

    <div class="row">
      <label>
        ¿De quién?
        <select bind:value={memberId}>
          <option value="">Todos</option>
          {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
        </select>
      </label>
      <label>
        Lugar
        <input type="text" placeholder="Aula, pista, casa…" bind:value={place} />
      </label>
    </div>

    <textarea rows="2" placeholder="Notas (material, profesor…)" bind:value={notes}></textarea>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if entry?.id}
        <button type="button" class="danger" onclick={remove} disabled={busy}>Eliminar</button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{entry?.id ? 'Guardar' : 'Añadir'}</button>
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
    width: min(480px, 100%);
    max-height: 90dvh;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  h3 {
    margin: 0;
    font-size: 1rem;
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

  .error {
    color: #ef4444;
    font-size: 0.88rem;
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
