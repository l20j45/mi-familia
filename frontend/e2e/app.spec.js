import { test, expect } from '@playwright/test';

const ADMIN = { name: 'Admin', username: 'admin', password: 'pw123456' };

test.beforeAll(async ({ request }) => {
  const res = await request.post('/api/auth/register', { data: ADMIN });
  expect([200, 400, 403]).toContain(res.status());
});

async function login(page) {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Bienvenida de vuelta' })).toBeVisible();
  await page.getByLabel('Usuario').fill(ADMIN.username);
  await page.getByLabel('Contraseña').fill(ADMIN.password);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page.locator('.rail')).toBeVisible();
}

async function token(page) {
  return page.evaluate(() => localStorage.getItem('fw_token'));
}

test('inicio de sesión y navegación a Listas', async ({ page }) => {
  await login(page);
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
  await expect(page.getByText('dieta-bariatra')).toBeVisible();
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
