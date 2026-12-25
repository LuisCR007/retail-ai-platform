import { Component, output, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';

export interface Producto { sku: string; nombre: string; precio: number; stock?: number; }
interface Oferta { total_lista: number; descuento_pct: number; descuento: number; total_final: number; }
interface Mensaje { de: 'cliente' | 'asesor'; texto: string; productos?: Producto[]; oferta?: Oferta; }

// Panel de chat con el asistente (POST /api/asistente). Precios y descuentos llegan del servidor (el descuento lo calcula y cobra pedidos): aquí solo se muestran.
@Component({
  selector: 'app-asesor',
  imports: [DecimalPipe],
  template: `
    <button class="abrir" type="button" aria-controls="panel-asesor" [attr.aria-expanded]="abierto()" (click)="abierto.set(!abierto())">Asesor</button>
    @if (abierto()) {
      <section id="panel-asesor" aria-labelledby="titulo-asesor">
        <h2 id="titulo-asesor">Asesor de ventas</h2>
        <div role="log" aria-live="polite" aria-label="Conversación con el asesor">
        <ul class="mensajes">
          @for (m of mensajes(); track $index) {
            <li [class]="m.de">
              <span class="quien">{{ m.de === 'cliente' ? 'Tú' : 'Asesor' }}:</span>
              <span class="texto">{{ m.texto }}</span>
              @if (m.productos?.length) {
                <div class="tarjetas">
                  @for (p of m.productos; track p.sku) {
                    <article class="tarjeta"><h3>{{ p.nombre }}</h3><p>S/ {{ p.precio | number: '1.2-2' }}</p>
                      @if (p.stock !== undefined) { <p>{{ p.stock }} en tienda</p> }</article>
                  }
                </div>
                @if (m.oferta; as o) {
                  <p>Precio de lista S/ {{ o.total_lista | number: '1.2-2' }} · Descuento por canasta {{ o.descuento_pct }} %
                    (−S/ {{ o.descuento | number: '1.2-2' }}): total final <b>S/ {{ o.total_final | number: '1.2-2' }}</b></p>
                }
                <button type="button" [attr.aria-label]="'Agregar canasta: ' + nombres(m.productos!)" (click)="canasta.emit(m.productos!)">Agregar canasta</button>
              }
            </li>
          }
        </ul>
        </div>
        <form (submit)="enviar($event, pregunta.value); pregunta.value = ''">
          <label for="pregunta">Tu pregunta</label>
          <input #pregunta id="pregunta" maxlength="1000" autocomplete="off" required />
          <button type="submit" [disabled]="enviando()">Enviar</button>
        </form>
        @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
      </section>
    }`,
  styles: ['.texto { white-space: pre-line; }'],
})
export class Asesor {
  canasta = output<Producto[]>();
  abierto = signal(false);
  mensajes = signal<Mensaje[]>([]);
  enviando = signal(false);
  error = signal('');

  nombres(ps: Producto[]) { return ps.map(p => p.nombre).join(', '); }

  async enviar(e: Event, texto: string) {
    e.preventDefault();
    texto = texto.trim();
    if (!texto) return;
    this.error.set('');
    this.enviando.set(true);
    this.mensajes.update(m => [...m, { de: 'cliente', texto }]);
    try {
      const r = await fetch('/api/asistente', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mensaje: texto }),
      });
      if (!r.ok) throw new Error(`El asesor no pudo responder (${r.status}).`);
      const d = await r.json();
      this.mensajes.update(m => [...m, { de: 'asesor', texto: d.respuesta, productos: d.productos, oferta: d.oferta }]);
    } catch (err) {
      this.error.set(err instanceof Error ? err.message : 'No se pudo contactar al asesor.');
    } finally {
      this.enviando.set(false);
    }
  }
}
