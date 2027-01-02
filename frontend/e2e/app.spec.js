import { test, expect } from '@playwright/test';

const ADMIN = { name: 'Admin', username: 'admin', password: 'pw123456' };

test.beforeAll(async ({ request }) => {
  const res = await request.post('/api/auth/register', { data: ADMIN });
  expect([200, 400, 403]).toContain(res.status());
});

async function dismissVersionModal(page) {
  const modal = page.locator('.version-modal');
  try {
    await modal.waitFor({ state: 'visible', timeout: 1500 });
  } catch {
    return;
  }
  if (await modal.count()) {
    await modal.getByRole('button', { name: 'Entendido' }).click();
    await expect(modal).toHaveCount(0);
  }
}

async function login(page, { dismissVersion = true } = {}) {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Bienvenida de vuelta' })).toBeVisible();
  await page.getByLabel('Usuario').fill(ADMIN.username);
  await page.getByLabel('Contraseña').fill(ADMIN.password);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page.locator('.rail')).toBeVisible();
  if (dismissVersion) await dismissVersionModal(page);
}

async function token(page) {
  return page.evaluate(() => localStorage.getItem('fw_token'));
}

test('inicio de sesión, menú plegable y navegación a Listas', async ({ page }) => {
  await login(page);
  await expect(page.locator('.layout')).not.toHaveClass(/collapsed/);
  await page.locator('.logo-row').click();
  await expect(page.locator('.layout')).toHaveClass(/collapsed/);
  expect(await page.locator('.rail').evaluate((el) => el.getBoundingClientRect().width)).toBeLessThan(100);
  await page.locator('.logo-row').click();
  await expect(page.locator('.layout')).not.toHaveClass(/collapsed/);
  expect(await page.locator('.rail').evaluate((el) => el.getBoundingClientRect().width)).toBeGreaterThan(250);

  await page.goto('/#lists');
  await expect(page.getByRole('button', { name: '+ Lista' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Compras/ }).first()).toBeVisible();
});

test('listas: archivar, ver archivo, restaurar y eliminar', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const created = await page.request.post('/api/lists', {
    headers: auth,
    data: { name: 'Compras E2E', kind: 'shopping' },
  });
  expect(created.ok()).toBeTruthy();

  await page.goto('/#lists');
  await page.locator('.list-btn', { hasText: 'Compras E2E' }).click();
  await page.getByLabel('Añadir elemento…').fill('Leche');
  await page.locator('.add-item button[type="submit"]').click();
  await expect(page.getByRole('button', { name: 'Leche', exact: true })).toBeVisible();

  // Marcar como hecho y mandarlo al archivo al momento.
  await page.locator('.item input[type="checkbox"]').first().check();
  await expect(page.getByRole('button', { name: 'Archivar' })).toBeVisible();
  await page.getByRole('button', { name: 'Archivar' }).click();
  await expect(page.getByRole('button', { name: 'Leche', exact: true })).toHaveCount(0);

  await page.getByRole('button', { name: 'Ver archivo de Compras E2E' }).click();
  await expect(page.locator('.archive-panel')).toContainText('Leche');
  await expect(page.locator('.archive-panel')).toContainText('Hecho');

  // Restaurar la devuelve a la lista.
  await page.getByRole('button', { name: 'Restaurar Leche' }).click();
  await expect(page.locator('.archive-panel')).toContainText('El archivo está vacío');
  await page.getByRole('button', { name: 'Ver archivo de Compras E2E' }).click();
  await expect(page.getByRole('button', { name: 'Leche', exact: true })).toBeVisible();

  // Eliminar de la lista y comprobar que desaparece.
  await page.getByRole('button', { name: 'Quitar Leche' }).click();
  await expect(page.getByRole('button', { name: 'Leche', exact: true })).toHaveCount(0);
});

test('dieta: subir dieta del bariatra y guardar receta IA', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };

  await page.route('**/api/medical/diets/suggestions**', (route) =>
    route.fulfill({
      json: {
        query: 'tomate',
        ingredient: 'Tomate',
        matched: true,
        diet_type: 'omnivora',
        diet_label: 'Sin restricciones',
        ideas: [{ title: 'Ensalada de tomate', detail: 'Tomate con aceite de oliva.' }],
        recipes: [],
        message: '',
        llm: {
          configured: true,
          note: '',
          error: '',
          recipes: [
            {
              title: 'Ensalada fresca de tomate',
              summary: 'Rápida y ligera',
              ingredients: ['2 tomates', 'aceite de oliva', 'sal'],
              steps: ['Cortar el tomate.', 'Aliñar y servir.'],
            },
          ],
        },
      },
    })
  );

  await page.goto('/#salud');
  await page.locator('.salud .tabs button', { hasText: 'Dieta' }).click();
  await expect(page.getByRole('heading', { name: /Dieta del bariatra/ })).toBeVisible();

  // Subir PDF de dieta.
  await page.locator('input[type="file"][accept*=".pdf"]').setInputFiles({
    name: 'dieta-bariatra.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4 dieta de prueba'),
  });
  await expect(page.getByText('dieta-bariatra').first()).toBeVisible();
  const view = page.getByRole('link', { name: 'Ver' }).first();
  await expect(view).toHaveAttribute('href', /\/api\/medical\/diet-files\/.*token=/);

  // Buscar ideas con un ingrediente y guardar la receta de la IA.
  await page.getByRole('combobox', { name: 'Ingrediente' }).fill('tomate');
  await page.getByRole('button', { name: 'Buscar ideas' }).click();
  await expect(page.getByText('Ensalada fresca de tomate')).toBeVisible();
  await page.getByRole('button', { name: 'Guardar en recetario' }).click();
  await expect(page.getByRole('button', { name: 'Guardada en el recetario' })).toBeVisible();

  const recipes = await page.request.get('/api/recipes', { headers: auth });
  expect(recipes.ok()).toBeTruthy();
  const all = await recipes.json();
  expect(all.some((r) => r.title === 'Ensalada fresca de tomate')).toBeTruthy();
});

test('botiquín: autocompletar para qué sirve con IA', async ({ page }) => {
  await login(page);
  await page.route(/\/api\/medical\/firstaid\/lookup/, async (route) => {
    if (route.request().url().includes('/status')) {
      await route.fulfill({ json: { configured: true, model: 'modelo-prueba' } });
    } else {
      await route.fulfill({
        json: { name: 'Ibuprofeno 400 mg', uses: 'Alivia el dolor y baja la fiebre.' },
      });
    }
  });

  await page.goto('/#botiquin');
  await page.getByRole('button', { name: '+ Elemento' }).click();
  await expect(page.getByRole('button', { name: 'Rellenar con IA' })).toBeVisible();
  await page.getByLabel('Nombre del elemento').fill('Ibuprofeno 400 mg');
  await page.getByLabel('Nombre del elemento').blur();
  await expect(page.getByLabel('¿Para qué sirve?')).toHaveValue(
    'Alivia el dolor y baja la fiebre.'
  );
});


test('seguimiento: subir foto, verla y ampliarla con zoom', async ({ page }) => {
  await login(page);
  await page.goto('/#salud');
  await page.locator('.salud .tabs button', { hasText: 'Seguimientos' }).click();
  await page.getByRole('button', { name: '+ Seguimiento' }).click();

  await page.getByLabel('Título del seguimiento').fill('Revisión con foto');
  // PNG 1x1 válido: el navegador lo convierte a JPEG antes de subirlo.
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
    'base64'
  );
  await page.locator('.modal input[type="file"][accept="image/*"]').setInputFiles({
    name: 'receta.png',
    mimeType: 'image/png',
    buffer: png,
  });
  await expect(page.getByAltText('Vista previa de la foto')).toBeVisible();
  await page.getByRole('button', { name: 'Crear seguimiento' }).click();

  const thumb = page.getByRole('button', { name: 'Ver fotos de Revisión con foto' });
  await expect(thumb).toBeVisible();
  await expect(thumb.locator('img')).toHaveJSProperty('complete', true);
  expect(await thumb.locator('img').evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);

  await thumb.click();
  await expect(page.locator('.zoom-overlay')).toBeVisible();
  await expect(page.locator('.zoom-overlay img')).toHaveJSProperty('complete', true);
  expect(await page.locator('.zoom-overlay img').evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await page.locator('.zoom-overlay').getByRole('button', { name: 'Ampliar foto', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Reducir foto' })).toBeVisible();
  await page.getByRole('button', { name: 'Cerrar visor' }).click();
  await expect(page.locator('.zoom-overlay')).toHaveCount(0);
});


test('apariencia Tauri: barra lateral plegable en ventana estrecha', async ({ page }) => {
  await page.addInitScript(() => {
    window.__TAURI_INTERNALS__ = {};
    try {
      localStorage.setItem('fw_server', location.origin);
    } catch {
      /* sin almacenamiento */
    }
  });
  await page.setViewportSize({ width: 820, height: 700 });
  await login(page);
  await expect(page.locator('.layout')).toHaveClass(/desktop/);
  await expect(page.locator('.layout')).toHaveClass(/collapsed/);
  await expect(page.locator('.bottom-nav')).toBeHidden();
  await expect(page.locator('.menu-toggle')).toBeHidden();
  expect(await page.locator('.rail').evaluate((el) => el.getBoundingClientRect().width)).toBeLessThan(100);
  await page.locator('.logo-row').click();
  await expect(page.locator('.layout')).not.toHaveClass(/collapsed/);
  expect(await page.locator('.rail').evaluate((el) => el.getBoundingClientRect().width)).toBeGreaterThan(250);
  await expect(page.locator('.group-head').first()).toBeVisible();
});


test('actualizador de escritorio: aviso y botón Actualizar instalan la versión nueva', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'userAgent', {
      get: () => 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) MiFamiliaTest',
    });
    const callbacks = new Map();
    let nextId = 1;
    window.__FW_TAURI_CALLS__ = [];
    window.__TAURI_INTERNALS__ = {
      invoke: async (cmd, args) => {
        window.__FW_TAURI_CALLS__.push(cmd);
        if (cmd === 'plugin:updater|check') {
          return {
            rid: nextId++,
            currentVersion: '1.7.45',
            version: '9.8.7',
            date: '2026-01-02',
            body: '- Mejora de prueba\n- Otra mejora',
            rawJson: {},
          };
        }
        if (cmd === 'plugin:updater|download_and_install') {
          const cb = callbacks.get(args?.onEvent?.id);
          cb?.({ index: 0, message: { event: 'Started', data: { contentLength: 100 } } });
          cb?.({ index: 1, message: { event: 'Progress', data: { chunkLength: 50 } } });
          cb?.({ index: 2, message: { event: 'Finished', data: {} } });
          return null;
        }
        if (cmd === 'plugin:process|restart') return null;
        if (cmd === 'plugin:app|version') return '1.7.45';
        return null;
      },
      transformCallback: (cb) => {
        const id = nextId++;
        callbacks.set(id, cb);
        return id;
      },
      unregisterCallback: (id) => callbacks.delete(id),
    };
    try {
      localStorage.setItem('fw_server', location.origin);
    } catch {
      /* sin almacenamiento */
    }
  });
  await login(page, { dismissVersion: false });
  const modal = page.locator('.version-modal');
  await expect(modal).toBeVisible();
  await expect(modal).toContainText('Versión 9.8.7');
  await expect(modal).toContainText('Mejora de prueba');
  await modal.getByRole('button', { name: /Descargar e instalar/ }).click();
  await expect
    .poll(() => page.evaluate(() => window.__FW_TAURI_CALLS__))
    .toContain('plugin:process|restart');
  const calls = await page.evaluate(() => window.__FW_TAURI_CALLS__);
  expect(calls).toContain('plugin:updater|download_and_install');
});

test('salud: marcar un seguimiento para que salga en el muro', async ({ page }) => {
  await login(page);
  await page.goto('/#seguimiento');
  await page.getByRole('button', { name: '+ Seguimiento' }).click();
  await page.getByLabel('Título del seguimiento').fill('Receta visible en el muro');
  await page.locator('.kind-chip', { hasText: 'Receta' }).click();
  const wallCheck = page.getByLabel('Mostrar en el muro');
  await expect(wallCheck).toBeVisible();
  await wallCheck.check();
  await page.getByRole('button', { name: 'Crear seguimiento' }).click();

  await page.goto('/#dashboard');
  const post = page.locator('.post', { hasText: 'Receta visible en el muro' });
  await expect(post).toBeVisible();
  await expect(post).toContainText('receta médica');
  await expect(post.getByRole('button', { name: 'Ver en Salud' })).toBeVisible();
});


test('seguimiento con siguiente cita crea evento y Ajustes muestra enlace ICS fijo', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  await page.goto('/#seguimiento');
  await page.getByRole('button', { name: '+ Seguimiento' }).click();
  await page.getByLabel('Título del seguimiento').fill('Control calendario');
  await page.getByLabel('Siguiente cita').fill('2027-06-15');
  await page.getByRole('button', { name: 'Crear seguimiento' }).click();

  const eventsRes = await page.request.get('/api/events?start=2027-06-01&end=2027-06-30', { headers: auth });
  expect(eventsRes.ok()).toBeTruthy();
  const events = await eventsRes.json();
  const ev = events.find((e) => e.title === 'Siguiente cita: Control calendario');
  expect(ev).toBeTruthy();
  expect(ev.all_day).toBe(true);
  expect(ev.start.startsWith('2027-06-15')).toBeTruthy();

  const tokRes = await page.request.get('/api/calendar/token', { headers: auth });
  const { token: calToken } = await tokRes.json();
  await page.goto('/#settings');
  await expect(page.getByText('Sincronizar con Google Calendar')).toBeVisible();
  const icsForm = page.locator('form', { hasText: 'Sincronizar con Google Calendar' });
  const ics = icsForm.locator('input[readonly]');
  await expect(ics).toHaveValue(new RegExp(`calendar\\.ics\\?token=${calToken}`));
});


test('salud: pendientes médicos (cita sin fecha y tema) y marcar resuelto', async ({ page }) => {
  await login(page);
  await page.goto('/#salud');
  await page.locator('.salud .tabs button', { hasText: 'Pendientes' }).click();

  await page.getByRole('button', { name: '+ Pendiente' }).click();
  await page.getByRole('button', { name: 'Cita pendiente sin fecha' }).click();
  await page.getByLabel('Título de la cita pendiente').fill('Pedir cita con el dentista');
  await page.getByRole('button', { name: 'Añadir pendiente' }).click();
  await expect(page.getByText('Pedir cita con el dentista').first()).toBeVisible();

  await page.getByRole('button', { name: '+ Pendiente' }).click();
  await page.getByLabel('Tema médico pendiente').fill('Duda sobre análisis');
  await page.getByLabel('Notas').fill('Preguntar al médico');
  await page.getByRole('button', { name: 'Añadir pendiente' }).click();
  await expect(page.getByText('Duda sobre análisis').first()).toBeVisible();

  await page.getByRole('button', { name: 'Marcar como resuelto: Duda sobre análisis' }).click();
  await expect(page.locator('.resolved-card')).toContainText('Duda sobre análisis');
});

test('puntos: tarea con puntos, resumen e historial, y ajuste del admin', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const created = await page.request.post('/api/lists', {
    headers: auth,
    data: { name: 'Tareas Puntos E2E', kind: 'todo' },
  });
  expect(created.ok()).toBeTruthy();

  // Crear una tarea con 10 puntos desde la interfaz y completarla.
  await page.goto('/#lists');
  await page.reload();
  await page.locator('.lists .tabs button', { hasText: 'Tareas' }).click();
  await page.locator('.list-btn', { hasText: 'Tareas Puntos E2E' }).click();
  await page.getByLabel('Añadir elemento…').fill('Regar E2E');
  await page.locator('.points-pick .pts-chip', { hasText: /^10$/ }).click();
  await page.locator('.add-item button[type="submit"]').click();
  await expect(page.locator('.item', { hasText: 'Regar E2E' }).locator('.pts-badge')).toContainText('10 pts');
  await page.locator('.item', { hasText: 'Regar E2E' }).locator('input[type="checkbox"]').check();
  await expect(page.locator('.item.done', { hasText: 'Regar E2E' }).locator('.pts-badge')).toContainText('+10 pts');

  // Resumen e historial en la vista Puntos.
  await page.goto('/#points');
  await expect(page.getByRole('heading', { name: 'Puntos por miembro' })).toBeVisible();
  // 10 pts de la tarea + 5 del logro «Primer paso».
  await expect(page.locator('.stat-card', { hasText: 'Mi saldo' })).toContainText('15 pts');
  await expect(page.locator('.entry', { hasText: 'Regar E2E' })).toContainText('+10');

  // Ajuste manual del admin con motivo obligatorio.
  await page.getByRole('tab', { name: 'Administrar' }).click();
  await page.getByLabel('Cantidad de puntos a ajustar').fill('-2');
  await page.getByLabel('Motivo del ajuste').fill('Corrección E2E');
  await page.getByRole('button', { name: 'Aplicar ajuste' }).click();
  await expect(page.locator('.toast')).toContainText('Ajuste aplicado');
  await page.getByRole('tab', { name: 'Resumen' }).click();
  await expect(page.locator('.entry', { hasText: 'Corrección E2E' })).toContainText('-2');
  await expect(page.locator('.stat-card', { hasText: 'Mi saldo' })).toContainText('13 pts');

  // El muro refleja la tarea completada con sus puntos.
  await page.goto('/#dashboard');
  await expect(page.locator('.post', { hasText: 'completó «Regar E2E»' })).toContainText('+10 pts');
});

test('cupones: catálogo, canje, uso, cupón a medida con diseñador y rechazo con reembolso', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };

  // Miembro adicional para aprobar/rechazar el cupón a medida.
  const createdMember = await page.request.post('/api/auth/members', {
    headers: auth,
    data: { name: 'Maria Cupones', username: 'maria_cupones', password: 'pw123456' },
  });
  expect(createdMember.ok()).toBeTruthy();
  const maria = await createdMember.json();

  // Saldo suficiente para el admin.
  const adjust = await page.request.post('/api/points/adjust', {
    headers: auth,
    data: { member_id: (await page.request.get('/api/auth/me', { headers: auth }).then((r) => r.json())).id, delta: 50, reason: 'Prueba E2E cupones' },
  });
  expect(adjust.ok()).toBeTruthy();

  // Crear un cupón de recompensa en el catálogo desde Administrar.
  await page.goto('/#points');
  await page.getByRole('tab', { name: 'Administrar' }).click();
  await page.getByRole('button', { name: 'Nuevo cupón' }).click();
  const catalogModal = page.locator('.modal', { hasText: 'Nuevo cupón del catálogo' });
  await catalogModal.getByLabel('Nombre del cupón').fill('Tarde de cine E2E');
  await catalogModal.getByLabel('Descripción (opcional)').fill('Elige película y sofá.');
  await catalogModal.getByLabel('Coste en puntos del cupón del catálogo').fill('5');
  await catalogModal.getByRole('button', { name: 'Crear cupón' }).click();
  await expect(page.locator('.toast')).toContainText('Cupón añadido al catálogo');
  await expect(page.locator('.template-row', { hasText: 'Tarde de cine E2E' })).toBeVisible();

  // Canjearlo en la tienda y usarlo desde Mis cupones.
  await page.getByRole('tab', { name: 'Tienda' }).click();
  const shopCard = page.locator('.catalog-card', { hasText: 'Tarde de cine E2E' });
  await expect(shopCard).toBeVisible();
  await shopCard.getByRole('button', { name: /Canjear por 5 pts/ }).click();
  await expect(page.locator('.toast')).toContainText('Cupón canjeado');
  await page.getByRole('tab', { name: 'Mis cupones' }).click();
  const rewardCard = page.locator('.coupon-card', { hasText: 'Tarde de cine E2E' });
  await expect(rewardCard.locator('.status-chip')).toHaveText('Disponible');
  await rewardCard.getByRole('button', { name: 'Usar cupón' }).click();
  await expect(page.locator('.toast')).toContainText('Cupón usado');
  await expect(rewardCard.locator('.status-chip')).toHaveText('Completado');

  // Solicitar un cupón a medida con imagen generada en el diseñador.
  await page.getByRole('tab', { name: 'Tienda' }).click();
  await page.getByRole('button', { name: 'Cupón a medida' }).click();
  const customForm = page.locator('.custom-form');
  await customForm.getByLabel('Nombre del cupón').fill('Desayuno E2E');
  await customForm.getByLabel('Coste en puntos del cupón a medida').fill('7');
  await customForm.getByLabel('Quién aprueba el cupón a medida').selectOption(String(maria.id));
  await customForm.getByRole('button', { name: 'Diseñar imagen' }).click();
  const designer = page.locator('.modal', { hasText: 'Diseñar imagen del cupón' });
  await expect(designer.locator('canvas')).toBeVisible();
  await designer.getByRole('button', { name: 'Usar esta imagen' }).click();
  await expect(customForm.locator('.image-preview img')).toBeVisible();
  await customForm.getByRole('button', { name: 'Solicitar cupón' }).click();
  await expect(page.locator('.toast')).toContainText('Solicitud de cupón enviada');

  await page.getByRole('tab', { name: 'Mis cupones' }).click();
  const pendingCard = page.locator('.coupon-card', { hasText: 'Desayuno E2E' });
  await expect(pendingCard.locator('.status-chip')).toHaveText('Pendiente de aprobación');
  await expect(pendingCard.locator('.coupon-img img')).toBeVisible();

  // Maria rechaza la solicitud desde la API; el muro y los puntos se actualizan en vivo.
  const loginMaria = await page.request.post('/api/auth/token', {
    form: { username: 'maria_cupones', password: 'pw123456' },
  });
  expect(loginMaria.ok()).toBeTruthy();
  const mariaAuth = { Authorization: `Bearer ${(await loginMaria.json()).access_token}` };
  const assigned = await page.request.get('/api/coupons', { headers: mariaAuth }).then((r) => r.json());
  const request = assigned.assigned.find((c) => c.title === 'Desayuno E2E');
  expect(request).toBeTruthy();
  const rejected = await page.request.post(`/api/coupons/${request.id}/reject`, {
    headers: mariaAuth,
    data: { reason: 'No puedo ese día' },
  });
  expect(rejected.ok()).toBeTruthy();
  await expect(pendingCard.locator('.status-chip')).toHaveText('Rechazado');
  await expect(pendingCard).toContainText('7 pts devueltos');

  // El muro refleja el cupón solicitado.
  await page.goto('/#dashboard');
  await expect(page.locator('.post', { hasText: 'solicitó el cupón a medida «Desayuno E2E»' })).toBeVisible();
});

test('gamificación: logros, retos editables y regalo de puntos en el muro', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };

  // Miembro nuevo para recibir el regalo.
  const createdMember = await page.request.post('/api/auth/members', {
    headers: auth,
    data: { name: 'Maria Regalos', username: 'maria_regalos', password: 'pw123456' },
  });
  expect(createdMember.ok()).toBeTruthy();
  const maria = await createdMember.json();
  const me = await page.request.get('/api/auth/me', { headers: auth }).then((r) => r.json());
  const adjust = await page.request.post('/api/points/adjust', {
    headers: auth,
    data: { member_id: me.id, delta: 100, reason: 'Prueba E2E gamificación' },
  });
  expect(adjust.ok()).toBeTruthy();

  // Crear un reto de puntos regalados desde la pestaña Retos.
  await page.goto('/#points');
  await page.getByRole('tab', { name: 'Retos' }).click();
  await page.getByRole('button', { name: 'Nuevo reto' }).click();
  const challengeForm = page.locator('.challenge-form');
  await challengeForm.getByLabel('Título del reto').fill('Reto regalo E2E');
  await challengeForm.getByLabel('Tipo de meta del reto').selectOption('gift_points');
  await challengeForm.getByLabel('Meta numérica del reto').fill('5');
  await challengeForm.getByLabel('Recompensa en puntos del reto').fill('12');
  await challengeForm.getByRole('button', { name: 'Crear reto' }).click();
  await expect(page.locator('.toast')).toContainText('Reto creado');
  const challengeCard = page.locator('.challenge-card', { hasText: 'Reto regalo E2E' });
  await expect(challengeCard).toBeVisible();
  await expect(challengeCard).toContainText('+12 pts');
  await expect(challengeCard).toContainText('0 / 5');

  // Editarlo desde la interfaz.
  await challengeCard.getByRole('button', { name: 'Editar' }).click();
  await challengeForm.getByLabel('Título del reto').fill('Reto regalo E2E bis');
  await challengeForm.getByRole('button', { name: 'Guardar cambios' }).click();
  await expect(page.locator('.toast')).toContainText('Reto actualizado');
  const editedCard = page.locator('.challenge-card', { hasText: 'Reto regalo E2E bis' });
  await expect(editedCard).toBeVisible();

  // Regalar 5 puntos a María: se descuenta el saldo, sube al muro y supera el reto.
  await page.getByRole('tab', { name: 'Regalos' }).click();
  const giftForm = page.locator('.gift-form');
  await giftForm.getByLabel('Miembro que recibe los puntos').selectOption(String(maria.id));
  await giftForm.getByLabel('Puntos a regalar').fill('5');
  await giftForm.getByLabel('Mensaje (opcional)').fill('Gracias E2E');
  await giftForm.getByRole('button', { name: 'Regalar puntos' }).click();
  await expect(page.locator('.toast')).toContainText('Regalaste 5 pts a Maria Regalos');
  const sentRow = page.locator('.gift-row', { hasText: 'Para Maria Regalos' });
  await expect(sentRow).toContainText('Gracias E2E');
  await expect(sentRow).toContainText('−5');

  // El logro «Detalle» se desbloquea automáticamente.
  await page.getByRole('tab', { name: 'Logros' }).click();
  await expect(page.locator('.achievement-card.unlocked', { hasText: 'Detalle' })).toBeVisible();
  await expect(page.locator('.achievement-card.unlocked', { hasText: 'Primer paso' })).toBeVisible();

  // El reto queda superado y el admin puede desactivarlo.
  await page.getByRole('tab', { name: 'Retos' }).click();
  await expect(editedCard.locator('.status-chip', { hasText: 'Superado por ti' })).toBeVisible();
  await expect(editedCard).toContainText('5 / 5');
  await expect(editedCard.locator('.challenge-winners')).toContainText('Admin');
  await editedCard.getByRole('button', { name: 'Desactivar' }).click();
  await expect(page.locator('.toast')).toContainText('Reto desactivado');
  await expect(editedCard.locator('.status-chip', { hasText: 'Inactivo' })).toBeVisible();

  // El muro publica regalo, logro y reto, y se pueden filtrar.
  await page.goto('/#dashboard');
  await expect(page.locator('.post', { hasText: 'regaló 5 pts a Maria Regalos' })).toContainText('Gracias E2E');
  await expect(page.locator('.post', { hasText: 'desbloqueó el logro «Detalle»' })).toContainText('+5 pts');
  await expect(page.locator('.post', { hasText: 'superó el reto «Reto regalo E2E bis»' })).toContainText('+12 pts');
  await page.locator('.feed-chip', { hasText: /^Regalos$/ }).click();
  await expect(page.locator('.post', { hasText: 'regaló 5 pts a Maria Regalos' })).toBeVisible();
  await expect(page.locator('.post', { hasText: 'desbloqueó el logro «Detalle»' })).toHaveCount(0);
});

test('kiosco: modos por tablet con modo recordado por dispositivo', async ({ page }) => {
  await login(page);
  await page.goto('/#kiosk');
  const kiosk = page.locator('.kiosk');
  await expect(kiosk).toBeVisible();
  const cocina = kiosk.getByRole('button', { name: 'Cocina' });
  const finanzas = kiosk.getByRole('button', { name: 'Finanzas' });
  await expect(cocina).toHaveAttribute('aria-pressed', 'true');
  await expect(kiosk.getByText('Hoy', { exact: true }).first()).toBeVisible();

  // Cambiar de modo filtra los paneles y se guarda en el dispositivo.
  await finanzas.click();
  await expect(finanzas).toHaveAttribute('aria-pressed', 'true');
  await expect(kiosk.getByText(/Resumen de .* ·|Resumen de /).first()).toBeVisible();
  await expect(kiosk.getByRole('heading', { name: 'Deudas pendientes' })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem('fw_kiosk_mode'))).toBe('finanzas');

  // Al recargar, la tablet recuerda su modo.
  await page.reload();
  await expect(page.locator('.kiosk').getByRole('button', { name: 'Finanzas' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.kiosk').getByRole('heading', { name: 'Deudas pendientes' })).toBeVisible();

  // Dormitorio muestra el reloj grande y el día de mañana.
  await page.locator('.kiosk').getByRole('button', { name: 'Dormitorio' }).click();
  await expect(page.locator('.kiosk .hero-time')).toBeVisible();
  await expect(page.locator('.kiosk').getByText('Comidas de mañana')).toBeVisible();
});

test('ajustes: descarga el informe mensual en PDF', async ({ page }) => {
  await login(page);
  await page.goto('/#settings');
  const card = page.locator('.card', { hasText: 'Informe mensual' });
  await expect(card).toBeVisible();
  await card.locator('input[type="month"]').fill('2026-01');
  const downloadPromise = page.waitForEvent('download');
  await card.getByRole('button', { name: 'Descargar informe PDF' }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe('informe-2026-01.pdf');
  const fs = await import('node:fs/promises');
  const path = await download.path();
  const head = (await fs.readFile(path)).subarray(0, 5).toString('latin1');
  expect(head).toBe('%PDF-');
  await expect(card.locator('.ok')).toContainText('informe-2026-01.pdf');
});

test('despensa: descarga plantilla CSV e importa productos', async ({ page }) => {
  await login(page);
  await page.goto('/#pantry');
  await expect(page.getByRole('button', { name: 'Plantilla CSV' })).toBeVisible();

  const templateDownload = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Plantilla CSV' }).click();
  const tpl = await templateDownload;
  expect(tpl.suggestedFilename()).toBe('plantilla-despensa.csv');
  const fs = await import('node:fs/promises');
  const tplText = await fs.readFile(await tpl.path(), 'utf8');
  expect(tplText).toContain('nombre;cantidad;ubicacion;caduca');
  expect(tplText).toContain('Leche entera;1 l;Nevera;2027-01-15');

  await page.getByRole('button', { name: 'Importar CSV' }).click();
  const modal = page.locator('.import-modal');
  await expect(modal.getByRole('heading', { name: 'Cargar la despensa desde CSV' })).toBeVisible();
  const csv = [
    'nombre;cantidad;ubicacion;caduca',
    'Leche E2E;1 l;Nevera;2027-01-15',
    ';2 kg;;',
  ].join('\r\n');
  await modal.locator('input[type=file]').setInputFiles({
    name: 'despensa.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(csv, 'utf8'),
  });
  await expect(modal.locator('.import-result')).toContainText('1 producto añadido desde despensa.csv');
  await expect(modal.locator('.import-result')).toContainText('Fila 3: falta el nombre');
  await expect(page.getByText('Leche E2E')).toBeVisible();
  await page.locator('.import-foot button').click();
  await expect(modal).toHaveCount(0);
});

test('perfil y ajustes: contraseña en el perfil y alta de miembro en Ajustes', async ({ page }) => {
  await login(page);
  await page.goto('/#family');
  const pwdCard = page.locator('.password-card');
  await expect(pwdCard.getByRole('heading', { name: 'Contraseña' })).toBeVisible();
  await pwdCard.getByLabel('Contraseña actual').fill('actual12345');
  await pwdCard.getByLabel('Nueva contraseña').fill('clave12345');
  await pwdCard.getByLabel('Repite la nueva').fill('otra12345');
  await pwdCard.getByRole('button', { name: 'Cambiar contraseña' }).click();
  await expect(pwdCard.locator('.error')).toContainText('no coinciden');

  await page.goto('/#settings');
  await expect(page.getByRole('heading', { name: 'Contraseña' })).toHaveCount(0);
  await expect(page.getByText('Permitir que personas nuevas se registren solas')).toBeVisible();
  const add = page.locator('form', { hasText: 'Añadir miembro' });
  await add.getByLabel('Nombre').fill('Marta E2E');
  await add.getByLabel('Usuario').fill('martae2e');
  await add.getByLabel('Contraseña').fill('clave1234');
  await add.getByRole('button', { name: '+ Añadir a la familia' }).click();
  await expect(add.locator('.ok')).toContainText('Marta E2E ya forma parte de la familia.');

  await page.goto('/#family');
  await expect(page.locator('.member', { hasText: 'Marta E2E' })).toBeVisible();
});

test('widgets: mostrar todo y ocultar todo con estado recordado', async ({ page }) => {
  await login(page);
  await page.getByRole('button', { name: 'Widgets', exact: true }).click();
  const cfg = page.locator('.cfg');
  await expect(cfg).toBeVisible();
  const widgets = page.locator('.side > .card:not(.cfg)');
  const initial = await widgets.count();
  expect(initial).toBeGreaterThan(1);

  await cfg.getByRole('button', { name: 'Ocultar todo' }).click();
  await expect(widgets).toHaveCount(0);
  await expect(cfg.getByRole('button', { name: 'Mostrar todo' })).toBeEnabled();

  await page.reload();
  await expect(page.locator('.side > .card:not(.cfg)')).toHaveCount(0);
  await page.getByRole('button', { name: 'Widgets', exact: true }).click();
  await page.locator('.cfg').getByRole('button', { name: 'Mostrar todo' }).click();
  await expect(page.locator('.side > .card:not(.cfg)')).toHaveCount(initial);
});

test('perfil: cambiar usuario y cerrar las demás sesiones', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const second = await page.request.post('/api/auth/token', {
    headers: { 'X-Device-Name': 'Tablet E2E' },
    form: { username: 'admin', password: 'pw123456' },
  });
  expect(second.ok()).toBeTruthy();
  const secondToken = (await second.json()).access_token;

  await page.goto('/#family');
  const profile = page.locator('.profile');
  await profile.getByLabel('Usuario').fill('admin_e2e');
  await profile.getByRole('button', { name: 'Guardar' }).click();
  await expect(profile.locator('.ok')).toContainText('Perfil guardado');
  const me = await page.request.get('/api/auth/me', { headers: auth });
  expect((await me.json()).username).toBe('admin_e2e');
  await profile.getByLabel('Usuario').fill('admin');
  await profile.getByRole('button', { name: 'Guardar' }).click();
  await expect(profile.locator('.ok')).toContainText('Perfil guardado');

  const sessions = page.locator('.sessions-card');
  await expect(sessions).toContainText('Tablet E2E');
  await sessions.getByRole('button', { name: 'Cerrar las demás' }).click();
  await expect(sessions.locator('.session-row')).toHaveCount(1);
  await expect(sessions).toContainText('Este dispositivo');
  const revoked = await page.request.get('/api/auth/me', {
    headers: { Authorization: `Bearer ${secondToken}` },
  });
  expect(revoked.status()).toBe(401);
});

test('móvil: wake lock del kiosco, animaciones de modal y reduced motion', async ({ page }) => {
  await page.addInitScript(() => {
    window.__wake = { requests: 0, releases: 0 };
    Object.defineProperty(navigator, 'wakeLock', {
      configurable: true,
      value: {
        request: async () => {
          window.__wake.requests += 1;
          const lock = {
            released: false,
            release: async () => {
              if (lock.released) return;
              lock.released = true;
              window.__wake.releases += 1;
            },
            addEventListener: () => {},
          };
          return lock;
        },
      },
    });
  });
  await login(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/#kiosk');
  await expect(page.locator('.kiosk')).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.__wake.requests)).toBeGreaterThan(0);
  await page.getByRole('button', { name: 'Salir del modo kiosco' }).click();
  await expect(page.locator('.kiosk')).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => window.__wake.releases)).toBeGreaterThan(0);

  await page.goto('/#pantry');
  await page.getByRole('button', { name: 'Importar CSV' }).click();
  const modal = page.locator('.import-modal');
  await expect(modal).toBeVisible();
  const anim = await page.evaluate(() => ({
    overlay: getComputedStyle(document.querySelector('.overlay')).animationName,
    panel: getComputedStyle(document.querySelector('.overlay > *')).animationName,
  }));
  expect(anim.overlay).toBe('fw-fade-in');
  expect(anim.panel).toBe('fw-modal-in');
  await modal.locator('.import-foot button').click();

  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.getByRole('button', { name: 'Importar CSV' }).click();
  await expect(modal).toBeVisible();
  const duration = await page.evaluate(
    () => getComputedStyle(document.querySelector('.overlay > *')).animationDuration
  );
  const seconds = duration.endsWith('ms')
    ? parseFloat(duration) / 1000
    : parseFloat(duration);
  expect(seconds).toBeLessThan(0.001);
  await modal.locator('.import-foot button').click();
});

test('móvil: Share Target abre el contacto compartido una sola vez', async ({ page }) => {
  await page.goto('/');
  await page.evaluate(async () => {
    const cache = await caches.open('share-inbox');
    await cache.put(
      '/share-inbox.json',
      new Response(
        JSON.stringify({ title: 'Contacto E2E', text: 'Ana 600123456', url: '', vcard: '' }),
        { headers: { 'Content-Type': 'application/json' } }
      )
    );
  });
  await login(page);
  const contactModal = page.locator('.modal', { hasText: 'Nuevo contacto' });
  await expect(contactModal).toBeVisible();
  await expect(contactModal.locator('input[aria-label="Nombre"]')).toHaveValue('Contacto E2E');
  await expect(contactModal.locator('input[aria-label="Teléfono"]')).toHaveValue('600123456');
  await contactModal.getByRole('button', { name: 'Cancelar' }).click();
  await expect(contactModal).toHaveCount(0);

  await page.locator('.rail').getByRole('button', { name: 'Listas', exact: true }).click();
  await expect(page.locator('.lists')).toBeVisible();
  await page.locator('.rail').getByRole('button', { name: 'Contactos', exact: true }).click();
  await expect(page.locator('.contacts')).toBeVisible();
  await expect(page.locator('.modal', { hasText: 'Nuevo contacto' })).toHaveCount(0);
});

test('muro: límite configurable y carga perezosa de entradas', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  await page.goto('/#settings');
  // Tres listas intercaladas: las entradas no se agrupan entre sí (cada
  // list_item es de una lista distinta) y el muro conserva 60 publicaciones.
  const listIds = [];
  for (let n = 0; n < 3; n++) {
    const list = await page.request.post('/api/lists', {
      headers: auth,
      data: { name: `Muro E2E ${n}`, kind: 'todo' },
    });
    expect(list.ok()).toBeTruthy();
    listIds.push((await list.json()).id);
  }
  for (let i = 0; i < 60; i++) {
    const item = await page.request.post(`/api/lists/${listIds[i % 3]}/items`, {
      headers: auth,
      data: { text: `Muro E2E ${i}` },
    });
    expect(item.ok()).toBeTruthy();
  }

  await page.goto('/#dashboard');
  const limit = page.locator('.feed-limit select');
  await expect(limit).toHaveValue('50');
  await expect(page.locator('.post')).toHaveCount(50);

  await limit.selectOption('20');
  await expect(page.locator('.post')).toHaveCount(20);
  await page.reload();
  await expect(page.locator('.feed-limit select')).toHaveValue('20');
  await expect(page.locator('.post')).toHaveCount(20);

  await page.locator('.feed-limit select').selectOption('all');
  await expect(page.locator('.post')).toHaveCount(50);
  await page.locator('.feed-more').scrollIntoViewIfNeeded();
  await expect.poll(() => page.locator('.post').count(), { timeout: 10000 }).toBeGreaterThan(50);
});

test('muro: reacciones persistentes y detalle en modal', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const tag = Date.now();
  const listName = `Reacciones E2E ${tag}`;
  const itemText = `Reacción E2E ${tag}`;
  const list = await page.request.post('/api/lists', {
    headers: auth,
    data: { name: listName, kind: 'todo' },
  });
  expect(list.ok()).toBeTruthy();
  const lid = (await list.json()).id;
  const created = await page.request.post(`/api/lists/${lid}/items`, {
    headers: auth,
    data: { text: itemText },
  });
  expect(created.ok()).toBeTruthy();

  await page.goto('/#dashboard');
  const post = page.locator('.post', { hasText: itemText });
  await expect(post).toBeVisible();
  await post.getByRole('button', { name: 'Elegir reacción' }).click();
  await post.locator('.picker button', { hasText: '👍' }).click();
  const chip = post.locator('.reaction-chip', { hasText: '👍' });
  await expect(chip).toContainText('1');
  await expect(chip).toHaveAttribute('aria-pressed', 'true');

  // Se guardó en el servidor.
  const stored = async () => {
    const res = await page.request.get('/api/activity?limit=200&offset=0', { headers: auth });
    const rows = await res.json();
    const row = rows.find((r) => r.type === 'list_item' && r.text === itemText);
    return (row?.reactions ?? []).map((r) => r.emoji).join(',');
  };
  await expect.poll(stored).toBe('👍');

  await page.reload();
  const loaded = page.locator('.post', { hasText: itemText });
  await expect(loaded.locator('.reaction-chip', { hasText: '👍' })).toContainText('1');

  // Pulsar el resumen abre el detalle en modal, con reacciones incluidas.
  await loaded.locator('.summary-btn').click();
  const modal = page.locator('.overlay .modal');
  await expect(modal).toBeVisible();
  await expect(modal.locator('.lead')).toContainText(`añadió «${itemText}» a ${listName}`);
  await expect(modal.locator('.reaction-chip', { hasText: '👍' })).toContainText('1');
  await modal.locator('.actions button', { hasText: 'Cerrar' }).click();
  await expect(modal).toHaveCount(0);

  // Quitar la reacción (toggle) se refleja al momento y en el servidor.
  await loaded.locator('.reaction-chip', { hasText: '👍' }).click();
  await expect(loaded.locator('.reaction-chip', { hasText: '👍' })).toHaveCount(0);
  await expect.poll(stored).toBe('');
  await page.reload();
  await expect(
    page.locator('.post', { hasText: itemText }).locator('.reaction-chip', { hasText: '👍' })
  ).toHaveCount(0);
});

test('muro: agrupa ráfagas de la misma lista y abre el detalle de cada elemento', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const tag = Date.now();
  const listName = `Agrupada E2E ${tag}`;
  const list = await page.request.post('/api/lists', {
    headers: auth,
    data: { name: listName, kind: 'shopping' },
  });
  expect(list.ok()).toBeTruthy();
  const lid = (await list.json()).id;
  const names = [`Pan ${tag}`, `Leche ${tag}`, `Huevos ${tag}`];
  for (const text of names) {
    const item = await page.request.post(`/api/lists/${lid}/items`, {
      headers: auth,
      data: { text },
    });
    expect(item.ok()).toBeTruthy();
  }

  await page.goto('/#dashboard');
  await page.reload();
  const group = page.locator('.post.group-post', {
    hasText: `añadió 3 productos a ${listName}`,
  });
  await expect(group).toBeVisible();
  await expect(group.locator('.group-detail')).toHaveCount(0);

  await group.locator('.group-toggle').click();
  await expect(group.locator('.group-child')).toHaveCount(3);
  await expect(group).toContainText(names[0]);
  await expect(group).toContainText(names[2]);

  // Reacción compacta en un elemento del grupo.
  const child = group.locator('.group-child', { hasText: names[0] });
  await child.getByRole('button', { name: 'Elegir reacción' }).click();
  await child.locator('.picker button', { hasText: '🎉' }).click();
  await expect(child.locator('.reaction-chip', { hasText: '🎉' })).toContainText('1');

  // Pulsar un elemento abre su detalle en modal, con reacción y enlace a Listas.
  await child.locator('.group-row').click();
  const modal = page.locator('.overlay .modal');
  await expect(modal.locator('.lead')).toContainText(`añadió «${names[0]}» a ${listName}`);
  await expect(modal.locator('.reaction-chip', { hasText: '🎉' })).toContainText('1');
  await modal.getByRole('button', { name: 'Ver lista' }).click();
  await expect(page.locator('.lists')).toBeVisible();
  await expect(page.locator('.list-btn', { hasText: listName })).toBeVisible();
});

test('salud: cita y seguimiento enlazados avisan y abren el evento en el calendario', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const me = await page.request.get('/api/auth/me', { headers: auth }).then((r) => r.json());
  const tag = Date.now();
  const apptTitle = `Cita enlazada E2E ${tag}`;
  const followTitle = `Control enlazado E2E ${tag}`;
  const isoDay = (offset) => {
    const d = new Date();
    d.setDate(d.getDate() + offset);
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  };
  const apptDay = isoDay(10);
  const followDay = isoDay(20);

  const apptRes = await page.request.post('/api/medical/appointments', {
    headers: auth,
    data: {
      member_id: me.id,
      title: apptTitle,
      at: `${apptDay}T10:30:00`,
      show_on_wall: true,
    },
  });
  expect(apptRes.ok()).toBeTruthy();
  const appt = await apptRes.json();
  expect(appt.calendar_event_id).toBeTruthy();
  expect(appt.calendar_event_start).toContain(apptDay);

  const followRes = await page.request.post('/api/medical/followups', {
    headers: auth,
    data: {
      member_id: me.id,
      kind: 'control',
      title: followTitle,
      next_date: followDay,
      show_on_wall: true,
    },
  });
  expect(followRes.ok()).toBeTruthy();
  const follow = await followRes.json();
  expect(follow.calendar_event_id).toBeTruthy();
  expect(follow.calendar_event_start).toContain(followDay);

  const eventModal = page.locator('.overlay form.modal', { hasText: 'Editar evento' });
  const openCalButton = page.getByRole('button', { name: `Ver ${apptTitle} en el calendario` });

  // Desde la fila de la cita en Salud se abre el evento en Calendario.
  await page.goto('/#salud');
  await page.reload();
  await expect(page.locator('.salud')).toBeVisible();
  await expect(openCalButton).toBeVisible();
  await openCalButton.click();
  await expect(page.locator('.cal')).toBeVisible();
  await expect(eventModal).toBeVisible();
  await expect(eventModal.getByLabel('Título')).toHaveValue(`Cita médica: ${apptTitle}`);
  await expect(eventModal).toContainText('Este evento viene de Salud');
  await eventModal.getByRole('button', { name: 'Cancelar' }).click();
  await expect(eventModal).toHaveCount(0);
  // Al cerrar el modal no se reabre solo.
  await page.waitForTimeout(350);
  await expect(eventModal).toHaveCount(0);

  // El modal de la cita avisa y enlaza al evento.
  await page.goto('/#salud');
  await page.reload();
  await expect(page.locator('.salud')).toBeVisible();
  await page.locator('.salud .row-main', { hasText: apptTitle }).click();
  const apptModal = page.locator('.overlay form.modal', { hasText: 'Editar cita' });
  await expect(apptModal).toBeVisible();
  await expect(apptModal).toContainText('Esta cita también está en el calendario.');
  await apptModal.getByRole('button', { name: 'Ver en calendario' }).click();
  await expect(apptModal).toHaveCount(0);
  await expect(eventModal).toBeVisible();
  await expect(eventModal.getByLabel('Título')).toHaveValue(`Cita médica: ${apptTitle}`);
  await eventModal.getByRole('button', { name: 'Cancelar' }).click();
  await expect(eventModal).toHaveCount(0);

  // Seguimiento: fila y modal enlazan con su evento de todo el día.
  await page.goto('/#seguimiento');
  await page.reload();
  await expect(page.locator('.seguimiento')).toBeVisible();
  await page.getByRole('button', { name: `Ver ${followTitle} en el calendario` }).click();
  await expect(eventModal).toBeVisible();
  await expect(eventModal.getByLabel('Título')).toHaveValue(`Siguiente cita: ${followTitle}`);
  await eventModal.getByRole('button', { name: 'Cancelar' }).click();

  await page.goto('/#seguimiento');
  await page.reload();
  await page.locator('.seguimiento .row-main', { hasText: followTitle }).click();
  const followModal = page.locator('.overlay form.modal', { hasText: 'Editar seguimiento' });
  await expect(followModal).toBeVisible();
  await expect(followModal).toContainText('Este seguimiento también está en el calendario.');
  await followModal.getByRole('button', { name: 'Ver en calendario' }).click();
  await expect(followModal).toHaveCount(0);
  await expect(eventModal).toBeVisible();
  await expect(eventModal.getByLabel('Título')).toHaveValue(`Siguiente cita: ${followTitle}`);
  await eventModal.getByRole('button', { name: 'Cancelar' }).click();

  // En el muro: enlace directo en la cita y desde el detalle en la del seguimiento.
  await page.goto('/#dashboard');
  await page.reload();
  const apptPost = page.locator('.post', { hasText: `agendó la cita médica «${apptTitle}»` });
  await expect(apptPost).toBeVisible();
  await apptPost.getByRole('button', { name: 'En calendario', exact: true }).click();
  await expect(eventModal).toBeVisible();
  await expect(eventModal.getByLabel('Título')).toHaveValue(`Cita médica: ${apptTitle}`);
  await eventModal.getByRole('button', { name: 'Cancelar' }).click();
  await expect(page.locator('.cal')).toBeVisible();

  // Se vuelve al muro para abrir el detalle del seguimiento.
  await page.goto('/#dashboard');
  const followPost = page.locator('.post', {
    hasText: `compartió el control «${followTitle}»`,
  });
  await expect(followPost).toBeVisible();
  await followPost.locator('.summary-btn').click();
  const detail = page.locator('.overlay .modal');
  await expect(detail.locator('.lead')).toContainText(followTitle);
  await detail.locator('button.calendar-link').click();
  await expect(detail).toHaveCount(0);
  await expect(eventModal).toBeVisible();
  await expect(eventModal.getByLabel('Título')).toHaveValue(`Siguiente cita: ${followTitle}`);
  await eventModal.getByRole('button', { name: 'Cancelar' }).click();
});

test('offline: lee de la copia local SQLite/IndexedDB, encola escrituras y las borra al salir', async ({ page, context }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const me = await page.request.get('/api/auth/me', { headers: auth }).then((r) => r.json());
  const tag = Date.now();
  const person = await page.request.post('/api/debts/people', {
    headers: auth,
    data: { name: `Prestamista offline ${tag}` },
  });
  expect(person.ok()).toBeTruthy();
  const personData = await person.json();
  const debtText = `Deuda offline E2E ${tag}`;
  const debt = await page.request.post('/api/debts', {
    headers: auth,
    data: {
      lender_person_id: personData.id,
      debtor_id: me.id,
      amount: 77.5,
      description: debtText,
    },
  });
  expect(debt.ok()).toBeTruthy();

  // La recarga dispara la precarga y guarda la copia en SQLite (IndexedDB).
  const debtsCached = page.waitForResponse(
    (r) => new URL(r.url()).pathname === '/api/debts' && r.request().method() === 'GET',
    { timeout: 20000 }
  );
  await page.reload();
  await expect(page.locator('.dash')).toBeVisible();
  await debtsCached;
  // Espera a que terminen de cargarse los trozos precargados (Vite dev)
  // antes de cortar la red.
  await page.waitForLoadState('networkidle');

  const idbBytes = () =>
    page.evaluate(async () => {
      const idb = await new Promise((resolve, reject) => {
        const req = indexedDB.open('fw_localdb', 1);
        req.onupgradeneeded = () => {
          if (!req.result.objectStoreNames.contains('kv')) req.result.createObjectStore('kv');
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
      });
      const size = await new Promise((resolve) => {
        const tx = idb.transaction('kv', 'readonly');
        const get = tx.objectStore('kv').get('sqlite');
        get.onsuccess = () =>
          resolve(get.result instanceof Uint8Array ? get.result.byteLength : 0);
        get.onerror = () => resolve(0);
      });
      idb.close();
      return size;
    });
  await expect.poll(idbBytes, { timeout: 10000 }).toBeGreaterThan(0);

  // Sin red: la vista de Deudas se sirve desde la copia local.
  await context.setOffline(true);
  await page.evaluate(() => {
    location.hash = '#debts';
  });
  await expect(page.locator('.debts')).toBeVisible();
  await expect(page.locator('.debts .debt', { hasText: debtText })).toBeVisible();

  // Sin red: una escritura se encola en el outbox y se anuncia.
  await page.evaluate(() => {
    location.hash = '#lists';
  });
  await expect(page.locator('.lists')).toBeVisible();
  await page.getByRole('button', { name: '+ Lista' }).click();
  await page
    .locator('input[placeholder="Nombre de la lista (Ej. Supermercado)"]')
    .fill(`Lista offline E2E ${tag}`);
  await page.getByRole('button', { name: 'Crear', exact: true }).click();
  await expect
    .poll(() => page.evaluate(() => JSON.parse(localStorage.getItem('fw_outbox') ?? '[]').length))
    .toBe(1);
  await expect(page.locator('.notice')).toContainText('1 cambios en espera');

  // Cerrar sesión sin red limpia la cola, el token y la copia local.
  await page.getByRole('button', { name: 'Cerrar sesión' }).first().click();
  await expect(page.getByRole('heading', { name: 'Bienvenida de vuelta' })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem('fw_outbox'))).toBeNull();
  expect(await page.evaluate(() => localStorage.getItem('fw_token'))).toBeNull();
  await expect.poll(idbBytes, { timeout: 10000 }).toBe(0);
  await context.setOffline(false);
});

test('offline: encola fotos y PDFs y los envía al volver la conexión', async ({ page, context }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const tag = Date.now();
  const apptTitle = `Cita con foto offline ${tag}`;
  const dietName = `dieta-offline-${tag}.pdf`;
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
    'base64'
  );

  const uploadDbCount = () =>
    page.evaluate(async () => {
      const idb = await new Promise((resolve, reject) => {
        const req = indexedDB.open('fw_upload_queue', 1);
        req.onupgradeneeded = () => {
          if (!req.result.objectStoreNames.contains('files')) req.result.createObjectStore('files');
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
      });
      const count = await new Promise((resolve) => {
        const tx = idb.transaction('files', 'readonly');
        const req = tx.objectStore('files').count();
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => resolve(0);
      });
      idb.close();
      return count;
    });
  const queue = () =>
    page.evaluate(() => JSON.parse(localStorage.getItem('fw_outbox') ?? '[]'));

  // Cargar Salud y Dieta con red para que la vista funcione sin conexión.
  await page.goto('/#salud');
  await expect(page.locator('.salud')).toBeVisible();
  await page.locator('.salud .tabs button', { hasText: 'Dieta' }).click();
  await expect(page.getByRole('heading', { name: /Dieta del bariatra/ })).toBeVisible();
  await page.locator('.salud .tabs button', { hasText: 'Citas médicas' }).click();

  await context.setOffline(true);

  // Cita nueva con foto: se encolan la cita (JSON) y su foto (multipart).
  await page.getByRole('button', { name: '+ Cita' }).click();
  const apptModal = page.locator('.overlay form.modal');
  await expect(apptModal).toContainText('Nueva cita médica');
  await apptModal
    .getByLabel('Motivo (Ej. Pediatría, Analítica, Dentista)')
    .fill(apptTitle);
  await apptModal.locator('input[type="file"][accept="image/*"]').setInputFiles({
    name: 'cita-offline.png',
    mimeType: 'image/png',
    buffer: png,
  });
  await apptModal.getByRole('button', { name: 'Crear cita' }).click();
  await expect(apptModal).toHaveCount(0);
  await expect.poll(async () => (await queue()).length).toBe(2);
  await expect(page.locator('.notice')).toContainText('2 cambios en espera');

  // Dieta del bariatra en PDF: también se encola sin red.
  await page.locator('.salud .tabs button', { hasText: 'Dieta' }).click();
  await expect(page.getByRole('heading', { name: /Dieta del bariatra/ })).toBeVisible();
  await page
    .locator('input[type="file"][accept=".pdf,application/pdf,image/*"]')
    .setInputFiles({
      name: dietName,
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4 dieta offline de prueba'),
    });
  await expect.poll(async () => (await queue()).length).toBe(3);

  const queued = await queue();
  expect(queued[0].method).toBe('POST');
  expect(queued[0].path).toBe('/api/medical/appointments');
  expect(queued[0].clientId).toBeTruthy();
  expect(queued[1].kind).toBe('form');
  // La ruta de la foto conserva el id temporal; al volver la red se reescribe
  // con el id real que devuelve el servidor al crear la cita.
  expect(queued[1].path).toBe(`/api/medical/appointments/${queued[0].clientId}/photos`);
  expect(queued[1].entries.some((e) => e.type === 'file')).toBeTruthy();
  expect(queued[2].kind).toBe('form');
  expect(queued[2].path).toBe('/api/medical/diets/files');
  expect(
    queued[2].entries.some((e) => e.type === 'file' && e.filename === dietName)
  ).toBeTruthy();
  await expect.poll(uploadDbCount, { timeout: 10000 }).toBe(2);

  // Al volver la conexión se reenvía todo en orden y se limpian los blobs.
  await context.setOffline(false);
  await expect.poll(async () => (await queue()).length, { timeout: 20000 }).toBe(0);
  await expect.poll(uploadDbCount, { timeout: 10000 }).toBe(0);

  const apptsRes = await page.request.get('/api/medical/appointments', { headers: auth });
  const appts = await apptsRes.json();
  const created = appts.find((a) => a.title === apptTitle);
  expect(created).toBeTruthy();
  expect(created.photos?.length).toBe(1);

  const dietsRes = await page.request.get('/api/medical/diets', { headers: auth });
  const diets = await dietsRes.json();
  expect(diets.files.some((f) => f.original_name === dietName)).toBeTruthy();
});

test('offline: una subida fallida con red aparente se encola y se reintenta', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
    'base64'
  );
  const galleryCount = async () => {
    const res = await page.request.get('/api/gallery', { headers: auth });
    return (await res.json()).length;
  };
  const before = await galleryCount();

  await page.goto('/#gallery');
  await expect(page.locator('.gallery')).toBeVisible();

  // La red del navegador dice estar online, pero la subida falla (móvil con
  // poca cobertura): el archivo debe quedar en cola y reintentarse solo.
  await page.route('**/api/gallery', async (route) => {
    if (route.request().method() === 'POST') await route.abort();
    else await route.continue();
  });
  await page.locator('input[type="file"][accept*="image/*"]').setInputFiles({
    name: 'galeria-offline.png',
    mimeType: 'image/png',
    buffer: png,
  });
  const queued = () =>
    page.evaluate(() => JSON.parse(localStorage.getItem('fw_outbox') ?? '[]').length);
  await expect.poll(queued, { timeout: 5000 }).toBe(1);
  await expect(page.locator('.notice')).toContainText('El archivo se enviará');

  await page.unroute('**/api/gallery');
  await expect.poll(queued, { timeout: 15000 }).toBe(0);
  await expect.poll(galleryCount, { timeout: 10000 }).toBe(before + 1);
});

test('asistente: un ingreso dictado con miles españoles se registra bien', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const input = page.getByLabel('Escribe un mensaje o una orden');
  await input.fill('agrega un nuevo ingreso que es para Daniel de su rifa son 11.000 pesos');
  const card = page.locator('.intent-card');
  await expect(card).toContainText('Registrar ingreso de 11000');
  await card.getByRole('button', { name: 'Crear' }).click();
  await expect(page.locator('.voice-status')).toContainText('Ingreso registrado: Rifa (11.000)');

  const now = new Date();
  const res = await page.request.get(
    `/api/finance/incomes?year=${now.getFullYear()}&month=${now.getMonth() + 1}`,
    { headers: auth }
  );
  expect(res.ok()).toBeTruthy();
  const incomes = await res.json();
  expect(incomes.some((i) => i.title === 'Rifa' && i.amount === 11000)).toBeTruthy();
});

test('documentos: vista previa, etiquetas, progreso, error y aviso en vivo', async ({ page }) => {
  const tag = Date.now();
  const docId = `doc-ui-${tag}`;
  const docName = `Foto E2E ${tag}.png`;
  const newDocName = `Recibo en vivo ${tag}.pdf`;
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
    'base64'
  );
  let docs = [
    {
      id: docId,
      name: docName,
      size: 2048,
      mime_type: 'image/png',
      created_at: '2026-12-01T10:00:00',
      tags: ['family'],
    },
  ];
  let uploadMode = 'fail';
  let patchBody = null;
  let uploadFormText = '';
  let wsRoute = null;

  await page.routeWebSocket(/\/api\/ws/, (ws) => {
    wsRoute = ws;
  });

  await page.route('**/api/papra/**', async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const method = req.method();
    if (path === '/api/papra/status') {
      return route.fulfill({
        json: { connected: true, url: 'http://papra.local', organization: 'Familia' },
      });
    }
    if (path === '/api/papra/tags') {
      return route.fulfill({
        json: [
          { id: 't-colegio', name: 'colegio' },
          { id: 't-salud', name: 'salud' },
        ],
      });
    }
    if (path === '/api/papra/documents' && method === 'GET') {
      return route.fulfill({ json: docs });
    }
    if (path === `/api/papra/documents/${docId}/file`) {
      return route.fulfill({ status: 200, contentType: 'image/png', body: png });
    }
    if (path === `/api/papra/documents/${docId}/tags` && method === 'PATCH') {
      patchBody = req.postDataJSON();
      docs = [{ ...docs[0], tags: patchBody.tags }];
      return route.fulfill({ json: docs[0] });
    }
    if (path === '/api/papra/documents' && method === 'POST') {
      uploadFormText = req.postDataBuffer()?.toString('latin1') ?? '';
      await new Promise((resolve) => setTimeout(resolve, 700));
      if (uploadMode === 'fail') {
        return route.fulfill({
          status: 502,
          contentType: 'application/json',
          body: JSON.stringify({
            detail: 'Papra (subir documento) devolvió HTTP 500: fallo de prueba',
          }),
        });
      }
      const created = {
        id: `doc-up-${tag}`,
        name: `Recibo E2E ${tag}.pdf`,
        size: 12,
        mime_type: 'application/pdf',
        created_at: '2027-01-02T09:00:00',
        tags: ['family', 'colegio', 'salud'],
      };
      docs = [created, ...docs];
      return route.fulfill({ status: 201, json: created });
    }
    return route.continue();
  });

  await login(page);
  await page.goto('/#documents');
  await expect(page.locator('.docs')).toBeVisible();
  await expect(page.getByRole('button', { name: docName, exact: true })).toBeVisible();

  // Llega un documento nuevo por WebSocket y la lista se actualiza sin cambiar de vista.
  await expect.poll(() => !!wsRoute).toBe(true);
  wsRoute.send(
    JSON.stringify({
      type: 'document.created',
      payload: {
        id: `doc-ws-${tag}`,
        name: newDocName,
        size: 100,
        mime_type: 'application/pdf',
        created_at: '2027-01-02T10:00:00',
        tags: ['family', 'colegio'],
      },
    })
  );
  await expect(page.getByRole('button', { name: newDocName, exact: true })).toBeVisible();

  // Vista previa y etiquetas en el modal.
  await page.getByRole('button', { name: docName, exact: true }).click();
  const modal = page.getByRole('dialog', { name: `Documento ${docName}` });
  await expect(modal.locator('img.preview-image')).toBeVisible();
  await expect(modal.locator('img.preview-image')).toHaveAttribute('src', /^blob:/);
  await modal.getByLabel('Añadir etiqueta').fill('colegio');
  await modal.getByRole('button', { name: 'Añadir', exact: true }).click();
  await modal.getByRole('button', { name: 'salud', exact: true }).click();
  await expect(modal.locator('.tag-chip', { hasText: 'colegio' })).toBeVisible();
  await modal.getByRole('button', { name: 'Guardar etiquetas' }).click();
  await expect(modal).toHaveCount(0);
  await expect.poll(() => patchBody?.tags).toEqual(['family', 'colegio', 'salud']);
  await expect(
    page.locator('.doc', { hasText: docName }).locator('.tag-chip', { hasText: 'colegio' })
  ).toBeVisible();

  // Subida: estado visible, error claro y reintento.
  await page.getByLabel('Etiquetas al subir').fill('colegio, salud');
  await page.locator('input[type="file"][multiple]').setInputFiles({
    name: `Recibo E2E ${tag}.pdf`,
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4 recibo'),
  });
  await expect(page.locator('.upload-line')).toContainText(/Subiendo|Guardando en Papra/);
  const failedRow = page.locator('.doc.is-failed');
  await expect(failedRow).toContainText('fallo de prueba');
  expect(uploadFormText.match(/name="tag"/g)?.length).toBe(2);
  expect(uploadFormText).toContain('colegio');
  expect(uploadFormText).toContain('salud');

  uploadMode = 'ok';
  await failedRow.getByRole('button', { name: 'Reintentar' }).click();
  await expect(
    page.getByRole('button', { name: `Recibo E2E ${tag}.pdf`, exact: true })
  ).toBeVisible();
  await expect(page.getByText(`Documento subido: Recibo E2E ${tag}.pdf`)).toBeVisible();
});

test.describe('móvil', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test('móvil: menú, atrás al muro, filtros sin desbordar e Inicio arriba', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('Usuario').fill(ADMIN.username);
    await page.getByLabel('Contraseña').fill(ADMIN.password);
    await page.getByRole('button', { name: 'Entrar' }).click();
    await expect(page.locator('.dash')).toBeVisible();
    await dismissVersionModal(page);
    const auth = { Authorization: `Bearer ${await token(page)}` };
    const list = await page.request.post('/api/lists', {
      headers: auth,
      data: { name: 'Muro móvil', kind: 'todo' },
    });
    expect(list.ok()).toBeTruthy();
    const lid = (await list.json()).id;
    for (let i = 0; i < 25; i++) {
      const item = await page.request.post(`/api/lists/${lid}/items`, {
        headers: auth,
        data: { text: `Muro móvil ${i}` },
      });
      expect(item.ok()).toBeTruthy();
    }
    await page.reload();
    await expect(page.locator('.dash')).toBeVisible();

    // Filtros del muro compactos y dentro de la pantalla.
    await expect(page.locator('.feed-filter-mobile select')).toBeVisible();
    const overflow = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.clientWidth);
    const filterBox = await page.locator('.feed-filter-mobile select').boundingBox();
    const limitBox = await page.locator('.feed-limit select').boundingBox();
    expect(filterBox.height).toBeGreaterThan(30);
    expect(filterBox.x).toBeGreaterThanOrEqual(0);
    expect(limitBox.x + limitBox.width).toBeLessThanOrEqual(390);

    await page.locator('.feed-filter-mobile select').selectOption('list');
    await expect(page.locator('.feed-chips')).toBeHidden();
    await expect(page.locator('.feed-meta')).toContainText('Quitar filtros');
    await page.locator('.feed-filter-mobile select').selectOption('all');

    // «Inicio» estando en el muro sube arriba.
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(500);
    await page.locator('.bottom-nav button', { hasText: 'Inicio' }).click();
    await expect.poll(() => page.evaluate(() => window.scrollY), { timeout: 4000 }).toBeLessThan(5);

    // Menú lateral: «Colapsar todo» / «Desplegar todo» funciona y muestra su estado.
    await page.locator('.bottom-nav button', { hasText: 'Más' }).tap();
    await expect(page.locator('.layout')).toHaveClass(/menu-open/);
    const toggle = page.locator('.compact-toggle');
    await expect(toggle).toContainText('Desplegar todo');
    await toggle.tap();
    await expect(toggle).toContainText('Colapsar todo');
    await expect(page.locator('.group-items')).toHaveCount(6);
    await toggle.tap();
    await expect(toggle).toContainText('Desplegar todo');
    await expect(page.locator('.group-items')).toHaveCount(0);

    // Atrás con el menú abierto solo cierra el menú, sin salir del muro.
    await page.goBack();
    await expect(page.locator('.layout')).not.toHaveClass(/menu-open/);
    await expect(page.locator('.dash')).toBeVisible();

    // Navegar a otra sección y volver con atrás al muro.
    await page.locator('.bottom-nav button', { hasText: 'Más' }).tap();
    await toggle.tap();
    await page.locator('.rail button', { hasText: 'Calendario' }).first().tap();
    await expect(page.locator('.cal')).toBeVisible();
    expect(page.url()).toContain('#calendar');
    await page.goBack();
    await expect(page.locator('.dash')).toBeVisible();
    expect(page.url()).not.toContain('#calendar');
  });
});

test('menú: Juegos en Ocio se carga bajo demanda', async ({ page }) => {
  await login(page);
  const rail = page.locator('.rail');
  const ocio = rail.locator('.group-head', { hasText: 'Ocio' });
  await expect(ocio).toBeVisible();
  // Juegos sale del grupo Día a día y vive en Ocio.
  const dia = rail.locator('.group-head', { hasText: 'Día a día' });
  if (!(await dia.evaluate((el) => el.classList.contains('open')))) await dia.click();
  const diaItems = rail.locator('.group-head', { hasText: 'Día a día' }).locator('+ .group-items');
  if (await diaItems.count()) {
    await expect(diaItems.getByRole('button', { name: 'Juegos' })).toHaveCount(0);
  }
  if (!(await ocio.evaluate((el) => el.classList.contains('open')))) await ocio.click();
  await rail.getByRole('button', { name: 'Juegos' }).first().click();
  await expect(page).toHaveURL(/#games$/);
  await expect(page.getByRole('heading', { name: 'Juegos', level: 2 })).toBeVisible();
});

test('ajustes: ocultar y mostrar secciones del menú por miembro', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  // Deja todas visibles antes de empezar (por si se repite la prueba).
  await page.request.put('/api/prefs/views', { headers: auth, data: { view: 'games', hidden: false } });

  await page.goto('/#settings');
  const card = page.locator('.card', { hasText: 'Lo que ves en el menú' });
  await expect(card.getByRole('heading', { name: 'Lo que ves en el menú' })).toBeVisible();
  const juegos = card.getByRole('checkbox', { name: 'Juegos' });
  await expect(juegos).toBeChecked();
  await juegos.uncheck();

  const rail = page.locator('.rail');
  await expect(rail.locator('.group-head', { hasText: 'Ocio' })).toHaveCount(0);
  await expect(rail.getByRole('button', { name: 'Juegos', exact: true })).toHaveCount(0);
  const prefs = await page.request.get('/api/prefs/views', { headers: auth }).then((r) => r.json());
  expect(prefs.hidden).toContain('games');

  // Una sección oculta no se abre ni escribiendo su dirección.
  await page.evaluate(() => history.replaceState(null, '', '/#games'));
  await page.reload();
  await expect(page).not.toHaveURL(/#games$/);
  await expect(page.locator('.dash')).toBeVisible();

  await page.goto('/#settings');
  const restore = page.locator('.card', { hasText: 'Lo que ves en el menú' });
  await restore.getByRole('button', { name: 'Mostrar todas las secciones' }).click();
  await expect(page.locator('.rail .group-head', { hasText: 'Ocio' })).toBeVisible();
  await expect(page.locator('.rail').getByRole('button', { name: 'Juegos', exact: true })).toBeVisible();
});

test('tablero: varios tableros, pines de nota y lista, y compartir', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };

  // Asegura otro miembro para compartir.
  const members = await page.request.get('/api/auth/members', { headers: auth }).then((r) => r.json());
  let other = members.find((m) => m.username !== 'admin');
  if (!other) {
    await page.request.post('/api/auth/members', {
      headers: auth,
      data: { name: 'Marta E2E', username: `marta${Date.now() % 100000}`, password: 'clave1234' },
    });
    const again = await page.request.get('/api/auth/members', { headers: auth }).then((r) => r.json());
    other = again.find((m) => m.username !== 'admin');
  }
  expect(other).toBeTruthy();

  const created = await page.request.post('/api/lists', {
    headers: auth,
    data: { name: 'Lista tablero E2E', kind: 'todo' },
  });
  expect(created.ok()).toBeTruthy();
  const list = await created.json();
  const added = await page.request.post(`/api/lists/${list.id}/items`, {
    headers: auth,
    data: { text: 'Pintar pasillo E2E' },
  });
  expect(added.ok()).toBeTruthy();

  await page.goto('/#board');
  await expect(page.getByRole('heading', { name: 'Tablero', level: 2 })).toBeVisible();

  // Crea el primer tablero (o uno nuevo si ya existían).
  await expect(page.locator('.empty-state, .boards-bar').first()).toBeVisible();
  if (await page.locator('.empty-state').count()) {
    await page.locator('.empty-state').getByRole('button', { name: 'Crear tablero' }).click();
  } else {
    await page.locator('.board-tab.new').click();
  }
  const modal = page.locator('.modal');
  await modal.getByLabel('Nombre del tablero').fill('Tablero E2E');
  await modal.getByRole('button', { name: 'Crear tablero' }).click();
  await expect(page.locator('.board-title h3')).toHaveText('Tablero E2E');

  // Añade una nota.
  await page.locator('.head-actions').getByRole('button', { name: 'Añadir' }).click();
  const pinModal = page.locator('.modal', { hasText: 'Añadir al tablero' });
  await pinModal.getByLabel('Título de la nota').fill('Idea E2E');
  await pinModal.getByLabel('Texto de la nota').fill('Llamar al fontanero');
  await pinModal.getByRole('button', { name: 'Fijar nota' }).click();
  const noteCard = page.locator('.pin-card', { hasText: 'Idea E2E' });
  await expect(noteCard).toContainText('Llamar al fontanero');

  // Añade la lista y marca un pendiente desde el propio tablero.
  await page.locator('.head-actions').getByRole('button', { name: 'Añadir' }).click();
  const pinModal2 = page.locator('.modal', { hasText: 'Añadir al tablero' });
  await pinModal2.locator('.kind-tabs').getByRole('button', { name: 'Lista' }).click();
  await pinModal2.getByLabel('Lista').selectOption(String(list.id));
  await pinModal2.getByRole('button', { name: 'Fijar en el tablero' }).click();
  const listCard = page.locator('.pin-card', { hasText: 'Lista tablero E2E' });
  await expect(listCard).toContainText('1 pendiente');
  await listCard.getByRole('checkbox').check();
  await expect(listCard).toContainText('0 pendientes');
  await expect
    .poll(async () => {
      const items = await page.request.get('/api/lists', { headers: auth }).then((r) => r.json());
      const savedItems = items.find((l) => l.id === list.id).items;
      return savedItems.find((i) => i.text === 'Pintar pasillo E2E').done;
    })
    .toBe(true);

  // Varios tableros: crea un segundo y cambia entre ellos.
  await page.locator('.board-tab.new').click();
  const modal2 = page.locator('.modal');
  await modal2.getByLabel('Nombre del tablero').fill('Salud E2E');
  await modal2.getByRole('button', { name: 'Crear tablero' }).click();
  await expect(page.locator('.board-title h3')).toHaveText('Salud E2E');
  await page.locator('.board-tab', { hasText: 'Tablero E2E' }).click();
  await expect(page.locator('.board-title h3')).toHaveText('Tablero E2E');

  // Comparte el tablero con el otro miembro.
  await page.locator('.head-actions').getByRole('button', { name: /Compartir/ }).click();
  const shareModal = page.locator('.modal', { hasText: 'Compartir «Tablero E2E»' });
  const otherName = other.name + (other.last_name ? ` ${other.last_name}` : '');
  await shareModal.getByRole('checkbox', { name: otherName }).check();
  await shareModal.getByRole('button', { name: 'Guardar' }).click();
  await expect(page.locator('.board-title p')).toContainText(`Compartido con ${otherName}`);
});

test('tablero: los iconos de editar y quitar nota se ven en la tarjeta', async ({ page }) => {
  await login(page);
  await page.goto('/#board');
  await expect(page.getByRole('heading', { name: 'Tablero', level: 2 })).toBeVisible();
  await expect(page.locator('.empty-state, .boards-bar').first()).toBeVisible();
  if (await page.locator('.empty-state').count()) {
    await page.locator('.empty-state').getByRole('button', { name: 'Crear tablero' }).click();
  } else {
    await page.locator('.board-tab.new').click();
  }
  const modal = page.locator('.modal');
  await modal.getByLabel('Nombre del tablero').fill(`Iconos E2E ${Date.now()}`);
  await modal.getByRole('button', { name: 'Crear tablero' }).click();

  await page.locator('.head-actions').getByRole('button', { name: 'Añadir' }).click();
  const pinModal = page.locator('.modal', { hasText: 'Añadir al tablero' });
  const noteTitle = `Nota iconos ${Date.now()}`;
  await pinModal.getByLabel('Título de la nota').fill(noteTitle);
  await pinModal.getByRole('button', { name: 'Fijar nota' }).click();

  const card = page.locator('.pin-card', { hasText: noteTitle });
  const edit = card.getByRole('button', { name: 'Editar nota' });
  const remove = card.getByRole('button', { name: /Quitar/ });
  await expect(edit).toBeVisible();
  await expect(remove).toBeVisible();
  for (const btn of [edit, remove]) {
    const style = await btn.evaluate((el) => getComputedStyle(el).paddingLeft);
    expect(style).toBe('0px');
    const svg = await btn.locator('svg').boundingBox();
    expect(svg?.width ?? 0).toBeGreaterThan(8);
    expect(svg?.height ?? 0).toBeGreaterThan(8);
  }
});

test('seguimiento: estados asistido, no asistido y reagendado desde la fila', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const me = await page.request.get('/api/auth/me', { headers: auth }).then((r) => r.json());
  const pad = (n) => String(n).padStart(2, '0');
  const isoDay = (offset) => {
    const d = new Date();
    d.setDate(d.getDate() + offset);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  };
  const title = `Seguimiento estados E2E ${Date.now()}`;
  const created = await page.request.post('/api/medical/followups', {
    headers: auth,
    data: {
      member_id: me.id,
      kind: 'control',
      title,
      next_date: isoDay(15),
    },
  });
  expect(created.ok()).toBeTruthy();
  const fid = (await created.json()).id;

  const statusOf = async () => {
    const rows = await page.request
      .get('/api/medical/followups', { headers: auth })
      .then((r) => r.json());
    return rows.find((f) => f.id === fid);
  };

  await page.goto('/#seguimiento');
  await page.reload();
  const row = page.locator('.seguimiento .row', { hasText: title });
  await expect(row).toBeVisible();

  await row.getByRole('button', { name: `Marcar ${title} como asistido` }).click();
  await expect(row.locator('.status-badge')).toHaveText('Asistido');
  await expect.poll(async () => (await statusOf())?.status).toBe('done');

  await row.getByRole('button', { name: `Marcar ${title} como no asistido` }).click();
  await expect(row.locator('.status-badge')).toHaveText('No asistido');
  await expect.poll(async () => (await statusOf())?.status).toBe('missed');

  await row.getByRole('button', { name: `Reagendar ${title}` }).click();
  const modal = page.locator('.overlay form.modal', { hasText: 'Editar seguimiento' });
  await expect(modal).toBeVisible();
  await expect(modal.locator('.status-chip.active')).toHaveText('Reagendado');
  await modal.getByLabel('Siguiente cita').fill('');
  await modal.getByRole('button', { name: 'Guardar' }).click();
  await expect(modal).toContainText('Añade la nueva fecha de la cita reagendada.');
  await modal.getByLabel('Siguiente cita').fill(isoDay(25));
  await modal.getByRole('button', { name: 'Guardar' }).click();
  await expect(modal).toHaveCount(0);
  await expect.poll(async () => (await statusOf())?.status).toBe('rescheduled');
  await expect.poll(async () => (await statusOf())?.status_label).toBe('Reagendado');

  await page.reload();
  await expect(page.locator('.seguimiento .row', { hasText: title }).locator('.status-badge')).toHaveText(
    'Reagendado'
  );
});

test('salud: estados de cita y reagendar cambiando la fecha', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const me = await page.request.get('/api/auth/me', { headers: auth }).then((r) => r.json());
  const pad = (n) => String(n).padStart(2, '0');
  const isoDay = (offset) => {
    const d = new Date();
    d.setDate(d.getDate() + offset);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  };
  const title = `Cita estados E2E ${Date.now()}`;
  const created = await page.request.post('/api/medical/appointments', {
    headers: auth,
    data: {
      member_id: me.id,
      title,
      at: `${isoDay(12)}T10:30:00`,
    },
  });
  expect(created.ok()).toBeTruthy();
  const aid = (await created.json()).id;

  const apptOf = async () => {
    const rows = await page.request
      .get('/api/medical/appointments', { headers: auth })
      .then((r) => r.json());
    return rows.find((a) => a.id === aid);
  };

  await page.goto('/#salud');
  await page.reload();
  const row = page.locator('.salud .row', { hasText: title });
  await expect(row).toBeVisible();

  await row.getByRole('button', { name: `Marcar ${title} como asistida` }).click();
  await expect(row.locator('.status-badge')).toHaveText('Asistida');
  await expect.poll(async () => (await apptOf())?.status).toBe('done');

  await row.getByRole('button', { name: `Marcar ${title} como no asistida` }).click();
  await expect(row.locator('.status-badge')).toHaveText('No asistida');
  await expect.poll(async () => (await apptOf())?.status).toBe('missed');

  await row.getByRole('button', { name: `Reagendar ${title}` }).click();
  const modal = page.locator('.overlay form.modal', { hasText: 'Editar cita' });
  await expect(modal).toBeVisible();
  await expect(modal.locator('.status-chip.active')).toHaveText('Reagendada');
  await modal.locator('input[type="date"]').fill(isoDay(18));
  await modal.getByRole('button', { name: 'Guardar' }).click();
  await expect(modal).toHaveCount(0);
  await expect.poll(async () => (await apptOf())?.status).toBe('rescheduled');
  await expect.poll(async () => (await apptOf())?.at.startsWith(isoDay(18))).toBe(true);
});

test('médicos: usar un contacto, guardar uno nuevo y ver bien el textarea de Notas', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const tag = Date.now();
  const contactName = `Dra. García E2E ${tag}`;
  const contactAddress = `Clínica Central E2E ${tag}`;
  const created = await page.request.post('/api/contacts', {
    headers: auth,
    data: { name: contactName, relation: 'Médico', address: contactAddress },
  });
  expect(created.ok()).toBeTruthy();
  const contact = await created.json();

  await page.goto('/#seguimiento');
  await page.getByRole('button', { name: '+ Seguimiento' }).click();
  const modal = page.locator('.overlay form.modal', { hasText: 'Nuevo seguimiento' });
  await expect(modal).toBeVisible();

  // El textarea de Notas no se aplasta bajo la caja de privacidad.
  const notesBox = await modal.getByLabel('Notas de la consulta').boundingBox();
  expect(notesBox?.height ?? 0).toBeGreaterThan(55);

  await modal.getByLabel('Usar contacto registrado').selectOption(String(contact.id));
  await expect(modal.getByLabel('Profesional o centro (opcional)')).toHaveValue(contactName);
  await expect(modal.getByLabel('Lugar (opcional)')).toHaveValue(contactAddress);

  const newName = `Dr. Nuevo E2E ${tag}`;
  await modal.getByLabel('Profesional o centro (opcional)').fill(newName);
  await modal.getByRole('button', { name: 'Guardar en contactos' }).click();
  await expect(modal).toContainText('guardado en contactos');
  await expect
    .poll(async () => {
      const rows = await page.request.get('/api/contacts', { headers: auth }).then((r) => r.json());
      return rows.some((c) => c.name === newName && c.relation === 'Médico');
    })
    .toBe(true);

  await modal.getByRole('button', { name: 'Cancelar' }).click();
  await expect(modal).toHaveCount(0);
});

test('tablero: fijar receta médica, control, cita médica y documento', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const me = await page.request.get('/api/auth/me', { headers: auth }).then((r) => r.json());
  const tag = Date.now();
  const pad = (n) => String(n).padStart(2, '0');
  const isoDay = (offset) => {
    const d = new Date();
    d.setDate(d.getDate() + offset);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  };
  const boardName = `Salud tablero E2E ${tag}`;
  const boardRes = await page.request.post('/api/board/boards', {
    headers: auth,
    data: { name: boardName },
  });
  expect(boardRes.ok()).toBeTruthy();
  const board = await boardRes.json();

  const recipeRes = await page.request.post('/api/medical/followups', {
    headers: auth,
    data: {
      member_id: me.id,
      kind: 'receta',
      title: `Receta médica E2E ${tag}`,
      doctor: 'Dra. García',
      status: 'pending',
    },
  });
  expect(recipeRes.ok()).toBeTruthy();
  const recipe = await recipeRes.json();

  const controlRes = await page.request.post('/api/medical/followups', {
    headers: auth,
    data: {
      member_id: me.id,
      kind: 'control',
      title: `Control médico E2E ${tag}`,
      next_date: isoDay(20),
      place: 'https://maps.app.goo.gl/test123',
    },
  });
  expect(controlRes.ok()).toBeTruthy();
  const control = await controlRes.json();

  const apptRes = await page.request.post('/api/medical/appointments', {
    headers: auth,
    data: {
      member_id: me.id,
      title: `Cita tablero E2E ${tag}`,
      at: `${isoDay(10)}T09:30:00`,
      place: 'Clínica E2E',
    },
  });
  expect(apptRes.ok()).toBeTruthy();
  const appt = await apptRes.json();

  const docId = `doc-e2e-${tag}`;
  const docName = `Informe E2E ${tag}.pdf`;
  await page.route('**/api/papra/documents', (route) =>
    route.fulfill({
      json: [
        {
          id: docId,
          name: docName,
          size: 2048,
          mime_type: 'application/pdf',
          created_at: '2026-12-01T10:00:00',
          tags: ['family'],
        },
      ],
    })
  );

  await page.goto('/#board');
  await page.locator('.board-tab', { hasText: boardName }).click();
  await expect(page.locator('.board-title h3')).toHaveText(boardName);

  async function addPin(kindLabel, selectLabel, optionValue) {
    await page.locator('.head-actions').getByRole('button', { name: 'Añadir' }).click();
    const modal = page.locator('.modal', { hasText: 'Añadir al tablero' });
    await modal.locator('.kind-tabs button', { hasText: kindLabel }).click();
    await modal.getByLabel(selectLabel).selectOption(optionValue);
    await modal.getByRole('button', { name: 'Fijar en el tablero' }).click();
    await expect(modal).toHaveCount(0);
  }

  await addPin('Seguimiento médico', 'Seguimiento médico', String(recipe.id));
  const recipeCard = page.locator('.pin-card', { hasText: recipe.title });
  await expect(recipeCard).toBeVisible();
  await expect(recipeCard).toContainText('Receta');
  await expect(recipeCard).toContainText('Pendiente');

  await addPin('Seguimiento médico', 'Seguimiento médico', String(control.id));
  const controlCard = page.locator('.pin-card', { hasText: control.title });
  await expect(controlCard).toBeVisible();
  await expect(controlCard).toContainText('Control');
  await expect(controlCard).toContainText('Siguiente cita');
  await expect(controlCard.locator('a.map-link')).toHaveAttribute('href', 'https://maps.app.goo.gl/test123');
  await expect(controlCard.locator('a.map-link')).toContainText('Ver en Google Maps');

  await addPin('Cita médica', 'Cita médica', String(appt.id));
  const apptCard = page.locator('.pin-card', { hasText: appt.title });
  await expect(apptCard).toBeVisible();
  await expect(apptCard).toContainText('Programada');
  await expect(apptCard).toContainText('Clínica E2E');
  await expect(apptCard.locator('a.map-link')).toHaveAttribute(
    'href',
    'https://www.google.com/maps/search/?api=1&query=Cl%C3%ADnica%20E2E'
  );

  await addPin('Documento', 'Documento', docId);
  const docCard = page.locator('.pin-card', { hasText: docName });
  await expect(docCard).toBeVisible();
  await expect(docCard.getByRole('button', { name: 'Abrir documento' })).toBeVisible();
  await expect(docCard.getByRole('button', { name: 'Ver en Documentos' })).toBeVisible();

  // Persistencia: al recargar siguen todos.
  await page.reload();
  await page.locator('.board-tab', { hasText: boardName }).click();
  await expect(page.locator('.pin-card', { hasText: recipe.title })).toBeVisible();
  await expect(page.locator('.pin-card', { hasText: docName })).toBeVisible();

  // El tablero guarda los pines con la fuente correcta.
  const detail = await page.request
    .get(`/api/board/boards/${board.id}`, { headers: auth })
    .then((r) => r.json());
  const kinds = detail.pins.map((p) => p.kind).sort();
  expect(kinds).toEqual(['appointment', 'document', 'followup', 'followup']);
});

test('tablero: medicación, contacto, botiquín, evento, cumpleaños, enlace, foto y tarea con fecha', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const me = await page.request.get('/api/auth/me', { headers: auth }).then((r) => r.json());
  const tag = Date.now();
  const pad = (n) => String(n).padStart(2, '0');
  const isoDay = (offset) => {
    const d = new Date();
    d.setDate(d.getDate() + offset);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  };
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
    'base64'
  );

  const boardName = `Vida diaria E2E ${tag}`;
  const boardRes = await page.request.post('/api/board/boards', {
    headers: auth,
    data: { name: boardName },
  });
  expect(boardRes.ok()).toBeTruthy();
  const board = await boardRes.json();

  const medRes = await page.request.post('/api/medical/records', {
    headers: auth,
    data: {
      member_id: me.id,
      kind: 'medicacion',
      title: `Omeprazol ${tag}`,
      dose: '20 mg',
      frequency: 'cada 24 h',
      end_date: '2027-12-31',
    },
  });
  expect(medRes.ok()).toBeTruthy();
  const med = await medRes.json();

  const contactName = `Dra. Botiquín ${tag}`;
  const contactRes = await page.request.post('/api/contacts', {
    headers: auth,
    data: {
      name: contactName,
      relation: 'Médico',
      phone: '555 123 456',
      address: 'Calle Mayor 1, Madrid',
    },
  });
  expect(contactRes.ok()).toBeTruthy();
  const contact = await contactRes.json();

  const firstAidName = `Paracetamol ${tag}`;
  const firstAidRes = await page.request.post('/api/medical/firstaid', {
    headers: auth,
    data: { name: firstAidName, category: 'medicamento', expires_at: '2027-01-15' },
  });
  expect(firstAidRes.ok()).toBeTruthy();
  const firstAid = await firstAidRes.json();

  const eventTitle = `Reunión E2E ${tag}`;
  const eventRes = await page.request.post('/api/events', {
    headers: auth,
    data: {
      title: eventTitle,
      start: `${isoDay(12)}T10:00:00`,
      end: `${isoDay(12)}T11:00:00`,
      recurrence: 'weekly',
    },
  });
  expect(eventRes.ok()).toBeTruthy();
  const event = await eventRes.json();

  const birthRes = await page.request.patch(`/api/auth/members/${me.id}`, {
    headers: auth,
    data: { birthday: '1990-06-15' },
  });
  expect(birthRes.ok()).toBeTruthy();

  const photoCaption = `Foto tablero E2E ${tag}`;
  const photoRes = await page.request.post('/api/gallery', {
    headers: auth,
    multipart: {
      caption: photoCaption,
      file: { name: `tablero-${tag}.png`, mimeType: 'image/png', buffer: png },
    },
  });
  expect(photoRes.ok()).toBeTruthy();
  const photo = await photoRes.json();
  expect(photo.uid).toBe(`galeria-${photo.id}`);

  const listName = `Tareas E2E ${tag}`;
  const listRes = await page.request.post('/api/lists', {
    headers: auth,
    data: { name: listName, kind: 'todo' },
  });
  expect(listRes.ok()).toBeTruthy();
  const list = await listRes.json();
  const taskText = `Pagar la luz E2E ${tag}`;
  const taskDue = isoDay(6);
  const taskRes = await page.request.post(`/api/lists/${list.id}/items`, {
    headers: auth,
    data: { text: taskText, due_date: taskDue },
  });
  expect(taskRes.ok()).toBeTruthy();
  const task = await taskRes.json();

  await page.goto('/#board');
  await page.locator('.board-tab', { hasText: boardName }).click();
  await expect(page.locator('.board-title h3')).toHaveText(boardName);

  async function addPin(kindLabel, selectLabel, value) {
    await page.locator('.head-actions').getByRole('button', { name: 'Añadir' }).click();
    const modal = page.locator('.modal', { hasText: 'Añadir al tablero' });
    await modal.locator('.kind-tabs button', { hasText: kindLabel }).click();
    await modal.getByLabel(selectLabel).selectOption(value);
    await modal.getByRole('button', { name: 'Fijar en el tablero' }).click();
    await expect(modal).toHaveCount(0);
  }

  await addPin('Medicación', 'Medicación activa', String(med.id));
  const medCard = page.locator('.pin-card', { hasText: med.title });
  await expect(medCard).toContainText('Activa');
  await expect(medCard).toContainText('20 mg');
  await expect(medCard).toContainText('cada 24 h');

  await addPin('Contacto', 'Contacto', String(contact.id));
  const contactCard = page.locator('.pin-card', { hasText: contactName });
  await expect(contactCard).toContainText('555 123 456');
  await expect(contactCard.getByRole('link', { name: 'Llamar' })).toHaveAttribute(
    'href',
    'tel:555123456'
  );
  await expect(contactCard.locator('a.map-link')).toHaveAttribute(
    'href',
    'https://www.google.com/maps/search/?api=1&query=Calle%20Mayor%201%2C%20Madrid'
  );

  await addPin('Botiquín', 'Elemento del botiquín', String(firstAid.id));
  const firstAidCard = page.locator('.pin-card', { hasText: firstAidName });
  await expect(firstAidCard).toContainText('Caduca');

  await addPin('Evento', 'Evento', String(event.id));
  const eventCard = page.locator('.pin-card', { hasText: eventTitle });
  await expect(eventCard).toContainText('Semanal');
  await expect(eventCard.getByRole('button', { name: 'Abrir en calendario' })).toBeVisible();

  await addPin('Cumpleaños', 'Cumpleaños', String(me.id));
  const bdayCard = page.locator('.pin-card').filter({ has: page.locator('.pin-kind', { hasText: 'Cumpleaños' }) });
  await expect(bdayCard).toContainText('15/06/90');

  await page.locator('.head-actions').getByRole('button', { name: 'Añadir' }).click();
  const linkModal = page.locator('.modal', { hasText: 'Añadir al tablero' });
  await linkModal.locator('.kind-tabs button', { hasText: 'Enlace' }).click();
  await linkModal.getByLabel('Título del enlace').fill(`Web favorita ${tag}`);
  await linkModal.getByLabel('Enlace', { exact: true }).fill('example.com/favorito');
  await linkModal.getByRole('button', { name: 'Fijar enlace' }).click();
  await expect(linkModal).toHaveCount(0);
  const linkCard = page.locator('.pin-card', { hasText: `Web favorita ${tag}` });
  const openLink = linkCard.getByRole('link', { name: 'Abrir enlace' });
  await expect(openLink).toHaveAttribute('href', 'https://example.com/favorito');

  await addPin('Foto', 'Foto de la galería', photo.uid);
  const photoCard = page.locator('.pin-card', { hasText: photoCaption });
  await expect(photoCard.locator('img')).toBeVisible();
  await expect(photoCard.locator('img')).toHaveJSProperty('complete', true);
  await photoCard.getByRole('button', { name: `Ampliar foto ${photoCaption}` }).click();
  await expect(page.locator('.zoom-overlay')).toBeVisible();
  await expect(page.locator('.zoom-overlay img')).toHaveJSProperty('complete', true);
  await page.locator('.zoom-overlay').getByRole('button', { name: 'Ampliar foto', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Reducir foto' })).toBeVisible();
  await page.getByRole('button', { name: 'Cerrar visor' }).click();
  await expect(page.locator('.zoom-overlay')).toHaveCount(0);

  await addPin('Tarea con fecha', 'Tarea con fecha límite', String(task.id));
  const taskCard = page.locator('.pin-card', { hasText: taskText });
  await expect(taskCard).toContainText(listName);
  await expect(taskCard).toContainText('Vence');
  await expect(taskCard.locator('input[type="checkbox"]')).not.toBeChecked();

  // Persistencia y fuentes correctas.
  await page.reload();
  await page.locator('.board-tab', { hasText: boardName }).click();
  await expect(page.locator('.pin-card', { hasText: med.title })).toBeVisible();
  await expect(page.locator('.pin-card', { hasText: photoCaption })).toBeVisible();

  const detail = await page.request
    .get(`/api/board/boards/${board.id}`, { headers: auth })
    .then((r) => r.json());
  const kinds = detail.pins.map((p) => p.kind).sort();
  expect(kinds).toEqual([
    'birthday',
    'contact',
    'event',
    'first_aid',
    'link',
    'medication',
    'photo',
    'task',
  ]);
});

test('listas: fecha límite editable en la fila de la tarea', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const tag = Date.now();
  const listName = `Tareas fecha E2E ${tag}`;
  const listRes = await page.request.post('/api/lists', {
    headers: auth,
    data: { name: listName, kind: 'todo' },
  });
  expect(listRes.ok()).toBeTruthy();
  const list = await listRes.json();
  const text = `Tarea con fecha UI ${tag}`;
  const itemRes = await page.request.post(`/api/lists/${list.id}/items`, {
    headers: auth,
    data: { text },
  });
  expect(itemRes.ok()).toBeTruthy();

  await page.goto('/#lists');
  await page.reload();
  await page.locator('.lists .tabs button', { hasText: 'Tareas' }).first().click();
  await page.locator('.list-btn', { hasText: listName }).click();
  const dueInput = page.getByLabel(`Fecha límite de ${text}`);
  await expect(dueInput).toBeVisible();
  await dueInput.fill('2027-05-20');
  await dueInput.dispatchEvent('change');
  await expect
    .poll(async () => {
      const rows = await page.request.get('/api/lists', { headers: auth }).then((r) => r.json());
      const item = rows.find((l) => l.id === list.id)?.items?.find((i) => i.text === text);
      return item?.due_date ?? null;
    })
    .toBe('2027-05-20');
});


test('tablero: notas con editor Markdown, vista previa y render en la tarjeta', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const boardName = `Markdown E2E ${Date.now()}`;
  const boardRes = await page.request.post('/api/board/boards', {
    headers: auth,
    data: { name: boardName },
  });
  expect(boardRes.ok()).toBeTruthy();
  await page.goto('/#board');
  await page.locator('.board-tab', { hasText: boardName }).click();
  await expect(page.locator('.board-title h3')).toHaveText(boardName);

  await page.locator('.head-actions').getByRole('button', { name: 'Añadir' }).click();
  const modal = page.locator('.modal', { hasText: 'Añadir al tablero' });
  await modal.getByLabel('Título de la nota').fill('Plan Markdown');
  const markdown = [
    '# Plan del día',
    '',
    '**Llamar** al _fontanero_ y ver [la web](https://example.com).',
    '',
    '- Primero',
    '- [x] Segundo',
  ].join('\n');
  await modal.getByLabel('Texto de la nota').fill(markdown);
  await expect(modal.getByRole('toolbar', { name: 'Formato Markdown' })).toBeVisible();
  await expect(modal.getByRole('button', { name: 'Negrita' })).toBeVisible();

  await modal.getByRole('button', { name: 'Vista previa' }).click();
  const preview = modal.locator('.md-preview');
  await expect(preview.locator('h1')).toHaveText('Plan del día');
  await expect(preview.locator('strong')).toHaveText('Llamar');
  await expect(preview.locator('em')).toHaveText('fontanero');
  await expect(preview.getByRole('link', { name: 'la web' })).toHaveAttribute('href', 'https://example.com');

  // Volver a escribir conserva el contenido y se fija en el tablero.
  await modal.getByRole('button', { name: 'Escribir' }).click();
  await expect(modal.getByLabel('Texto de la nota')).toHaveValue(markdown);
  await modal.getByRole('button', { name: 'Fijar nota' }).click();
  await expect(modal).toHaveCount(0);

  const card = page.locator('.pin-card', { hasText: 'Plan Markdown' });
  await expect(card.locator('.markdown-body h1')).toHaveText('Plan del día');
  await expect(card.locator('.markdown-body strong')).toHaveText('Llamar');
  await expect(card.locator('.markdown-body em')).toHaveText('fontanero');
  await expect(card.locator('.markdown-body a')).toHaveAttribute('href', 'https://example.com');
  await expect(card.locator('.markdown-body li.task-item input')).toBeChecked();

  // Al editar sigue mostrando el Markdown original.
  await card.getByRole('button', { name: 'Editar nota' }).click();
  const editModal = page.locator('.modal', { hasText: 'Editar nota' });
  await expect(editModal.getByLabel('Texto de la nota')).toHaveValue(markdown);
  await editModal.getByRole('button', { name: 'Cancelar' }).click();
});


test('menú: Tablero está arriba del todo y fuera de Día a día', async ({ page }) => {
  await login(page);
  const rail = page.locator('.rail');
  const navButtons = rail.locator('nav > button');
  await expect(navButtons.first()).toHaveAccessibleName('Tablero');
  const boardBox = await navButtons.first().boundingBox();
  const homeBox = await rail.getByRole('button', { name: 'Inicio', exact: true }).boundingBox();
  expect(boardBox.y).toBeLessThan(homeBox.y);

  const dia = rail.locator('.group-head', { hasText: 'Día a día' });
  if (!(await dia.evaluate((el) => el.classList.contains('open')))) await dia.click();
  const diaItems = dia.locator('+ .group-items');
  await expect(diaItems.getByRole('button', { name: 'Tablero' })).toHaveCount(0);
  await rail.getByRole('button', { name: 'Tablero', exact: true }).click();
  await expect(page).toHaveURL(/#board$/);
});

test('novedades: aviso de versión nueva al abrir y registro de cambios', async ({ page }) => {
  await login(page, { dismissVersion: false });
  const modal = page.locator('.version-modal');
  await expect(modal).toBeVisible();
  await expect(modal).toContainText('Hay una versión nueva');
  await expect(modal).toContainText(/Versión \d+\.\d+\.\d+/);
  await modal.getByRole('button', { name: /Ver registro de cambios/ }).click();
  await expect(modal).toHaveCount(0);
  const view = page.locator('.changelog');
  await expect(view).toBeVisible();
  await expect(view.getByRole('heading', { name: 'Novedades' })).toBeVisible();
  await expect(view.locator('.entry.current')).toBeVisible();
  const seen = await page.evaluate(() => localStorage.getItem('fw_last_seen_version'));
  expect(seen).toMatch(/^\d+\.\d+\.\d+$/);

  // Al volver a abrir con la versión ya vista no sale el aviso otra vez.
  await page.reload();
  await expect(page.locator('.changelog')).toBeVisible();
  await expect(page.locator('.version-modal')).toHaveCount(0);
});

test('novedades: aviso cuando el servidor publica una versión más nueva', async ({ page }) => {
  await page.route('**/api/app/version', (route) =>
    route.fulfill({
      json: {
        versionCode: 999,
        versionName: '9.9.9',
        notes: '- Cambio de prueba del servidor',
        sha256: 'abc',
        apkAvailable: false,
        downloadUrl: '/api/app/apk',
      },
    })
  );
  await login(page, { dismissVersion: false });
  const modal = page.locator('.version-modal');
  await expect(modal).toBeVisible();
  await expect(modal).toContainText('Versión 9.9.9');
  await expect(modal).toContainText('Cambio de prueba del servidor');
  await modal.getByRole('button', { name: 'Entendido' }).click();
  await expect(modal).toHaveCount(0);
  const notice = page.locator('.notice.update');
  await expect(notice).toContainText('Hay una versión nueva: 9.9.9');
  await notice.getByRole('button', { name: 'Ver cambios' }).click();
  await expect(page.locator('.version-modal')).toBeVisible();
});

test('tablero: abre al instante desde la copia local y actualiza por detrás', async ({ page }) => {
  await login(page);
  const auth = { Authorization: `Bearer ${await token(page)}` };
  const name = `Tablero caché E2E ${Date.now()}`;
  const boardRes = await page.request.post('/api/board/boards', {
    headers: auth,
    data: { name },
  });
  expect(boardRes.ok()).toBeTruthy();
  const board = await boardRes.json();
  const pinRes = await page.request.post(`/api/board/boards/${board.id}/pins`, {
    headers: auth,
    data: { kind: 'note', title: 'Nota en caché', body: 'Contenido guardado localmente' },
  });
  expect(pinRes.ok()).toBeTruthy();

  await page.goto('/#board');
  await page.locator('.board-tab', { hasText: name }).click();
  const card = page.locator('.pin-card', { hasText: 'Nota en caché' });
  await expect(card).toBeVisible();
  // Deja que la copia local (SQLite/IndexedDB) termine de persistirse.
  await page.waitForTimeout(600);

  // La siguiente apertura tiene la red lenta: debe pintar desde la caché.
  const slow = `**/api/board/boards/${board.id}`;
  await page.route(slow, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 6000));
    await route.continue().catch(() => {});
  });
  const started = Date.now();
  await page.reload();
  await expect(card).toBeVisible({ timeout: 2500 });
  expect(Date.now() - started).toBeLessThan(2500);

  // Cuando llega la respuesta del servidor, se actualiza sola.
  await page.route(`**/api/board/boards/${board.id}`, (route) => route.continue());
  await page.unroute(slow);
  await page.reload();
  await expect(card).toBeVisible({ timeout: 2500 });
});
