import { expect, test, type Page } from '@playwright/test';

const taladro = { sku: 'FER-00001', nombre: 'Taladro percutor 650W', precio: 118 };
const asiento = [
  { cuenta: '1212', glosa: 'Venta', debe: 118, haber: 0 },
  { cuenta: '70121', glosa: 'Venta', debe: 0, haber: 100 },
  { cuenta: '40111', glosa: 'IGV', debe: 0, haber: 18 },
];

async function simularApis(page: Page) {
  await page.route('**/api/buscar?*', r => r.fulfill({ json: { corregida: 'taladro percutor', resultados: [taladro] } }));
  await page.route('**/api/cotizaciones', r => r.fulfill({ json: { valorVenta: 100, igv: 18, total: 118, asiento: [] } }));
  await page.route('**/api/pedidos', r => {
    expect(r.request().headers()['idempotency-key']).toBeTruthy();
    return r.fulfill({ status: 201, json: { id: 4321, total: 118, asiento } });
  });
}

const valorDe = (page: Page, etiqueta: string) =>
  page.getByText(etiqueta, { exact: true }).locator('xpath=following-sibling::dd[1]');

test('compra completa: buscar con error de tipeo, cotizar y comprar', async ({ page }) => {
  await simularApis(page);
  await page.goto('/');
  await page.getByLabel('Buscar producto').fill('talador percutor');
  await expect(page.getByText('Mostrando resultados para')).toContainText('taladro percutor');
  await page.getByRole('button', { name: 'Agregar Taladro percutor 650W' }).click();
  await expect(page.getByRole('heading', { name: 'Carrito (1)' })).toBeVisible();
  await expect(valorDe(page, 'Valor de venta')).toHaveText('S/ 100.00');
  await expect(valorDe(page, 'IGV 18 %')).toHaveText('S/ 18.00');
  await expect(valorDe(page, 'Total')).toHaveText('S/ 118.00');
  await page.getByRole('button', { name: 'Comprar' }).click();
  await expect(page.getByRole('heading', { name: /Pedido N\.° 4321/ })).toBeVisible();
});

test('accesibilidad básica: roles y etiquetas', async ({ page }) => {
  await simularApis(page);
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1, name: 'Ferretería' })).toBeVisible();
  await expect(page.getByRole('searchbox', { name: 'Buscar producto' })).toBeVisible();
  await page.getByLabel('Buscar producto').fill('taladro');
  await page.getByRole('button', { name: 'Agregar Taladro percutor 650W' }).click();
  await expect(page.getByRole('button', { name: 'Quitar Taladro percutor 650W' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Comprar' })).toBeEnabled();
  await expect(page.locator('html')).toHaveAttribute('lang', /\w+/);
});
