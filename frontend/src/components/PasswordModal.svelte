<script>
  import { backguard } from '../lib/backguard.js';
  import { api } from '../lib/api.svelte.js';

  let { member, onclose } = $props();

  let pw = $state('');
  let pw2 = $state('');
  let error = $state('');
  let busy = $state(false);

  async function save(e) {
    e.preventDefault();
    error = '';
    if (pw.length < 8) {
      error = 'La contraseña debe tener al menos 8 caracteres.';
      return;
    }
    if (pw !== pw2) {
      error = 'Las contraseñas no coinciden.';
      return;
    }
    busy = true;
    try {
      await api.post(`/api/auth/members/${member.id}/password`, { new_password: pw });
      onclose();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }
</script>

<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>Nueva contraseña para {member.name}</h3>
    <p class="hint">Se la tendrás que decir a {member.name} para que entre.</p>

    <label>
      Contraseña
      <input type="password" bind:value={pw} autocomplete="new-password" required />
    </label>
    <label>
      Repite la contraseña
      <input type="password" bind:value={pw2} autocomplete="new-password" required />
    </label>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{busy ? 'Guardando…' : 'Cambiar'}</button>
    </div>
  </form>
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
    width: min(420px, 100%);
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  h3 {
    margin: 0;
    font-size: 1rem;
  }

  .hint {
    margin: -0.35rem 0 0;
    color: var(--muted);
    font-size: 0.82rem;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.85rem;
  }

  .error {
    color: #ef4444;
    font-size: 0.88rem;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .spacer {
    flex: 1;
  }
</style>
