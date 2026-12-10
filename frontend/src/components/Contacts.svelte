<script>
  import { api } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import ContactModal from './ContactModal.svelte';

  let { shared = null } = $props();

  let contacts = $state([]);
  let editing = $state(null); // contact object or {} for new
  let error = $state('');

  // Contacto compartido desde Android (Share Target): abrir el modal prellenado.
  $effect(() => {
    if (shared) {
      editing = parseShared(shared);
    }
  });

  function parseShared(data) {
    let name = '', phone = '', email = '', notes = '';
    if (data.vcard) {
      const lines = data.vcard.split(/\r?\n/);
      const first = (prefix) => {
        const line = lines.find((x) => new RegExp('^' + prefix, 'i').test(x));
        return line ? line.split(':').slice(1).join(':').trim() : '';
      };
      name = first('FN') || first('N').split(';').filter(Boolean)[0];
      phone = first('TEL');
      email = first('EMAIL');
      const org = first('ORG');
      const bday = first('BDAY');
      notes = [
        org && `Organización: ${org}`,
        bday && `Cumpleaños: ${bday}`,
        data.title && `Compartido: ${data.title}`,
        data.text,
        data.url,
      ].filter(Boolean).join('\n');
    } else {
      const blob = [data.text, data.url].filter(Boolean).join(' ').trim();
      const telMatch = blob.match(/(\+?[\d][\d\s().-]{6,}\d)/);
      const emailMatch = blob.match(/[\w.+-]+@[\w-]+\.[\w.]+/);
      phone = telMatch ? telMatch[1].trim() : '';
      email = emailMatch ? emailMatch[0] : '';
      let name = (data.title || '').trim();
      if (!name && email) name = blob.replace(email, '').trim().slice(0, 60);
      if (!name && phone) name = phone;
      notes = blob;
      return { name, relation: '', phone, email, address: '', notes };
    }
    return { name, relation: '', phone, email, address: '', notes };
  }

  async function load() {
    try {
      contacts = await api.get('/api/contacts');
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type.startsWith('contact.')) load();
    });
    return off;
  });

  async function remove(contact) {
    if (!confirm(`¿Eliminar el contacto "${contact.name}"?`)) return;
    error = '';
    try {
      await api.del(`/api/contacts/${contact.id}`);
    } catch (err) {
      error = err.message;
    }
  }
</script>

<div class="contacts">
  <div class="toolbar">
    <h2>☎️ Contactos importantes</h2>
    <span class="spacer"></span>
    <button class="primary" onclick={() => (editing = {})}>+ Contacto</button>
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  <div class="grid">
    {#each contacts as c (c.id)}
      <div class="card">
        <header>
          <strong>{c.name}</strong>
          {#if c.relation}<span class="relation">{c.relation}</span>{/if}
        </header>
        {#if c.phone}
          <a class="row" href={`tel:${c.phone}`}>📞 {c.phone}</a>
        {/if}
        {#if c.email}
          <a class="row" href={`mailto:${c.email}`}>✉️ {c.email}</a>
        {/if}
        {#if c.address}<span class="row muted">📍 {c.address}</span>{/if}
        {#if c.notes}<span class="row muted">📝 {c.notes}</span>{/if}
        <footer>
          <button class="ghost" onclick={() => (editing = c)}>✏️ Editar</button>
          <button class="ghost danger" onclick={() => remove(c)}>🗑️</button>
        </footer>
      </div>
    {:else}
      <p class="empty">Añade a los abuelos, el canguro, el cole, el médico…</p>
    {/each}
  </div>
</div>

{#if editing}
  <ContactModal contact={editing} onclose={() => (editing = null)} />
{/if}

<style>
  .contacts {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 900px;
  }

  .toolbar {
    display: flex;
    align-items: center;
  }

  .toolbar h2 {
    margin: 0;
    font-size: 1.1rem;
  }

  .spacer {
    flex: 1;
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
    gap: 0.75rem;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    padding: 0.9rem 1rem;
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  header {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .relation {
    font-size: 0.7rem;
    background: var(--bg);
    color: var(--muted);
    padding: 0.15rem 0.5rem;
    border-radius: 999px;
  }

  .row {
    font-size: 0.9rem;
    color: var(--text);
    text-decoration: none;
  }

  a.row:hover {
    text-decoration: underline;
  }

  .muted {
    color: var(--muted);
  }

  footer {
    display: flex;
    gap: 0.4rem;
    margin-top: 0.25rem;
  }

  .empty {
    color: var(--muted);
  }
</style>
