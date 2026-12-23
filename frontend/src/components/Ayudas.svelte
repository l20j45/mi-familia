<script>
 import { Mic, BookOpen, Search } from 'lucide-svelte';
 import { VOICE_GROUPS, VOICE_TIPS } from '../lib/voiceHelp.js';

 const MANUAL = [
 {
 id: 'primeros-pasos',
 title: 'Primeros pasos',
 paragraphs: [
 'Entra con tu usuario y contraseña. El primer usuario que se registra es el administrador.',
 'Puedes usar la app desde el navegador o instalarla en el móvil. En Android se instala como app, con notificaciones y micrófono.',
 ],
 },
 {
 id: 'inicio',
 title: 'Inicio',
 paragraphs: [
 'Inicio es el muro de la familia: la actividad reciente, las ubicaciones compartidas y las deudas pendientes.',
 'Arriba está el cuadro de órdenes. Escribe o dicta con el micrófono y revisa la tarjeta antes de crear nada. Consulta la pestaña de comandos de voz para ver qué puedes decir.',
 ],
 },
 {
 id: 'calendario',
 title: 'Calendario y horario',
 paragraphs: [
 'Calendario muestra los eventos de todos. Cada evento puede ser de todo el día, tener hora, asignarse a un miembro y repetirse (diaria, semanal, quincenal, mensual o anual). Las citas médicas y los seguimientos con siguiente cita crean su evento automáticamente.',
 'En Ajustes puedes copiar el enlace ICS para suscribir el calendario en Google Calendar (Otros calendarios → Suscribirse a un calendario → Desde URL); se actualiza solo cada pocas horas en un solo sentido.',
 'Horario muestra la semana de la familia con turnos de semana A y semana B.',
 ],
 },
 {
 id: 'listas',
 title: 'Listas',
 paragraphs: [
 'Compras y Tareas son las listas base. Puedes crear más listas con su propio nombre.',
 'Al crear una lista eliges si es compartida (la ven todos) o privada (solo la ve y gestiona quien la creó, ni siquiera el administrador). Quien la creó puede cambiarla de privada a compartida o al revés. Las listas privadas no aparecen en el muro, la búsqueda ni los avisos de los demás.',
 ],
 bullets: [
 'Un elemento puede tener notas y asignarse a una persona.',
 'Los borrados se pueden deshacer. Lo hecho o eliminado pasa al archivo de la lista tras los días elegidos en Ajustes (también puedes archivarlo al momento con «Archivar»); desde el archivo se puede restaurar o eliminar definitivamente.',
 'Un elemento de Tareas puede convertirse en evento del calendario.',
 'Si Compras lleva varios días sin cambios, la familia recibe un recordatorio.',
 ],
 },
 {
 id: 'comidas',
 title: 'Comidas',
 paragraphs: [
 'Plan semanal: anota desayuno, comida y cena de cada día, con un plato del recetario o con texto libre.',
 'Recetario: guarda recetas con fotos. Desde una receta puedes enviar sus ingredientes a una lista de la compra.',
 ],
 },
 {
 id: 'juegos',
 title: 'Juegos',
 paragraphs: [
 'Inventario de juegos de mesa. Puedes buscar en BoardGameGeek para rellenar los datos o añadirlos a mano.',
 'Registra partidas con jugadores (familia o invitados), puntuaciones y ganador. Queda el histórico.',
 ],
 },
 {
 id: 'chat',
 title: 'Chat',
 paragraphs: [
 'El chat familiar es para todos. El chat privado es entre dos personas. Puedes dictar mensajes con el micrófono.',
 ],
 },
 {
 id: 'fotos',
 title: 'Fotos',
 paragraphs: [
 'Fotos reúne imágenes de la galería y de los demás módulos: recetas, casa, mantenimiento, despensa y citas. Cada foto indica de dónde viene.',
 'Las fotos de una cita privada solo las ve su creador.',
 ],
 },
 {
 id: 'gastos',
 title: 'Gastos',
 paragraphs: [
 'Registra gastos e ingresos por categoría. Puedes poner límite mensual a cada categoría y ver el balance del mes y el resumen anual.',
 'La moneda se elige en Ajustes.',
 ],
 },
 {
 id: 'deudas',
 title: 'Deudas',
 paragraphs: [
 'Anota lo que debes o te deben, entre miembros o con personas externas. Registra abonos parciales y sigue el progreso.',
 'También puedes llevar tarjetas de crédito y compras a meses sin intereses, con el pago mensual.',
 ],
 },
 {
 id: 'despensa',
 title: 'Despensa',
 paragraphs: [
 'Productos organizados en Despensa, Nevera y Congelador, con cantidad y fecha de caducidad.',
 'Consumir un producto descuenta una unidad. Si dices “se acabó la leche”, se añade a Compras y, si está en la despensa, se descuenta de allí.',
 'La app avisa por push cuando un producto está por caducar, según los días de antelación de Ajustes.',
 ],
 },
 {
 id: 'casa',
 title: 'Casa y mantenimiento',
 paragraphs: [
 'Casa agrupa Vehículos, Inventario (electrodomésticos y muebles), Suscripciones, Pólizas y Mascotas. Cada elemento tiene sus datos y fotos.',
 'Mantenimiento lleva las tareas de la casa con su historial y el coste de cada intervención.',
 ],
 },
 {
 id: 'salud',
 title: 'Salud',
 paragraphs: [
 'Citas médicas, expediente (alergias, medicación, condiciones y vacunas), signos vitales con gráficas, estudios médicos escaneados, seguimientos, botiquín y dieta.',
 'En Dieta eliges el tipo de dieta de cada miembro, ves pautas básicas y puedes subir la dieta que manda el bariatra (PDF o foto) para abrirla rápido desde el botón Ver. Con un ingrediente (o uno de la despensa) sugiere ideas de comida compatibles y recetas del recetario que lo usan. Si el servidor tiene un LLM configurado, también propone recetas adaptadas a la dieta. Las sugerencias son orientativas.',
 'Los estudios se guardan en Documentos. Un registro privado (cita, entrada, estudio o medición) solo lo ve quien lo creó, y solo esa persona puede cambiarlo a compartido.',
 'En citas, expediente, estudios y seguimientos puedes marcar «Mostrar en el muro» para publicar ese elemento en el muro de Inicio; si es privado nunca sale en el muro.',
 'En Pendientes guardas citas que aún no tienen fecha y temas médicos por resolver (dudas para preguntar al médico); aparecen también en el buscador global y se pueden marcar como resueltos.',
 ],
 },
 {
 id: 'documentos',
 title: 'Documentos',
 paragraphs: [
 'Guarda y busca documentos en Papra. La búsqueda también encuentra el texto de las imágenes escaneadas (OCR).',
 ],
 },
 {
 id: 'contactos',
 title: 'Contactos',
 paragraphs: [
 'Contactos de la familia y de fuera. En Android puedes compartir una tarjeta de contacto (vCard) desde otra app y se guarda aquí.',
 ],
 },
 {
 id: 'mapa',
 title: 'Mapa',
 paragraphs: [
 'Muestra dónde está cada miembro que ha compartido su ubicación. Puedes compartir la tuya con un botón y elegir cada cuánto se actualiza de forma periódica.',
 'Al tocar un aviso de ubicación en el móvil se abre directamente el mapa.',
 ],
 },
 {
 id: 'familia',
 title: 'Familia',
 paragraphs: [
 'Miembros de la familia, con su nombre, color y foto. El administrador añade miembros y decide si se pueden registrar nuevas personas desde la pantalla de acceso.',
 'Desde tu perfil puedes editar tus datos.',
 ],
 },
 {
 id: 'cocina',
 title: 'Kiosco (modo tablet)',
 paragraphs: [
 'Pantalla a pantalla completa pensada para dejar una tablet siempre encendida. Cada tablet elige su modo: Cocina (día, comidas y compra), Recibidor (agenda, vencimientos y cumpleaños), Dormitorio (reloj y el día de mañana), Salud (citas, seguimientos, pendientes y botiquín), Finanzas (resumen del mes, presupuesto y deudas) o Puntos (clasificación familiar y retos activos).',
 'El modo elegido se recuerda en cada tablet. La pantalla se mantiene encendida mientras el kiosco está abierto y los datos se actualizan solos. Para salir pulsa el botón de volver o la X.',
 ],
 },
 {
 id: 'buscador',
 title: 'Buscador',
 paragraphs: [
 'Busca en todo a la vez: eventos, mensajes, recetas, documentos y elementos de las listas. Se abre con el botón Buscar o con Ctrl+K.',
 ],
 },
 {
 id: 'ajustes',
 title: 'Ajustes',
 paragraphs: [
 'Nombre de la familia, moneda, tema, contraseña y avisos.',
 'En Avisos eliges qué tipos de aviso recibes (listas, citas, ubicación…) y puedes silenciar cada uno.',
 'En Actualizaciones, la app Android y las apps de escritorio para Windows y macOS buscan e instalan versiones nuevas sin pasar por tiendas.',
 ],
 },
 {
 id: 'avisos-android',
 title: 'Avisos en el móvil',
 paragraphs: [
 'Las notificaciones abren la pantalla que corresponde: si tocas un aviso de compras, se abre Listas; si es de ubicación, se abre el Mapa.',
 'También se avisa por push cuando está por caducar un producto de la despensa o un elemento del botiquín.',
 'Si el micrófono no funciona, revisa que la app tenga permiso de micrófono en los ajustes de Android.',
 ],
 },
 ];

 let tab = $state('voz');
 let query = $state('');

 const q = $derived(
 query.trim().toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
 );
 const norm = (s) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
 const groups = $derived(
 VOICE_GROUPS.map((g) => ({
 ...g,
 items: q ? g.items.filter((i) => norm(i.say).includes(q) || norm(i.does).includes(q)) : g.items,
 })).filter((g) => g.items.length)
 );

 function goTo(id) {
 document.getElementById(`ayuda-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
 }
</script>

<div class="wrap">
 <h2>Ayudas</h2>

 <div class="tabs">
 <button class:active={tab === 'voz'} onclick={() => (tab = 'voz')}>
 <Mic size={14} strokeWidth={1.5} /> Comandos de voz
 </button>
 <button class:active={tab === 'manual'} onclick={() => (tab = 'manual')}>
 <BookOpen size={14} strokeWidth={1.5} /> Manual de la app
 </button>
 </div>

 {#if tab === 'voz'}
 <section class="card">
 <h3>Cómo usarlo</h3>
 <ul class="tips">
 {#each VOICE_TIPS as tip (tip)}
 <li>{tip}</li>
 {/each}
 </ul>
 </section>

 <div class="search">
 <Search size={15} strokeWidth={1.5} />
 <input
 type="search"
 placeholder="Buscar una orden, por ejemplo “compra” o “cita”"
 aria-label="Buscar órdenes de voz"
 bind:value={query}
 />
 </div>

 {#each groups as g (g.key)}
 <section class="card">
 <h3>{g.label}</h3>
 <ul class="cmds">
 {#each g.items as item (item.say)}
 <li>
 <span class="say">“{item.say}”</span>
 <span class="does">{item.does}</span>
 </li>
 {/each}
 </ul>
 </section>
 {:else}
 <p class="empty">No hay órdenes que coincidan con “{query}”.</p>
 {/each}
 {:else}
 <nav class="toc" aria-label="Índice del manual">
 {#each MANUAL as s (s.id)}
 <button type="button" onclick={() => goTo(s.id)}>{s.title}</button>
 {/each}
 </nav>

 {#each MANUAL as s (s.id)}
 <section class="card manual" id={`ayuda-${s.id}`}>
 <h3>{s.title}</h3>
 {#each s.paragraphs as p (p)}
 <p>{p}</p>
 {/each}
 {#if s.bullets}
 <ul>
 {#each s.bullets as b (b)}
 <li>{b}</li>
 {/each}
 </ul>
 {/if}
 </section>
 {/each}
 {/if}
</div>

<style>
 .wrap {
 display: flex;
 flex-direction: column;
 gap: 0.85rem;
 max-width: 760px;
 }
 .tabs button {
 display: inline-flex;
 align-items: center;
 gap: 0.35rem;
 }
 .card {
 display: flex;
 flex-direction: column;
 gap: 0.4rem;
 }
 .card h3 {
 margin: 0;
 }
 .tips {
 margin: 0;
 padding-left: 1.1rem;
 color: var(--muted);
 display: flex;
 flex-direction: column;
 gap: 0.25rem;
 font-size: 0.9rem;
 }
 .search {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 border: 1px solid var(--border);
 border-radius: 8px;
 padding: 0.45rem 0.65rem;
 color: var(--muted);
 }
 .search input {
 flex: 1;
 border: none;
 background: transparent;
 font: inherit;
 color: inherit;
 outline: none;
 }
 .cmds {
 list-style: none;
 margin: 0;
 padding: 0;
 display: flex;
 flex-direction: column;
 }
 .cmds li {
 display: flex;
 flex-direction: column;
 gap: 0.1rem;
 padding: 0.5rem 0;
 border-top: 1px solid var(--border);
 }
 .cmds li:first-child {
 border-top: none;
 }
 .say {
 font-weight: 500;
 }
 .does {
 color: var(--muted);
 font-size: 0.85rem;
 }
 .empty {
 color: var(--muted);
 }
 .toc {
 display: flex;
 flex-wrap: wrap;
 gap: 0.35rem;
 }
 .toc button {
 font-size: 0.85rem;
 }
 .manual p,
 .manual ul {
 margin: 0;
 font-size: 0.92rem;
 line-height: 1.5;
 }
 .manual ul {
 padding-left: 1.1rem;
 }
 .manual {
 scroll-margin-top: 1rem;
 }
</style>
