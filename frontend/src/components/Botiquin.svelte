<script>
  import Icon from './Icon.svelte';
  import { api, session } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import { tempId, reconcile, takeById, insertAt, isTemp } from '../lib/optimistic.js';
  import FirstAidModal from './FirstAidModal.svelte';

  const CATEGORIES = [
    { key: 'medicamento', label: 'Medicamentos', icon: 'pill' },
    { key: 'material', label: 'Material de curación', icon: 'shield' },
    { key: 'instrumental', label: 'Instrumental', icon: 'wrench' },
    { key: 'otro', label: 'Otro', icon: 'package' },
  ];
  const CAT_META = Object.fromEntries(CATEGORIES.map((c) => [c.key, c]));

  let items = $state([]);
  let filterCat = $state('all');
  let query = $state('');
  let editing = $state(null);
  let error = $state('');
  let loaded = $state(false);

  async function load() {
    try {
      items = await api.get('/api/medical/firstaid');
    } catch {
      /* 401 handled globally */
    } finally {
      loaded = true;
    }
  }

  function sortItems() {
    items.sort((a, b) => {
      const c = String(a.category ?? '').localeCompare(String(b.category ?? ''));
      if (c !== 0) return c;
      return String(a.name ?? '').localeCompare(String(b.name ?? ''), 'es');
    });
  }

  function upsert(data) {
    if (!data || data.id == null) return;
    const i = items.findIndex((x) => x.id === data.id);
    if (i === -1) items.push(data);
    else items[i] = data;
    sortItems();
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (!m.type.startsWith('firstaid.')) return;
      const p = m.payload ?? {};
      if (m.type === 'firstaid.deleted') {
        takeById(items, p.id);
        return;
      }
      upsert(p);
    });
    return off;
  });

  function fmtDate(iso) {
    return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}` : '';
  }

  function expiryInfo(item) {
    if (!item.expires_at) return null;
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const d = new Date(`${item.expires_at}T00:00:00`);
    const days = Math.round((d.getTime() - today.getTime()) / 86400000);
    if (days < 0) return { cls: 'red', text: 'Caducado' };
    if (days <= 30) return { cls: 'amber', text: `Caduca en ${days} día${days === 1 ? '' : 's'}` };
    return { cls: '', text: `Caduca ${fmtDate(item.expires_at)}` };
  }

  // Alta y edición desde el modal: la lista cambia al instante.
  async function saveItem(body, existing, pendingPhoto = null) {
    error = '';
    if (existing?.id && isTemp(existing.id)) {
      error = 'Espera a que se guarde el elemento.';
      return;
    }
    const cat = CAT_META[body.category] ?? CAT_META.otro;
    if (existing?.id) {
      const before = { ...existing };
      upsert({ ...before, ...body, category_label: cat.label, icon: cat.icon });
      try {
        const saved = await api.patch(`/api/medical/firstaid/${existing.id}`, body);
        upsert(saved);
        if (pendingPhoto) {
          const form = new FormData();
          form.append('file', pendingPhoto);
          try {
            const withPhoto = await api.postForm(`/api/medical/firstaid/${existing.id}/photo`, form);
            if (!withPhoto?.queued) upsert(withPhoto);
          } catch (err) {
            error = `Se guardó el elemento, pero la foto falló: ${err.message}`;
          }
        }
      } catch (err) {
        error = err.message;
        upsert(before);
      }
      return;
    }
    const tmp = {
      id: tempId('firstaid'),
      ...body,
      category_label: cat.label,
      icon: cat.icon,
      image_url: pendingPhoto ? URL.createObjectURL(pendingPhoto) : '',
      created_by: session.member?.id ?? null,
    };
    upsert(tmp);
    let saved;
    try {
      saved = await api.post('/api/medical/firstaid', body);
      reconcile(items, tmp.id, saved);
      sortItems();
    } catch (err) {
      error = err.message;
      takeById(items, tmp.id);
      return;
    }
    if (pendingPhoto) {
      const form = new FormData();
      form.append('file', pendingPhoto);
      try {
        const withPhoto = await api.postForm(`/api/medical/firstaid/${saved.id}/photo`, form);
        if (!withPhoto?.queued) upsert(withPhoto);
      } catch (err) {
        error = `Se añadió el elemento, pero la foto falló: ${err.message}`;
      }
    }
  }

  function onUpdated(data) {
    if (!data || data.id == null) return;
    upsert(data);
    if (editing?.id === data.id) editing = data;
  }

  async function removeItem(item) {
    error = '';
    if (isTemp(item.id)) {
      error = 'Espera a que se guarde el elemento.';
      return;
    }
    const gone = takeById(items, item.id);
    try {
      await api.del(`/api/medical/firstaid/${item.id}`);
    } catch (err) {
      error = err.message;
      if (gone) insertAt(items, gone.index, gone.value);
      sortItems();
    }
  }

  const filtered = $derived.by(() => {
    const q = query.trim().toLowerCase();
    return items.filter((it) => {
      if (filterCat !== 'all' && it.category !== filterCat) return false;
      if (!q) return true;
      const hay = `${it.name} ${it.uses} ${it.notes} ${it.location} ${it.quantity}`.toLowerCase();
      return hay.includes(q);
    });
  });

  const expiredCount = $derived(
    items.filter((it) => it.expires_at && it.expires_at < new Date().toISOString().slice(0, 10)).length
  );
</script>

<div class="botiquin">
  <div class="head">
    <div>
      <h2>Botiquín</h2>
      <p class="muted">
        Lo que tienes en casa, para qué sirve y dónde está. Hazle una foto para reconocerlo sin abrir cajas.
        {#if items.length}
          · {items.length} elemento{items.length === 1 ? '' : 's'}{#if expiredCount} · <span class="expired">{expiredCount} caducado{expiredCount === 1 ? '' : 's'}</span>{/if}
        {/if}
      </p>
    </div>
    <button class="primary" onclick={() => (editing = {})}>+ Elemento</button>
  </div>

  <div class="toolbar">
    <div class="search-wrap">
      <Icon name="search" size={15} />
      <input type="search" placeholder="Buscar por nombre, uso o lugar…" aria-label="Buscar en el botiquín" bind:value={query} />
    </div>
    <div class="chips-filter" role="group" aria-label="Filtrar por categoría">
      <button class:active={filterCat === 'all'} onclick={() => (filterCat = 'all')}>Todo</button>
      {#each CATEGORIES as c (c.key)}
        <button class:active={filterCat === c.key} onclick={() => (filterCat = c.key)}>{c.label}</button>
      {/each}
    </div>
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  {#if filtered.length}
    <div class="grid">
      {#each filtered as it (it.id)}
        {@const exp = expiryInfo(it)}
        <button class="item-card" onclick={() => (editing = it)} title={`Editar ${it.name}`}>
          <span class="thumb">
            {#if it.image_url}
              <img src={it.image_url} alt={it.name} loading="lazy" />
            {:else}
              <Icon name={it.icon || 'package'} size={26} />
            {/if}
          </span>
          <span class="info">
            <strong>{it.name}</strong>
            <span class="cat"><Icon name={it.icon || 'package'} size={12} /> {it.category_label}</span>
            {#if it.uses}<span class="uses">{it.uses}</span>{/if}
            {#if it.quantity || it.location}
              <small class="muted">{[it.quantity, it.location].filter(Boolean).join(' · ')}</small>
            {/if}
            {#if exp}
              <small class="exp {exp.cls}">{exp.text}</small>
            {/if}
          </span>
        </button>
      {/each}
    </div>
  {:else}
    <div class="empty-card">
      {#if !loaded}
        <p class="empty">Cargando…</p>
      {:else if items.length}
        <p class="empty">Nada coincide con el filtro.</p>
      {:else}
        <p class="empty">El botiquín está vacío. Añade lo que tienes en casa: medicamentos, gasas, termómetro…</p>
        <button class="primary" onclick={() => (editing = {})}>+ Añadir el primero</button>
      {/if}
    </div>
  {/if}
</div>

{#if editing}
  <FirstAidModal
    item={editing.id ? editing : null}
    onsave={saveItem}
    onremove={removeItem}
    onupdated={onUpdated}
    onclose={() => (editing = null)}
  />
{/if}

<style>
.botiquin {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  max-width: 960px;
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
}

.head h2 {
  margin: 0 0 0.15rem;
  font-size: 1.25rem;
}

.head p {
  margin: 0;
  max-width: 62ch;
}

.expired {
  color: #ef4444;
}

.toolbar {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.search-wrap {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  border: 1px solid var(--border);
  background: var(--surface);
  border-radius: 999px;
  padding: 0.35rem 0.75rem;
  color: var(--muted);
}

.search-wrap input {
  border: none;
  background: transparent;
  padding: 0;
  flex: 1;
  min-width: 0;
  color: var(--text);
  font: inherit;
}

.search-wrap input:focus {
  outline: none;
}

.chips-filter {
  display: flex;
  gap: 0.35rem;
  flex-wrap: wrap;
}

.chips-filter button {
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--muted);
  border-radius: 999px;
  padding: 0.3rem 0.7rem;
  font-size: 0.8rem;
  cursor: pointer;
}

.chips-filter button.active {
  background: var(--primary);
  border-color: var(--primary);
  color: var(--on-primary);
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 0.6rem;
}

.item-card {
  display: flex;
  align-items: flex-start;
  gap: 0.7rem;
  text-align: left;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 0.7rem;
  color: var(--text);
  cursor: pointer;
  font: inherit;
}

.item-card:hover {
  border-color: var(--primary);
}

.thumb {
  width: 64px;
  height: 64px;
  border-radius: var(--radius);
  border: 1px solid var(--border);
  background: var(--surface-2);
  display: grid;
  place-items: center;
  color: var(--muted);
  overflow: hidden;
  flex-shrink: 0;
}

.thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.info {
  display: flex;
  flex-direction: column;
  gap: 0.18rem;
  min-width: 0;
  flex: 1;
}

.info strong {
  font-size: 0.95rem;
}

.cat {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  font-size: 0.72rem;
  color: var(--muted);
}

.uses {
  font-size: 0.82rem;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.muted {
  color: var(--muted);
  font-size: 0.78rem;
}

.exp {
  font-size: 0.76rem;
  color: var(--muted);
}

.exp.red {
  color: #ef4444;
  font-weight: 600;
}

.exp.amber {
  color: #d97706;
  font-weight: 600;
}

.empty-card {
  border: 1px dashed var(--border);
  border-radius: var(--radius);
  padding: 1.2rem 1rem;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.6rem;
}

.empty {
  color: var(--muted);
  font-size: 0.88rem;
  margin: 0;
}

.error {
  color: #ef4444;
  font-size: 0.88rem;
  margin: 0;
}
</style>
