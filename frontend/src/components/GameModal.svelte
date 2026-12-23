<script>
  // GameModal.svelte — crear (BGG o manual) y editar juegos.
  //
  // Props y callbacks (el padre, Games.svelte, es quien habla con la API y hace
  // las actualizaciones optimistas; este modal solo valida y llama):
  //   game: null | objeto juego. null/undefined => modo nuevo; objeto con id => edición.
  //   oncreated: async (payload, photoFile?) => Promise
  //       payload = { title, bgg_id?, year, image?, thumbnail?, min_players,
  //                   max_players, playing_time, collection, notes }
  //       El padre hace POST /api/games (+ postForm de la foto si existe) y cierra
  //       el modal (gameModal = null) al terminar. Si rechaza, el modal muestra
  //       err.message y permanece abierto para corregir.
  //   onupdated: async (id, patch, photoFile?) => Promise
  //       El padre hace PATCH /api/games/{id} (+ postForm si hay foto nueva) con
  //       optimismo/rollback y cierra el modal al terminar.
  //   ondelete: async (game) => Promise<boolean|void>
  //       El padre pide confirmación y borra de forma optimista. Cierra el modal.
  //   onclose: () => void — cierre sin guardar (Cancelar, Escape, overlay, atrás).
  import { onDestroy } from 'svelte';
  import {
    Dices,
    Search,
    Trash2,
    ImagePlus,
    X,
    Loader2,
    Clock,
  } from 'lucide-svelte';
  import { backguard } from '../lib/backguard.js';
  import { api } from '../lib/api.svelte.js';
  import { SCORE_SHEETS } from '../lib/scoreSheets.js';

  let {
    game = null,
    stats = null,
    oncreated = async () => {},
    onupdated = async () => {},
    ondelete = async () => false,
    onclose = () => {},
  } = $props();

  const COLLECTIONS = [
    { key: 'owned', label: 'En propiedad' },
    { key: 'other', label: 'No propio' },
    { key: 'wishlist', label: 'Lista de deseos' },
  ];

  // svelte-ignore state_referenced_locally
  const isEdit = Boolean(game?.id);

  // ---------- Edición ----------
  // svelte-ignore state_referenced_locally
  let title = $state(game?.title ?? '');
  // svelte-ignore state_referenced_locally
  let collection = $state(game?.collection ?? 'owned');
  // svelte-ignore state_referenced_locally
  let year = $state(game?.year ? String(game.year) : '');
  // svelte-ignore state_referenced_locally
  let minPlayers = $state(game?.min_players ? String(game.min_players) : '');
  // svelte-ignore state_referenced_locally
  let maxPlayers = $state(game?.max_players ? String(game.max_players) : '');
  // svelte-ignore state_referenced_locally
  let playingTime = $state(game?.playing_time ? String(game.playing_time) : '');
  // svelte-ignore state_referenced_locally
  let cost = $state(game?.cost != null ? String(game.cost) : '');
  // svelte-ignore state_referenced_locally
  let newValue = $state(game?.new_value != null ? String(game.new_value) : '');
  // svelte-ignore state_referenced_locally
  let notes = $state(game?.notes ?? '');
  // svelte-ignore state_referenced_locally
  let scoreSheet = $state(game?.score_sheet ?? '');
  let error = $state('');
  let busy = $state(false);

  let editFileInput = $state(null);
  let editPhoto = $state(null);
  let editPreview = $state('');
  let editUrl = null;

  // ---------- Nuevo: pestañas ----------
  let mode = $state('bgg');

  // ---------- Nuevo: BGG ----------
  let bggQuery = $state('');
  let bggResults = $state([]);
  let bggSearched = $state(false);
  let bggSearching = $state(false);
  let bggError = $state('');
  let selected = $state(null);
  let loadingThing = $state(false);
  let bggCollection = $state('owned');
  let bggScoreSheet = $state('');
  let bggCost = $state('');
  let bggNewValue = $state('');
  let bggBusy = $state(false);
  let searchSeq = 0;
  let thingSeq = 0;

  // ---------- Nuevo: manual ----------
  let mTitle = $state('');
  let mYear = $state('');
  let mMin = $state('');
  let mMax = $state('');
  let mTime = $state('');
  let mCollection = $state('owned');
  let mScoreSheet = $state('');
  let mCost = $state('');
  let mNewValue = $state('');
  let mNotes = $state('');
  let mPhoto = $state(null);
  let mPreview = $state('');
  let manualError = $state('');
  let manualBusy = $state(false);
  let manualFileInput = $state(null);
  let manualUrl = null;

  onDestroy(() => {
    if (editUrl) URL.revokeObjectURL(editUrl);
    if (manualUrl) URL.revokeObjectURL(manualUrl);
  });

  function parseIntOrNull(value) {
    const raw = String(value ?? '').trim();
    if (raw === '') return null;
    const n = parseInt(raw, 10);
    return Number.isFinite(n) ? n : null;
  }

  function intOrZero(value) {
    const n = parseInt(String(value ?? '').trim(), 10);
    return Number.isFinite(n) && n > 0 ? n : 0;
  }

  function priceValue(value) {
    const raw = String(value ?? '').trim();
    if (raw === '') return { ok: true, value: null };
    const n = Number(raw.replace(',', '.'));
    if (!Number.isFinite(n) || n < 0) return { ok: false, value: null };
    return { ok: true, value: Math.round(n * 100) / 100 };
  }

  function formatScoreLocal(score) {
    const n = Number(score);
    if (!Number.isFinite(n)) return '—';
    return String(Math.round(n * 100) / 100).replace('.', ',');
  }

  function playersLabel(min, max) {
    const a = Number(min) || 0;
    const b = Number(max) || 0;
    if (!a && !b) return 'Jugadores sin indicar';
    if (a && b) {
      if (a === b) return `${a} ${a === 1 ? 'jugador' : 'jugadores'}`;
      return `${a}–${b} jugadores`;
    }
    if (b) return `Hasta ${b} jugadores`;
    return `Desde ${a} jugadores`;
  }

  function pickEditPhoto(e) {
    const file = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!file) return;
    if (editUrl) URL.revokeObjectURL(editUrl);
    editUrl = URL.createObjectURL(file);
    editPreview = editUrl;
    editPhoto = file;
  }

  function pickManualPhoto(e) {
    const file = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!file) return;
    if (manualUrl) URL.revokeObjectURL(manualUrl);
    manualUrl = URL.createObjectURL(file);
    mPreview = manualUrl;
    mPhoto = file;
  }

  function clearManualPhoto() {
    if (manualUrl) URL.revokeObjectURL(manualUrl);
    manualUrl = null;
    mPreview = '';
    mPhoto = null;
  }

  // ---------- Guardar edición ----------
  async function saveEdit(e) {
    e.preventDefault();
    if (busy) return;
    error = '';
    if (!title.trim()) {
      error = 'Escribe el título del juego.';
      return;
    }
    const costRes = priceValue(cost);
    if (!costRes.ok) {
      error = 'El costo debe ser un número positivo.';
      return;
    }
    const newRes = priceValue(newValue);
    if (!newRes.ok) {
      error = 'El valor nuevo debe ser un número positivo.';
      return;
    }
    const patch = {
      title: title.trim(),
      collection,
      year: parseIntOrNull(year),
      min_players: intOrZero(minPlayers),
      max_players: intOrZero(maxPlayers),
      playing_time: intOrZero(playingTime),
      score_sheet: scoreSheet,
      cost: costRes.value,
      new_value: newRes.value,
      notes: notes.trim(),
    };
    if (patch.min_players > 0 && patch.max_players > 0 && patch.min_players > patch.max_players) {
      error = 'El mínimo de jugadores no puede superar el máximo.';
      return;
    }
    busy = true;
    try {
      await onupdated(game.id, patch, editPhoto);
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function remove() {
    if (busy) return;
    error = '';
    busy = true;
    try {
      await ondelete(game);
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  // ---------- BGG ----------
  async function searchBgg(e) {
    e?.preventDefault();
    if (bggSearching) return;
    const q = bggQuery.trim();
    if (!q) {
      bggError = 'Escribe el título del juego que quieres buscar.';
      return;
    }
    bggSearching = true;
    bggError = '';
    selected = null;
    bggResults = [];
    bggSearched = false;
    const seq = ++searchSeq;
    try {
      const rows = await api.get('/api/games/bgg/search?q=' + encodeURIComponent(q));
      if (seq !== searchSeq) return;
      bggResults = Array.isArray(rows) ? rows : [];
      bggSearched = true;
    } catch (err) {
      if (seq !== searchSeq) return;
      bggError = err.message;
    } finally {
      if (seq === searchSeq) bggSearching = false;
    }
  }

  async function pickThing(row) {
    if (loadingThing) return;
    loadingThing = true;
    bggError = '';
    bggBusy = false;
    selected = null;
    const seq = ++thingSeq;
    try {
      const thing = await api.get('/api/games/bgg/thing?id=' + encodeURIComponent(row.bgg_id));
      if (seq !== thingSeq) return;
      selected = thing;
      bggScoreSheet = SCORE_SHEETS.find((s) => s.match?.(thing))?.id ?? '';
    } catch (err) {
      if (seq !== thingSeq) return;
      bggError = err.message;
    } finally {
      if (seq === thingSeq) loadingThing = false;
    }
  }

  async function addFromBgg() {
    if (!selected || bggBusy) return;
    bggError = '';
    const costRes = priceValue(bggCost);
    if (!costRes.ok) {
      bggError = 'El costo debe ser un número positivo.';
      return;
    }
    const newRes = priceValue(bggNewValue);
    if (!newRes.ok) {
      bggError = 'El valor nuevo debe ser un número positivo.';
      return;
    }
    bggBusy = true;
    const payload = {
      title: selected.title,
      bgg_id: selected.bgg_id,
      year: selected.year ?? null,
      image: selected.image ?? null,
      thumbnail: selected.thumbnail ?? null,
      min_players: Number(selected.min_players) || 0,
      max_players: Number(selected.max_players) || 0,
      playing_time: Number(selected.playing_time) || 0,
      collection: bggCollection,
      score_sheet: bggScoreSheet,
      cost: costRes.value,
      new_value: newRes.value,
      notes: '',
    };
    try {
      await oncreated(payload, null);
    } catch (err) {
      bggError = err.message;
    } finally {
      bggBusy = false;
    }
  }

  // ---------- Manual ----------
  async function addManual(e) {
    e.preventDefault();
    if (manualBusy) return;
    manualError = '';
    if (!mTitle.trim()) {
      manualError = 'Escribe el título del juego.';
      return;
    }
    const costRes = priceValue(mCost);
    if (!costRes.ok) {
      manualError = 'El costo debe ser un número positivo.';
      return;
    }
    const newRes = priceValue(mNewValue);
    if (!newRes.ok) {
      manualError = 'El valor nuevo debe ser un número positivo.';
      return;
    }
    const payload = {
      title: mTitle.trim(),
      year: parseIntOrNull(mYear),
      min_players: intOrZero(mMin),
      max_players: intOrZero(mMax),
      playing_time: intOrZero(mTime),
      collection: mCollection,
      score_sheet: mScoreSheet,
      cost: costRes.value,
      new_value: newRes.value,
      notes: mNotes.trim(),
    };
    if (payload.min_players > 0 && payload.max_players > 0 && payload.min_players > payload.max_players) {
      manualError = 'El mínimo de jugadores no puede superar el máximo.';
      return;
    }
    manualBusy = true;
    try {
      await oncreated(payload, mPhoto);
    } catch (err) {
      manualError = err.message;
    } finally {
      manualBusy = false;
    }
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div
  class="overlay"
  use:backguard={onclose}
  role="dialog"
  aria-modal="true"
  tabindex="-1"
  onclick={(e) => e.target === e.currentTarget && onclose()}
  onkeydown={(e) => e.key === 'Escape' && onclose()}
>
  {#if isEdit}
    <form class="modal" onsubmit={saveEdit}>
      <h3>Editar juego</h3>

      <div class="photo-row">
        {#if editPreview || game?.thumbnail || game?.image}
          <img
            class="thumb"
            src={editPreview || game?.thumbnail || game?.image}
            alt={`Portada de ${title || game?.title || 'juego'}`}
          />
        {:else}
          <span class="thumb placeholder" aria-hidden="true">
            <Dices size={22} strokeWidth={1.5} />
          </span>
        {/if}
        <button type="button" class="photo-btn" onclick={() => editFileInput?.click()}>
          <ImagePlus size={15} strokeWidth={1.5} />
          {editPhoto ? 'Cambiar selección' : 'Cambiar foto'}
        </button>
        <input
          bind:this={editFileInput}
          type="file"
          accept="image/*"
          hidden
          onchange={pickEditPhoto}
        />
      </div>

      <label>
        Título
        <input type="text" placeholder="Título" bind:value={title} required />
      </label>

      <div class="row">
        <label>
          Colección
          <select bind:value={collection}>
            {#each COLLECTIONS as c (c.key)}
              <option value={c.key}>{c.label}</option>
            {/each}
          </select>
        </label>
        <label>
          Año
          <input type="text" inputmode="numeric" placeholder="2020" bind:value={year} />
        </label>
      </div>

      <div class="row three">
        <label>
          Mín. jugadores
          <input type="text" inputmode="numeric" placeholder="2" bind:value={minPlayers} />
        </label>
        <label>
          Máx. jugadores
          <input type="text" inputmode="numeric" placeholder="4" bind:value={maxPlayers} />
        </label>
        <label>
          Duración (min)
          <input type="text" inputmode="numeric" placeholder="45" bind:value={playingTime} />
        </label>
      </div>

      <div class="row">
        <label>
          Cuánto me costó
          <input type="text" inputmode="decimal" placeholder="0,00" bind:value={cost} />
        </label>
        <label>
          En cuánto está nuevo
          <input type="text" inputmode="decimal" placeholder="0,00" bind:value={newValue} />
        </label>
      </div>

      <label>
        Hoja de puntos
        <select bind:value={scoreSheet}>
          <option value="">Detectar automáticamente</option>
          {#each SCORE_SHEETS as s (s.id)}
            <option value={s.id}>{s.name}</option>
          {/each}
        </select>
        <small class="hint">Vacío = detectar por el nombre del juego.</small>
      </label>

      <label>
        Notas
        <textarea rows="3" placeholder="Notas" bind:value={notes}></textarea>
      </label>

      {#if stats && stats.sessions > 0}
        <div class="game-stats">
          <h4>Estadísticas del juego</h4>
          <div class="gs-grid">
            <div>
              <span>Partidas</span>
              <strong>{stats.sessions}</strong>
            </div>
            <div>
              <span>Récord</span>
              <strong>{stats.best != null ? `${formatScoreLocal(stats.best)} pts` : '—'}</strong>
              {#if stats.bestNames?.length}
                <small>{stats.bestNames.join(', ')}</small>
              {/if}
            </div>
            <div>
              <span>Media</span>
              <strong>
                {stats.average != null
                  ? formatScoreLocal(Math.round(stats.average * 10) / 10)
                  : '—'}
              </strong>
            </div>
            <div>
              <span>Peor puntuación</span>
              <strong>{stats.worst != null ? formatScoreLocal(stats.worst) : '—'}</strong>
            </div>
          </div>
          {#if stats.topWinner}
            <p class="hint">
              Más victorias: {stats.topWinner.name} ({stats.topWinner.wins})
            </p>
          {/if}
        </div>
      {/if}

      {#if error}
        <p class="error" role="alert">{error}</p>
      {/if}

      <div class="actions">
        <button type="button" class="danger icon-text" onclick={remove} disabled={busy}>
          <Trash2 size={15} strokeWidth={1.5} /> Eliminar
        </button>
        <span class="spacer"></span>
        <button type="button" onclick={() => onclose()} disabled={busy}>Cancelar</button>
        <button type="submit" class="primary" disabled={busy}>
          {busy ? 'Guardando…' : 'Guardar'}
        </button>
      </div>
    </form>
  {:else}
    <div class="modal">
      <h3>Nuevo juego</h3>

      <div class="mode-tabs" role="tablist" aria-label="Forma de añadir el juego">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'bgg'}
          class:active={mode === 'bgg'}
          onclick={() => (mode = 'bgg')}
        >
          Buscar en BGG
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'manual'}
          class:active={mode === 'manual'}
          onclick={() => (mode = 'manual')}
        >
          Añadir manual
        </button>
      </div>

      {#if mode === 'bgg'}
        <form class="search-row" onsubmit={searchBgg}>
          <input
            type="search"
            placeholder="Título del juego en BoardGameGeek"
            aria-label="Buscar en BoardGameGeek"
            bind:value={bggQuery}
            disabled={bggSearching}
          />
          <button type="submit" class="primary" disabled={bggSearching}>
            {#if bggSearching}
              <Loader2 class="spin" size={14} strokeWidth={1.5} />
              Buscando…
            {:else}
              <Search size={14} strokeWidth={1.5} />
              Buscar en BGG
            {/if}
          </button>
        </form>

        {#if bggSearching}
          <p class="loading">
            <Loader2 class="spin" size={15} strokeWidth={1.5} /> Buscando en BoardGameGeek…
          </p>
        {:else if loadingThing}
          <p class="loading">
            <Loader2 class="spin" size={15} strokeWidth={1.5} /> Cargando ficha…
          </p>
        {:else if bggSearched && bggResults.length === 0}
          <p class="hint">No se encontraron juegos en BoardGameGeek.</p>
        {:else if bggResults.length > 0}
          <ul class="results" aria-label="Resultados de BoardGameGeek">
            {#each bggResults as r (r.bgg_id)}
              <li>
                <button
                  type="button"
                  class:active={selected?.bgg_id === r.bgg_id}
                  onclick={() => pickThing(r)}
                >
                  <span class="res-title">{r.title}</span>
                  {#if r.year}<span class="res-year">{r.year}</span>{/if}
                </button>
              </li>
            {/each}
          </ul>
        {:else}
          <p class="hint">
            Busca un juego por su título para traer portada, año, jugadores y duración desde
            BoardGameGeek. Si la búsqueda pide token, descarga el CSV de tu colección desde
            BoardGameGeek (con tu sesión iniciada) e impórtalo con «Importar CSV de BGG» en la
            pestaña Juegos.
          </p>
        {/if}

        {#if selected}
          <div class="preview">
            <div class="preview-cover">
              {#if selected.thumbnail || selected.image}
                <img
                  src={selected.thumbnail || selected.image}
                  alt={`Portada de ${selected.title}`}
                />
              {:else}
                <Dices size={24} strokeWidth={1.5} />
              {/if}
            </div>
            <div class="preview-info">
              <strong>{selected.title}</strong>
              <div class="preview-meta">
                {#if selected.year}<span>{selected.year}</span>{/if}
                <span>{playersLabel(selected.min_players, selected.max_players)}</span>
                {#if Number(selected.playing_time) > 0}
                  <span class="inline-meta">
                    <Clock size={12} strokeWidth={1.5} /> {selected.playing_time} min
                  </span>
                {/if}
              </div>
              {#if selected.description}
                <p class="preview-desc">{selected.description}</p>
              {/if}
            </div>
          </div>

          <label>
            Colección
            <select bind:value={bggCollection} disabled={bggBusy}>
              {#each COLLECTIONS as c (c.key)}
                <option value={c.key}>{c.label}</option>
              {/each}
            </select>
          </label>

          <label>
            Hoja de puntos
            <select bind:value={bggScoreSheet} disabled={bggBusy}>
              <option value="">Detectar automáticamente</option>
              {#each SCORE_SHEETS as s (s.id)}
                <option value={s.id}>{s.name}</option>
              {/each}
            </select>
            <small class="hint">Vacío = detectar por el nombre del juego.</small>
          </label>

          <div class="row">
            <label>
              Cuánto me costó
              <input
                type="text"
                inputmode="decimal"
                placeholder="0,00"
                bind:value={bggCost}
                disabled={bggBusy}
              />
            </label>
            <label>
              En cuánto está nuevo
              <input
                type="text"
                inputmode="decimal"
                placeholder="0,00"
                bind:value={bggNewValue}
                disabled={bggBusy}
              />
            </label>
          </div>
        {/if}

        {#if bggError}
          <p class="error" role="alert">{bggError}</p>
        {/if}

        <div class="actions">
          <span class="spacer"></span>
          <button type="button" onclick={() => onclose()} disabled={bggBusy}>Cancelar</button>

          <button
            type="button"
            class="primary"
            onclick={addFromBgg}
            disabled={!selected || bggBusy || loadingThing}
          >
            {bggBusy ? 'Añadiendo…' : 'Añadir juego'}
          </button>
        </div>
      {:else}
        <form class="manual-form" onsubmit={addManual}>
          <div class="photo-row">
            {#if mPreview}
              <img class="thumb" src={mPreview} alt="Vista previa de la portada" />
            {:else}
              <span class="thumb placeholder" aria-hidden="true">
                <ImagePlus size={22} strokeWidth={1.5} />
              </span>
            {/if}
            <button type="button" class="photo-btn" onclick={() => manualFileInput?.click()}>
              <ImagePlus size={15} strokeWidth={1.5} />
              {mPhoto ? 'Cambiar foto' : 'Añadir foto'}
            </button>
            {#if mPhoto}
              <button type="button" class="ghost icon-text" onclick={clearManualPhoto}>
                <X size={15} strokeWidth={1.5} /> Quitar
              </button>
            {/if}
            <input
              bind:this={manualFileInput}
              type="file"
              accept="image/*"
              hidden
              onchange={pickManualPhoto}
            />
          </div>

          <label>
            Título
            <input
              type="text"
              placeholder="Nombre del juego"
              bind:value={mTitle}
              required
            />
          </label>

          <div class="row">
            <label>
              Año
              <input type="text" inputmode="numeric" placeholder="2020" bind:value={mYear} />
            </label>
            <label>
              Colección
              <select bind:value={mCollection}>
                {#each COLLECTIONS as c (c.key)}
                  <option value={c.key}>{c.label}</option>
                {/each}
              </select>
            </label>
          </div>

          <div class="row three">
            <label>
              Mín. jugadores
              <input type="text" inputmode="numeric" placeholder="2" bind:value={mMin} />
            </label>
            <label>
              Máx. jugadores
              <input type="text" inputmode="numeric" placeholder="4" bind:value={mMax} />
            </label>
            <label>
              Duración (min)
              <input type="text" inputmode="numeric" placeholder="45" bind:value={mTime} />
            </label>
          </div>

          <div class="row">
            <label>
              Cuánto me costó
              <input type="text" inputmode="decimal" placeholder="0,00" bind:value={mCost} />
            </label>
            <label>
              En cuánto está nuevo
              <input type="text" inputmode="decimal" placeholder="0,00" bind:value={mNewValue} />
            </label>
          </div>

          <label>
            Hoja de puntos
            <select bind:value={mScoreSheet}>
              <option value="">Detectar automáticamente</option>
              {#each SCORE_SHEETS as s (s.id)}
                <option value={s.id}>{s.name}</option>
              {/each}
            </select>
            <small class="hint">Vacío = detectar por el nombre del juego.</small>
          </label>

          <label>
            Notas
            <textarea rows="2" placeholder="Notas opcionales" bind:value={mNotes}></textarea>
          </label>

          {#if manualError}
            <p class="error" role="alert">{manualError}</p>
          {/if}

          <div class="actions">
            <span class="spacer"></span>
            <button type="button" onclick={() => onclose()} disabled={manualBusy}>Cancelar</button>
            <button type="submit" class="primary" disabled={manualBusy}>
              {manualBusy ? 'Añadiendo…' : 'Añadir'}
            </button>
          </div>
        </form>
      {/if}
    </div>
  {/if}
</div>

<style>
  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.5);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 60;
  }

  .modal {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.25rem;
    width: min(480px, 100%);
    max-height: 90dvh;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  h3 {
    margin: 0;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.85rem;
    min-width: 0;
  }

  .row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.6rem;
    min-width: 0;
  }

  .row.three {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .mode-tabs {
    display: flex;
    gap: 0.3rem;
    background: var(--bg);
    border: 1px solid var(--border);
    padding: 0.22rem;
    border-radius: var(--radius);
  }

  .mode-tabs button {
    flex: 1;
    border: none;
    background: transparent;
    padding: 0.42rem 0.5rem;
    border-radius: 8px;
    font-size: 0.85rem;
    color: var(--muted);
  }

  .mode-tabs button:hover {
    background: var(--surface-2);
    color: var(--text);
  }

  .mode-tabs button.active {
    background: var(--primary-soft);
    color: var(--primary);
    font-weight: 500;
  }

  .search-row {
    display: flex;
    gap: 0.45rem;
    min-width: 0;
  }

  .search-row input {
    flex: 1;
    min-width: 0;
  }

  .search-row button {
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    white-space: nowrap;
  }

  .hint {
    margin: 0;
    font-size: 0.85rem;
    color: var(--muted);
  }

  .game-stats {
    border: 1px solid var(--border);
    background: var(--bg);
    border-radius: var(--radius);
    padding: 0.65rem 0.75rem;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .game-stats h4 {
    margin: 0;
    font-size: 0.82rem;
    color: var(--muted);
    font-weight: 600;
  }

  .gs-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.5rem;
  }

  .gs-grid > div {
    display: flex;
    flex-direction: column;
    gap: 0.05rem;
    min-width: 0;
  }

  .gs-grid span {
    font-size: 0.7rem;
    color: var(--muted);
  }

  .gs-grid strong {
    font-size: 0.95rem;
    line-height: 1.2;
  }

  .gs-grid small {
    font-size: 0.7rem;
    color: var(--muted);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .loading {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    margin: 0;
    font-size: 0.85rem;
    color: var(--muted);
  }

  .results {
    list-style: none;
    margin: 0;
    padding: 0.3rem;
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    max-height: 210px;
    overflow-y: auto;
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  .results li button {
    width: 100%;
    text-align: left;
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.5rem;
    border: 1px solid transparent;
    background: transparent;
    padding: 0.45rem 0.55rem;
    border-radius: 8px;
  }

  .results li button:hover {
    background: var(--surface-2);
    border-color: transparent;
  }

  .results li button.active {
    background: var(--primary-soft);
    border-color: var(--primary);
  }

  .res-title {
    font-weight: 500;
    font-size: 0.88rem;
    overflow-wrap: anywhere;
    min-width: 0;
  }

  .res-year {
    color: var(--muted);
    font-size: 0.78rem;
    flex-shrink: 0;
  }

  .preview {
    display: flex;
    gap: 0.75rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.65rem;
    background: var(--bg);
    min-width: 0;
  }

  .preview-cover {
    width: 84px;
    height: 112px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--muted);
    overflow: hidden;
    display: grid;
    place-items: center;
    flex-shrink: 0;
  }

  .preview-cover img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .preview-info {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  .preview-info strong {
    font-size: 0.98rem;
    overflow-wrap: anywhere;
  }

  .preview-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 0.15rem 0.55rem;
    font-size: 0.8rem;
    color: var(--muted);
  }

  .inline-meta {
    display: inline-flex;
    align-items: center;
    gap: 0.2rem;
  }

  .preview-desc {
    margin: 0.2rem 0 0;
    font-size: 0.78rem;
    color: var(--muted);
    display: -webkit-box;
    line-clamp: 4;
    -webkit-line-clamp: 4;
    -webkit-box-orient: vertical;
    overflow: hidden;
    overflow-wrap: anywhere;
  }

  .photo-row {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    flex-wrap: wrap;
  }

  .thumb {
    width: 64px;
    height: 64px;
    border-radius: var(--radius);
    object-fit: cover;
    border: 1px solid var(--border);
    flex-shrink: 0;
  }

  .thumb.placeholder {
    display: grid;
    place-items: center;
    background: var(--surface-2);
    color: var(--muted);
  }

  .photo-btn,
  .icon-text {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .manual-form {
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
    margin-top: 0.1rem;
  }

  .spacer {
    flex: 1;
  }

  .error {
    margin: 0;
  }
</style>
