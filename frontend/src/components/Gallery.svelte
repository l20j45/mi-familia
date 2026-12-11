<script>
  import { api, session } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';

  let photos = $state([]);
  let fileInput = $state(null);
  let uploading = $state(false);
  let error = $state('');
  let viewerIndex = $state(null); // index into photos when open

  async function load() {
    try {
      photos = await api.get('/api/gallery');
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type === 'photo.created') {
        if (!photos.some((p) => p.id === m.payload.id)) {
          photos = [m.payload, ...photos];
        }
      } else if (m.type === 'photo.deleted') {
        photos = photos.filter((p) => p.id !== m.payload.id);
      } else if (m.type === 'photo.updated') {
        photos = photos.map((p) => (p.id === m.payload.id ? m.payload : p));
      }
    });
    return off;
  });

  function canManage(photo) {
    return photo.member_id === session.member.id || session.member.is_admin;
  }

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
        form.append('caption', '');
        const res = await fetch('/api/gallery', {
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

  async function remove(photo) {
    if (!confirm('¿Eliminar este elemento de la galería?')) return;
    try {
      await api.del(`/api/gallery/${photo.id}`);
      if (viewerIndex !== null) viewerIndex = null;
    } catch (err) {
      error = err.message;
    }
  }

  async function saveCaption(photo) {
    const caption = prompt('Pie de foto:', photo.caption) ?? photo.caption;
    if (caption === photo.caption) return;
    try {
      const form = new FormData();
      form.append('caption', caption);
      const res = await fetch(`/api/gallery/${photo.id}`, {
        method: 'PATCH',
        headers: { Authorization: `Bearer ${session.token}` },
        body: form,
      });
      if (!res.ok) throw new Error('No se pudo guardar el pie');
    } catch (err) {
      error = err.message;
    }
  }

  function fmtDate(iso) {
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
  }
</script>

<div class="gallery">
  <div class="toolbar">
    <h2>📸 Galería familiar</h2>
    <span class="spacer"></span>
    {#if uploading}<span class="muted">Subiendo…</span>{/if}
    <button class="primary" onclick={() => fileInput.click()} disabled={uploading}>
      + Subir fotos / vídeos
    </button>
    <input
      type="file"
      accept="image/*,video/mp4,video/webm,video/quicktime"
      multiple
      hidden
      bind:this={fileInput}
      onchange={upload}
    />
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  {#if photos.length === 0}
    <p class="empty">La galería está vacía. Sube los primeros momentos 🎉</p>
  {:else}
    <div class="grid">
      {#each photos as photo, i (photo.id)}
        <figure class="tile" role="button" tabindex="0" onclick={() => (viewerIndex = i)} onkeydown={(e) => e.key === 'Enter' && (viewerIndex = i)}>
          {#if photo.is_video}
            <video src={photo.url} preload="metadata" muted></video>
            <span class="badge">🎬 vídeo</span>
          {:else}
            <img src={photo.thumb} alt={photo.caption || 'Foto familiar'} loading="lazy" />
          {/if}
          <figcaption>
            {#if photo.caption}
              {photo.caption}
            {:else}
              <em>{photo.member_name} · {fmtDate(photo.created_at)}</em>
            {/if}
          </figcaption>
        </figure>
      {/each}
    </div>
  {/if}
</div>

{#if viewerIndex !== null && photos[viewerIndex]}
  {@const photo = photos[viewerIndex]}
  <!-- unslop-anything-ignore clickable-div -->
  <div class="lightbox" role="presentation" onclick={(e) => e.target === e.currentTarget && (viewerIndex = null)}>
    <div class="viewer">
      {#if photo.is_video}
        <video src={photo.url} controls autoplay></video>
      {:else}
        <img src={photo.url} alt={photo.caption || 'Foto familiar'} />
      {/if}
      <div class="viewer-bar">
        <span class="who">
          <span class="dot" style={`background:${photo.member_color}`}></span>
          {photo.member_name} · {fmtDate(photo.created_at)}
        </span>
        {#if photo.caption}<span class="caption">{photo.caption}</span>{/if}
        <span class="spacer"></span>
        {#if canManage(photo)}
          <button class="ghost" onclick={() => saveCaption(photo)}>✏️ Pie</button>
          <button class="ghost danger" onclick={() => remove(photo)}>🗑️</button>
        {/if}
        <button class="ghost" onclick={() => (viewerIndex = null)}>✕</button>
      </div>
    </div>
  </div>
{/if}

<style>
  .toolbar {
    display: flex;
    align-items: center;
    gap: 0.6rem;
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

  .empty {
    color: var(--muted);
    text-align: center;
    margin-top: 2rem;
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
    gap: 10px;
  }

  .tile {
    margin: 0;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    overflow: hidden;
    cursor: pointer;
    position: relative;
  }

  .tile img,
  .tile video {
    width: 100%;
    aspect-ratio: 1;
    object-fit: cover;
    display: block;
  }

  .badge {
    position: absolute;
    top: 6px;
    right: 6px;
    background: rgb(15 23 42 / 0.7);
    color: #fff;
    font-size: 0.7rem;
    padding: 0.15rem 0.45rem;
    border-radius: 999px;
  }

  figcaption {
    font-size: 0.75rem;
    padding: 0.35rem 0.5rem;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--muted);
  }

  figcaption em {
    font-style: normal;
    opacity: 0.8;
  }

  .lightbox {
    position: fixed;
    inset: 0;
    background: rgb(15 23 42 / 0.85);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 60;
  }

  .viewer {
    max-width: min(900px, 100%);
    max-height: 100%;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .viewer img,
  .viewer video {
    max-width: 100%;
    max-height: 78dvh;
    border-radius: 10px;
    object-fit: contain;
    display: block;
  }

  .viewer-bar {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    color: #e2e8f0;
    background: rgb(15 23 42 / 0.6);
    border-radius: 10px;
    padding: 0.35rem 0.6rem;
  }

  .who {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.85rem;
  }

  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
  }

  .caption {
    font-size: 0.85rem;
  }

  .viewer-bar .ghost {
    color: #e2e8f0;
  }
</style>
