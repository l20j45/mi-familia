<script>
  import { api } from '../lib/api.svelte.js';

  let { debt = null, members = [], onclose } = $props();

  const KINDS = [
    { key: 'familiar', label: '👨‍👩‍👧 Familiar' },
    { key: 'prestamo', label: '🏦 Préstamo' },
    { key: 'tarjeta', label: '💳 Tarjeta' },
    { key: 'servicio', label: '🧾 Servicio' },
  ];

  let kind = $state(debt?.kind ?? 'familiar');
  let debtorId = $state(debt?.debtor_id ?? '');
  let lenderId = $state(debt?.lender_id ?? '');
  let amount = $state(debt?.amount ?? '');
  let description = $state(debt?.description ?? '');
  let dueDate = $state(debt?.due_date ?? '');
  let notes = $state(debt?.notes ?? '');
  let error = $state('');
  let busy = $state(false);

  async function save(e) {
    e.preventDefault();
    error = '';
    const value = parseFloat(String(amount).replace(',', '.'));
    if (!debtorId || !lenderId) {
      error = 'Elige quién debe y quién pagó.';
      return;
    }
    if (Number(debtorId) === Number(lenderId)) {
      error = 'El deudor y el prestamista no pueden ser la misma persona.';
      return;
    }
    if (!value || value <= 0) {
      error = 'Pon un importe válido.';
      return;
    }
    busy = true;
    try {
      if (debt?.id) {
        await api.patch(`/api/debts/${debt.id}`, {
          description: description.trim(),
          kind,
          notes: notes.trim(),
          due_date: dueDate || null,
          amount: value,
        });
      } else {
        await api.post('/api/debts', {
          lender_id: Number(lenderId),
          debtor_id: Number(debtorId),
          amount: value,
          description: description.trim(),
          kind,
          notes: notes.trim(),
          due_date: dueDate || null,
        });
      }
      onclose();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function remove() {
    if (!confirm('¿Eliminar esta deuda y todos sus abonos?')) return;
    busy = true;
    try {
      await api.del(`/api/debts/${debt.id}`);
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
    <h3>{debt?.id ? 'Editar deuda' : 'Nueva deuda'}</h3>

    <label>
      Tipo
      <select bind:value={kind}>
        {#each KINDS as k (k.key)}<option value={k.key}>{k.label}</option>{/each}
      </select>
    </label>

    {#if !debt?.id}
      <div class="row">
        <label>
          ¿Quién debe?
          <select bind:value={debtorId} required>
            <option value="">—</option>
            {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
          </select>
        </label>
        <label>
          ¿Quién pagó?
          <select bind:value={lenderId} required>
            <option value="">—</option>
            {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
          </select>
        </label>
      </div>
    {/if}

    <div class="row">
      <label>
        Importe total
        <input type="text" inputmode="decimal" placeholder="0,00" aria-label="0,00" bind:value={amount} required />
      </label>
      <label>
        Vence (opcional)
        <input type="date" bind:value={dueDate} />
      </label>
    </div>

    <input type="text" placeholder="Concepto (Ej. Cena, gasolina, regalo)" aria-label="Concepto (Ej. Cena, gasolina, regalo)" bind:value={description} />
    <textarea rows="2" placeholder="Notas: condiciones, cuotas acordadas…" aria-label="Notas: condiciones, cuotas acordadas…" bind:value={notes}></textarea>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if debt?.id}
        <button type="button" class="danger" onclick={remove} disabled={busy}>🗑️</button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{debt?.id ? 'Guardar' : 'Añadir'}</button>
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
    width: min(460px, 100%);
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
