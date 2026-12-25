import { expect, test, type Page } from '@playwright/test';

const taladro = { sku: 'FER-00001', nombre: 'Taladro percutor 550 W Pucará', precio: 117.9, stock: 30 };
const broca = { sku: 'FER-00064', nombre: 'Juego de brocas', precio: 30, stock: 25 };

async function simular(page: Page) {
  let cuerpo: unknown;
  await page.route('**/api/asistente', r => {
    cuerpo = r.request().postDataJSON();
    return r.fulfill({ json: {
      respuesta: 'Canasta sugerida con stock en LIM01. Total final S/ 143.46.', agentes: ['ofertas'], fuentes: [], productos: [taladro, broca],
      oferta: { total_lista: 147.9, descuento_pct: 3, descuento: 4.44, total_final: 143.46 }, traza_id: 't-1',
    } });
  });
  // Imita el contrato de pedidos: el descuento por canasta ya viene aplicado en `total` (precio unitario rebajado por línea).
  await page.route('**/api/cotizaciones', r => {
    const items: { sku: string }[] = r.request().postDataJSON().items;
    const pct = items.length >= 2 ? 3 : 0;
    const precios: Record<string, number> = { [taladro.sku]: taladro.precio, [broca.sku]: broca.precio };
    const lista = items.reduce((n, i) => n + precios[i.sku], 0);
    const total = Math.round(items.reduce((n, i) => n + Math.round(precios[i.sku] * (100 - pct)) / 100, 0) * 100) / 100;
    return r.fulfill({ json: { valorVenta: total / 1.18, igv: total - total / 1.18, total, totalLista: lista, descuentoPct: pct, asiento: [] } });
  });
  return () => cuerpo;
}

test('el asesor responde con tarjetas y agrega la canasta al carrito', async ({ page }) => {
  const enviado = await simular(page);
  await page.goto('/');
  await page.getByRole('button', { name: 'Asesor' }).click();
  await page.getByLabel('Tu pregunta').fill('Quiero un taladro, ¿qué canasta tienen?');
  await page.getByRole('button', { name: 'Enviar' }).click();
  const registro = page.getByRole('log', { name: 'Conversación con el asesor' });
  await expect(registro).toHaveAttribute('aria-live', 'polite');
  await expect(registro.getByRole('listitem')).toHaveCount(2); // el <ul> conserva su papel de lista dentro del log
  await expect(registro).toContainText('Descuento por canasta 3 %');
  await expect(registro).toContainText('total final S/ 143.46');
  await expect(registro.getByRole('heading', { name: 'Taladro percutor 550 W Pucará' })).toBeVisible();
  expect(enviado()).toEqual({ mensaje: 'Quiero un taladro, ¿qué canasta tienen?' });
  await registro.getByRole('button', { name: /^Agregar canasta/ }).click();
  await expect(page.getByRole('heading', { name: 'Carrito (2)' })).toBeVisible();
  // lo que promete el chat es lo que cobra el carrito
  const prometido = /total final S\/ ([\d.]+)/.exec(await registro.innerText())![1];
  const carrito = page.getByRole('complementary');
  await expect(carrito.getByText('Precio de lista', { exact: true }).locator('xpath=following-sibling::dd[1]')).toHaveText('S/ 147.90');
  await expect(carrito.getByText('Descuento por canasta 3 %', { exact: true })).toBeVisible();
  await expect(carrito.getByText('Total', { exact: true }).locator('xpath=following-sibling::dd[1]')).toHaveText(`S/ ${prometido}`);
});

test('accesibilidad del asesor: el botón expone su estado y el campo tiene etiqueta', async ({ page }) => {
  await simular(page);
  await page.goto('/');
  const boton = page.getByRole('button', { name: 'Asesor' });
  await expect(boton).toHaveAttribute('aria-expanded', 'false');
  await boton.click();
  await expect(boton).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByRole('textbox', { name: 'Tu pregunta' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Asesor de ventas' })).toBeVisible();
});
