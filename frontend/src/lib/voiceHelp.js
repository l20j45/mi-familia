// Referencia de órdenes de voz/texto del muro (Inicio). Cada ejemplo lleva el tipo de
// intención que debe producir parseIntent; scripts/test-assistant.mjs lo comprueba
// para que esta guía no se quede desfasada del intérprete.

export const VOICE_TIPS = [
  'Pulsa el micrófono del Inicio, dicta la orden y revisa el texto antes de crear nada.',
  'Aparece una tarjeta con lo que entendió: “Crear” lo guarda y “Enviar al chat” lo manda como mensaje.',
  'Si no hay orden reconocible, el texto se envía al chat familiar.',
  'Puedes decir números en letras (“veinte euros”, “a las diez y media”) o en cifras.',
  'No hace falta decir signos de puntuación: “coma” y “punto” se convierten en separadores.',
  'Si la orden es ambigua, mejor di más: “añade pan a la lista de compras” es más seguro que “pan”.',
];

export const VOICE_GROUPS = [
  {
    key: 'listas',
    label: 'Listas y compras',
    items: [
      { say: 'Compra leche', type: 'list', does: 'Añade “leche” a Compras.' },
      { say: 'Añade pan y huevos a la lista de compras', type: 'list', does: 'Añade varios artículos a Compras.' },
      { say: 'Necesitamos huevos', type: 'list', does: 'Falta algo: lo añade a Compras.' },
      { say: 'Hay que comprar detergente', type: 'list', does: 'Lo añade a Compras, no a Tareas.' },
      { say: 'Recuérdame llamar al fontanero', type: 'list', does: 'Crea una tarea en Tareas.' },
      { say: 'Se acabó la leche', type: 'list', does: 'Lo repone en Compras y lo descuenta de la despensa si está.' },
      { say: 'Ya compré el pan', type: 'list_done', does: 'Marca “pan” como hecho.' },
      { say: 'Tacha la leche como hecha', type: 'list_done', does: 'Marca “leche” como hecha.' },
      { say: 'Quita el pan de la lista', type: 'list_remove', does: 'Quita “pan” de la lista.' },
      { say: 'Borra los hechos de la lista', type: 'list_clear_done', does: 'Elimina los elementos ya hechos.' },
    ],
  },
  {
    key: 'despensa',
    label: 'Despensa',
    items: [
      { say: 'Mete dos litros de leche en la nevera', type: 'pantry', does: 'Añade leche (2 litros) a Nevera.' },
      { say: 'Me comí el yogur', type: 'pantry_consume', does: 'Descuenta una unidad de yogur.' },
      { say: 'Quedan tres huevos en la nevera', type: 'pantry_update', does: 'Pone la cantidad de huevos en 3.' },
    ],
  },
  {
    key: 'gastos',
    label: 'Gastos y deudas',
    items: [
      { say: 'Pagué 25 euros de luz', type: 'expense', does: 'Registra un gasto de 25 en Servicios.' },
      { say: 'Gasté veinte euros en farmacia', type: 'expense', does: 'Registra 20 en Salud.' },
      { say: 'Recibí 11.000 pesos de su rifa para Daniel', type: 'income', does: 'Registra un ingreso de 11.000 para Daniel.' },
      { say: 'Me pagaron 500 euros por un trabajo', type: 'income', does: 'Registra un ingreso de 500.' },
      { say: 'Le debo 20 a Juan', type: 'debt', does: 'Anota una deuda tuya con Juan.' },
      { say: 'Juan me debe 15', type: 'debt', does: 'Anota que Juan te debe 15.' },
      { say: 'Pagué 10 de la deuda con Juan', type: 'debt_payment', does: 'Registra un abono de 10 en esa deuda.' },
    ],
  },
  {
    key: 'calendario',
    label: 'Calendario y citas',
    items: [
      { say: 'Reunión mañana a las cinco de la tarde', type: 'event', does: 'Crea un evento mañana a las 17:00.' },
      { say: 'Reunión todos los lunes a las siete', type: 'event', does: 'Crea un evento que se repite cada semana.' },
      { say: 'Cita con el dentista el lunes a las diez', type: 'appointment', does: 'Crea una cita médica en el expediente.' },
      { say: 'Cita médica en tres días a las diez y media', type: 'appointment', does: 'Cita dentro de 3 días a las 10:30.' },
      { say: 'Cancela la cita del dentista', type: 'cancel', does: 'Elimina la cita médica más próxima.' },
      { say: 'Borra el evento reunión de vecinos', type: 'cancel', does: 'Elimina el evento.' },
    ],
  },
  {
    key: 'comidas',
    label: 'Comidas',
    items: [
      { say: 'Pon paella el jueves para comer', type: 'plan', does: 'Anota paella en la comida del jueves.' },
      { say: 'Apunta sopa para cenar mañana', type: 'plan', does: 'Anota sopa en la cena de mañana.' },
      { say: 'Apunta pollo en el menú del jueves para comer', type: 'plan', does: 'Igual, con la palabra “menú”.' },
      { say: 'Quita la cena del viernes', type: 'plan_remove', does: 'Quita la cena de ese día del plan.' },
    ],
  },
  {
    key: 'salud',
    label: 'Salud',
    items: [
      { say: 'Mi peso es 72 kilos', type: 'vital', does: 'Registra una medición de peso.' },
      { say: 'Tensión 120/80', type: 'vital', does: 'Registra presión arterial.' },
      { say: 'Glucosa 95', type: 'vital', does: 'Registra glucosa.' },
      { say: 'Tengo 38 y medio de fiebre', type: 'vital', does: 'Registra temperatura de 38,5 °C.' },
      { say: 'Anota alergia a la penicilina para Daniel', type: 'record', does: 'Añade una alergia al expediente de Daniel.' },
    ],
  },
  {
    key: 'mensajes',
    label: 'Mensajes, muro y ubicación',
    items: [
      { say: 'Dile a María que llego tarde', type: 'message', does: 'Envía un mensaje privado a María.' },
      { say: 'Avisa a todos que hay pizza', type: 'message', does: 'Envía un mensaje al chat familiar.' },
      { say: 'Publica en el muro que ya llegamos', type: 'note', does: 'Publica una nota en el muro.' },
      { say: 'Comparte mi ubicación', type: 'location', does: 'Comparte tu ubicación con la familia.' },
    ],
  },
  {
    key: 'navegar',
    label: 'Ir a una pantalla',
    items: [
      { say: 'Abre el calendario', type: 'navigate', does: 'Abre Calendario.' },
      { say: 'Muéstrame el mapa', type: 'navigate', does: 'Abre Mapa.' },
      { say: 'Abre la lista de la compra', type: 'navigate', does: 'Abre Listas.' },
      { say: 'Quiero ver los gastos', type: 'navigate', does: 'Abre Gastos.' },
      { say: 'Abre ajustes', type: 'navigate', does: 'Abre Ajustes.' },
      { say: 'Llévame al chat', type: 'navigate', does: 'Abre el Chat.' },
      { say: 'Abre las ayudas', type: 'navigate', does: 'Abre esta pantalla de ayuda.' },
    ],
  },
];
