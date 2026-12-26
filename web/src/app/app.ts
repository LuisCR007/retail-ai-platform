import { Component, computed, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { Asesor, Producto } from './asesor';
import { Contador } from './contador';

interface Resultado { sku: string; nombre: string; precio: number; }
interface LineaAsiento { cuenta: string; glosa: string; debe: number; haber: number; }
interface Cotizacion { valorVenta: number; igv: number; total: number; totalLista: number; descuentoPct: number; asiento: LineaAsiento[]; }
interface Linea { producto: Resultado; cantidad: number; }

@Component({
  selector: 'app-root',
  imports: [DecimalPipe, Asesor, Contador],
  template: `
    <header><h1>Ferretería</h1><p>Busca como escribes: con o sin tildes, con errores de tipeo.</p></header>
    <main>
      <section>
        <label for="q">Buscar producto</label>
        <input id="q" type="search" placeholder="taladro percutor, pintura látex…" (input)="escribir($any($event.target).value)" />
        @if (corregida()) { <p class="nota">Mostrando resultados para <b>{{ corregida() }}</b></p> }
        <ul class="resultados">
          @for (r of resultados(); track r.sku) {
            <li><span>{{ r.nombre }}</span><b>S/ {{ r.precio | number: '1.2-2' }}</b>
              <button (click)="agregar(r)" [attr.aria-label]="'Agregar ' + r.nombre">Agregar</button></li>
          } @empty { @if (consulta()) { <li>Sin resultados.</li> } }
        </ul>
      </section>
      <aside>
        <h2>Carrito ({{ unidades() }})</h2>
        <label for="tienda">Recoger en</label>
        <select id="tienda" (change)="elegirTienda($any($event.target).value)">
          @for (t of tiendas; track t.id) { <option [value]="t.id">{{ t.nombre }}</option> }
        </select>
        @for (l of carrito(); track l.producto.sku) {
          <div class="linea"><span>{{ l.cantidad }} × {{ l.producto.nombre }}
              @if (stock()[l.producto.sku] !== undefined) { <small [class.error]="stock()[l.producto.sku] < l.cantidad">{{ stock()[l.producto.sku] }} disponibles</small> }</span>
            <button (click)="quitar(l.producto.sku)" [attr.aria-label]="'Quitar ' + l.producto.nombre">−</button></div>
        }
        @if (cotizacion(); as c) {
          <dl>@if (c.descuentoPct > 0) {
              <dt>Precio de lista</dt><dd>S/ {{ c.totalLista | number: '1.2-2' }}</dd>
              <dt>Descuento por canasta {{ c.descuentoPct }} %</dt><dd>−S/ {{ c.totalLista - c.total | number: '1.2-2' }}</dd>
              }
              <dt>Valor de venta</dt><dd>S/ {{ c.valorVenta | number: '1.2-2' }}</dd>
              <dt>IGV 18 %</dt><dd>S/ {{ c.igv | number: '1.2-2' }}</dd>
              <dt>Total</dt><dd><b>S/ {{ c.total | number: '1.2-2' }}</b></dd></dl>
          <button class="comprar" [disabled]="enviando()" (click)="comprar()">Comprar</button>
        }
        @if (pedido(); as p) {
          <h3>Pedido N.° {{ p.id }}: asiento contable generado</h3>
          <table><thead><tr><th>Cuenta</th><th>Glosa</th><th>Debe</th><th>Haber</th></tr></thead>
            <tbody>@for (a of p.asiento; track a.cuenta) {
              <tr><td>{{ a.cuenta }}</td><td>{{ a.glosa }}</td><td>{{ a.debe | number: '1.2-2' }}</td><td>{{ a.haber | number: '1.2-2' }}</td></tr>
            }</tbody></table>
          <p><a [href]="'/api/pedidos/' + p.id + '/comprobante'" target="_blank" rel="noopener">Ver boleta electrónica (XML)</a></p>
          <h3>¿Quieres devolver algo?</h3>
          @for (l of p.lineas; track l.producto.sku) {
            <div class="linea"><span>{{ l.cantidad }} × {{ l.producto.nombre }}</span>
              <button [disabled]="enviando() || l.cantidad === 0" (click)="devolver(p.id, l.producto.sku)" [attr.aria-label]="'Devolver uno: ' + l.producto.nombre">Devolver uno</button></div>
          }
          @if (nota(); as n) { <p role="status">Nota de crédito N.° {{ n.id }} por <b>S/ {{ n.total | number: '1.2-2' }}</b>. El stock ya volvió a la tienda.</p> }
        }
        @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
      </aside>
    </main>
    <footer><app-contador /></footer>
    <app-asesor (canasta)="agregarVarios($event)" />`,
})
export class App {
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
      this.error.set(e instanceof Error ? e.message : 'No se pudo completar la operación.');
      return null;
    }
  }
}
