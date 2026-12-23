<script>
  import Icon from './Icon.svelte';
  import PasswordModal from './PasswordModal.svelte';
 import { api, session, settings, updateSessionMember } from '../lib/api.svelte.js';
 import { prepareImage } from '../lib/image.js';
 import { tempId } from '../lib/optimistic.js';
 import { on } from '../lib/realtime.js';
 import { Award } from 'lucide-svelte';

 let { members, onadded, onremoved, goto = null } = $props();

 let name = $state('');
 let username = $state('');
 let password = $state('');
 let error = $state('');
 let pwdMember = $state(null);
 let busy = $state(false);
 let regError = $state('');
 let regBusy = $state(false);

 // El admin abre o cierra las inscripciones: abiertas, cada persona crea su
 // cuenta; cerradas, solo él añade miembros desde el formulario de abajo.
 async function toggleRegistration() {
  regError = '';
  regBusy = true;
  const next = !settings.allow_registration;
  settings.allow_registration = next; // optimista
  try {
  const data = await api.patch('/api/settings', { allow_registration: next });
  settings.allow_registration = data.allow_registration;
  } catch (err) {
  settings.allow_registration = !next;
  regError = err.message;
  } finally {
  regBusy = false;
  }
 }

 // --- mis puntos (Fase 1) ---
 let myPoints = $state(null);
 let myPointsLoading = $state(true);

 async function loadMyPoints() {
 try {
 myPoints = await api.get('/api/points/history');
 } catch {
 /* 401 se gestiona globalmente */
 } finally {
 myPointsLoading = false;
 }
 }

 $effect(() => {
 loadMyPoints();
 const off = on('points.updated', loadMyPoints);
 return off;
 });

 function fmtDelta(n) {
 const v = Number(n ?? 0);
 return `${v > 0 ? '+' : ''}${v}`;
 }

 function fmtPointDate(iso) {
 if (!iso) return '';
 const d = new Date(iso);
 if (Number.isNaN(d.getTime())) return '';
 return d.toLocaleDateString('es-ES', { day: 'numeric', month: 'short' });
 }

 // --- own profile ---
 let myName = $state(session.member.name);
 let myLastName = $state(session.member.last_name ?? '');
 let profileBusy = $state(false);
 let profileMsg = $state('');
 let profileError = $state('');
 let photoInput = $state(null);

 async function saveProfile(e) {
 e.preventDefault();
 profileMsg = '';
 profileBusy = true;
 const before = { name: session.member.name, last_name: session.member.last_name };
 const next = { name: myName.trim(), last_name: myLastName.trim() };
 // Optimista: el menú y el chat ya muestran el nombre nuevo
 updateSessionMember({ ...session.member, ...next });
 try {
 const updated = await api.patch('/api/auth/profile', next);
 updateSessionMember(updated);
 profileMsg = 'Perfil guardado';
 setTimeout(() => (profileMsg = ''), 2500);
 } catch (err) {
 updateSessionMember({ ...session.member, ...before });
 profileError = `No se logró guardar el perfil: ${err.message}`;
 } finally {
 profileBusy = false;
 }
 }

 async function uploadPhoto(e) {
 const file = e.currentTarget.files?.[0];
 e.currentTarget.value = '';
 if (!file) return;
 profileMsg = '';
 profileError = '';
 if (!file.type.startsWith('image/') && !/\.(jpe?g|png|webp|gif|bmp|avif|heic|heif)$/i.test(file.name || '')) {
 profileError = 'No se logró cambiar la foto: el archivo elegido no es una imagen.';
 return;
 }
 profileBusy = true;
 const before = session.member.avatar;
 const preview = URL.createObjectURL(file);
 // Optimista: la foto se ve ya mientras se sube
 updateSessionMember({ ...session.member, avatar: preview });
 try {
 const ready = await prepareImage(file, { maxSide: 1024 });
 const form = new FormData();
 form.append('file', ready);
 const updated = await api.postForm('/api/auth/profile/photo', form);
 updateSessionMember(updated);
 profileMsg = 'Foto actualizada';
 setTimeout(() => (profileMsg = ''), 2500);
 } catch (err) {
 updateSessionMember({ ...session.member, avatar: before });
 profileError = `No se logró cambiar la foto: ${err.message}`;
 } finally {
 URL.revokeObjectURL(preview);
 profileBusy = false;
 }
 }

 async function removePhoto() {
 const before = session.member.avatar;
 updateSessionMember({ ...session.member, avatar: '' }); // optimista
 profileBusy = true;
 profileError = '';
 try {
 const updated = await api.del('/api/auth/profile/photo');
 updateSessionMember(updated);
 } catch (err) {
 updateSessionMember({ ...session.member, avatar: before });
 profileError = `No se logró quitar la foto: ${err.message}`;
 } finally {
 profileBusy = false;
 }
 }

 function nextBirthday(member) {
 if (!member.birthday) return null;
 const [, m, d] = member.birthday.split('-').map(Number);
 const today = new Date();
 let next = new Date(today.getFullYear(), m - 1, d);
 if (next < new Date(today.getFullYear(), today.getMonth(), today.getDate())) {
 next = new Date(today.getFullYear() + 1, m - 1, d);
 }
 const days = Math.round((next.getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 86400000);
 return { date: next, days, turning: next.getFullYear() - Number(member.birthday.slice(0, 4)) };
 }

 const birthdays = $derived.by(() => {
 const list = members
.map((m) => ({ member: m, next: nextBirthday(m) }))
.filter((x) => x.next)
.sort((a, b) => a.next.days - b.next.days);
 return list;
 });

 async function addMember(e) {
 e.preventDefault();
 error = '';
 busy = true;
 // Optimista: aparece ya en la familia
 const tmp = {
 id: tempId('m'),
 name: name.trim(),
 username: username.trim().toLowerCase(),
 color: '#94a3b8',
 is_admin: false,
 birthday: null,
 avatar: '',
 };
 const typedName = name;
 const typedUser = username;
 const typedPwd = password;
 onadded(tmp);
 name = username = password = '';
 try {
 const created = await api.post('/api/auth/members', {
 name: tmp.name,
 username: tmp.username,
 password: typedPwd,
 });
 onremoved(tmp.id);
 onadded(created);
 } catch (err) {
 onremoved(tmp.id);
 name = typedName;
 username = typedUser;
 error = err.message;
 } finally {
 busy = false;
 }
 }

 async function removeMember(m) {
 if (!confirm(`¿Quitar a ${m.name} de la familia? Sus eventos pasarán a ser de toda la familia.`)) return;
 error = '';
 const gone = { ...m };
 onremoved(m.id); // optimista
 try {
 await api.del(`/api/auth/members/${m.id}`);
 } catch (err) {
 onadded(gone);
 error = err.message;
 }
 }
 async function setBirthday(m, value) {
 error = '';
 const before = m.birthday;
 m.birthday = value; // optimista
 try {
 await api.patch(`/api/auth/members/${m.id}`, { birthday: value });
 } catch (err) {
 m.birthday = before;
 error = err.message;
 }
 }
</script>

<div class="family">
 <h2>Tu familia</h2>

 <!-- Own profile -->
 <form class="card profile" onsubmit={saveProfile}>
 <h3>Mi perfil</h3>
 <div class="profile-row">
 <div class="avatar-big" style={session.member.avatar ? '': `background:${session.member.color}`}>
 {#if session.member.avatar}
 <img src={session.member.avatar} alt={session.member.name} />
 {:else}
 {session.member.name.slice(0, 1).toUpperCase()}
 {/if}
 </div>
 <div class="profile-fields">
 <label>
 Nombre
 <input type="text" bind:value={myName} required />
 </label>
 <label>
 Apellidos
 <input type="text" bind:value={myLastName} placeholder="Opcional" aria-label="Opcional" />
 </label>
 </div>
 <div class="profile-actions">
 <input type="file" accept="image/*" hidden bind:this={photoInput} onchange={uploadPhoto} />
 <button type="button" onclick={() => photoInput.click()} disabled={profileBusy}> Foto</button>
 {#if session.member.avatar}
 <button type="button" class="ghost danger" onclick={removePhoto} disabled={profileBusy}>✕</button>
 {/if}
 <button class="primary" type="submit" disabled={profileBusy}>Guardar</button>
 </div>
 </div>
 {#if profileMsg}<p class="ok" role="status">{profileMsg}</p>{/if}
 {#if profileError}<p class="error" role="alert">{profileError}</p>{/if}
 <p class="hint">Tu foto y nombre aparecen en el menú, el chat y el muro.</p>
 </form>

 <section class="card my-points" aria-label="Mis puntos">
 <header class="mp-head">
 <h3><Award size={17} strokeWidth={1.5} /> Mis puntos</h3>
 <button type="button" class="link" onclick={() => goto?.('points')}>Ver detalle</button>
 </header>
 {#if myPointsLoading && !myPoints}
 <p class="hint">Cargando puntos…</p>
 {:else if myPoints}
 <div class="mp-totals">
 <div><small>Saldo</small><strong>{myPoints.balance ?? 0} pts</strong></div>
 <div><small>Esta semana</small><strong>{myPoints.week ?? 0}</strong></div>
 <div><small>Este mes</small><strong>{myPoints.month ?? 0}</strong></div>
 </div>
 {#if myPoints.entries?.length}
 <ul class="mp-history">
 {#each myPoints.entries.slice(0, 6) as entry (entry.id)}
 <li>
 <span class="mp-delta" class:plus={(entry.delta ?? 0) > 0} class:minus={(entry.delta ?? 0) < 0}>
 {fmtDelta(entry.delta)}
 </span>
 <span class="mp-reason">{entry.reason || 'Movimiento'}</span>
 <small>{fmtPointDate(entry.created_at)}</small>
 </li>
 {/each}
 </ul>
 {:else}
 <p class="hint">Aún no tienes movimientos. Completa una tarea con puntos para empezar.</p>
 {/if}
 {:else}
 <p class="hint">No se pudieron cargar tus puntos.</p>
 {/if}
 </section>

 <div class="grid">
 {#each members as m (m.id)}
 <div class="member card" style={`border-left: 6px solid ${m.color}`}>
 <span class="avatar" style={m.avatar ? '': `background:${m.color}`}>
 {#if m.avatar}
 <img src={m.avatar} alt={m.name} />
 {:else}
 {m.name.slice(0, 1).toUpperCase()}
 {/if}
 </span>
 <div class="info">
 <strong>{m.name}{m.last_name ? ` ${m.last_name}`: ''}</strong>
 <small>@{m.username}{m.birthday ? ` · ${m.birthday.split('-').reverse().join('/')}`: ''}</small>
 </div>
 {#if m.is_admin}
 <span class="admin-badge">admin</span>
 {:else if session.member.is_admin}
 <button class="ghost" onclick={() => (pwdMember = m)} title="Resetear contraseña"><Icon name="lock" size={15} /></button>
 <button class="ghost danger" onclick={() => removeMember(m)} title="Quitar"><Icon name="trash" size={15} /></button>
 {/if}
 </div>
 {/each}
 </div>

 {#if session.member.is_admin}
 <div class="card inscriptions">
 <div class="reg-row">
 <div class="reg-text">
 <h3>Inscripciones {settings.allow_registration ? 'abiertas' : 'cerradas'}</h3>
 <p class="hint">
 {settings.allow_registration
 ? 'Quien tenga el enlace puede crear su cuenta de miembro. No tienes que añadir a nadie.'
 : 'Solo tú puedes añadir miembros. Ábrelas si prefieres que cada persona cree su cuenta.'}
 </p>
 </div>
 <button
 type="button"
 class="switch"
 class:on={settings.allow_registration}
 role="switch"
 aria-checked={settings.allow_registration}
 aria-label="Permitir que las personas nuevas se registren solas"
 onclick={toggleRegistration}
 disabled={regBusy}
 >
 <span class="knob"></span>
 </button>
 </div>
 {#if regError}<p class="error">{regError}</p>{/if}
 </div>
 {/if}

 {#if birthdays.length}
 <div class="card bdays">
 <h3> Próximos cumpleaños</h3>
 {#each birthdays as b (b.member.id)}
 <div class="bd-row">
 <span class="dot" style={`background:${b.member.color}`}></span>
 <strong>{b.member.name}</strong>
 <span class="when">
 {b.next.date.getDate()}/{b.next.date.getMonth() + 1}
 - {b.next.days === 0 ? 'hoy': `en ${b.next.days} día${b.next.days === 1 ? '': 's'}`}
 (cumple {b.next.turning})
 </span>
 </div>
 {/each}
 </div>
 {/if}

 {#if session.member.is_admin}
 <form class="add card" onsubmit={addMember}>
 <h3>Añadir miembro</h3>
 <div class="fields">
 <label>Nombre <input type="text" bind:value={name} required placeholder="Ej. Marta" aria-label="Ej. Marta" /></label>
 <label>Usuario <input type="text" bind:value={username} required placeholder="martita" aria-label="martita" /></label>
 <label>Contraseña <input type="password" bind:value={password} required minlength="4" /></label>
 </div>
 {#if error}<p class="error">{error}</p>{/if}
 <button class="primary" type="submit" disabled={busy}>
 {busy ? 'Añadiendo…': '+ Añadir a la familia'}
 </button>
 <p class="hint">Cada miembro entra en la app con su usuario y contraseña, y tendrá su propio color en el calendario.</p>
 </form>

 <div class="card bday-edit">
 <h3> Fechas de nacimiento</h3>
 {#each members as m (m.id)}
 <div class="brow">
 <span class="dot" style={`background:${m.color}`}></span>
 <span class="bname">{m.name}</span>
 <input
 type="date"
 value={m.birthday ?? ''}
 onchange={(e) => setBirthday(m, e.currentTarget.value)}
 />
 </div>
 {/each}
 <p class="hint">Con la fecha puesta, verás el en el calendario y el contador en "Próximos cumpleaños".</p>
 </div>
 {/if}
</div>

{#if pwdMember}
  <PasswordModal member={pwdMember} onclose={() => (pwdMember = null)} />
{/if}

<style>
.family {
 display: flex;
 flex-direction: column;
 gap: 1rem;
 max-width: 640px;
 }

 h2,
 h3 {
 margin: 0;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 box-shadow: var(--shadow);
 padding: 0.9rem 1rem;
 }

.grid {
 display: flex;
 flex-direction: column;
 gap: 0.6rem;
 }

.inscriptions .reg-row {
 display: flex;
 align-items: flex-start;
 gap: 1rem;
 }

.reg-text {
 flex: 1;
 min-width: 0;
 }

.reg-text .hint {
 margin: 0.25rem 0 0;
 }

.switch {
 flex-shrink: 0;
 width: 48px;
 height: 28px;
 padding: 2px;
 border-radius: 999px;
 border: 1px solid var(--border-strong);
 background: var(--surface-2);
 display: inline-flex;
 align-items: center;
 cursor: pointer;
 transition: background 0.15s ease, border-color 0.15s ease;
 }

.switch .knob {
 width: 22px;
 height: 22px;
 border-radius: 50%;
 background: var(--muted);
 transition: transform 0.15s ease, background 0.15s ease;
 }

.switch.on {
 background: var(--primary);
 border-color: var(--primary);
 }

.switch.on .knob {
 transform: translateX(20px);
 background: #fff;
 }

.switch:disabled {
 opacity: 0.6;
 cursor: default;
 }

.member {
 display: flex;
 align-items: center;
 gap: 0.75rem;
 }

.avatar {
 width: 38px;
 height: 38px;
 border-radius: 50%;
 display: grid;
 place-items: center;
 color: #fff;
 font-weight: 600;
 flex-shrink: 0;
 overflow: hidden;
 }

.avatar img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 display: block;
 }

.info {
 display: flex;
 flex-direction: column;
 flex: 1;
 }

.info small {
 color: var(--muted);
 }

.admin-badge {
 font-size: 0.72rem;
 letter-spacing: 0;
 background: var(--bg);
 color: var(--muted);
 padding: 0.2rem 0.5rem;
 border-radius: 999px;
 }

.add {
 display: flex;
 flex-direction: column;
 gap: 0.6rem;
 }

.fields {
 display: grid;
 grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
 gap: 0.6rem;
 }

 label {
 display: flex;
 flex-direction: column;
 gap: 0.3rem;
 font-size: 0.85rem;
 }

.hint {
 margin: 0;
 color: var(--muted);
 font-size: 0.8rem;
 }

.profile {
 display: flex;
 flex-direction: column;
 gap: 0.6rem;
 }

.profile h3 {
 margin: 0;
 }

.profile-row {
 display: flex;
 align-items: center;
 gap: 1rem;
 flex-wrap: wrap;
 }

.avatar-big {
 width: 72px;
 height: 72px;
 min-width: 72px;
 border-radius: 50%;
 display: grid;
 place-items: center;
 color: #fff;
 font-weight: 600;
 font-size: 1.6rem;
 overflow: hidden;
 box-shadow: var(--shadow);
 }

.avatar-big img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 display: block;
 }

.profile-fields {
 display: flex;
 flex-direction: column;
 gap: 0.5rem;
 flex: 1;
 min-width: 180px;
 }

.profile-fields label {
 display: flex;
 flex-direction: column;
 gap: 0.25rem;
 font-size: 0.8rem;
 font-weight: 600;
 }

.profile-actions {
 display: flex;
 align-items: center;
 gap: 0.4rem;
 flex-wrap: wrap;
 }

.ok {
 color: var(--ok);
 font-size: 0.85rem;
 margin: 0;
 }

.bdays h3,
.bday-edit h3 {
 margin: 0 0 0.5rem;
 }

.bd-row {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 padding: 0.25rem 0;
 font-size: 0.9rem;
 }

.when {
 color: var(--muted);
 font-size: 0.85rem;
 }

.brow {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 padding: 0.2rem 0;
 }

.bname {
 flex: 1;
 }

.brow input {
 width: 11rem;
 }

.dot {
 width: 10px;
 height: 10px;
 border-radius: 50%;
 flex-shrink: 0;
 }

.my-points {
 display: flex;
 flex-direction: column;
 gap: 0.6rem;
}

.mp-head {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.5rem;
}

.mp-head h3 {
 display: inline-flex;
 align-items: center;
 gap: 0.4rem;
 margin: 0;
 font-size: 1rem;
}

.mp-head .link {
 background: none;
 border: none;
 color: var(--primary);
 padding: 0;
 font-size: 0.82rem;
}

.mp-totals {
 display: grid;
 grid-template-columns: repeat(3, minmax(0, 1fr));
 gap: 0.5rem;
}

.mp-totals div {
 display: flex;
 flex-direction: column;
 gap: 0.1rem;
 padding: 0.45rem 0.55rem;
 border: 1px solid var(--border);
 border-radius: var(--radius);
}

.mp-totals small {
 color: var(--muted);
 font-size: 0.72rem;
}

.mp-totals strong {
 font-size: 1rem;
 font-weight: 600;
 font-variant-numeric: tabular-nums;
}

.mp-history {
 list-style: none;
 padding: 0;
 margin: 0;
 display: flex;
 flex-direction: column;
}

.mp-history li {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 padding: 0.4rem 0;
 border-top: 1px solid var(--border);
 font-size: 0.84rem;
}

.mp-history li:first-child {
 border-top: none;
}

.mp-delta {
 min-width: 2.6rem;
 text-align: center;
 padding: 0.1rem 0.35rem;
 border-radius: 999px;
 background: var(--surface-2);
 color: var(--muted);
 font-size: 0.75rem;
 font-weight: 600;
 font-variant-numeric: tabular-nums;
}

.mp-delta.plus {
 background: var(--primary-soft);
 color: var(--primary);
}

.mp-delta.minus {
 background: rgb(180 35 24 / 0.12);
 color: var(--danger);
}

.mp-reason {
 flex: 1;
 min-width: 0;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
}

.mp-history small {
 color: var(--muted);
 font-size: 0.72rem;
}

</style>
