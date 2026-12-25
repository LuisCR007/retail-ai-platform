import { expect, test } from '@playwright/test';

// Contra un despliegue real (BASE_URL). Solo lectura: no crea pedidos.
test('el despliegue busca con error de tipeo', async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Buscar producto').fill('talador percutor');
  await expect(page.getByRole('button', { name: /^Agregar / }).first()).toBeVisible();
});
