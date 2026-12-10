<script>
  import { api, session } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';

  let docs = $state([]);
  let fileInput = $state(null);
  let folder = $state('General');
  let uploading = $state(false);
  let error = $state('');
  let newFolder = $state('');

  const folders = $derived([...new Set(docs.map((d) => d.folder))].sort());
  const visible = $derived(docs.filter((d) => d.folder === folder));

  async function load() {
    try {
      docs = await api.get('/api/documents');
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type.startsWith('document.')) load();
    });
    return off;
  });

  async function upload(e) {
    const files = Array.from(e.currentTarget.files ?? []);
    e.currentTarget.value = '';
    if (!files.length) return;
    uploading = true;
    error = '';
    try {
      for (const file of files) {
        const form = new FormData();
        form.append('file', file);
        form.append('folder', folder);
        const res = await fetch('/api/documents', {
          method: 'POST',
          headers: { Authorization: `Bearer ${session.token}` },
          body: form,
        });
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.detail ?? `Error subiendo ${file.name}`);
        }
      }
    } catch (err) {
      error = err.message;
    } finally {
      uploading = false;
    }
  }

  async function remove(doc) {
    if (!confirm(`¿Eliminar "${doc.original_name}"?`)) return;
    try {
      await api.del(`/api/documents/${doc.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  function fmtDate(iso) {
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
  }

  function icon(name) {
    const ext = name.split('.').pop().toLowerCase();
    if (['pdf'].includes(ext)) return '📕';
    if (['doc', 'docx', 'odt', 'rtf', 'txt'].includes(ext)) return '📘';
    if (['xls', 'xlsx', 'ods', 'csv'].includes(ext)) return '📗';
    if (['jpg', 'jpeg', 'png', 'gif', 'webp', 'heic'].includes(ext)) return '🖼️';
    if (['zip', 'rar', '7z'].includes(ext)) return '🗜️';
    return '📄';
  }
</script>

<div class="docs">
  <div class="toolbar">
    <h2>📁 Documentos</h2>
    <span class="spacer"></span>
    {#if uploading}<span class="muted">Subiendo…</span>{/if}
    <a class="papra" href="https://documentos.l20j45.us" target="_blank" rel="noreferrer" title="Archivo con OCR (Papra)">
      🗂️ Papra
    </a>
    <input type="text" class="folder-input" placeholder="Carpeta" bind:value={folder} list="folder-list" />
    <datalist id="folder-list">
      {#each folders as f}<option value={f} />{/each}
    </datalist>
    <button class="primary" onclick={() => fileInput.click()} disabled={uploading}>+ Subir</button>
    <input
      type="file"
      multiple
      hidden
      bind:this={fileInput}
      onchange={upload}
    />
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  <div class="tabs">
    {#each folders as f (f)}
      <button class:active={f === folder} onclick={() => (folder = f)}>{f}</button>
    {:else}
      <span class="empty">Sin documentos todavía. Sube el primero (informes, recibos, papeles del colegio…)</span>
    {/each}
  </div>

  <div class="list">
    {#each visible as doc (doc.id)}
      <div class="doc">
        <span class="icon">{icon(doc.original_name)}</span>
        <a href={doc.url} target="_blank" rel="noreferrer" class="name">{doc.original_name}</a>
        <small class="meta">{fmtDate(doc.created_at)} · {doc.member_name}</small>
        <button class="ghost danger" onclick={() => remove(doc)}>🗑️</button>
      </div>
    {:else}
      {#if folders.length}
        <p class="empty">Carpeta vacía.</p>
      {/if}
    {/each}
  </div>
</div>

<style>
  .docs {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 760px;
  }

  .toolbar {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .toolbar h2 {
    margin: 0;
    font-size: 1.1rem;
  }

  .spacer {
    flex: 1;
  }

  .muted {
    color: var(--muted);
    font-size: 0.85rem;
  }

  .papra {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.45rem 0.8rem;
    color: var(--text);
    text-decoration: none;
    font-size: 0.9rem;
  }

  .papra:hover {
    background: var(--surface-2);
    border-color: var(--primary);
  }

  .folder-input {
    width: 10rem;
  }

  .tabs {
    display: flex;
    gap: 0.35rem;
    flex-wrap: wrap;
  }

  .tabs button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: #fff;
  }

  .list {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    display: flex;
    flex-direction: column;
  }

  .doc {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.55rem 0.75rem;
    border-bottom: 1px solid var(--border);
  }

  .doc:last-child {
    border-bottom: none;
  }

  .icon {
    font-size: 1.1rem;
  }

  .name {
    color: var(--text);
    text-decoration: none;
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .name:hover {
    text-decoration: underline;
  }

  .meta {
    color: var(--muted);
    white-space: nowrap;
  }

  .empty {
    color: var(--muted);
    font-size: 0.9rem;
  }
</style>
