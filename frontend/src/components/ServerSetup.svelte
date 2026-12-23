<script>
 import { Server, Loader2, ArrowRight } from 'lucide-svelte';
 import { normalizeServerUrl, setServerBase, getServerBase } from '../lib/server.js';

 let { ondone } = $props();

 let url = $state(getServerBase());
 let busy = $state(false);
 let error = $state('');

 async function connect(e) {
 e.preventDefault();
 if (busy) return;
 error = '';
 const clean = normalizeServerUrl(url);
 if (!clean) {
 error = 'Escribe la dirección del servidor.';
 return;
 }
 let parsed;
 try {
 parsed = new URL(clean);
 } catch {
 error = 'La dirección no es válida. Ejemplo: https://familia.ejemplo.com';
 return;
 }
 if (!parsed.protocol.startsWith('http')) {
 error = 'Usa una dirección http:// o https://';
 return;
 }
 busy = true;
 try {
 const controller = new AbortController();
 const timer = setTimeout(() => controller.abort(), 9000);
 let res;
 try {
 res = await fetch(`${clean}/api/health`, { signal: controller.signal });
 } catch {
 clearTimeout(timer);
 error = 'No se pudo conectar con el servidor. Revisa la dirección y que el dispositivo tenga red.';
 return;
 }
 clearTimeout(timer);
 if (!res.ok) {
 error = `El servidor respondió con error ${res.status}.`;
 return;
 }
 const data = await res.json().catch(() => ({}));
 if (!data || data.ok !== true) {
 error = 'Esa dirección no parece ser el servidor de Mi Familia.';
 return;
 }
 // Servidor nuevo: la sesión anterior (de otro servidor) ya no sirve.
 try {
 localStorage.removeItem('fw_token');
 localStorage.removeItem('fw_member');
 } catch {
 /* sin almacenamiento */
 }
 setServerBase(clean);
 ondone?.();
 } catch (err) {
 error = err?.message ?? 'No se pudo conectar con el servidor.';
 } finally {
 busy = false;
 }
 }
</script>

<div class="setup">
 <form class="card" onsubmit={connect}>
 <span class="logo"><Server size={26} strokeWidth={1.5} /></span>
 <h1>Mi Familia</h1>
 <p class="sub">Escribe la dirección de tu servidor familiar para conectar la app.</p>

 <label>
 Servidor
 <input
 type="text"
 inputmode="url"
 autocapitalize="off"
 autocomplete="url"
 autocorrect="off"
 spellcheck="false"
 placeholder="https://familia.ejemplo.com"
 aria-label="Dirección del servidor"
 bind:value={url}
 disabled={busy}
 />
 </label>
 <p class="hint">
 Ejemplos: <code>https://familia.ejemplo.com</code> o <code>http://192.168.1.100:9040</code>
 </p>

 {#if error}<p class="error" role="alert">{error}</p>{/if}

 <button class="primary" type="submit" disabled={busy || !url.trim()}>
 {#if busy}
 <span class="spin"><Loader2 size={16} strokeWidth={1.5} /></span> Comprobando…
 {:else}
 Conectar <ArrowRight size={16} strokeWidth={1.5} />
 {/if}
 </button>
 </form>
</div>

<style>
.setup {
 min-height: 100dvh;
 display: grid;
 place-items: center;
 padding: 1.25rem;
 background: var(--bg);
}

.card {
 width: min(420px, 100%);
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 padding: 1.5rem;
 display: flex;
 flex-direction: column;
 gap: 0.65rem;
}

.logo {
 width: 48px;
 height: 48px;
 border-radius: var(--radius);
 display: grid;
 place-items: center;
 background: var(--primary-soft);
 color: var(--primary);
}

h1 {
 margin: 0.2rem 0 0;
 font-size: 1.35rem;
}

.sub {
 margin: 0 0 0.3rem;
 color: var(--muted);
 font-size: 0.92rem;
}

label {
 display: flex;
 flex-direction: column;
 gap: 0.35rem;
 font-size: 0.85rem;
 font-weight: 600;
}

.hint {
 margin: 0;
 color: var(--muted);
 font-size: 0.8rem;
 line-height: 1.5;
}

.hint code {
 font-size: 0.76rem;
 background: var(--bg);
 border: 1px solid var(--border);
 border-radius: 5px;
 padding: 0.08rem 0.3rem;
 overflow-wrap: anywhere;
}

.error {
 margin: 0;
 color: #ef4444;
 font-size: 0.85rem;
}

button.primary {
 display: inline-flex;
 align-items: center;
 justify-content: center;
 gap: 0.4rem;
 margin-top: 0.35rem;
 padding: 0.7rem 1rem;
}

.spin {
 display: inline-flex;
 animation: spin 1s linear infinite;
}

@keyframes spin {
 to {
 transform: rotate(360deg);
 }
}
</style>
