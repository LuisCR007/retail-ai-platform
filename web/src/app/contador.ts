import { Component, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';

interface Balance { cuentas: { cuenta: string; debe: number; haber: number }[]; cuadra: boolean; }
const NOMBRES: Record<string, string> = { '1212': 'Por cobrar a clientes', '40111': 'IGV por pagar', '70121': 'Ventas' };

// Balance de comprobación en vivo (GET /api/balance). Solo lectura: las sumas las hace PostgreSQL.
@Component({
  selector: 'app-contador',
  imports: [DecimalPipe],
  template: `
    <details (toggle)="$any($event.target).open && leer()">
      <summary>Panel del contador</summary>
      @if (balance(); as b) {
        <table><thead><tr><th>Cuenta</th><th>Nombre</th><th>Debe</th><th>Haber</th></tr></thead>
          <tbody>@for (c of b.cuentas; track c.cuenta) {
            <tr><td>{{ c.cuenta }}</td><td>{{ nombre(c.cuenta) }}</td><td>{{ c.debe | number: '1.2-2' }}</td><td>{{ c.haber | number: '1.2-2' }}</td></tr>
          }</tbody></table>
        <p role="status"><b>{{ b.cuadra ? 'El libro cuadra: debe y haber suman lo mismo.' : 'El libro no cuadra: hay que revisarlo.' }}</b></p>
        <button type="button" (click)="leer()">Actualizar</button>
      }
      @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
    </details>`,
})
export class Contador {
  balance = signal<Balance | null>(null);
  error = signal('');

  nombre(cuenta: string) { return NOMBRES[cuenta] ?? ''; }

  async leer() {
    this.error.set('');
    try {
      const r = await fetch('/api/balance');
      if (!r.ok) throw new Error();
      this.balance.set(await r.json());
    } catch { this.error.set('No se pudo leer el balance. Intenta de nuevo.'); }
  }
}
