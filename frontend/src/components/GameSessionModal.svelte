<script>
  // GameSessionModal.svelte — registrar una partida con jugadores y puntuaciones.
  //
  // Props y callbacks (el padre, Games.svelte, habla con la API y actualiza
  // optimistamente; este modal valida, construye el payload y llama):
  //   games: array de juegos (GET /api/games)
  //   players: array de jugadores (GET /api/games/players: familia + invitados)
  //   members: array de miembros de la familia (fallback de color/avatar)
  //   session: objeto de sesión existente para editar (null = nueva partida).
  //   oncreated: async (payload, photoFile?) => Promise
  //       payload = { game_id, played_at, location, duration_minutes, notes,
  //                   winner_rule, players: [{ player_id, score }] }
  //       El padre inserta la fila optimista, POSTea /api/games/sessions (+ foto
  //       con postForm si existe), reconcilia y cierra el modal. Si rechaza, el
  //       modal muestra err.message y sigue abierto.
  //   onupdated: async (sessionId, payload, photoFile?) => Promise
  //       Igual que oncreated pero para PATCH /api/games/sessions/{id}.
  //   onplayercreated: (player) => void — aviso al padre cuando se crea un
  //       invitado nuevo aquí mismo (POST /api/games/players) para que lo sume a
  //       su lista de jugadores.
  //   onclose: () => void — cierre sin guardar (Cancelar, Escape, overlay, atrás).
  import { onDestroy } from 'svelte';
  import { X, ImagePlus, Timer, Square, RotateCcw } from 'lucide-svelte';
  import { backguard } from '../lib/backguard.js';
  import { api } from '../lib/api.svelte.js';
  import { detectScoreSheet, sheetValuesTotal, sheetWinnerRule } from '../lib/scoreSheets.js';

  let {
    games = [],
    players = [],
    members = [],
    session = null,
    oncreated = async () => {},
    onupdated = async () => {},
    onplayercreated = () => {},
    onclose = () => {},
  } = $props();

  // svelte-ignore state_referenced_locally
  const isEdit = Boolean(session?.id);
  const now = new Date();
  const pad2 = (n) => String(n).padStart(2, '0');
  const todayStr = `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
  const timeStr = `${pad2(now.getHours())}:${pad2(now.getMinutes())}`;

  function initialDateTime() {
    const iso = session?.played_at;
    if (iso) {
      const m = String(iso).match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})?/);
      if (m) return { day: m[1], time: `${m[2]}:${m[3] ?? '00'}` };
    }
    return { day: todayStr, time: timeStr };
  }
  const initialDT = initialDateTime();

  function initialSelected() {
    if (!session) return [];
    return (session.players ?? []).map((p) => {
      const known = players.find((x) => x.id === p.player_id);
      return {
        player_id: p.player_id,
        name: p.name,
        member_id: p.member_id ?? known?.member_id ?? null,
        member_color: p.member_color ?? known?.member_color ?? null,
        member_avatar: p.member_avatar ?? known?.member_avatar ?? null,
        is_member: known?.is_member ?? (p.member_id != null),
        score: p.score != null ? String(p.score) : '0',
        values: { ...(p.details?.categories ?? {}) },
        instantWin: p.details?.instant_win ?? '',
      };
    });
  }

  // svelte-ignore state_referenced_locally
  let gameId = $state(session ? String(session.game_id ?? '') : '');
  let day = $state(initialDT.day);
  let time = $state(initialDT.time);
  // svelte-ignore state_referenced_locally
  let location = $state(session?.location ?? '');
  // svelte-ignore state_referenced_locally
  let duration = $state(session?.duration_minutes ? String(session.duration_minutes) : '');
  // svelte-ignore state_referenced_locally
  let notes = $state(session?.notes ?? '');
  // svelte-ignore state_referenced_locally
  let winnerRule = $state(session?.winner_rule === 'lowest' ? 'lowest' : 'highest');

  let selected = $state(initialSelected());
  let addPlayerSel = $state('');
  let guestName = $state('');
  let guestError = $state('');
  let guestBusy = $state(false);

  let sessionPhoto = $state(null);
  let sessionPreview = $state('');
  let sessionUrl = null;
  // svelte-ignore state_referenced_locally
  const existingImage = session?.image ?? '';
  let fileInput = $state(null);

  // ---------- Timer ----------
  let timerStart = $state(null);
  let timerEnd = $state(null);
  let timerTick = $state(0);
  let timerStartDay = $state('');
  let timerStartTime = $state('');
  let timerInterval = null;

  let error = $state('');
  let busy = $state(false);

  const selectedGame = $derived(games.find((g) => String(g.id) === String(gameId)) ?? null);
  const activeSheet = $derived(detectScoreSheet(selectedGame));

  const timerActive = $derived(timerStart !== null);
  const timerRunning = $derived(timerStart !== null && timerEnd === null);
  const elapsedMs = $derived.by(() => {
    if (timerStart === null) return 0;
    const end = timerEnd ?? timerTick;
    return Math.max(0, end - timerStart);
  });
  const elapsedLabel = $derived.by(() => {
    const total = Math.floor(elapsedMs / 1000);
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    return h > 0 ? `${pad2(h)}:${pad2(m)}:${pad2(s)}` : `${pad2(m)}:${pad2(s)}`;
  });

  $effect(() => {
    if (!timerActive) return;
    duration = String(Math.max(1, Math.round(elapsedMs / 60000)));
  });

  function clearTimerInterval() {
    if (timerInterval) {
      clearInterval(timerInterval);
      timerInterval = null;
    }
  }

  function startTimer() {
    const now = new Date();
    const ms = now.getTime();
    timerStart = ms;
    timerEnd = null;
    timerTick = ms;
    timerStartDay = `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
    timerStartTime = `${pad2(now.getHours())}:${pad2(now.getMinutes())}`;
    day = timerStartDay;
    time = timerStartTime;
    clearTimerInterval();
    timerInterval = setInterval(() => {
      timerTick = Date.now();
    }, 500);
  }

  function stopTimer() {
    if (timerStart === null || timerEnd !== null) return;
    const ms = Date.now();
    timerEnd = ms;
    timerTick = ms;
    clearTimerInterval();
  }

  onDestroy(() => {
    clearTimerInterval();
    if (sessionUrl) URL.revokeObjectURL(sessionUrl);
  });

  function initial(name) {
    const s = String(name ?? '').trim();
    return s ? s.slice(0, 1).toUpperCase() : '?';
  }

  function playerColor(p) {
    if (p.member_color) return p.member_color;
    const m = members.find((x) => x.id === p.member_id);
    return m?.color || '';
  }

  function parseScore(raw) {
    const s = String(raw ?? '').trim();
    if (s === '') return NaN;
    return Number(s.replace(',', '.'));
  }

  const availablePlayers = $derived(
    players.filter((p) => !selected.some((s) => s.player_id === p.id))
  );

  function formatPoints(n) {
    const rounded = Math.round((Number(n) || 0) * 100) / 100;
    return String(rounded).replace('.', ',');
  }

  function toggleInstantWin(p, key) {
    p.instantWin = p.instantWin === key ? '' : key;
  }

  const liveResult = $derived.by(() => {
    if (!selected.length) return null;
    if (activeSheet) {
      const instant = selected.filter((p) => p.instantWin);
      if (instant.length) {
        const winners = instant.map((p) => p.name);
        return { winners, tie: winners.length > 1 };
      }
      const nums = selected.map((p) => sheetValuesTotal(activeSheet, p.values));
      const rule = sheetWinnerRule(activeSheet);
      const target = rule === 'lowest' ? Math.min(...nums) : Math.max(...nums);
      const winners = selected.filter((p, i) => nums[i] === target).map((p) => p.name);
      return { winners, tie: winners.length > 1 };
    }
    const nums = selected.map((p) => parseScore(p.score));
    if (nums.some((n) => Number.isNaN(n))) return null;
    const target = winnerRule === 'lowest' ? Math.min(...nums) : Math.max(...nums);
    const winners = selected.filter((p, i) => nums[i] === target).map((p) => p.name);
    return { winners, tie: winners.length > 1 };
  });

  function addSelectedPlayer() {
    const p = players.find((x) => String(x.id) === addPlayerSel);
    if (!p) return;
    if (selected.some((s) => s.player_id === p.id)) return;
    selected = [
      ...selected,
      {
        player_id: p.id,
        name: p.name,
        member_id: p.member_id ?? null,
        member_color: p.member_color ?? null,
        member_avatar: p.member_avatar ?? null,
        is_member: p.is_member,
        score: '0',
        values: {},
        instantWin: '',
      },
    ];
    addPlayerSel = '';
  }

  function removePlayer(playerId) {
    selected = selected.filter((p) => p.player_id !== playerId);
  }

  async function addGuest() {
    if (guestBusy) return;
    const name = guestName.trim();
    if (!name) {
      guestError = 'Escribe el nombre del invitado.';
      return;
    }
    guestError = '';
    guestBusy = true;
    try {
      const saved = await api.post('/api/games/players', { name });
      onplayercreated(saved);
      if (!selected.some((p) => p.player_id === saved.id)) {
        selected = [
          ...selected,
          {
            player_id: saved.id,
            name: saved.name,
            member_id: saved.member_id ?? null,
            member_color: saved.member_color ?? null,
            member_avatar: saved.member_avatar ?? null,
            is_member: saved.is_member,
            score: '0',
            values: {},
            instantWin: '',
          },
        ];
      }
      guestName = '';
    } catch (err) {
      guestError = err.message;
    } finally {
      guestBusy = false;
    }
  }

  function pickSessionPhoto(e) {
    const file = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!file) return;
    if (sessionUrl) URL.revokeObjectURL(sessionUrl);
    sessionUrl = URL.createObjectURL(file);
    sessionPreview = sessionUrl;
    sessionPhoto = file;
  }

  function clearSessionPhoto() {
    if (sessionUrl) URL.revokeObjectURL(sessionUrl);
    sessionUrl = null;
    sessionPreview = '';
    sessionPhoto = null;
  }

  async function save() {
    if (busy) return;
    error = '';
    const game = games.find((g) => String(g.id) === String(gameId));
    if (!game) {
      error = 'Elige un juego.';
      return;
    }
    if (!selected.length) {
      error = 'Añade al menos un jugador.';
      return;
    }
    const entries = [];
    if (activeSheet) {
      for (const p of selected) {
        const categories = {};
        for (const cat of activeSheet.categories) {
          const raw = String(p.values?.[cat.key] ?? '').trim();
          if (raw === '') {
            categories[cat.key] = 0;
            continue;
          }
          const num = Number(raw.replace(',', '.'));
          if (!Number.isFinite(num) || num < 0) {
            error = `${cat.label} de ${p.name} debe ser un número mayor o igual que 0.`;
            return;
          }
          categories[cat.key] = num;
        }
        entries.push({
          player_id: p.player_id,
          score: sheetValuesTotal(activeSheet, categories),
          details: {
            sheet: activeSheet.id,
            categories,
            instant_win: p.instantWin || '',
          },
        });
      }
    } else {
      for (const p of selected) {
        const raw = String(p.score ?? '').trim();
        if (raw === '') {
          error = 'Pon la puntuación de cada jugador.';
          return;
        }
        const num = Number(raw.replace(',', '.'));
        if (!Number.isFinite(num)) {
          error = 'La puntuación debe ser un número.';
          return;
        }
        entries.push({ player_id: p.player_id, score: num });
      }
    }
    let minutes = 0;
    if (timerActive) {
      const endMs = timerEnd ?? Date.now();
      minutes = Math.max(1, Math.round(Math.max(0, endMs - timerStart) / 60000));
    } else if (String(duration ?? '').trim() !== '') {
      const d = Number(String(duration).trim().replace(',', '.'));
      if (!Number.isFinite(d) || d < 0) {
        error = 'La duración debe ser un número de minutos.';
        return;
      }
      minutes = Math.round(d);
    }
    const playedAt = timerActive
      ? `${timerStartDay}T${timerStartTime || '00:00'}`
      : day
        ? `${day}T${time || '00:00'}`
        : null;
    const payload = {
      game_id: game.id,
      played_at: playedAt,
      location: location.trim(),
      duration_minutes: minutes,
      notes: notes.trim(),
      winner_rule: activeSheet ? sheetWinnerRule(activeSheet) : winnerRule,
      sheet: activeSheet ? activeSheet.id : '',
      players: entries,
    };
    busy = true;
    try {
      if (isEdit) await onupdated(session.id, payload, sessionPhoto);
      else await oncreated(payload, sessionPhoto);
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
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
  <div class="modal">
    <header class="modal-head">
      <h3>{isEdit ? 'Editar partida' : 'Nueva partida'}</h3>
      <button type="button" class="ghost icon-btn" aria-label="Cerrar" onclick={() => onclose()}>
        <X size={18} strokeWidth={1.5} />
      </button>
    </header>

    <label>
      Juego
      <select bind:value={gameId} disabled={!games.length}>
        <option value="">{games.length ? 'Elige un juego…' : 'Sin juegos en la colección'}</option>
        {#each games as g (g.id)}
          <option value={String(g.id)}>{g.title}</option>
        {/each}
      </select>
    </label>
    {#if !games.length}
      <p class="warn">Añade primero un juego</p>
    {/if}

    <div class="row">
      <label>
        Fecha
        <input type="date" bind:value={day} />
      </label>
      <label>
        Hora
        <input type="time" bind:value={time} />
      </label>
    </div>

    {#if !isEdit}
      <div class="timer-row">
        {#if !timerActive}
          <button type="button" class="icon-text" onclick={startTimer}>
            <Timer size={15} strokeWidth={1.5} /> Iniciar timer
          </button>
        {:else}
          <span class="timer-display">
            <Timer size={16} strokeWidth={1.5} />
            <strong>{elapsedLabel}</strong>
          </span>
          {#if timerRunning}
            <button type="button" class="icon-text" onclick={stopTimer}>
              <Square size={14} strokeWidth={1.5} /> Detener
            </button>
          {/if}
          <button type="button" class="icon-text" onclick={startTimer}>
            <RotateCcw size={14} strokeWidth={1.5} /> Reiniciar timer
          </button>
        {/if}
      </div>
    {/if}

    <div class="row">
      <label>
        Localización
        <input type="text" placeholder="Casa, bar…" bind:value={location} />
      </label>
      <label>
        Duración (min)
        <input type="text" inputmode="numeric" placeholder="45" bind:value={duration} />
      </label>
    </div>

    {#if activeSheet}
      <div class="sheet-banner">Hoja de puntos · {activeSheet.name}</div>
    {:else}
      <label>
        Regla de ganador
        <select bind:value={winnerRule}>
          <option value="highest">Gana la puntuación más alta</option>
          <option value="lowest">Gana la puntuación más baja</option>
        </select>
      </label>
    {/if}

    <fieldset class="players-box">
      <legend>Jugadores</legend>

      <div class="add-row">
        <select
          bind:value={addPlayerSel}
          aria-label="Jugador para añadir"
          disabled={!availablePlayers.length}
        >
          <option value="">
            {availablePlayers.length ? 'Elige un jugador…' : 'Todos añadidos'}
          </option>
          {#each availablePlayers as p (p.id)}
            <option value={String(p.id)}>{p.name}</option>
          {/each}
        </select>
        <button type="button" onclick={addSelectedPlayer} disabled={!addPlayerSel}>Añadir</button>
      </div>

      <div class="guest-row">
        <input
          type="text"
          placeholder="Invitado nuevo"
          aria-label="Nombre del invitado nuevo"
          bind:value={guestName}
          disabled={guestBusy}
          onkeydown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              addGuest();
            }
          }}
        />
        <button type="button" onclick={addGuest} disabled={guestBusy}>
          {guestBusy ? 'Creando…' : 'Nuevo invitado'}
        </button>
      </div>
      {#if guestError}
        <p class="error" role="alert">{guestError}</p>
      {/if}

      {#if selected.length}
        {#if activeSheet}
          <div class="sheet-players">
            {#each selected as p (p.player_id)}
              <article class="sheet-card">
                <header class="sheet-card-head">
                  {#if p.member_avatar}
                    <img class="avatar sm" src={p.member_avatar} alt="" />
                  {:else}
                    <span
                      class="avatar sm"
                      style={`background:${playerColor(p) || 'var(--muted)'}`}
                      aria-hidden="true"
                    >
                      {initial(p.name)}
                    </span>
                  {/if}
                  <span class="sel-name">{p.name}</span>
                  <span class="sheet-total">{formatPoints(sheetValuesTotal(activeSheet, p.values))} pts</span>
                  <button
                    type="button"
                    class="ghost icon-btn danger"
                    aria-label={`Quitar a ${p.name}`}
                    title="Quitar"
                    onclick={() => removePlayer(p.player_id)}
                  >
                    <X size={15} strokeWidth={1.5} />
                  </button>
                </header>

                <div class="sheet-grid">
                  {#each activeSheet.categories as cat (cat.key)}
                    <label class="sheet-field">
                      <span class="sheet-cat-label">
                        {#if cat.color}
                          <span class="cat-dot" style={`background:${cat.color}`}></span>
                        {/if}
                        {cat.label}
                      </span>
                      <input
                        type="text"
                        inputmode="decimal"
                        placeholder="0"
                        aria-label={`${cat.label} de ${p.name}`}
                        bind:value={p.values[cat.key]}
                      />
                    </label>
                  {/each}
                </div>

                {#if activeSheet.instantWins?.length}
                  <div class="instant-wins" role="group" aria-label={`Victoria inmediata de ${p.name}`}>
                    <span class="instant-label">Victoria inmediata</span>
                    <div class="instant-pills">
                      {#each activeSheet.instantWins as win (win.key)}
                        <button
                          type="button"
                          class="win-pill"
                          class:active={p.instantWin === win.key}
                          aria-pressed={p.instantWin === win.key}
                          onclick={() => toggleInstantWin(p, win.key)}
                        >
                          {win.label}
                        </button>
                      {/each}
                    </div>
                  </div>
                {/if}
              </article>
            {/each}
          </div>
        {:else}
          <ul class="selected-list">
            {#each selected as p (p.player_id)}
              <li>
                {#if p.member_avatar}
                  <img class="avatar sm" src={p.member_avatar} alt="" />
                {:else}
                  <span
                    class="avatar sm"
                    style={`background:${playerColor(p) || 'var(--muted)'}`}
                    aria-hidden="true"
                  >
                    {initial(p.name)}
                  </span>
                {/if}
                <span class="sel-name">{p.name}</span>
                <input
                  class="score-input"
                  type="text"
                  inputmode="decimal"
                  placeholder="puntos"
                  aria-label={`Puntuación de ${p.name}`}
                  bind:value={p.score}
                />
                <button
                  type="button"
                  class="ghost icon-btn danger"
                  aria-label={`Quitar a ${p.name}`}
                  title="Quitar"
                  onclick={() => removePlayer(p.player_id)}
                >
                  <X size={15} strokeWidth={1.5} />
                </button>
              </li>
            {/each}
          </ul>
        {/if}
      {:else}
        <p class="muted empty-inline">Añade al menos un jugador.</p>
      {/if}

      {#if liveResult}
        <p class="winner-preview" class:tie={liveResult.tie}>
          {liveResult.tie
            ? `Empate: ${liveResult.winners.join(', ')}`
            : `Ganador: ${liveResult.winners[0]}`}
        </p>
      {/if}
    </fieldset>

    <label>
      Notas
      <textarea rows="2" placeholder="Notas de la partida" bind:value={notes}></textarea>
    </label>

    <div class="photo-row">
      {#if sessionPreview || existingImage}
        <img class="thumb" src={sessionPreview || existingImage} alt="Foto de la partida" />
      {:else}
        <span class="thumb placeholder" aria-hidden="true">
          <ImagePlus size={20} strokeWidth={1.5} />
        </span>
      {/if}
      <button type="button" class="photo-btn" onclick={() => fileInput?.click()}>
        <ImagePlus size={15} strokeWidth={1.5} />
        {sessionPhoto || existingImage ? 'Cambiar foto' : 'Añadir foto (opcional)'}
      </button>
      {#if sessionPhoto}
        <button type="button" class="ghost icon-text" onclick={clearSessionPhoto}>
          <X size={15} strokeWidth={1.5} /> Quitar
        </button>
      {/if}
      <input bind:this={fileInput} type="file" accept="image/*" hidden onchange={pickSessionPhoto} />
    </div>

    {#if error}
      <p class="error" role="alert">{error}</p>
    {/if}

    <div class="actions">
      <span class="spacer"></span>
      <button type="button" onclick={() => onclose()} disabled={busy}>Cancelar</button>
      <button type="button" class="primary" onclick={save} disabled={busy || !games.length}>
        {busy ? 'Guardando…' : isEdit ? 'Guardar cambios' : 'Guardar partida'}
      </button>
    </div>
  </div>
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
    padding: 1.15rem;
    width: min(520px, 100%);
    max-height: 90dvh;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  .modal-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
  }

  .modal-head h3 {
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

  .warn {
    margin: 0;
    padding: 0.45rem 0.6rem;
    border-radius: 8px;
    background: rgb(232 163 61 / 0.12);
    color: var(--warn);
    font-size: 0.82rem;
    border: 1px solid rgb(232 163 61 / 0.3);
  }

  .players-box {
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.55rem 0.7rem 0.7rem;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    min-width: 0;
  }

  .players-box legend {
    padding: 0 0.3rem;
    font-size: 0.85rem;
  }

  .add-row,
  .guest-row {
    display: flex;
    gap: 0.4rem;
    min-width: 0;
  }

  .add-row select,
  .guest-row input {
    flex: 1;
    min-width: 0;
  }

  .add-row button,
  .guest-row button {
    flex-shrink: 0;
    white-space: nowrap;
  }

  .selected-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  .selected-list li {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    min-width: 0;
  }

  .sel-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 0.9rem;
  }

  .score-input {
    width: 5rem;
    flex-shrink: 0;
    text-align: right;
  }

  @media (max-width: 420px) {
    .score-input {
      width: 4.2rem;
    }
  }

  .winner-preview {
    margin: 0;
    font-size: 0.85rem;
    font-weight: 600;
    color: var(--primary);
    overflow-wrap: anywhere;
  }

  .winner-preview.tie {
    color: var(--text);
  }

  .timer-row {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    flex-wrap: wrap;
    min-width: 0;
  }

  .timer-row button {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
  }

  .timer-display {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.25rem 0.55rem;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--bg);
    color: var(--primary);
    font-variant-numeric: tabular-nums;
    font-size: 0.88rem;
  }

  .sheet-banner {
    font-size: 0.85rem;
    font-weight: 600;
    color: var(--primary);
    padding: 0.4rem 0.6rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface-2);
    overflow-wrap: anywhere;
  }

  .sheet-players {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
  }

  .sheet-card {
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.55rem;
    background: var(--bg);
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    min-width: 0;
  }

  .sheet-card-head {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    min-width: 0;
  }

  .sheet-total {
    font-size: 0.85rem;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    flex-shrink: 0;
  }

  .sheet-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.45rem;
    min-width: 0;
  }

  @media (min-width: 500px) {
    .sheet-grid {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }

  .sheet-field {
    gap: 0.2rem;
    font-size: 0.76rem;
    min-width: 0;
  }

  .sheet-cat-label {
    display: flex;
    align-items: center;
    gap: 0.25rem;
    color: var(--muted);
    line-height: 1.2;
    overflow-wrap: anywhere;
    min-width: 0;
  }

  .cat-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
    display: inline-block;
  }

  .sheet-field input {
    width: 100%;
    min-width: 0;
    padding: 0.35rem 0.45rem;
    text-align: right;
    font-variant-numeric: tabular-nums;
  }

  .instant-wins {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    min-width: 0;
  }

  .instant-label {
    font-size: 0.74rem;
    color: var(--muted);
  }

  .instant-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .win-pill {
    border-radius: 999px;
    padding: 0.25rem 0.65rem;
    font-size: 0.78rem;
    background: var(--surface);
    color: var(--muted);
  }

  .win-pill.active {
    background: var(--primary-soft);
    border-color: var(--primary);
    color: var(--primary);
    font-weight: 600;
  }

  .avatar {
    width: 30px;
    height: 30px;
    border-radius: 50%;
    object-fit: cover;
    flex-shrink: 0;
    display: grid;
    place-items: center;
    color: #fff;
    font-weight: 600;
    font-size: 0.75rem;
    overflow: hidden;
    background: var(--muted);
  }

  .avatar.sm {
    width: 26px;
    height: 26px;
    font-size: 0.7rem;
  }

  .icon-btn {
    padding: 0.3rem;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }

  .empty-inline {
    margin: 0;
    font-size: 0.83rem;
  }

  .photo-row {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    flex-wrap: wrap;
  }

  .photo-btn,
  .icon-text {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .thumb {
    width: 52px;
    height: 52px;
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

  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .spacer {
    flex: 1;
  }

  .error {
    margin: 0;
  }
</style>
