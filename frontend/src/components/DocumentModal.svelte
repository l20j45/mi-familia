<script>
  import { backguard } from '../lib/backguard.js';
  import { apiUrl } from '../lib/server.js';
  import { session } from '../lib/api.svelte.js';
  import { FileText, Download, Trash2, X, Plus, Tag, Loader2 } from 'lucide-svelte';

  let {
    doc,
    tagOptions = [],
    downloading = false,
    onclose,
    onsave,
    ondownload,
    onremove,
  } = $props();

  const MAX_TAG_LEN = 48;
  const MAX_TAGS = 20;

  // svelte-ignore state_referenced_locally
  let tags = $state((doc?.tags ?? []).filter(Boolean));
  let newTag = $state('');
  let tagError = $state('');
  let previewState = $state('loading'); // loading | ready | error | other
  let previewError = $state('');
  let previewUrl = $state('');
  let previewText = $state('');
  let removing = $state(false);

  const familyTag = $derived(tags.find((t) => t.toLowerCase() === 'family') ?? 'family');
  const customTags = $derived(tags.filter((t) => t.toLowerCase() !== 'family'));

  const ext = $derived((doc?.name || '').split('.').pop().toLowerCase());
  const previewKind = $derived.by(() => {
    const mime = (doc?.mime_type || '').toLowerCase();
    if (mime.startsWith('image/') || ['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'avif'].includes(ext)) return 'image';
    if (mime === 'application/pdf' || ext === 'pdf') return 'pdf';
    if (mime.startsWith('text/') || ['txt', 'csv', 'md', 'json', 'log', 'xml', 'ics'].includes(ext)) return 'text';
    return 'other';
  });

  const suggestions = $derived(
    tagOptions
      .filter((t) => t && t.toLowerCase() !== 'family')
      .filter((t) => !tags.some((x) => x.toLowerCase() === t.toLowerCase()))
      .slice(0, 12)
  );

  const dirty = $derived(tags.join('\u0000') !== (doc?.tags ?? []).join('\u0000'));

  $effect(() => {
    const docId = doc?.id;
    const kind = previewKind;
    let cancelled = false;
    let objectUrl = '';
    previewUrl = '';
    previewText = '';
    previewError = '';
    if (!docId || String(docId).startsWith('tmp-')) {
      previewState = 'loading';
      return;
    }
    if (kind === 'other') {
      previewState = 'other';
      return;
    }
    previewState = 'loading';
    (async () => {
      try {
        const res = await fetch(apiUrl(`/api/papra/documents/${docId}/file`), {
          headers: { Authorization: `Bearer ${session.token}` },
        });
        if (!res.ok) {
          throw new Error(
            res.status === 404 ? 'No se encontró el documento' : 'No se pudo cargar la vista previa'
          );
        }
        if (kind === 'text') {
          const text = await res.text();
          if (cancelled) return;
          previewText = text.length > 200000 ? `${text.slice(0, 200000)}\n…` : text;
          previewState = 'ready';
        } else {
          const blob = await res.blob();
          if (cancelled) return;
          objectUrl = URL.createObjectURL(blob);
          previewUrl = objectUrl;
          previewState = 'ready';
        }
      } catch (err) {
        if (!cancelled) {
          previewError = err?.message || 'No se pudo cargar la vista previa';
          previewState = 'error';
        }
      }
    })();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  });

  function addTag(raw = newTag) {
    tagError = '';
    const parts = String(raw)
      .split(',')
      .map((p) => p.trim())
      .filter(Boolean);
    if (!parts.length) return;
    const next = [...tags];
    for (const part of parts) {
      if (part.length > MAX_TAG_LEN) {
        tagError = `Cada etiqueta puede tener como máximo ${MAX_TAG_LEN} caracteres.`;
        continue;
      }
      if (part.toLowerCase() === 'family') continue;
      if (next.some((t) => t.toLowerCase() === part.toLowerCase())) continue;
      if (next.filter((t) => t.toLowerCase() !== 'family').length >= MAX_TAGS) {
        tagError = `Máximo ${MAX_TAGS} etiquetas por documento.`;
        break;
      }
      next.push(part);
    }
    tags = next;
    newTag = '';
  }

  function removeTag(tag) {
    if (tag.toLowerCase() === 'family') return;
    tags = tags.filter((t) => t !== tag);
    tagError = '';
  }

  function onTagKeydown(e) {
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault();
      addTag();
    }
  }

  function save() {
    if (newTag.trim()) addTag();
    if (!dirty) {
      onclose();
      return;
    }
    onsave(doc, tags);
  }

  async function remove() {
    if (removing) return;
    removing = true;
    try {
      const removed = await onremove(doc);
      if (removed) onclose();
    } finally {
      removing = false;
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
</script>

<!-- unslop-anything-ignore clickable-div -->
<div
  class="overlay"
  use:backguard={onclose}
  role="dialog"
  aria-modal="true"
  aria-label={`Documento ${doc?.name ?? ''}`}
  tabindex="-1"
  onclick={(e) => e.target === e.currentTarget && onclose()}
  onkeydown={(e) => e.key === 'Escape' && onclose()}
>
  <div class="modal">
    <header>
      <span class="doc-icon"><FileText size={18} strokeWidth={1.5} /></span>
      <div class="heading">
        <h3>{doc?.name ?? 'Documento'}</h3>
        <p class="meta">
          {fmtDate(doc?.created_at)} · {fmtSize(doc?.size)}
          {#if doc?.mime_type}· {doc.mime_type.split('/')[1]?.split(';')[0]}{/if}
        </p>
      </div>
      <button type="button" class="ghost icon-btn" onclick={onclose} aria-label="Cerrar" title="Cerrar">
        <X size={18} strokeWidth={1.5} />
      </button>
    </header>

    <section class="preview-box" aria-label="Vista previa">
      {#if previewState === 'loading'}
        <div class="preview-state"><Loader2 class="spin" size={20} strokeWidth={1.5} /> Cargando vista previa…</div>
      {:else if previewState === 'error'}
        <div class="preview-state preview-error">{previewError}</div>
      {:else if previewState === 'other'}
        <div class="preview-state">
          <FileText size={28} strokeWidth={1.5} />
          <span>Vista previa no disponible para este tipo de archivo.</span>
        </div>
      {:else if previewKind === 'image'}
        <img class="preview-image" src={previewUrl} alt={doc?.name ?? 'Documento'} />
      {:else if previewKind === 'pdf'}
        <iframe class="preview-pdf" src={previewUrl} title={doc?.name ?? 'Documento'}></iframe>
      {:else if previewKind === 'text'}
        <pre class="preview-text">{previewText}</pre>
      {/if}
    </section>

    <section class="tags-section">
      <div class="section-head">
        <Tag size={15} strokeWidth={1.5} />
        <span>Etiquetas</span>
      </div>
      <div class="tag-list">
        <span class="tag-chip family" title="Siempre presente en los documentos de la app">
          {familyTag}
        </span>
        {#each customTags as tag (tag)}
          <span class="tag-chip">
            {tag}
            <button
              type="button"
              class="tag-remove"
              onclick={() => removeTag(tag)}
              aria-label={`Quitar etiqueta ${tag}`}
              title={`Quitar ${tag}`}
            >
              <X size={12} strokeWidth={1.75} />
            </button>
          </span>
        {/each}
        {#if !customTags.length}
          <span class="muted">Sin etiquetas extra</span>
        {/if}
      </div>

      <div class="add-tag-row">
        <input
          type="text"
          placeholder="Añadir etiqueta (p. ej. colegio, salud)"
          aria-label="Añadir etiqueta"
          bind:value={newTag}
          onkeydown={onTagKeydown}
          maxlength={MAX_TAG_LEN * 2}
        />
        <button type="button" onclick={() => addTag()} disabled={!newTag.trim()}>
          <Plus size={15} strokeWidth={1.5} /> Añadir
        </button>
      </div>
      {#if tagError}<p class="error">{tagError}</p>{/if}
      {#if suggestions.length}
        <div class="suggestions">
          <span class="muted">Sugerencias:</span>
          {#each suggestions as s (s)}
            <button type="button" class="suggestion" onclick={() => addTag(s)}>{s}</button>
          {/each}
        </div>
      {/if}
    </section>

    <div class="actions">
      <button type="button" class="ghost" onclick={() => ondownload?.(doc)} disabled={downloading}>
        <Download size={15} strokeWidth={1.5} />
        {downloading ? 'Descargando…' : 'Descargar'}
      </button>
      <button type="button" class="ghost danger" onclick={remove} disabled={removing}>
        <Trash2 size={15} strokeWidth={1.5} />
        {removing ? 'Eliminando…' : 'Eliminar'}
      </button>
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="button" class="primary" onclick={save}>
        {dirty ? 'Guardar etiquetas' : 'Cerrar'}
      </button>
    </div>
  </div>
</div>

<style>
  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.68);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 60;
  }

  .modal {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.15rem;
    width: min(760px, 100%);
    max-height: min(92vh, 900px);
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.85rem;
  }

  .modal > * {
    flex-shrink: 0;
  }

  header {
    display: flex;
    align-items: flex-start;
    gap: 0.65rem;
  }

  .doc-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2rem;
    height: 2rem;
    border-radius: var(--radius-sm);
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--primary);
    flex-shrink: 0;
  }

  .heading {
    min-width: 0;
    flex: 1;
  }

  h3 {
    margin: 0;
    font-size: 1rem;
    overflow-wrap: anywhere;
  }

  .meta {
    margin: 0.15rem 0 0;
    color: var(--muted);
    font-size: 0.8rem;
  }

  .icon-btn {
    padding: 0.35rem;
    line-height: 1;
    flex-shrink: 0;
  }

  .preview-box {
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    min-height: 150px;
    max-height: 50vh;
    display: grid;
    place-items: center;
    overflow: hidden;
  }

  .preview-state {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 0.5rem;
    padding: 1.25rem;
    color: var(--muted);
    font-size: 0.88rem;
    text-align: center;
  }

  .preview-error {
    color: var(--danger);
  }

  .preview-image {
    max-width: 100%;
    max-height: 50vh;
    object-fit: contain;
    display: block;
  }

  .preview-pdf {
    width: 100%;
    height: 48vh;
    border: 0;
    background: #fff;
  }

  .preview-text {
    width: 100%;
    max-height: 48vh;
    margin: 0;
    padding: 0.75rem;
    overflow: auto;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    align-self: stretch;
    font-family: var(--font-code);
    font-size: 0.82rem;
    color: var(--text);
  }

  .tags-section {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .section-head {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.8rem;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.08em;
  }

  .tag-list {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.35rem;
  }

  .tag-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.2rem;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius-pill);
    padding: 0.12rem 0.5rem;
    font-size: 0.78rem;
  }

  .tag-chip.family {
    background: var(--primary-soft);
    border-color: var(--primary);
    color: var(--primary);
  }

  .tag-remove {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border: none;
    background: transparent;
    color: inherit;
    padding: 0.1rem;
    line-height: 1;
    border-radius: var(--radius-pill);
  }

  .tag-remove:hover {
    background: var(--primary-soft);
  }

  .add-tag-row {
    display: flex;
    gap: 0.5rem;
  }

  .add-tag-row input {
    flex: 1;
    min-width: 0;
  }

  .add-tag-row button {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    white-space: nowrap;
  }

  .suggestions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.78rem;
  }

  .suggestion {
    padding: 0.15rem 0.55rem;
    border-radius: var(--radius-pill);
    font-size: 0.78rem;
    color: var(--body);
  }

  .muted {
    color: var(--muted);
    font-size: 0.82rem;
  }

  .error {
    margin: 0;
  }

  .actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    padding-top: 0.25rem;
  }

  .actions button {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .spacer {
    flex: 1;
  }

  @media (max-width: 560px) {
    .overlay {
      padding: 0.5rem;
    }

    .modal {
      padding: 1rem;
      max-height: 94vh;
    }

    .actions .spacer {
      display: none;
    }

    .actions {
      justify-content: flex-end;
    }
  }
</style>
