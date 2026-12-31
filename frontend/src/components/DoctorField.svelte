<script>
  import { api } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import Icon from './Icon.svelte';

  let {
    value = $bindable(''),
    place = $bindable(''),
    label = 'Doctor/a (opcional)',
    placeholder = 'Doctor/a (opcional)',
    ariaLabel = 'Doctor/a (opcional)',
    relation = 'Médico',
  } = $props();

  const listId = $props.id();
  let contacts = $state([]);
  let saving = $state(false);
  let error = $state('');
  let savedNotice = $state('');

  const trimmed = $derived((value ?? '').trim());
  const matched = $derived(
    contacts.find((c) => (c.name ?? '').trim().toLowerCase() === trimmed.toLowerCase())
  );
  const doctorContacts = $derived(
    [...contacts].sort((a, b) => {
      const score = (c) =>
        /m[eé]dic|doctor|pediatr|dentist|salud|cl[ií]nic|hospital|laborator/i.test(
          `${c.relation ?? ''} ${c.name ?? ''}`
        )
          ? 0
          : 1;
      return score(a) - score(b) || (a.name ?? '').localeCompare(b.name ?? '', 'es');
    })
  );

  async function loadContacts() {
    try {
      const data = await api.get('/api/contacts', { silent: true });
      if (Array.isArray(data)) contacts = data;
    } catch {
      /* sin red o sin permiso: se puede escribir el nombre a mano */
    }
  }

  $effect(() => {
    loadContacts();
    const off = on('*', (m) => {
      if (!m.type.startsWith('contact.')) return;
      if (m.type === 'contact.deleted') {
        contacts = contacts.filter((c) => c.id !== m.payload?.id);
        return;
      }
      const row = m.payload;
      if (!row || row.id == null) return;
      const i = contacts.findIndex((c) => c.id === row.id);
      contacts = i === -1 ? [...contacts, row] : contacts.map((c) => (c.id === row.id ? row : c));
    });
    return off;
  });

  function onInput() {
    savedNotice = '';
    error = '';
  }

  function syncPlace() {
    if (place == null) return;
    if (!matched?.address || String(place).trim()) return;
    place = matched.address;
  }

  function pickContact(e) {
    const id = Number(e.currentTarget.value);
    e.currentTarget.value = '';
    if (!id) return;
    const c = contacts.find((x) => x.id === id);
    if (!c) return;
    value = c.name;
    if (place != null && !String(place).trim() && c.address) place = c.address;
    savedNotice = '';
    error = '';
  }

  async function saveContact() {
    if (!trimmed) return;
    saving = true;
    error = '';
    savedNotice = '';
    try {
      const data = await api.post('/api/contacts', {
        name: trimmed,
        relation,
        phone: '',
        email: '',
        address: place ? String(place).trim() : '',
        notes: '',
      });
      if (data?.id != null) {
        const i = contacts.findIndex((c) => c.id === data.id);
        contacts = i === -1 ? [...contacts, data] : contacts.map((c) => (c.id === data.id ? data : c));
      }
      savedNotice = `«${trimmed}» guardado en contactos.`;
    } catch (err) {
      error = err.message || 'No se pudo guardar en contactos.';
    } finally {
      saving = false;
    }
  }
</script>

<div class="doctor-field">
  <label>
    {label}
    <input
      type="text"
      {placeholder}
      aria-label={ariaLabel}
      list={listId}
      bind:value
      oninput={onInput}
      onchange={syncPlace}
    />
  </label>
  <datalist id={listId}>
    {#each doctorContacts as c (c.id)}
      <option value={c.name}>{c.relation}</option>
    {/each}
  </datalist>

  {#if doctorContacts.length || (trimmed && !matched)}
    <div class="doctor-tools">
      {#if doctorContacts.length}
        <select aria-label="Usar contacto registrado" onchange={pickContact}>
          <option value="">Usar contacto registrado…</option>
          {#each doctorContacts as c (c.id)}
            <option value={c.id}>{c.name}{c.relation ? ` · ${c.relation}` : ''}</option>
          {/each}
        </select>
      {/if}
      {#if trimmed && !matched}
        <button type="button" class="save-contact" onclick={saveContact} disabled={saving}>
          <Icon name="contact" size={13} /> {saving ? 'Guardando…' : 'Guardar en contactos'}
        </button>
      {/if}
    </div>
  {/if}
  {#if savedNotice}<p class="hint" role="status">{savedNotice}</p>{/if}
  {#if error}<p class="error">{error}</p>{/if}
</div>

<style>
  .doctor-field {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  .doctor-tools {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
    align-items: center;
  }

  .doctor-tools select {
    flex: 1;
    min-width: 150px;
    font-size: 0.82rem;
    padding: 0.35rem 0.55rem;
  }

  .save-contact {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    font-size: 0.78rem;
    padding: 0.35rem 0.6rem;
  }

  .hint {
    margin: 0;
    font-size: 0.78rem;
    color: var(--primary);
  }

  .error {
    margin: 0;
    font-size: 0.8rem;
  }
</style>
