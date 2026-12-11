<script>
  import { api } from '../lib/api.svelte.js';

  let { entry, memberId, members = [], onclose } = $props();

  const KINDS = [
    { key: 'alergia', label: '🚨 Alergia' },
    { key: 'condicion', label: '🩺 Condición' },
    { key: 'medicacion', label: '💊 Medicación' },
    { key: 'vacuna', label: '💉 Vacuna' },
    { key: 'nota', label: '📝 Nota' },
  ];

  let memberIdSel = $state(entry?.member_id ?? memberId ?? (members[0]?.id ?? ''));
  let kind = $state(entry?.kind ?? 'nota');
  let title = $state(entry?.title ?? '');
  let detail = $state(entry?.detail ?? '');
  let day = $state(entry?.day ?? '');
  let dose = $state(entry?.dose ?? '');
  let frequency = $state(entry?.frequency ?? '');
  let endDate = $state(entry?.end_date ?? '');
  let error = $state('');
  let busy = $state(false);

  const showMedFields = $derived(kind === 'medicacion' || kind === 'vacuna');

  async function save(e) {
    e.preventDefault();
    error = '';
    busy = true;
    try {
      const body = {
        member_id: Number(memberIdSel),
        kind,
        title: title.trim(),
        detail: detail.trim(),
        day: day || null,
        dose: showMedFields ? dose.trim() : '',
        frequency: showMedFields ? frequency.trim() : '',
        end_date: showMedFields ? endDate || null : null,
      };
      if (entry?.id) {
        await api.patch(`/api/medical/records/${entry.id}`, body);
      } else {
        await api.post('/api/medical/records', body);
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
      await api.del(`/api/medical/records/${entry.id}`);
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
    <h3>{entry?.id ? 'Editar entrada' : 'Nueva entrada del expediente'}</h3>

    <label>
      ¿De quién?
      <select bind:value={memberIdSel}>
        {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
      </select>
    </label>

    <label>
      Tipo
      <select bind:value={kind}>
        {#each KINDS as k (k.key)}<option value={k.key}>{k.label}</option>{/each}
      </select>
    </label>

    <input type="text" placeholder="Título (Ej. Penicilina, Asma leve)" aria-label="Título (Ej. Penicilina, Asma leve)" bind:value={title} required />
    <textarea rows="2" placeholder="Detalles (reacción, indicaciones, notas…)" aria-label="Detalles (reacción, indicaciones, notas…)" bind:value={detail}></textarea>

    {#if showMedFields}
      <div class="row">
        <label>
          Dosis
          <input type="text" placeholder="Ej. 500 mg" aria-label="Ej. 500 mg" bind:value={dose} />
        </label>
        <label>
          Pauta
          <input type="text" placeholder="Ej. cada 8 h" aria-label="Ej. cada 8 h" bind:value={frequency} />
        </label>
      </div>
      <label>
        {kind === 'vacuna' ? 'Próxima dosis (opcional)' : 'Fin del tratamiento (opcional)'}
        <input type="date" bind:value={endDate} />
      </label>
    {/if}

    <label>
      Fecha (opcional)
      <input type="date" bind:value={day} />
    </label>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if entry?.id}
        <button type="button" class="danger" onclick={remove} disabled={busy}>🗑️</button>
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
    width: min(440px, 100%);
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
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
</style>
