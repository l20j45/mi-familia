<script>
  import { backguard } from '../lib/backguard.js';
  import { api } from '../lib/api.svelte.js';
  import { tempId, isTemp } from '../lib/optimistic.js';

  let { contact, onclose } = $props();

  // svelte-ignore state_referenced_locally
  let name = $state(contact?.name ?? '');
  // svelte-ignore state_referenced_locally
  let relation = $state(contact?.relation ?? '');
  // svelte-ignore state_referenced_locally
  let phone = $state(contact?.phone ?? '');
  // svelte-ignore state_referenced_locally
  let email = $state(contact?.email ?? '');
  // svelte-ignore state_referenced_locally
  let address = $state(contact?.address ?? '');
  // svelte-ignore state_referenced_locally
  let notes = $state(contact?.notes ?? '');
  let error = $state('');
  let busy = $state(false);

  function save(e) {
    e.preventDefault();
    if (!name.trim()) return;
    error = '';
    if (contact?.id && isTemp(contact.id)) {
      error = 'Espera un momento: guardando el contacto…';
      return;
    }
    const body = {
      name: name.trim(),
      relation: relation.trim(),
      phone: phone.trim(),
      email: email.trim(),
      address: address.trim(),
      notes: notes.trim(),
    };
    const created = !contact?.id;
    // Optimista: el modal se cierra ya y la fila aparece en la lista
    const optimistic = { ...(contact ?? {}), id: contact?.id ?? tempId('contact'), ...body };
    const pending = created
      ? api.post('/api/contacts', body)
      : api.patch(`/api/contacts/${contact.id}`, body);
    onclose(optimistic, { created, pending });
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{contact?.id ? 'Editar contacto' : 'Nuevo contacto'}</h3>

    <input type="text" placeholder="Nombre" aria-label="Nombre" bind:value={name} required />
    <input type="text" placeholder="Relación (abuela, canguro, pediatra…)" aria-label="Relación (abuela, canguro, pediatra…)" bind:value={relation} />
    <input type="tel" placeholder="Teléfono" aria-label="Teléfono" bind:value={phone} />
    <input type="email" placeholder="Email" aria-label="Email" bind:value={email} />
    <input type="text" placeholder="Dirección" aria-label="Dirección" bind:value={address} />
    <textarea rows="2" placeholder="Notas" aria-label="Notas" bind:value={notes}></textarea>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{contact?.id ? 'Guardar' : 'Crear'}</button>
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
    width: min(420px, 100%);
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }

  h3 {
    margin: 0;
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
