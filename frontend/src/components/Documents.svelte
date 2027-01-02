<script>
  import Icon from './Icon.svelte';
  import DocumentModal from './DocumentModal.svelte';
  import { api, session } from '../lib/api.svelte.js';
  import { apiUrl } from '../lib/server.js';
  import { on, onReconnect } from '../lib/realtime.js';
  import { flushOutbox } from '../lib/outbox.svelte.js';
  import {
    tempId,
    reconcile,
    takeById,
    insertAt,
    patchById,
    isTemp,
  } from '../lib/optimistic.js';
  import {
    Upload,
    Search,
    RefreshCw,
    Tag,
    Trash2,
    X,
    Check,
    Loader2,
  } from 'lucide-svelte';

  let docs = $state([]);
  let fileInput = $state(null);
  let uploading = $state(false);
  let error = $state('');
  let query = $state('');
  let uploadTags = $state('');
  let activeTag = $state('');
  let status = $state(null); // { connected, url, organization, error? }
  let downloading = $state('');
  let selected = $state(null);
  let apiTags = $state([]);
  let uploadNotice = $state('');
  let noticeTimer = null;
  const uploadFiles = new Map();

  async function load() {
    try {
      const [data, st] = await Promise.all([
        api.get('/api/papra/documents'),
        api.get('/api/papra/status'),
      ]);
      status = st;
      // Conserva las filas que se están subiendo o esperan conexión.
      const pending = docs.filter((d) => d.subiendo || isTemp(d.id));
      const seen = new Set();
      const merged = [];
      for (const d of [...pending, ...data]) {
        if (!d || seen.has(d.id)) continue;
        seen.add(d.id);
        merged.push(d);
      }
      docs = merged;
    } catch {
      /* 401 handled globally */
    }
  }

  function applyEvent(type, payload) {
    if ((type === 'document.created' || type === 'document.updated') && payload?.id != null) {
      const doc = { ...payload, tags: payload.tags ?? ['family'] };
      const existing = docs.findIndex((d) => d.id === doc.id);
      if (existing !== -1) {
        docs = docs.map((d, i) => (i === existing ? { ...d, ...doc } : d));
        if (selected?.id === doc.id) selected = { ...selected, ...doc };
        return;
      }
      // Una subida propia encolada: sustituye su fila temporal por la real.
      const tmpIndex = docs.findIndex((d) => isTemp(d.id) && d.name === doc.name);
      if (tmpIndex !== -1) {
        const tmp = docs[tmpIndex];
        uploadFiles.delete(tmp.id);
        docs = docs.map((d, i) => (i === tmpIndex ? doc : d));
        return;
      }
      docs = [doc, ...docs];
    } else if (type === 'document.deleted' && payload?.id != null) {
      docs = docs.filter((d) => d.id !== payload.id);
      if (selected?.id === payload.id) selected = null;
    }
  }

  $effect(() => {
    load();
    api
      .get('/api/papra/tags', { silent: true })
      .then((list) => {
        apiTags = Array.isArray(list)
          ? list.map((t) => (typeof t === 'string' ? t : t?.name)).filter(Boolean)
          : [];
      })
      .catch(() => {});
    const off = on('*', (m) => applyEvent(m?.type ?? '', m?.payload ?? {}));
    const offReconnect = onReconnect(() => load());
    return () => {
      off();
      offReconnect();
      clearTimeout(noticeTimer);
    };
  });

  function showUploaded(name) {
    uploadNotice = `Documento subido: ${name}`;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => {
      uploadNotice = '';
    }, 4500);
  }

  async function processUpload(tmpId) {
    const file = uploadFiles.get(tmpId);
    const row = docs.find((d) => d.id === tmpId);
    if (!file || !row) return;
    const extraTags = (row.tags ?? [])
      .filter((t) => t && t.toLowerCase() !== 'family');
    patchById(docs, tmpId, {
      estado: 'Subiendo…',
      progress: 0,
      fallo: false,
      error: '',
      enCola: false,
    });
    const form = new FormData();
    form.append('file', file);
    for (const tag of extraTags) form.append('tag', tag);
    let lastPct = -1;
    try {
      const saved = await api.postForm('/api/papra/documents', form, {
        silent: true,
        onProgress: (ratio) => {
          const pct = Math.min(100, Math.max(0, Math.round(ratio * 100)));
          if (pct === lastPct) return;
          lastPct = pct;
          patchById(docs, tmpId, {
            progress: pct,
            estado: pct >= 100 ? 'Guardando en Papra…' : 'Subiendo…',
          });
        },
      });
      if (saved?.queued) {
        patchById(docs, tmpId, {
          estado: 'En cola sin conexión',
          progress: 0,
          enCola: true,
        });
        return;
      }
      uploadFiles.delete(tmpId);
      reconcile(docs, tmpId, saved);
      if (saved?.id != null) {
        patchById(docs, saved.id, {
          ...saved,
          subiendo: false,
          fallo: false,
          enCola: false,
          progress: 100,
          estado: '',
          error: '',
        });
      }
      showUploaded(saved?.name || file.name);
    } catch (err) {
      const dup =
        err?.status === 409 &&
        (err.data?.document ?? (err.data?.id && err.data?.name ? err.data : null));
      if (dup) {
        uploadFiles.delete(tmpId);
        reconcile(docs, tmpId, dup);
        if (dup.id != null) {
          patchById(docs, dup.id, {
            ...dup,
            subiendo: false,
            fallo: false,
            enCola: false,
            progress: 100,
            estado: '',
            error: '',
          });
        }
        showUploaded(dup.name || file.name);
        return;
      }
      patchById(docs, tmpId, {
        estado: 'Error',
        fallo: true,
        error: err?.message || 'No se pudo subir el documento',
        progress: 0,
      });
    }
  }

  async function upload(e) {
    const files = Array.from(e.currentTarget.files ?? []);
    e.currentTarget.value = '';
    if (!files.length) return;
    error = '';
    uploadNotice = '';
    const seen = new Set(['family']);
    const parsedTags = [];
    for (const raw of uploadTags.split(',')) {
      const name = raw.trim();
      if (!name) continue;
      if (name.length > 48) {
        error = 'Cada etiqueta puede tener como máximo 48 caracteres.';
        return;
      }
      const key = name.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      parsedTags.push(name);
      if (parsedTags.length > 20) {
        error = 'Máximo 20 etiquetas por documento.';
        return;
      }
    }
    // Optimista: cada archivo aparece como fila con su progreso antes de viajar.
    const pending = files.map((file) => {
      const id = tempId('doc');
      uploadFiles.set(id, file);
      const row = {
        id,
        name: file.name,
        size: file.size,
        mime_type: file.type,
        created_at: new Date().toISOString(),
        tags: ['family', ...parsedTags],
        subiendo: true,
        progress: 0,
        estado: 'En cola',
        fallo: false,
        error: '',
        enCola: false,
      };
      return row;
    });
    docs = [...pending, ...docs];
    uploading = true;
    try {
      for (const row of pending) await processUpload(row.id);
    } finally {
      uploading = false;
    }
  }

  async function retryUpload(doc) {
    if (uploading) return;
    if (!uploadFiles.has(doc.id)) {
      takeById(docs, doc.id);
      return;
    }
    uploading = true;
    try {
      await processUpload(doc.id);
    } finally {
      uploading = false;
    }
  }

  function dismissUpload(doc) {
    uploadFiles.delete(doc.id);
    takeById(docs, doc.id);
  }

  function openDoc(doc) {
    if (doc.subiendo || !doc.id || isTemp(doc.id)) return;
    selected = { ...doc, tags: [...(doc.tags ?? ['family'])] };
  }

  function saveTags(doc, nextTags) {
    const clean = [];
    const seen = new Set();
    for (const raw of ['family', ...(nextTags ?? [])]) {
      const name = String(raw ?? '').trim();
      if (!name) continue;
      const key = name.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      clean.push(name);
    }
    const current = docs.find((d) => d.id === doc.id);
    const before = current ? [...(current.tags ?? [])] : [...(doc.tags ?? [])];
    patchById(docs, doc.id, { tags: clean });
    selected = null;
    error = '';
    (async () => {
      try {
        const saved = await api.patch(`/api/papra/documents/${doc.id}/tags`, {
          tags: clean,
        });
        if (saved?.id) patchById(docs, doc.id, saved);
      } catch (err) {
        patchById(docs, doc.id, { tags: before });
        error = err.message;
      }
    })();
  }

  async function remove(doc) {
    if (isTemp(doc.id)) return false;
    if (!confirm(`¿Eliminar "${doc.name}"? Irá a la papelera de Papra.`)) return false;
    error = '';
    // Optimista: la fila desaparece ya y vuelve si el servidor falla.
    const gone = takeById(docs, doc.id);
    try {
      await api.del(`/api/papra/documents/${doc.id}`);
      if (selected?.id === doc.id) selected = null;
      return true;
    } catch (err) {
      error = err.message;
      if (gone) insertAt(docs, gone.index, gone.value);
      return false;
    }
  }

  async function download(doc) {
    error = '';
    downloading = doc.id;
    try {
      const res = await fetch(apiUrl(`/api/papra/documents/${doc.id}/file`), {
        headers: { Authorization: `Bearer ${session.token}` },
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail ?? 'No se pudo descargar');
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = doc.name;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      error = err.message;
    } finally {
      downloading = '';
    }
  }

  function fmtSize(bytes) {
    if (!bytes) return '—';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  function fmtDate(iso) {
    if (!iso) return '—';
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
  }

  function icon(name) {
    const ext = (name || '').split('.').pop().toLowerCase();
    if (ext === 'pdf') return 'file';
    if (['doc', 'docx', 'odt', 'rtf', 'txt'].includes(ext)) return 'file';
    if (['xls', 'xlsx', 'ods', 'csv'].includes(ext)) return 'file';
    if (['jpg', 'jpeg', 'png', 'gif', 'webp', 'heic'].includes(ext)) return 'images';
    if (['zip', 'rar', '7z'].includes(ext)) return 'package';
    return 'file';
  }

  const allTags = $derived(
    [...new Set(docs.flatMap((d) => d.tags ?? []))].sort((a, b) =>
      a.localeCompare(b, 'es')
    )
  );
  const filterTags = $derived(
    allTags.filter((t) => t.toLowerCase() !== 'family')
  );
  const tagOptions = $derived([
    ...new Set([...filterTags, ...apiTags]),
  ].sort((a, b) => a.localeCompare(b, 'es')));

  const visible = $derived.by(() => {
    const q = query.trim().toLowerCase();
    return docs.filter((d) => {
      if (q && !d.name.toLowerCase().includes(q)) return false;
      if (
        activeTag &&
        !(d.tags ?? []).some((t) => t.toLowerCase() === activeTag.toLowerCase())
      ) {
        return false;
      }
      return true;
    });
  });
  const sorted = $derived(
    [...visible].sort((a, b) =>
      (b.created_at ?? '').localeCompare(a.created_at ?? '')
    )
  );
</script>

<div class="docs">
  <div class="toolbar">
    <div class="toolbar-head">
      <h2>Documentos</h2>
      {#if status?.connected}
        <span class="badge">
          Papra{status.organization ? ` · ${status.organization}` : ''}
        </span>
      {/if}
      {#if uploading}
        <span class="muted uploading-label">
          <Loader2 class="spin" size={14} strokeWidth={1.5} /> Subiendo…
        </span>
      {/if}
      <span class="spacer"></span>
      <button
        class="primary upload-btn"
        onclick={() => fileInput.click()}
        disabled={uploading || !status?.connected}
      >
        <Upload size={15} strokeWidth={1.5} /> Subir
      </button>
      <input type="file" multiple hidden bind:this={fileInput} onchange={upload} />
    </div>
    <div class="toolbar-controls">
      <div class="search-wrap">
        <Search size={15} strokeWidth={1.5} />
        <input
          type="search"
          class="search"
          placeholder="Buscar documentos…"
          aria-label="Buscar documentos…"
          bind:value={query}
        />
      </div>
      <input
        type="text"
        class="tag-input"
        placeholder="Etiquetas al subir (separadas por coma)"
        aria-label="Etiquetas al subir"
        bind:value={uploadTags}
        list="tag-list"
      />
      <datalist id="tag-list">
        {#each filterTags as t}<option value={t}></option>{/each}
      </datalist>
      <button
        class="ghost icon-btn"
        onclick={load}
        title="Actualizar documentos"
        aria-label="Actualizar documentos"
      >
        <RefreshCw size={15} strokeWidth={1.5} />
      </button>
    </div>
  </div>

  {#if filterTags.length}
    <div class="tag-filters" aria-label="Filtrar por etiqueta">
      <button
        type="button"
        class="filter-chip"
        class:active={!activeTag}
        onclick={() => (activeTag = '')}
      >
        Todas
      </button>
      {#each filterTags as t (t)}
        <button
          type="button"
          class="filter-chip"
          class:active={activeTag.toLowerCase() === t.toLowerCase()}
          onclick={() =>
            (activeTag = activeTag.toLowerCase() === t.toLowerCase() ? '' : t)}
        >
          {t}
        </button>
      {/each}
    </div>
  {/if}

  {#if uploadNotice}
    <p class="ok-notice" role="status">
      <Check size={15} strokeWidth={1.75} /> {uploadNotice}
    </p>
  {/if}

  {#if status && !status.connected}
    <p class="error">
      No hay conexión con Papra{status.error ? ` (${status.error})` : ''}.
      Revisa PAPRA_API_KEY en el backend o abre
      <a href={status.url} target="_blank" rel="noreferrer">la instancia</a>.
    </p>
  {/if}
  {#if error}<p class="error" role="alert">{error}</p>{/if}

  <div class="list">
    {#each sorted as doc (doc.id)}
      <div class="doc" class:is-failed={doc.fallo}>
        <span class="icon"><Icon name={icon(doc.name)} size={16} /></span>
        <div class="doc-main">
          {#if doc.subiendo && !doc.fallo}
            <div class="doc-top">
              <span class="name-text">{doc.name}</span>
            </div>
            <div class="upload-line" role="status">
              <div class="bar" aria-hidden="true">
                <span style={`width:${Math.round(doc.progress ?? 0)}%`}></span>
              </div>
              <small class="upload-state">
                {doc.estado}{#if !doc.enCola && (doc.progress ?? 0) > 0} · {doc.progress}%{/if}
              </small>
              {#if doc.enCola}
                <button
                  type="button"
                  class="link-btn"
                  onclick={() => flushOutbox()}
                >
                  Reintentar envío
                </button>
              {/if}
            </div>
          {:else if doc.fallo}
            <div class="doc-top">
              <span class="name-text">{doc.name}</span>
            </div>
            <small class="row-error" role="alert">{doc.error}</small>
            <div class="row-actions">
              <button
                type="button"
                class="small-btn"
                onclick={() => retryUpload(doc)}
                disabled={uploading || !uploadFiles.has(doc.id)}
              >
                Reintentar
              </button>
              <button
                type="button"
                class="ghost small-btn"
                onclick={() => dismissUpload(doc)}
              >
                Quitar
              </button>
            </div>
          {:else}
            <div class="doc-top">
              <button
                class="name"
                onclick={() => openDoc(doc)}
                title="Ver, previsualizar y editar etiquetas"
              >
                {doc.name}
              </button>
            </div>
            <small class="meta">
              <span>{fmtDate(doc.created_at)} · {fmtSize(doc.size)}</span>
              {#each doc.tags ?? [] as t}
                {#if t.toLowerCase() === 'family'}
                  <span class="tag-chip family">{t}</span>
                {:else}
                  <button
                    type="button"
                    class="tag-chip"
                    title={`Filtrar por ${t}`}
                    onclick={() =>
                      (activeTag = activeTag.toLowerCase() === t.toLowerCase() ? '' : t)}
                  >
                    {t}
                  </button>
                {/if}
              {/each}
            </small>
          {/if}
        </div>
        {#if doc.subiendo && !doc.fallo}
          {#if doc.enCola}
            <button
              class="ghost danger icon-btn"
              onclick={() => dismissUpload(doc)}
              title="Quitar de la lista (se enviará al volver la conexión)"
              aria-label={`Quitar ${doc.name} de la lista`}
            >
              <X size={15} strokeWidth={1.5} />
            </button>
          {/if}
        {:else if !doc.fallo}
          <div class="doc-actions">
            <button
              class="ghost icon-btn"
              onclick={() => openDoc(doc)}
              title="Vista previa y etiquetas"
              aria-label={`Ver y etiquetar ${doc.name}`}
            >
              <Tag size={15} strokeWidth={1.5} />
            </button>
            <button
              class="ghost danger icon-btn"
              onclick={() => remove(doc)}
              title="Eliminar"
              aria-label={`Eliminar ${doc.name}`}
            >
              <Trash2 size={15} strokeWidth={1.5} />
            </button>
          </div>
        {/if}
      </div>
    {:else}
      <p class="empty">
        {query || activeTag
          ? 'Sin resultados para ese filtro.'
          : 'Sin documentos todavía. Sube el primero (informes, recibos, papeles del colegio…) — se guardará en Papra con OCR y búsqueda a texto completo.'}
      </p>
    {/each}
  </div>
</div>

{#if selected}
  {#key selected.id}
    <DocumentModal
      doc={selected}
      tagOptions={tagOptions}
      downloading={downloading === selected.id}
      onclose={() => (selected = null)}
      onsave={saveTags}
      ondownload={download}
      onremove={remove}
    />
  {/key}
{/if}

<style>
  .docs {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 820px;
  }

  .toolbar {
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }

  .toolbar-head {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
  }

  .toolbar-head h2 {
    margin: 0;
    font-size: 1.1rem;
  }

  .toolbar-controls {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .search-wrap {
    position: relative;
    flex: 1 1 12rem;
    min-width: 0;
    display: flex;
    align-items: center;
  }

  .search-wrap > :global(svg) {
    position: absolute;
    left: 0.6rem;
    color: var(--muted);
    pointer-events: none;
  }

  .search {
    width: 100%;
    padding-left: 2rem;
  }

  .tag-input {
    flex: 1 1 13rem;
    min-width: 0;
    width: auto;
  }

  .badge {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.3rem 0.6rem;
    font-size: 0.85rem;
    color: var(--muted);
  }

  .spacer {
    flex: 1;
  }

  .muted {
    color: var(--muted);
    font-size: 0.85rem;
  }

  .uploading-label {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
  }

  .upload-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .icon-btn {
    padding: 0.4rem;
    line-height: 1;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }

  .tag-filters {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .filter-chip {
    padding: 0.22rem 0.65rem;
    border-radius: var(--radius-pill);
    font-size: 0.78rem;
    color: var(--body);
    background: var(--surface-2);
  }

  .filter-chip.active {
    background: var(--primary-soft);
    border-color: var(--primary);
    color: var(--primary);
  }

  .ok-notice {
    margin: 0;
    display: flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.5rem 0.65rem;
    border: 1px solid var(--primary);
    border-radius: var(--radius);
    background: var(--primary-soft);
    color: var(--primary);
    font-size: 0.88rem;
  }

  .tag-chip {
    display: inline-block;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius-pill);
    padding: 0 0.4rem;
    margin-left: 0.25rem;
    font-size: 0.72rem;
    line-height: 1.4;
    cursor: pointer;
  }

  .tag-chip.family {
    background: var(--primary-soft);
    border-color: var(--primary);
    color: var(--primary);
    cursor: default;
  }

  .error {
    margin: 0;
    color: var(--danger);
    font-size: 0.9rem;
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
    align-items: flex-start;
    gap: 0.6rem;
    padding: 0.6rem 0.75rem;
    border-bottom: 1px solid var(--border);
  }

  .doc:last-child {
    border-bottom: none;
  }

  .doc.is-failed {
    background: rgb(249 112 102 / 0.06);
  }

  .icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 1.5rem;
  }

  .doc-main {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  .doc-top {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    min-width: 0;
  }

  .name,
  .name-text {
    color: var(--text);
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    text-align: left;
  }

  .name {
    background: none;
    border: none;
    padding: 0;
    font: inherit;
    cursor: pointer;
  }

  .name:hover {
    text-decoration: underline;
    color: var(--primary);
  }

  .meta {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.25rem 0;
    color: var(--muted);
    font-size: 0.82rem;
  }

  .upload-line {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
  }

  .bar {
    width: min(17rem, 60%);
    height: 6px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius-pill);
    overflow: hidden;
  }

  .bar > span {
    display: block;
    height: 100%;
    background: var(--primary);
    transition: width 0.15s ease;
  }

  .upload-state {
    color: var(--muted);
    font-size: 0.8rem;
    font-variant-numeric: tabular-nums;
  }

  .link-btn {
    border: none;
    background: none;
    padding: 0;
    color: var(--primary);
    font-size: 0.8rem;
    text-decoration: underline;
  }

  .row-error {
    color: var(--danger);
    font-size: 0.82rem;
    overflow-wrap: anywhere;
  }

  .row-actions {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    margin-top: 0.15rem;
  }

  .small-btn {
    padding: 0.25rem 0.6rem;
    font-size: 0.8rem;
  }

  .doc-actions {
    display: flex;
    align-items: center;
    gap: 0.1rem;
    flex-shrink: 0;
  }

  .empty {
    color: var(--muted);
    font-size: 0.9rem;
    padding: 0.75rem;
  }

  @media (max-width: 560px) {
    .doc-actions {
      flex-direction: column;
    }
  }
</style>
