<script>
  import Icon from './Icon.svelte';
  import { api } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';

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
      if (m.type !== 'medical.diet') return;
      const p = m.payload ?? {};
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
              </li>
            {/each}
          </ul>
        {:else if result.llm?.error}
          <p class="hint result-msg">No se pudieron buscar recetas con IA: {result.llm.error}</p>
        {:else if result.llm?.note}
          <p class="hint result-msg">{result.llm.note}</p>
        {/if}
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
    color: #fff;
  }

  .chip-btn:hover {
    border-color: var(--primary);
    color: var(--text);
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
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
    border-radius: 10px;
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
    color: #3fb950;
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
    border-radius: 10px;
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
