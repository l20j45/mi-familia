<script>
  import Icon from './Icon.svelte';
  import { api, mediaUrl } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import { tempId, reconcile } from '../lib/optimistic.js';
  import { prepareImage } from '../lib/image.js';
  import { openPhoto } from '../lib/photoZoom.svelte.js';

  let { members = [], embedded = false } = $props();

  let types = $state([]);
  let diets = $state([]);
  let ingredients = $state([]);
  let pantryNames = $state([]);
  let selected = $state(null);
  let typeDraft = $state('omnivora');
  let notesDraft = $state('');
  let loading = $state(true);
  let saving = $state(false);
  let aiConfigured = $state(false);
  let error = $state('');
  let savedMsg = $state('');
  let files = $state([]);
  let fileInput = $state(null);
  let uploadBusy = $state(false);
  let savedRecipes = $state({});
  let savingRecipe = $state('');
  let recipeMsg = $state('');

  let ingredient = $state('');
  let result = $state(null);
  let searching = $state(false);
  let searchError = $state('');
  let timer = null;
  let reqSeq = 0;

  const currentMember = $derived(members.find((m) => m.id === Number(selected)));
  const currentDiet = $derived(
    diets.find((d) => d.member_id === Number(selected)) ?? null
  );
  const currentType = $derived(
    types.find((t) => t.key === typeDraft) ?? types[0] ?? null
  );
  const allIngredients = $derived([...new Set([...pantryNames, ...ingredients])]);
  const quickIngredients = $derived(
    [...new Set([...pantryNames, ...ingredients.slice(0, 8)])].slice(0, 12)
  );
  const memberFiles = $derived(
    files.filter((f) => f.member_id === Number(selected))
  );

  function applyDiet(data) {
    if (!data || data.member_id == null) return;
    const i = diets.findIndex((d) => d.member_id === data.member_id);
    if (i === -1) diets = [...diets, data];
    else {
      const copy = [...diets];
      copy[i] = data;
      diets = copy;
    }
  }

  function applyDietFile(data) {
    if (!data || data.id == null) return;
    const i = files.findIndex((f) => f.id === data.id);
    if (i === -1) files = [data, ...files];
    else {
      const copy = [...files];
      copy[i] = data;
      files = copy;
    }
  }

  function syncDraft() {
    const d = diets.find((x) => x.member_id === Number(selected));
    typeDraft = d?.diet_type ?? 'omnivora';
    notesDraft = d?.notes ?? '';
    result = null;
    searchError = '';
    savedMsg = '';
    error = '';
  }

  function selectMember(id) {
    if (Number(selected) === id) return;
    selected = id;
    syncDraft();
  }

  async function load() {
    try {
      const [d, p] = await Promise.all([
        api.get('/api/medical/diets'),
        api.get('/api/pantry').catch(() => []),
      ]);
      types = d.types ?? [];
      diets = d.diets ?? [];
      files = d.files ?? [];
      ingredients = d.ingredients ?? [];
      aiConfigured = !!d.ai?.configured;
      pantryNames = (Array.isArray(p) ? p : []).map((x) => x?.name).filter(Boolean);
      if (!selected && members.length) {
        selected = members[0].id;
        syncDraft();
      }
    } catch (err) {
      error = err.message;
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      const p = m.payload ?? {};
      if (m.type === 'medical.diet_file') {
        if (p.deleted) files = files.filter((f) => f.id !== p.id);
        else applyDietFile(p);
        return;
      }
      if (m.type !== 'medical.diet') return;
      applyDiet(p);
      // Si cambió la dieta de la persona seleccionada, actualiza las recomendaciones.
      if (Number(p.member_id) === Number(selected) && ingredient.trim()) {
        searchIdeas();
      }
    });
    return () => {
      off?.();
      clearTimeout(timer);
    };
  });

  async function saveDiet(e) {
    e.preventDefault();
    if (saving || !selected) return;
    error = '';
    savedMsg = '';
    const memberId = Number(selected);
    const prev = diets.find((d) => d.member_id === memberId) ?? null;
    const type = types.find((t) => t.key === typeDraft);
    const optimistic = {
      id: prev?.id ?? null,
      member_id: memberId,
      diet_type: typeDraft,
      diet_label: type?.label ?? '',
      notes: notesDraft.trim(),
      updated_by: prev?.updated_by ?? null,
      updated_at: prev?.updated_at ?? null,
    };
    applyDiet(optimistic);
    saving = true;
    try {
      const saved = await api.put(`/api/medical/diets/${memberId}`, {
        diet_type: typeDraft,
        notes: notesDraft.trim(),
      });
      applyDiet(saved);
      savedMsg = 'Dieta guardada';
      setTimeout(() => (savedMsg = ''), 2500);
      if (ingredient.trim()) searchIdeas();
    } catch (err) {
      error = err.message;
      if (prev) applyDiet(prev);
      else diets = diets.filter((d) => d.member_id !== memberId);
    } finally {
      saving = false;
    }
  }

  async function searchIdeas() {
    const q = ingredient.trim();
    if (!q) {
      result = null;
      searchError = '';
      return;
    }
    const seq = ++reqSeq;
    searching = true;
    searchError = '';
    try {
      const params = new URLSearchParams({ ingredient: q });
      if (selected != null) params.set('member_id', String(selected));
      const data = await api.get(`/api/medical/diets/suggestions?${params}`);
      if (seq === reqSeq) result = data;
    } catch (err) {
      if (seq === reqSeq) searchError = err.message;
    } finally {
      if (seq === reqSeq) searching = false;
    }
  }

  function scheduleSearch() {
    clearTimeout(timer);
    recipeMsg = '';
    if (ingredient.trim().length < 2) {
      result = null;
      return;
    }
    timer = setTimeout(searchIdeas, 350);
  }

  function pickIngredient(name) {
    ingredient = name;
    searchIdeas();
  }

  async function onDietFilePicked(e) {
    const input = e.currentTarget;
    const file = input.files?.[0];
    input.value = '';
    if (!file || !selected) return;
    error = '';
    const ext = (file.name.split('.').pop() || '').toLowerCase();
    const allowed = ['pdf', 'jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'heic', 'heif'];
    if (!allowed.includes(ext)) {
      error = 'Formato no soportado: sube un PDF o una foto.';
      return;
    }
    if (file.size > 20 * 1024 * 1024) {
      error = 'El archivo es demasiado grande (máx. 20 MB).';
      return;
    }
    const memberId = Number(selected);
    const tempIdValue = tempId('dietfile');
    const isImage = file.type.startsWith('image/');
    const preview = isImage ? URL.createObjectURL(file) : '';
    const tmp = {
      id: tempIdValue,
      member_id: memberId,
      title: file.name.replace(/\.[^.]+$/, '') || file.name,
      original_name: file.name,
      mime: file.type,
      size: file.size,
      url: preview,
      local: true,
      created_at: new Date().toISOString(),
    };
    files = [tmp, ...files];
    uploadBusy = true;
    try {
      const toSend = isImage ? await prepareImage(file, { maxSide: 2000 }) : file;
      const form = new FormData();
      form.append('member_id', String(memberId));
      form.append('title', tmp.title.slice(0, 120));
      form.append('file', toSend, toSend.name || file.name);
      const saved = await api.postForm('/api/medical/diets/files', form);
      reconcile(files, tempIdValue, saved);
      // Si el WebSocket llegó antes que la respuesta HTTP puede haber duplicado por id.
      const seen = new Set();
      files = files.filter((f) => {
        if (seen.has(f.id)) return false;
        seen.add(f.id);
        return true;
      });
      if (preview && !saved?.queued) URL.revokeObjectURL(preview);
    } catch (err) {
      files = files.filter((f) => f.id !== tempIdValue);
      if (preview) URL.revokeObjectURL(preview);
      error = err.message;
    } finally {
      uploadBusy = false;
    }
  }

  async function removeDietFile(f) {
    if (!confirm(`¿Eliminar «${f.title || f.original_name}» de los archivos de dieta?`)) return;
    error = '';
    const before = files;
    files = files.filter((x) => x.id !== f.id);
    try {
      await api.del(`/api/medical/diet-files/${f.id}`);
    } catch (err) {
      files = before;
      error = err.message;
    }
  }

  function isDietImage(f) {
    const name = (f.original_name || '').toLowerCase();
    if (/\.(pdf)$/.test(name)) return false;
    if ((f.mime || '').toLowerCase() === 'application/pdf') return false;
    return /\.(jpe?g|png|webp|gif|bmp)$/.test(name) || /^image\/(jpeg|png|webp|gif|bmp)/.test((f.mime || '').toLowerCase());
  }

  function fmtSize(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  }

  function fmtFileDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleDateString('es-MX', { day: 'numeric', month: 'short', year: 'numeric' });
  }

  function aiRecipeKey(r) {
    return `${result?.query ?? result?.ingredient ?? ''}|${r.title}`;
  }

  async function saveAiRecipe(r) {
    const key = aiRecipeKey(r);
    if (savedRecipes[key] || savingRecipe) return;
    error = '';
    recipeMsg = '';
    savingRecipe = key;
    try {
      const ingredients = (r.ingredients ?? []).map((x) => String(x).trim()).filter(Boolean);
      const steps = (r.steps ?? []).map((s, i) => `${i + 1}. ${s}`).join('\n');
      await api.post('/api/recipes', { title: r.title, ingredients, steps });
      savedRecipes = { ...savedRecipes, [key]: true };
      recipeMsg = `Receta «${r.title}» guardada en el recetario.`;
      setTimeout(() => (recipeMsg = ''), 3500);
    } catch (err) {
      error = err.message;
    } finally {
      savingRecipe = '';
    }
  }
</script>

<div class="dieta" class:embedded>
  {#if !embedded}
    <div class="head">
      <div>
        <h2>Dieta</h2>
        <p class="muted">Elige el tipo de dieta de cada persona y consulta ideas de comida con un ingrediente.</p>
      </div>
    </div>
  {:else}
    <p class="muted intro">Elige el tipo de dieta de cada persona y consulta ideas de comida con un ingrediente.</p>
  {/if}

  {#if members.length > 1}
    <div class="chips-filter" role="group" aria-label="Filtrar por persona">
      {#each members as m (m.id)}
        <button class:active={Number(selected) === m.id} onclick={() => selectMember(m.id)}>
          {m.name}
        </button>
      {/each}
    </div>
  {/if}

  {#if error}<p class="error">{error}</p>{/if}

  {#if loading}
    <section class="card"><p class="empty">Cargando…</p></section>
  {:else if !currentMember}
    <section class="card"><p class="empty">Añade miembros en Familia para definir su dieta.</p></section>
  {:else}
    <form class="card" onsubmit={saveDiet}>
      <h3><Icon name="salad" size={15} /> Dieta de {currentMember.name}</h3>
      <label>
        Tipo de dieta
        <select bind:value={typeDraft}>
          {#each types as t (t.key)}
            <option value={t.key}>{t.label}</option>
          {/each}
        </select>
      </label>
      {#if currentType?.summary}
        <p class="hint">{currentType.summary}</p>
      {/if}
      <label>
        Notas y preferencias
        <input
          type="text"
          maxlength="500"
          placeholder="Alergias, alimentos que no le gustan, comidas que sí…"
          bind:value={notesDraft}
        />
      </label>
      <div class="actions">
        <button class="primary" type="submit" disabled={saving}>
          {saving ? 'Guardando…' : 'Guardar dieta'}
        </button>
        {#if savedMsg}<span class="ok">{savedMsg}</span>{/if}
        {#if currentDiet?.updated_at && !savedMsg}
          <span class="muted small">Guardada {currentDiet.updated_at.slice(0, 10)}</span>
        {/if}
      </div>
    </form>

    <section class="card plan-files">
      <div class="files-head">
        <h3><Icon name="file" size={15} /> Dieta del bariatra</h3>
        <button type="button" class="primary" onclick={() => fileInput?.click()} disabled={uploadBusy || !selected}>
          {uploadBusy ? 'Subiendo…' : 'Subir dieta'}
        </button>
      </div>
      <p class="hint">
        Sube el PDF o la foto con la dieta que te mandó el bariatra para revisarla rápido cuando la necesites.
      </p>
      <input
        type="file"
        accept=".pdf,application/pdf,image/*"
        hidden
        bind:this={fileInput}
        onchange={onDietFilePicked}
      />
      {#if memberFiles.length}
        <ul class="plan-list">
          {#each memberFiles as f (f.id)}
            <li>
              <span class="plan-icon">
                <Icon name={f.mime === 'application/pdf' || f.original_name?.toLowerCase().endsWith('.pdf') ? 'file' : 'images'} size={17} />
              </span>
              <span class="plan-info">
                <strong>{f.title || f.original_name}</strong>
                <small class="muted">{fmtFileDate(f.created_at)}{#if f.size} · {fmtSize(f.size)}{/if}</small>
              </span>
              {#if f.local}
                <span class="muted small">Subiendo…</span>
              {:else}
                {#if isDietImage(f)}
                  <button type="button" class="btn-view" onclick={() => openPhoto(mediaUrl(f.url), f.title || f.original_name)} title="Ver imagen ampliada">Ver</button>
                {:else}
                  <a class="btn-view" href={mediaUrl(f.url)} target="_blank" rel="noopener" title="Abrir dieta">Ver</a>
                {/if}
                <button type="button" class="ghost danger" onclick={() => removeDietFile(f)} title="Eliminar archivo" aria-label={`Eliminar ${f.title || f.original_name}`}>
                  <Icon name="trash" size={15} />
                </button>
              {/if}
            </li>
          {/each}
        </ul>
      {:else}
        <p class="empty small">Aún no hay dieta subida para {currentMember.name}.</p>
      {/if}
    </section>

    {#if currentType}
      <section class="card guide">
        <h3><Icon name="leaf" size={15} /> Pautas de la dieta {currentType.label.toLowerCase()}</h3>
        <div class="guide-grid">
          <div>
            <h4>Conviene</h4>
            <ul>
              {#each currentType.eat ?? [] as item (item)}<li>{item}</li>{/each}
            </ul>
          </div>
          <div>
            <h4>Con moderación</h4>
            <ul>
              {#each currentType.limit ?? [] as item (item)}<li>{item}</li>{/each}
            </ul>
          </div>
          {#if currentType.avoid?.length}
            <div>
              <h4>Evitar</h4>
              <ul class="avoid">
                {#each currentType.avoid as item (item)}<li>{item}</li>{/each}
              </ul>
            </div>
          {/if}
        </div>
        {#if currentDiet?.notes}
          <p class="notes"><strong>Notas:</strong> {currentDiet.notes}</p>
        {/if}
      </section>
    {/if}

    <section class="card ideas">
      <h3>
        <Icon name="utensils-crossed" size={15} /> Ideas con un ingrediente
        {#if aiConfigured}<span class="ai-badge" title="Búsqueda de recetas con IA activa">IA activa</span>{/if}
      </h3>
      <p class="hint">
        Escribe un ingrediente o elige uno de la despensa y verás ideas compatibles con la dieta de {currentMember.name}, recetas del recetario que lo usan{#if aiConfigured} y recetas propuestas por IA{/if}.
      </p>
      {#if !aiConfigured}
        <p class="hint">La búsqueda de recetas con IA no está activada en el servidor.</p>
      {/if}
      <form class="search" onsubmit={(e) => { e.preventDefault(); searchIdeas(); }}>
        <input
          type="text"
          list="dieta-ingredientes"
          placeholder="Por ejemplo: pollo, huevo, tomate…"
          aria-label="Ingrediente"
          value={ingredient}
          oninput={(e) => {
            ingredient = e.currentTarget.value;
            scheduleSearch();
          }}
        />
        <datalist id="dieta-ingredientes">
          {#each allIngredients as name (name)}<option value={name}></option>{/each}
        </datalist>
        <button class="primary" type="submit" disabled={!ingredient.trim() || searching}>
          {searching ? 'Buscando…' : 'Buscar ideas'}
        </button>
      </form>

      {#if quickIngredients.length}
        <div class="quick" role="group" aria-label="Ingredientes rápidos">
          {#if pantryNames.length}<span class="muted small">En la despensa:</span>{/if}
          {#each quickIngredients as name (name)}
            <button type="button" class="chip-btn" onclick={() => pickIngredient(name)}>{name}</button>
          {/each}
        </div>
      {/if}

      {#if searchError}<p class="error">{searchError}</p>{/if}

      {#if result}
        {#if result.message}
          <p class="hint result-msg">{result.message}</p>
        {/if}
        {#if result.ideas?.length}
          <h4>Para {result.ingredient.toLowerCase()} · {result.diet_label}</h4>
          <ul class="idea-list">
            {#each result.ideas as idea (idea.title)}
              <li>
                <strong>{idea.title}</strong>
                <small class="muted">{idea.detail}</small>
              </li>
            {/each}
          </ul>
        {/if}
        {#if result.recipes?.length}
          <h4>En tus recetas</h4>
          <ul class="idea-list">
            {#each result.recipes as r (r.id)}
              <li>
                <strong>{r.title}</strong>
                <small class="muted">{r.ingredients.split('\n').slice(0, 4).join(' · ')}</small>
              </li>
            {/each}
          </ul>
        {/if}
        {#if result.llm?.recipes?.length}
          <h4>Recetas con IA · {result.diet_label}</h4>
          {#if result.llm.note}<p class="hint">{result.llm.note}</p>{/if}
          <ul class="idea-list">
            {#each result.llm.recipes as r, i (i)}
              <li>
                <strong>{r.title}</strong>
                {#if r.summary}<small class="muted">{r.summary}</small>{/if}
                {#if r.ingredients?.length}<small class="muted">Ingredientes: {r.ingredients.join(' · ')}</small>{/if}
                {#if r.steps?.length}
                  <details>
                    <summary>Preparación</summary>
                    <ol>{#each r.steps as step, j (j)}<li>{step}</li>{/each}</ol>
                  </details>
                {/if}
                <div class="recipe-actions">
                  <button
                    type="button"
                    class="small-btn"
                    onclick={() => saveAiRecipe(r)}
                    disabled={savedRecipes[aiRecipeKey(r)] || savingRecipe === aiRecipeKey(r)}
                  >
                    {savedRecipes[aiRecipeKey(r)]
                      ? 'Guardada en el recetario'
                      : savingRecipe === aiRecipeKey(r)
                        ? 'Guardando…'
                        : 'Guardar en recetario'}
                  </button>
                </div>
              </li>
            {/each}
          </ul>
        {:else if result.llm?.error}
          <p class="hint result-msg">No se pudieron buscar recetas con IA: {result.llm.error}</p>
        {:else if result.llm?.note}
          <p class="hint result-msg">{result.llm.note}</p>
        {/if}
        {#if recipeMsg}<p class="ok result-msg">{recipeMsg}</p>{/if}
        {#if !result.ideas?.length && !result.recipes?.length && !result.llm?.recipes?.length && !result.llm?.note && !result.llm?.error && !result.message}
          <p class="hint result-msg">Sin ideas para ese ingrediente con esta dieta.</p>
        {/if}
      {/if}
    </section>

    <p class="muted small disclaimer">
      Las recomendaciones son orientativas y no sustituyen el consejo de un profesional sanitario.
      Revisa siempre las etiquetas si hay alergias o intolerancias.
    </p>
  {/if}
</div>

<style>
  .dieta {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 860px;
  }

  .dieta.embedded {
    max-width: none;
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

  .head p,
  .intro {
    margin: 0;
  }

  .chips-filter {
    display: flex;
    gap: 0.35rem;
    flex-wrap: wrap;
  }

  .chips-filter button,
  .chip-btn {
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

  .chip-btn:hover {
    border-color: var(--primary);
    color: var(--text);
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.85rem 1rem;
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }

  .card h3 {
    margin: 0;
    font-size: 0.95rem;
    display: flex;
    align-items: center;
    gap: 0.35rem;
  }

  .card h4 {
    margin: 0;
    font-size: 0.85rem;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    font-size: 0.8rem;
    color: var(--muted);
  }

  select,
  input {
    font: inherit;
    color: var(--text);
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.5rem 0.65rem;
    min-width: 0;
  }

  .hint {
    margin: 0;
    font-size: 0.82rem;
    color: var(--muted);
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    flex-wrap: wrap;
  }

  .small {
    font-size: 0.78rem;
  }

  .ok {
    color: var(--ok);
    font-size: 0.82rem;
  }

  .guide-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 0.75rem;
  }

  .guide-grid ul {
    margin: 0.3rem 0 0;
    padding-left: 1.1rem;
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    font-size: 0.85rem;
  }

  .guide-grid .avoid {
    color: #e5534b;
  }

  .notes {
    margin: 0;
    font-size: 0.85rem;
  }

  .files-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .plan-list {
    margin: 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .plan-list li {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    padding: 0.5rem 0.65rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  .plan-icon {
    display: inline-flex;
    color: var(--primary);
    flex-shrink: 0;
  }

  .plan-info {
    display: flex;
    flex-direction: column;
    min-width: 0;
    flex: 1;
  }

  .plan-info strong {
    font-size: 0.9rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .plan-info small {
    font-size: 0.75rem;
  }

  .btn-view {
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    border-radius: 999px;
    padding: 0.28rem 0.7rem;
    font-size: 0.8rem;
    font-family: inherit;
    text-decoration: none;
    flex-shrink: 0;
    cursor: pointer;
  }

  .btn-view:hover {
    border-color: var(--primary);
    color: var(--primary);
  }

  .small {
    font-size: 0.78rem;
  }

  .plan-files .empty {
    text-align: left;
    padding: 0.25rem 0;
  }

  .search {
    display: flex;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .search input {
    flex: 1 1 220px;
  }

  .quick {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    flex-wrap: wrap;
  }

  .result-msg {
    padding: 0.35rem 0;
  }

  .idea-list {
    margin: 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .idea-list li {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    padding: 0.5rem 0.65rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    font-size: 0.88rem;
  }

  .idea-list small {
    font-size: 0.8rem;
  }

  .idea-list details {
    margin-top: 0.25rem;
    font-size: 0.82rem;
  }

  .idea-list details summary {
    cursor: pointer;
    color: var(--primary);
  }

  .idea-list details ol {
    margin: 0.3rem 0 0;
    padding-left: 1.2rem;
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  .ai-badge {
    font-size: 0.68rem;
    font-weight: 500;
    color: var(--primary);
    border: 1px solid var(--primary);
    border-radius: 999px;
    padding: 0.1rem 0.45rem;
  }

  .recipe-actions {
    display: flex;
    justify-content: flex-end;
    margin-top: 0.25rem;
  }

  .small-btn {
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    border-radius: 999px;
    padding: 0.22rem 0.65rem;
    font-size: 0.76rem;
    cursor: pointer;
  }

  .small-btn:hover:not(:disabled) {
    border-color: var(--primary);
    color: var(--primary);
  }

  .small-btn:disabled {
    opacity: 0.65;
    cursor: default;
  }

  .disclaimer {
    margin: 0;
  }

  .empty {
    margin: 0;
    color: var(--muted);
    text-align: center;
    padding: 0.5rem 0;
  }

  .error {
    margin: 0;
    color: #e5534b;
  }
</style>
