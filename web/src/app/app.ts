import { Component, computed, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { Asesor, Producto } from './asesor';
import { Contador } from './contador';
import { en, t } from './idioma';

interface Resultado { sku: string; nombre: string; precio: number; }
interface LineaAsiento { cuenta: string; glosa: string; debe: number; haber: number; }
interface Cotizacion { valorVenta: number; igv: number; total: number; totalLista: number; descuentoPct: number; asiento: LineaAsiento[]; }
interface Linea { producto: Resultado; cantidad: number; }

@Component({
  selector: 'app-root',
  imports: [DecimalPipe, Asesor, Contador],
  template: `
    <header><div><h1>{{ t('Ferretería', 'Hardware store') }}</h1><p>{{ t('Busca como escribes: con o sin tildes, con errores de tipeo.', 'Type it your way, typos included.') }}</p></div>
      <a [href]="en ? '#es' : '#en'" [attr.lang]="en ? 'es' : 'en'">{{ en ? 'Español' : 'English' }}</a></header>
    <main>
      <section>
        <label for="q">{{ t('Buscar producto', 'Search products') }}</label>
        <input id="q" type="search" [placeholder]="t('taladro percutor, pintura látex…', 'hammer drill, latex paint…')" maxlength="200" [value]="inicial" (input)="escribir($any($event.target).value)" #q />
        <p class="ejemplos"><span>{{ t('Prueba con un error:', 'Try a typo:') }}</span>
          @for (e of ejemplos; track e) { <button type="button" (click)="q.value = e; escribir(e)">{{ e }}</button> }</p>
        @if (corregida()) { <p class="nota">{{ t('Mostrando resultados para', 'Showing results for') }} <b>{{ corregida() }}</b></p> }
        <ul class="resultados">
          @for (r of resultados(); track r.sku) {
            <li><span>{{ r.nombre }}</span><b>S/ {{ r.precio | number: '1.2-2' }}</b>
              <button (click)="agregar(r)" [attr.aria-label]="t('Agregar', 'Add') + ' ' + r.nombre">{{ t('Agregar', 'Add') }}</button></li>
          } @empty { @if (consulta()) { <li>{{ t('Sin resultados.', 'No results.') }}</li> } }
        </ul>
      </section>
      <aside>
        <h2>{{ t('Carrito', 'Cart') }} ({{ unidades() }})</h2>
        <label for="tienda">{{ t('Recoger en', 'Pick up at') }}</label>
        <select id="tienda" (change)="elegirTienda($any($event.target).value)">
          @for (t of tiendas; track t.id) { <option [value]="t.id">{{ t.nombre }}</option> }
        </select>
        @if (!carrito().length && !pedido()) { <p class="nota">{{ t('Agrega dos productos distintos y el precio baja solo.', 'Add two different products and the price drops by itself.') }}</p> }
        @for (l of carrito(); track l.producto.sku) {
          <div class="linea"><span>{{ l.cantidad }} × {{ l.producto.nombre }}
              @if (stock()[l.producto.sku] !== undefined) { <small [class.error]="stock()[l.producto.sku] < l.cantidad">{{ stock()[l.producto.sku] }} {{ t('disponibles', 'available') }}</small> }</span>
            <button (click)="quitar(l.producto.sku)" [attr.aria-label]="t('Quitar', 'Remove') + ' ' + l.producto.nombre">−</button></div>
        }
        @if (cotizacion(); as c) {
          <dl>@if (c.descuentoPct > 0) {
              <dt>{{ t('Precio de lista', 'List price') }}</dt><dd>S/ {{ c.totalLista | number: '1.2-2' }}</dd>
              <dt>{{ t('Descuento por canasta', 'Basket discount') }} {{ c.descuentoPct }} %</dt><dd>−S/ {{ c.totalLista - c.total | number: '1.2-2' }}</dd>
              }
              <dt>{{ t('Valor de venta', 'Net value') }}</dt><dd>S/ {{ c.valorVenta | number: '1.2-2' }}</dd>
              <dt>{{ t('IGV 18 %', 'VAT 18%') }}</dt><dd>S/ {{ c.igv | number: '1.2-2' }}</dd>
              <dt>Total</dt><dd><b>S/ {{ c.total | number: '1.2-2' }}</b></dd></dl>
          <button class="comprar" [disabled]="enviando()" (click)="comprar()">{{ t('Comprar', 'Buy') }}</button>
        }
        @if (pedido(); as p) {
          <h3>{{ t('Pedido N.°', 'Order no.') }} {{ p.id }}: {{ t('asiento contable generado', 'accounting entry posted') }}</h3>
          <table><thead><tr><th>{{ t('Cuenta', 'Account') }}</th><th>{{ t('Glosa', 'Description') }}</th><th>{{ t('Debe', 'Debit') }}</th><th>{{ t('Haber', 'Credit') }}</th></tr></thead>
            <tbody>@for (a of p.asiento; track a.cuenta) {
              <tr><td>{{ a.cuenta }}</td><td>{{ a.glosa }}</td><td>{{ a.debe | number: '1.2-2' }}</td><td>{{ a.haber | number: '1.2-2' }}</td></tr>
            }</tbody></table>
          <p class="boleta"><a [href]="'/api/pedidos/' + p.id + '/comprobante'" target="_blank" rel="noopener">{{ t('Ver boleta electrónica (XML)', 'See the electronic receipt (XML)') }}</a></p>
          <h3>{{ t('¿Quieres devolver algo?', 'Want to return something?') }}</h3>
          @for (l of p.lineas; track l.producto.sku) {
            <div class="linea"><span>{{ l.cantidad }} × {{ l.producto.nombre }}</span>
              <button [disabled]="enviando() || l.cantidad === 0" (click)="devolver(p.id, l.producto.sku)" [attr.aria-label]="t('Devolver uno', 'Return one') + ': ' + l.producto.nombre">{{ t('Devolver uno', 'Return one') }}</button></div>
          }
          @if (nota(); as n) { <p role="status">{{ t('Nota de crédito N.°', 'Credit note no.') }} {{ n.id }} {{ t('por', 'for') }} <b>S/ {{ n.total | number: '1.2-2' }}</b>. {{ t('El stock ya volvió a la tienda.', 'The stock is back in the store.') }}</p> }
        }
        @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
      </aside>
    </main>
    <footer><app-contador /></footer>
    <app-asesor (canasta)="agregarVarios($event)" />`,
})
export class App {
  protected readonly t = t;
  protected readonly en = en;
  readonly ejemplos = en ? ['hamer dril', 'cordlss drill', 'paint bruhs'] : ['talador percutor', 'inalanbrico', 'pintura latx'];
  // Un enlace puede abrir la tienda con una búsqueda hecha: /?q=talador
  readonly inicial = (new URLSearchParams(location.search).get('q') ?? '').slice(0, 200);
  consulta = signal('');
  resultados = signal<Resultado[]>([]);
  corregida = signal<string | null>(null);
  carrito = signal<Linea[]>([]);
  cotizacion = signal<Cotizacion | null>(null);
  pedido = signal<{ id: number; asiento: LineaAsiento[]; lineas: Linea[] } | null>(null);
  nota = signal<{ id: number; total: number } | null>(null);
  // Las tres tiendas que crea pedidos/Libro.cs
  readonly tiendas = [{ id: 'LIM01', nombre: 'Lima Centro' }, { id: 'LIM02', nombre: 'Lima Norte' }, { id: 'ARE01', nombre: 'Arequipa' }];
  tienda = signal('LIM01');
  stock = signal<Record<string, number>>({});
  enviando = signal(false);
  error = signal('');
  unidades = computed(() => this.carrito().reduce((n, l) => n + l.cantidad, 0));
  // Una clave por carrito: si el cliente pulsa dos veces "Comprar", el servidor no cobra dos veces.
  private clave = crypto.randomUUID();
  private espera?: ReturnType<typeof setTimeout>;

  constructor() { if (this.inicial) this.escribir(this.inicial); }

  escribir(texto: string) {
    this.consulta.set(texto.trim());
    clearTimeout(this.espera);
    this.espera = setTimeout(() => this.buscar(), 200);
  }

  private async buscar() {
    if (!this.consulta()) { this.resultados.set([]); this.corregida.set(null); return; }
    const r = await this.pedir(`/api/buscar?q=${encodeURIComponent(this.consulta())}&n=8`);
    if (r) { this.resultados.set(r.resultados); this.corregida.set(r.corregida); }
  }

  agregar(p: Resultado) {
    const l = this.carrito().find(x => x.producto.sku === p.sku);
    this.carrito.set(l ? this.carrito().map(x => x === l ? { ...x, cantidad: x.cantidad + 1 } : x) : [...this.carrito(), { producto: p, cantidad: 1 }]);
    this.cotizar();
  }

  agregarVarios(ps: Producto[]) {
    for (const p of ps) {
      const l = this.carrito().find(x => x.producto.sku === p.sku);
      this.carrito.set(l ? this.carrito().map(x => x === l ? { ...x, cantidad: x.cantidad + 1 } : x) : [...this.carrito(), { producto: p, cantidad: 1 }]);
    }
    this.cotizar();
  }

  quitar(sku: string) {
    this.carrito.set(this.carrito().map(x => x.producto.sku === sku ? { ...x, cantidad: x.cantidad - 1 } : x).filter(x => x.cantidad > 0));
    this.cotizar();
  }

  elegirTienda(id: string) {
    this.tienda.set(id);
    this.stock.set({});
    this.leerStock();
  }

  // Solo pregunta por lo que falta: agregar otra unidad no repite la consulta.
  private async leerStock() {
    const tienda = this.tienda();
    for (const { producto: { sku } } of this.carrito()) {
      if (this.stock()[sku] !== undefined) continue;
      const r = await this.pedir(`/api/stock?tienda=${tienda}&sku=${encodeURIComponent(sku)}`);
      if (tienda !== this.tienda()) return;   // cambió de tienda mientras esperaba
      if (r) this.stock.set({ ...this.stock(), [sku]: r.disponible });
    }
  }

  async devolver(id: number, sku: string) {
    this.enviando.set(true);
    const n = await this.pedir(`/api/pedidos/${id}/notas-credito`, { items: [{ sku, cantidad: 1 }] });
    this.enviando.set(false);
    const p = this.pedido();
    if (!n || !p) return;
    this.nota.set(n);
    this.pedido.set({ ...p, lineas: p.lineas.map(l => l.producto.sku === sku ? { ...l, cantidad: l.cantidad - 1 } : l) });
  }

  private items() { return { tienda: this.tienda(), items: this.carrito().map(l => ({ sku: l.producto.sku, cantidad: l.cantidad })) }; }

  private async cotizar() {
    this.pedido.set(null);
    this.nota.set(null);
    this.leerStock();
    this.cotizacion.set(this.carrito().length ? await this.pedir('/api/cotizaciones', this.items()) : null);
  }

  async comprar() {
    this.enviando.set(true);
    const p = await this.pedir('/api/pedidos', this.items(), { 'Idempotency-Key': this.clave });
    this.enviando.set(false);
    if (p) { this.pedido.set({ ...p, lineas: this.carrito() }); this.stock.set({}); this.carrito.set([]); this.cotizacion.set(null); this.clave = crypto.randomUUID(); }
  }

  private async pedir(url: string, cuerpo?: unknown, cabeceras: Record<string, string> = {}) {
    this.error.set('');
    try {
      const r = await fetch(url, cuerpo === undefined ? {} : {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...cabeceras }, body: JSON.stringify(cuerpo),
      });
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `Error ${r.status}`);
      return await r.json();
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : t('No se pudo completar la operación.', 'The operation could not be completed.'));
      return null;
    }
  }
}
