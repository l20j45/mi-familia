<script>
  import { Pencil, Trash2, UtensilsCrossed, History, X, Download, Upload } from 'lucide-svelte';
  import Icon from './Icon.svelte';
  import { api, session } from '../lib/api.svelte.js';
  import { backguard } from '../lib/backguard.js';
  import { on } from '../lib/realtime.js';
  import { isTemp, reconcile, takeById, insertAt, tempId } from '../lib/optimistic.js';
  import PantryModal from './PantryModal.svelte';

  const LOCATIONS = ['Despensa', 'Nevera', 'Congelador'];
  const LOCATION_ICONS = { Despensa: 'package', Nevera: 'snowflake', Congelador: 'snowflake' };
  const MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

  let items = $state([]);
  let history = $state([]);
  let members = $state([]);
  let editing = $state(null); // item or {}
  let consuming = $state(null); // producto del que se elige quién se lo comió
  let filter = $state('Todas');
  let error = $state('');
  let importOpen = $state(false);
  let importBusy = $state(false);
  let importFileName = $state('');
  let importResult = $state(null);
  let importError = $state('');

  async function load() {
    try {
      items = await api.get('/api/pantry');
    } catch { /* 401 handled globally */ }
  }

  async function loadHistory() {
    try {
      history = await api.get('/api/pantry/history');
    } catch { /* 401 handled globally */ }
  }

  async function loadMembers() {
    try {
      members = await api.get('/api/auth/members');
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    loadHistory();
    loadMembers();
    const off = on('*', (m) => {
      if (m.type === 'members.updated') {
        loadMembers();
        return;
      }
      if (!m.type.startsWith('pantry.')) return;
      if (m.type === 'pantry.imported') {
        const rows = m.payload?.items ?? [];
        const existing = new Set(items.map((x) => x.id));
        const fresh = rows.filter((row) => !existing.has(row.id));
        if (fresh.length) items = sortItems([...items, ...fresh]);
        return;
      }
      if (m.type === 'pantry.deleted') {
        items = items.filter((i) => i.id !== m.payload.id);
        return;
      }
      if (m.type === 'pantry.consumed') {
        const row = m.payload;
        if (!history.some((h) => h.id === row.id)) {
          history = [row, ...history];
        }
        return;
      }
      if (m.type === 'pantry.history') {
        if (m.payload?.deleted) {
          history = history.filter((h) => h.id !== m.payload.id);
        } else {
          loadHistory();
        }
        return;
      }
      // pantry.created / pantry.updated: insertar o reemplazar por id (sin GET)
      const row = m.payload;
      const i = items.findIndex((x) => x.id === row.id);
      if (i === -1) items = sortItems([...items, row]);
      else items = sortItems(items.map((x) => (x.id === row.id ? row : x)));
    });
    return off;
  });

  // Orden del backend: ubicación y después nombre
  function sortItems(list) {
    return [...list].sort(
      (a, b) =>
        (a.location ?? '').localeCompare(b.location ?? '', 'es') ||
        (a.name ?? '').localeCompare(b.name ?? '', 'es')
    );
  }

  // El modal avisa al instante con la fila optimista; la petición viaja detrás.
  function handleSaved(saved, meta = {}) {
    editing = null;
    if (!saved || saved.id == null) return;
    error = '';
    const before = meta.created ? null : items.find((x) => x.id === saved.id);
    const prevImage = before?.image ?? '';
    const previewUrl =
      meta.pendingPhoto && typeof saved.image === 'string' && saved.image.startsWith('blob:')
        ? saved.image
        : '';
    if (meta.created) {
      items = sortItems([saved, ...items]);
    } else {
      const i = items.findIndex((x) => x.id === saved.id);
      items =
        i === -1
          ? sortItems([saved, ...items])
          : sortItems(items.map((x) => (x.id === saved.id ? saved : x)));
    }
    if (!meta.pending) {
      if (meta.pendingPhoto && !isTemp(saved.id)) {
        uploadPhoto(saved, meta.pendingPhoto, previewUrl, prevImage);
      } else if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
      return;
    }
    meta.pending
      .then((row) => {
        // Mientras se sube la foto nueva, conservar la vista previa local
        const applied = meta.pendingPhoto && previewUrl ? { ...row, image: previewUrl } : row;
        if (meta.created) {
          reconcile(items, saved.id, applied);
        } else {
          const i = items.findIndex((x) => x.id === applied.id);
          if (i === -1) items = [...items, applied];
          else items[i] = applied;
        }
        items = sortItems(items);
        if (meta.pendingPhoto) {
          uploadPhoto(row, meta.pendingPhoto, previewUrl, prevImage);
        }
      })
      .catch((err) => {
        error = err.message;
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        if (before) {
          const i = items.findIndex((x) => x.id === saved.id);
          if (i === -1) items = sortItems([before, ...items]);
          else items[i] = before;
        } else {
          takeById(items, saved.id);
        }
      });
  }

  // Sube la foto de un producto ya guardado (id real) y sustituye la vista
  // previa local por la URL del servidor. Si falla, conserva el producto.
  async function uploadPhoto(row, file, previewUrl, prevImage) {
    if (isTemp(row.id) && !row.queued) {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      return;
    }
    const form = new FormData();
    form.append('file', file);
    let queued = false;
    try {
      const updated = await api.postForm(`/api/pantry/${row.id}/photo`, form);
      if (updated?.queued) {
        queued = true;
      } else if (items.some((x) => x.id === updated.id)) {
        items = sortItems(items.map((x) => (x.id === updated.id ? updated : x)));
      }
    } catch (err) {
      error = err.message;
      // El producto sigue guardado; solo se descarta la foto fallida
      if (items.some((x) => x.id === row.id)) {
        items = items.map((x) => (x.id === row.id ? { ...x, image: prevImage } : x));
      }
    } finally {
      if (previewUrl && !queued) URL.revokeObjectURL(previewUrl);
    }
  }

  async function remove(item) {
    if (!confirm(`¿Quitar "${item.name}" de la despensa?`)) return;
    if (isTemp(item.id)) {
      error = 'Espera un momento: guardando el producto…';
      return;
    }
    error = '';
    // Optimista: desaparece ya; si falla vuelve a su sitio
    const gone = takeById(items, item.id);
    try {
      await api.del(`/api/pantry/${item.id}`);
    } catch (err) {
      error = err.message;
      if (gone) insertAt(items, gone.index, gone.value);
    }
  }

  function openConsume(item) {
    if (isTemp(item.id)) {
      error = 'Espera un momento: guardando el producto…';
      return;
    }
    error = '';
    consuming = item;
  }

  async function downloadTemplate() {
    error = '';
    try {
      await api.download('/api/pantry/template.csv', 'plantilla-despensa.csv');
    } catch (err) {
      error = err.message;
    }
  }

  function openImport() {
    importOpen = true;
    importBusy = false;
    importFileName = '';
    importResult = null;
    importError = '';
  }

  function closeImport() {
    if (importBusy) return;
    importOpen = false;
  }

  async function importCsv(e) {
    const file = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!file) return;
    importError = '';
    importResult = null;
    importFileName = file.name;
    importBusy = true;
    const form = new FormData();
    form.append('file', file);
    try {
      const res = await api.postForm('/api/pantry/import', form);
      if (res?.queued) {
        importResult = { created_count: 0, errors: [], queued: true };
        importError = '';
      } else {
        importResult = res;
      }
      const rows = res.queued ? [] : res.created ?? [];
      if (rows.length) {
        const existing = new Set(items.map((x) => x.id));
        const fresh = rows.filter((row) => !existing.has(row.id));
        if (fresh.length) items = sortItems([...items, ...fresh]);
      }
    } catch (err) {
      importError = err.message;
    } finally {
      importBusy = false;
    }
  }

  // "Me lo comí": saca el producto y apunta quién se lo comió en el histórico.
  async function consume(item, member) {
    if (!item || !member) return;
    consuming = null;
    if (isTemp(item.id)) {
      error = 'Espera un momento: guardando el producto…';
      return;
    }
    error = '';
    const gone = takeById(items, item.id);
    const name = `${member.name ?? ''} ${member.last_name ?? ''}`.trim();
    const temp = {
      id: tempId('pantry-history'),
      name: item.name,
      location: item.location,
      quantity: item.quantity ?? '',
      image: item.image ?? '',
      member_id: member.id,
      member_name: name,
      member_color: member.color ?? null,
      member_avatar: member.avatar ?? '',
      consumed_at: new Date().toISOString(),
    };
    history = [temp, ...history];
    try {
      const saved = await api.post(`/api/pantry/${item.id}/consume`, {
        member_id: member.id,
      });
      const rest = history.filter((h) => h.id !== temp.id && h.id !== saved.id);
      history = [saved, ...rest];
    } catch (err) {
      error = err.message;
      history = history.filter((h) => h.id !== temp.id);
      if (gone && !items.some((x) => x.id === gone.value.id)) {
        items = sortItems([...items, gone.value]);
      }
    }
  }

  async function removeHistory(record) {
    if (!confirm(`¿Borrar "${record.name}" del histórico?`)) return;
    if (isTemp(record.id)) {
      error = 'Espera un momento: guardando el registro…';
      return;
    }
    error = '';
    const index = history.findIndex((h) => h.id === record.id);
    if (index === -1) return;
    const before = history[index];
    history = history.filter((h) => h.id !== record.id);
    try {
      await api.del(`/api/pantry/history/${record.id}`);
    } catch (err) {
      error = err.message;
      if (!history.some((h) => h.id === before.id)) {
        const list = [...history];
        insertAt(list, index, before);
        history = list;
      }
    }
  }

  function fmtDate(iso) {
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
  }

  function fmtWhen(iso) {
    if (!iso) return '';
    const s = /[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`;
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) return '';
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getDate()} ${MONTHS[d.getMonth()]}, ${p(d.getHours())}:${p(d.getMinutes())}`;
  }

  function expiryState(item) {
    if (!item.expires) return null;
    const days = Math.round((new Date(item.expires).getTime() - Date.now()) / 86400000);
    if (days < 0) return { cls: 'expired', label: 'Caducado' };
    if (days <= 3) return { cls: 'soon', label: days === 0 ? 'Hoy' : `${days}d` };
    return null;
  }

  const visible = $derived(items.filter((i) => filter === 'Todas' || i.location === filter));

  // La sesión actual primero para "Me lo comí"
  const orderedMembers = $derived.by(() => {
    const list = members.length ? [...members] : session.member ? [session.member] : [];
    const meId = session.member?.id;
    return list.sort((a, b) => (a.id === meId ? 0 : 1) - (b.id === meId ? 0 : 1));
  });
</script>

<div class="wrap">
  <div class="toolbar">
    <h2>Despensa</h2>
    <span class="spacer"></span>
    <button
      type="button"
      class="ghost toolbar-btn"
      onclick={downloadTemplate}
      title="Descargar plantilla CSV para llenar la despensa"
    >
      <Download size={16} strokeWidth={1.5} /> Plantilla CSV
    </button>
    <button
      type="button"
      class="ghost toolbar-btn"
      onclick={openImport}
      title="Importar productos desde un archivo CSV"
    >
      <Upload size={16} strokeWidth={1.5} /> Importar CSV
    </button>
    <button class="primary toolbar-btn" onclick={() => (editing = {})}>+ Producto</button>
  </div>

  <div class="tabs">
    {#each ['Todas', ...LOCATIONS] as loc (loc)}
      <button class:active={filter === loc} onclick={() => (filter = loc)}>
        {#if loc === 'Todas'}
          Todas
        {:else}
          <Icon name={LOCATION_ICONS[loc]} size={14} /> {loc}
        {/if}
      </button>
    {/each}
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  {#each LOCATIONS as loc (loc)}
    {@const group = visible.filter((i) => i.location === loc)}
    {#if group.length}
      <h3 class="group"><Icon name={LOCATION_ICONS[loc]} size={16} /> {loc}</h3>
      <div class="grid">
        {#each group as item (item.id)}
          {@const exp = expiryState(item)}
          <div class="card" class:expired={exp?.cls === 'expired'}>
            {#if item.image}
              <img class="card-photo" src={item.image} alt={`Foto de ${item.name}`} loading="lazy" />
            {/if}
            <div class="head">
              <strong class="name">{item.name}</strong>
              {#if exp}<span class="exp-badge {exp.cls}">{exp.label}</span>{/if}
            </div>
            {#if item.quantity}<span class="qty">{item.quantity}</span>{/if}
            {#if item.expires}
              <small class="muted">Caduca: {fmtDate(item.expires)}</small>
            {/if}
            <footer>
              <button
                class="ghost icon-btn"
                type="button"
                title="Editar"
                aria-label={`Editar ${item.name}`}
                onclick={() => (editing = item)}
              >
                <Pencil size={16} strokeWidth={1.5} />
              </button>
              <button
                class="ghost icon-btn danger"
                type="button"
                title="Borrar"
                aria-label={`Borrar ${item.name}`}
                onclick={() => remove(item)}
              >
                <Trash2 size={16} strokeWidth={1.5} />
              </button>
              <span class="spacer"></span>
              <button class="eat-btn" type="button" onclick={() => openConsume(item)}>
                <UtensilsCrossed size={14} strokeWidth={1.5} />
                Me lo comí
              </button>
            </footer>
          </div>
        {/each}
      </div>
    {/if}
  {/each}

  {#if visible.length === 0}
    <p class="empty">
      {filter === 'Todas'
        ? 'La despensa está vacía. Añade lo que tengas en casa.'
        : 'Sin productos aquí.'}
    </p>
  {/if}

  <section class="history-section">
    <h3 class="group history-head"><History size={16} strokeWidth={1.5} /> Histórico</h3>
    {#if history.length === 0}
      <p class="empty small">Aún no hay nada en el histórico.</p>
    {:else}
      <div class="history-list">
        {#each history as record (record.id)}
          <div class="history-row">
            {#if record.image}
              <img class="hist-thumb" src={record.image} alt="" loading="lazy" />
            {:else}
              <div class="hist-thumb placeholder" aria-hidden="true">
                <UtensilsCrossed size={17} strokeWidth={1.5} />
              </div>
            {/if}
            <div class="hist-main">
              <strong class="hist-name">{record.name}</strong>
              {#if record.quantity || record.location}
                <span class="hist-meta">
                  {[record.quantity, record.location].filter(Boolean).join(' · ')}
                </span>
              {/if}
              <span class="hist-who">
                {#if record.member_avatar}
                  <img class="avatar" src={record.member_avatar} alt="" loading="lazy" />
                {:else}
                  <span
                    class="dot"
                    style={`background:${record.member_color || 'var(--muted)'}`}
                  ></span>
                {/if}
                Se lo comió {record.member_name || 'alguien'}
                <span class="sep">·</span> {fmtWhen(record.consumed_at)}
              </span>
            </div>
            <button
              class="ghost icon-btn danger"
              type="button"
              title="Borrar registro"
              aria-label={`Borrar ${record.name} del histórico`}
              onclick={() => removeHistory(record)}
            >
              <Trash2 size={16} strokeWidth={1.5} />
            </button>
          </div>
        {/each}
      </div>
    {/if}
  </section>
</div>

{#if editing}
  <PantryModal item={editing} onclose={handleSaved} />
{/if}

{#if consuming}
  <!-- unslop-anything-ignore clickable-div -->
  <div
    class="overlay"
    use:backguard={() => (consuming = null)}
    role="dialog"
    aria-modal="true"
    tabindex="-1"
    onclick={(e) => e.target === e.currentTarget && (consuming = null)}
    onkeydown={(e) => e.key === 'Escape' && (consuming = null)}
  >
    <div class="who-modal">
      <div class="who-head">
        <h4>¿Quién se lo comió?</h4>
        <button
          class="ghost icon-btn"
          type="button"
          title="Cerrar"
          aria-label="Cerrar"
          onclick={() => (consuming = null)}
        >
          <X size={16} strokeWidth={1.5} />
        </button>
      </div>
      <p class="who-product">
        {consuming.name}{#if consuming.quantity} · {consuming.quantity}{/if}
      </p>
      <div class="who-list">
        {#each orderedMembers as m (m.id)}
          <button type="button" class="who-btn" onclick={() => consume(consuming, m)}>
            {#if m.avatar}
              <img class="avatar" src={m.avatar} alt="" />
            {:else}
              <span class="avatar-fallback" style={`background:${m.color || 'var(--muted)'}`}>
                {(m.name ?? '').slice(0, 1).toUpperCase()}
              </span>
            {/if}
            <span class="who-name">{`${m.name ?? ''} ${m.last_name ?? ''}`.trim()}</span>
            {#if session.member?.id === m.id}<span class="me-tag">Yo</span>{/if}
          </button>
        {/each}
      </div>
      <div class="who-actions">
        <button type="button" onclick={() => (consuming = null)}>Cancelar</button>
      </div>
    </div>
  </div>
{/if}

{#if importOpen}
  <!-- unslop-anything-ignore clickable-div -->
  <div
    class="overlay"
    use:backguard={closeImport}
    role="dialog"
    aria-modal="true"
    tabindex="-1"
    onclick={(e) => e.target === e.currentTarget && closeImport()}
    onkeydown={(e) => e.key === 'Escape' && closeImport()}
  >
    <div class="import-modal">
      <div class="import-head">
        <h3>Cargar la despensa desde CSV</h3>
        <button
          class="ghost icon-btn"
          type="button"
          title="Cerrar"
          aria-label="Cerrar"
          onclick={closeImport}
          disabled={importBusy}
        >
          <X size={16} strokeWidth={1.5} />
        </button>
      </div>
      <p class="hint">
        Descarga la plantilla, rellena una fila por producto y súbela aquí. Columnas:
        <strong>nombre</strong>, <strong>cantidad</strong>, <strong>ubicación</strong>
        (Despensa, Nevera o Congelador) y <strong>caduca</strong> (AAAA-MM-DD o
        DD/MM/AAAA). Puedes borrar las filas de ejemplo.
      </p>
      <div class="import-actions">
        <button type="button" class="ghost" onclick={downloadTemplate}>
          <Download size={16} strokeWidth={1.5} /> Descargar plantilla CSV
        </button>
        <label class="file-btn" class:busy={importBusy}>
          <Upload size={16} strokeWidth={1.5} />
          {importBusy ? 'Importando…' : 'Elegir CSV e importar'}
          <input
            type="file"
            accept=".csv,text/csv,text/plain"
            onchange={importCsv}
            disabled={importBusy}
          />
        </label>
      </div>
      {#if importError}<p class="error" role="alert">{importError}</p>{/if}
      {#if importResult}
        <div class="import-result" role="status">
          {#if importResult.queued}
            <p class="ok">
              {`Importación guardada en cola${importFileName ? ` (${importFileName})` : ''}; se aplicará al recuperar la conexión.`}
            </p>
          {:else}
            <p class="ok">
              {`${importResult.created_count} ${importResult.created_count === 1 ? 'producto añadido' : 'productos añadidos'}${importFileName ? ` desde ${importFileName}` : ''}.`}
            </p>
          {/if}
          {#if importResult.errors?.length}
            <p class="hint">Filas con error ({importResult.errors.length}):</p>
            <ul class="import-errors">
              {#each importResult.errors.slice(0, 10) as msg}
                <li>{msg}</li>
              {/each}
            </ul>
            {#if importResult.errors.length > 10}
              <p class="hint">y {importResult.errors.length - 10} más…</p>
            {/if}
          {/if}
        </div>
      {/if}
      <div class="import-foot">
        <button type="button" onclick={closeImport} disabled={importBusy}>Cerrar</button>
      </div>
    </div>
  </div>
{/if}

<style>
  .wrap {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }

  .toolbar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.4rem;
  }

  .toolbar-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .toolbar h2 {
    margin: 0;
    font-size: 1.1rem;
  }

  .spacer {
    flex: 1;
  }

  .tabs {
    display: flex;
    gap: 0.35rem;
    flex-wrap: wrap;
  }

  .tabs button {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
  }

  .tabs button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: var(--on-primary);
  }

  .group {
    margin: 0.6rem 0 0.3rem;
    font-size: 0.95rem;
    display: flex;
    align-items: center;
    gap: 0.35rem;
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: 0.6rem;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.7rem 0.85rem;
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    min-width: 0;
  }

  .card.expired {
    border-color: rgb(239 68 68 / 0.5);
  }

  .card-photo {
    width: 100%;
    height: 128px;
    object-fit: cover;
    border-radius: 8px;
    border: 1px solid var(--border);
    margin-bottom: 0.25rem;
    display: block;
  }

  .head {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    min-width: 0;
  }

  .name {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .exp-badge {
    font-size: 0.7rem;
    font-weight: 600;
    padding: 0.12rem 0.45rem;
    border-radius: 999px;
    background: rgb(232 163 61 / 0.16);
    color: var(--warn);
  }

  .exp-badge.expired {
    background: rgb(239 68 68 / 0.9);
    color: #fff;
  }

  .qty {
    color: var(--muted);
    font-size: 0.85rem;
  }

  .muted {
    color: var(--muted);
    font-size: 0.78rem;
  }

  footer {
    display: flex;
    align-items: center;
    gap: 0.3rem;
    margin-top: 0.25rem;
  }

  .icon-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 0.4rem;
    line-height: 1;
  }

  .eat-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.8rem;
    padding: 0.4rem 0.6rem;
    white-space: nowrap;
  }

  .empty {
    color: var(--muted);
    text-align: center;
    margin-top: 2rem;
  }

  .empty.small {
    margin: 0.4rem 0 0.6rem;
    font-size: 0.85rem;
    text-align: left;
  }

  .history-section {
    margin-top: 0.75rem;
    padding-top: 0.75rem;
    border-top: 1px solid var(--border);
  }

  .history-head {
    margin-top: 0;
  }

  .history-list {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .history-row {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.55rem 0.65rem;
    min-width: 0;
  }

  .hist-thumb {
    width: 48px;
    height: 48px;
    border-radius: 8px;
    object-fit: cover;
    border: 1px solid var(--border);
    flex-shrink: 0;
  }

  .hist-thumb.placeholder {
    display: grid;
    place-items: center;
    background: var(--surface-2);
    color: var(--muted);
  }

  .hist-main {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.05rem;
  }

  .hist-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 0.92rem;
  }

  .hist-meta {
    color: var(--muted);
    font-size: 0.78rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .hist-who {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.3rem;
    color: var(--muted);
    font-size: 0.78rem;
  }

  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .avatar {
    width: 20px;
    height: 20px;
    border-radius: 50%;
    object-fit: cover;
    flex-shrink: 0;
  }

  .sep {
    opacity: 0.7;
  }

  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.5);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 60;
  }

  .import-modal {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.15rem 1.2rem;
    width: min(540px, 100%);
    max-height: calc(100dvh - 2rem);
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }

  .import-head {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .import-head h3 {
    margin: 0;
    flex: 1;
    font-size: 1rem;
    font-weight: 600;
    letter-spacing: -0.01em;
  }

  .import-actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .import-actions button,
  .file-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .file-btn {
    position: relative;
    cursor: pointer;
    border: 1px solid var(--primary);
    border-radius: var(--radius-sm);
    background: var(--primary);
    color: var(--on-primary);
    padding: 8px 14px;
    font-size: inherit;
    font-weight: 600;
    overflow: hidden;
  }

  .file-btn:hover {
    background: var(--primary-hover);
    border-color: var(--primary-hover);
  }

  .file-btn:focus-within {
    outline: 2px solid var(--primary);
    outline-offset: 2px;
  }

  .file-btn input {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    opacity: 0;
    cursor: pointer;
  }

  .file-btn.busy {
    opacity: 0.65;
    cursor: progress;
  }

  .file-btn.busy input {
    cursor: progress;
  }

  .import-result {
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    padding: 0.75rem 0.85rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface-2);
  }

  .import-result .ok {
    margin: 0;
    font-size: 0.88rem;
  }

  .import-result .hint {
    margin: 0;
  }

  .import-errors {
    margin: 0;
    padding-left: 1.1rem;
    color: var(--danger);
    font-size: 0.8rem;
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  .import-foot {
    display: flex;
    justify-content: flex-end;
  }

  .who-modal {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.1rem;
    width: min(360px, 100%);
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  .who-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
  }

  .who-head h4 {
    margin: 0;
    font-size: 1rem;
  }

  .who-product {
    margin: 0;
    color: var(--muted);
    font-size: 0.85rem;
    overflow-wrap: anywhere;
  }

  .who-list {
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    max-height: 50vh;
    overflow-y: auto;
  }

  .who-btn {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    width: 100%;
    text-align: left;
    background: var(--surface-2);
    border: 1px solid var(--border);
    padding: 0.55rem 0.65rem;
  }

  .who-btn:hover {
    border-color: var(--primary);
  }

  .avatar-fallback {
    width: 26px;
    height: 26px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    font-size: 0.78rem;
    font-weight: 600;
    flex-shrink: 0;
  }

  .who-btn .avatar {
    width: 26px;
    height: 26px;
  }

  .who-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .me-tag {
    font-size: 0.7rem;
    color: var(--primary);
    background: var(--primary-soft);
    border-radius: 999px;
    padding: 0.08rem 0.42rem;
    flex-shrink: 0;
  }

  .who-actions {
    display: flex;
    justify-content: flex-end;
  }

  @media (max-width: 420px) {
    .grid {
      grid-template-columns: 1fr;
    }

    .history-row {
      align-items: flex-start;
    }

    .card-photo {
      height: 150px;
    }
  }
</style>
