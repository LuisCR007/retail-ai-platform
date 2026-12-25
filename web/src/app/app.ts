import { Component, computed, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { Asesor, Producto } from './asesor';

interface Resultado { sku: string; nombre: string; precio: number; }
interface LineaAsiento { cuenta: string; glosa: string; debe: number; haber: number; }
interface Cotizacion { valorVenta: number; igv: number; total: number; totalLista: number; descuentoPct: number; asiento: LineaAsiento[]; }

@Component({
  selector: 'app-root',
  imports: [DecimalPipe, Asesor],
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
        @for (l of carrito(); track l.producto.sku) {
          <div class="linea"><span>{{ l.cantidad }} × {{ l.producto.nombre }}</span>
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
        }
        @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
      </aside>
    </main>
    <app-asesor (canasta)="agregarVarios($event)" />`,
})
export class App {
  consulta = signal('');
  resultados = signal<Resultado[]>([]);
  corregida = signal<string | null>(null);
  carrito = signal<{ producto: Resultado; cantidad: number }[]>([]);
  cotizacion = signal<Cotizacion | null>(null);
  pedido = signal<{ id: number; asiento: LineaAsiento[] } | null>(null);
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

  private items() { return { items: this.carrito().map(l => ({ sku: l.producto.sku, cantidad: l.cantidad })) }; }

  private async cotizar() {
    this.pedido.set(null);
    this.cotizacion.set(this.carrito().length ? await this.pedir('/api/cotizaciones', this.items()) : null);
  }

  async comprar() {
    this.enviando.set(true);
    const p = await this.pedir('/api/pedidos', this.items(), { 'Idempotency-Key': this.clave });
    this.enviando.set(false);
    if (p) { this.pedido.set(p); this.carrito.set([]); this.cotizacion.set(null); this.clave = crypto.randomUUID(); }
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
