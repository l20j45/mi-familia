<script>
  import { api, saveSession } from '../lib/api.svelte.js';

  let name = $state('');
  let username = $state('');
  let password = $state('');
  let mode = $state('login'); // 'login' | 'register'
  let error = $state('');
  let busy = $state(false);
  let publicInfo = $state({ has_members: true, allow_registration: false });

  $effect(() => {
    api
      .get('/api/settings/public')
      .then((s) => {
        publicInfo = s;
        // Sin miembros no hay familia todavía: la primera cuenta es la del admin.
        if (!s.has_members) mode = 'register';
      })
      .catch(() => {});
  });

  const canRegister = $derived(
    !publicInfo.has_members || publicInfo.allow_registration
  );

  async function submit(e) {
    e.preventDefault();
    error = '';
    busy = true;
    try {
      if (mode === 'register') {
        const res = await api.post('/api/auth/register', {
          name: name.trim(),
          username: username.trim(),
          password,
        });
        if (publicInfo.has_members) {
          // Miembro nuevo: registro exitoso, redirigir a login.
          error = `Bienvenido/a, ${res.member.name}. Ya puedes iniciar sesión.`;
          mode = 'login';
          return;
        }
        // Primer usuario (admin): el token ya está aquí, entrar directamente.
        saveSession(res.access_token, res.member);
        return;
      } else {
        await api.login(username.trim(), password);
      }
    } catch (err) {
      error = err.message;
      if (String(err.message).includes('ya está creada')) {
        mode = 'login';
        error = 'La familia ya existe. Inicia sesión con tu usuario y contraseña.';
      }
    } finally {
      busy = false;
    }
  }
</script>

<div class="login-wrap">
  <form class="card" onsubmit={submit}>
    <h1>{mode === 'register' ? 'Únete a la familia' : 'Bienvenida de vuelta'}</h1>
    <p class="hint">
      {mode === 'register'
        ? publicInfo.has_members
          ? 'Te registrarás como miembro de la familia (sin permisos de admin).'
          : 'El primer usuario que se registra crea la familia y será el administrador.'
        : 'Entra con tu usuario de la familia.'}
    </p>

    {#if mode === 'register'}
      <label>
        Nombre
        <input type="text" bind:value={name} placeholder="Ej. Marta" aria-label="Ej. Marta" required />
      </label>
    {/if}

    <label>
      Usuario
      <input type="text" bind:value={username} autocomplete="username" required />
    </label>
    <label>
      Contraseña
      <input type="password" bind:value={password} autocomplete="current-password" required />
    </label>

    {#if error}
      <p class="error">{error}</p>
    {/if}

    <button class="primary" type="submit" disabled={busy}>
      {busy
        ? 'Un momento…'
        : mode === 'register'
          ? publicInfo.has_members
            ? 'Crear cuenta'
            : 'Crear familia'
          : 'Entrar'}
    </button>

    {#if canRegister}
      <button type="button" class="ghost switch" onclick={() => (mode = mode === 'login' ? 'register' : 'login')}>
        {mode === 'register'
          ? 'Ya tengo cuenta: iniciar sesión'
          : publicInfo.has_members
            ? 'Crear una cuenta de miembro'
            : 'Primera vez: crear la familia'}
      </button>
    {:else}
      <p class="hint">Registro cerrado. Pide al administrador que lo abra en Familia → Inscripciones.</p>
    {/if}
  </form>
</div>

<style>
  .login-wrap {
    min-height: 100dvh;
    display: grid;
    place-items: center;
    padding: 1rem;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 20px;
    box-shadow: 0 10px 40px rgb(15 23 42 / 0.08);
    padding: 2.25rem 2rem;
    width: min(380px, 100%);
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  h1 {
    margin: 0;
    font-size: 1.35rem;
    text-align: center;
  }

  .hint {
    margin: -0.5rem 0 0;
    color: var(--muted);
    font-size: 0.85rem;
    text-align: center;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    font-size: 0.9rem;
  }

  .switch {
    color: var(--primary);
    font-size: 0.85rem;
  }
</style>
