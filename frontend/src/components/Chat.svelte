<script>
  import { api, session } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import { createRecorder } from '../lib/voice.js';
  import { Mic, Square, Loader2 } from 'lucide-svelte';

  let messages = $state([]);
  let text = $state('');
  let error = $state('');
  let busy = $state(false);
  let listEl = $state(null);
  let recorder = createRecorder();
  let recording = $state(false);
  let transcribing = $state(false);

  // Destinatario: null = chat familiar; un miembro = conversación privada
  let { members = [] } = $props();
  let to = $state(null);
  const others = $derived(members.filter((m) => m.id !== session.member.id));

  function pickThread(m) {
    to = m;
    messages = [];
    load();
  }

  async function toggleMic() {
    if (recording) {
      recording = false;
      transcribing = true;
      try {
        const t = await recorder.stop();
        if (t) text = text ? `${text} ${t}`.trim() : t;
      } catch (err) {
        error = err.message;
      } finally {
        transcribing = false;
      }
      return;
    }
    try {
      await recorder.start();
      recording = true;
    } catch (err) {
      error = 'No se pudo acceder al micrófono: ' + err.message;
    }
  }

  async function load() {
    try {
      messages = to
        ? await api.get(`/api/chat?limit=100&to=${to.id}`)
        : await api.get('/api/chat?limit=100');
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type === 'message.created') {
        const p = m.payload;
        // solo añadir si pertenece al hilo abierto
        const relevant = to
          ? (p.member_id === to.id && p.to_id === session.member.id)
            || (p.member_id === session.member.id && p.to_id === to.id)
          : p.to_id === null;
        if (relevant && !messages.some((x) => x.id === p.id)) {
          messages = [...messages, p];
        }
      } else if (m.type === 'message.deleted') {
        messages = messages.filter((x) => x.id !== m.payload.id);
      }
    });
    return off;
  });

  // Keep the view pinned to the newest message.
  $effect(() => {
    if (messages.length && listEl) {
      listEl.scrollTop = listEl.scrollHeight;
    }
  });

  async function send(e) {
    e.preventDefault();
    const t = text.trim();
    if (!t) return;
    text = '';
    busy = true;
    try {
      await api.post('/api/chat', { text: t, to_id: to?.id ?? null });
      // The broadcast adds it to the list; if WS lags, refetch as a fallback.
      setTimeout(() => {
        if (!messages.some((x) => x.text === t)) load();
      }, 800);
    } catch (err) {
      error = err.message;
      text = t; // restore so nothing is lost
    } finally {
      busy = false;
    }
  }

  async function remove(msg) {
    try {
      await api.del(`/api/chat/${msg.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  function fmtTime(iso) {
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)} ${iso.slice(11, 16)}`;
  }
</script>

<div class="chat">
  <div class="threadbar">
    <button class="chip" class:active={!to} onclick={() => pickThread(null)} title="Chat de toda la familia">
      👨‍👩‍👧 <span class="lbl">Familia</span>
    </button>
    {#each others as m (m.id)}
      <button
        class="chip"
        class:active={to && to.id === m.id}
        onclick={() => pickThread(m)}
        title={`Privado con ${m.name}`}
      >
        <span class="chip-avatar" style={m.avatar ? '' : `background:${m.color}`}>
          {#if m.avatar}<img src={m.avatar} alt={m.name} />{:else}{m.name.slice(0, 1).toUpperCase()}{/if}
        </span>
        <span class="lbl">{m.name.split(' ')[0]}</span>
      </button>
    {/each}
    {#if to}<span class="lock">🔒 privado</span>{/if}
  </div>

  <div class="messages" bind:this={listEl}>
    {#if messages.length === 0}
      <p class="empty">Aún no hay mensajes.</p>
    {/if}
    {#each messages as msg (msg.id)}
      <div class="msg" class:mine={msg.member_id === session.member.id}>
        <div class="avatar" style={msg.member_avatar ? '' : `background:${msg.member_color}`}>
          {#if msg.member_avatar}
            <img src={msg.member_avatar} alt={msg.member_name} />
          {:else}
            {msg.member_name.slice(0, 1).toUpperCase()}
          {/if}
        </div>
        <div class="bubble">
          <div class="meta">
            <strong>{msg.member_name}</strong>
            <small>{fmtTime(msg.created_at)}</small>
            {#if msg.member_id === session.member.id || session.member.is_admin}
              <button class="ghost del" onclick={() => remove(msg)} title="Borrar">✕</button>
            {/if}
          </div>
          <p>{msg.text}</p>
        </div>
      </div>
    {/each}
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  <form class="composer" onsubmit={send}>
    <input
      type="text"
      placeholder="Escribe un mensaje…"
      bind:value={text}
      maxlength="2000"
    />
    <button
      type="button"
      class="mic"
      class:recording
      onclick={toggleMic}
      disabled={transcribing}
      title={recording ? 'Parar y transcribir' : 'Dictar por voz'}
    >
      {#if transcribing}<Loader2 size={16} strokeWidth={1.5} class="spin" />{:else if recording}<Square size={14} strokeWidth={1.5} />{:else}<Mic size={16} strokeWidth={1.5} />{/if}
    </button>
    <button class="primary" type="submit" disabled={busy}>Enviar</button>
  </form>

  {#if recording || transcribing}
    <p class="voice-status">
      {#if recording}
        Escuchando… pulsa el botón de parar cuando termines de hablar y lo transcribiré aquí para que lo revises
      {:else}
        Transcribiendo tu voz… (la primera vez se descarga el modelo de Whisper, puede tardar unos minutos)
      {/if}
    </p>
  {/if}
</div>

<style>
  .chat {
    display: flex;
    flex-direction: column;
    height: calc(100dvh - 120px);
    min-height: 320px;
    gap: 0.5rem;
  }

  .threadbar {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    flex-wrap: wrap;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    border: 1px solid var(--border);
    background: var(--surface);
    border-radius: 999px;
    padding: 0.25rem 0.6rem;
    font-size: 0.85rem;
    cursor: pointer;
    color: var(--text);
  }

  .chip.active {
    background: var(--primary);
    border-color: var(--primary);
    color: #fff;
  }

  .chip-avatar {
    width: 1.15rem;
    height: 1.15rem;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 0.62rem;
    overflow: hidden;
    flex-shrink: 0;
  }

  .chip-avatar img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .lock {
    color: var(--muted);
    font-size: 0.78rem;
    margin-left: auto;
  }

  .messages {
    flex: 1;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    padding: 0.5rem 0.25rem;
  }

  .empty {
    color: var(--muted);
    text-align: center;
    margin-top: 2rem;
  }

  .msg {
    display: flex;
    gap: 0.5rem;
    max-width: 75%;
  }

  .msg.mine {
    align-self: flex-end;
    flex-direction: row-reverse;
  }

  .avatar {
    width: 32px;
    height: 32px;
    border-radius: 50%;
    display: grid;
    place-items: center;
    color: #fff;
    font-weight: 700;
    font-size: 0.85rem;
    flex-shrink: 0;
    overflow: hidden;
  }

  .avatar img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .bubble {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 0.4rem 0.7rem;
  }

  .msg.mine .bubble {
    background: rgb(79 106 245 / 0.22);
    border-color: rgb(79 106 245 / 0.45);
  }

  .meta {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.75rem;
    color: var(--muted);
  }

  .meta strong {
    color: var(--text);
    font-size: 0.8rem;
  }

  .meta .del {
    padding: 0 0.2rem;
    color: var(--muted);
  }

  .meta .del:hover {
    color: var(--danger);
  }

  .bubble p {
    margin: 0.15rem 0 0;
    white-space: pre-wrap;
    word-break: break-word;
  }

  .composer {
    display: flex;
    gap: 0.4rem;
  }

  .voice-status {
    margin: -0.2rem 0 0;
    padding: 0.5rem 0.8rem;
    border-radius: 10px;
    background: rgb(79 106 245 / 0.12);
    border: 1px solid rgb(79 106 245 / 0.35);
    color: var(--text);
    font-size: 0.85rem;
  }

  .mic {
    font-size: 1.05rem;
    border-radius: 50%;
    width: 42px;
    min-width: 42px;
    height: 42px;
    display: grid;
    place-items: center;
  }

  .mic.recording {
    background: rgb(239 68 68 / 0.9);
    border-color: rgb(239 68 68 / 0.9);
    color: #fff;
    animation: pulse 1.2s infinite;
  }

  @keyframes pulse {
    0%, 100% { box-shadow: 0 0 0 0 rgb(239 68 68 / 0.5); }
    50% { box-shadow: 0 0 0 8px rgb(239 68 68 / 0.15); }
  }
</style>
