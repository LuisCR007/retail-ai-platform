import { Component, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { t } from './idioma';

interface Balance { cuentas: { cuenta: string; debe: number; haber: number }[]; cuadra: boolean; }
const NOMBRES: Record<string, string> = { '1212': t('Por cobrar a clientes', 'Accounts receivable'), '40111': t('IGV por pagar', 'VAT payable'), '70121': t('Ventas', 'Sales') };

// Balance de comprobación en vivo (GET /api/balance). Solo lectura: las sumas las hace PostgreSQL.
@Component({
  selector: 'app-contador',
  imports: [DecimalPipe],
  template: `
    <details (toggle)="$any($event.target).open && leer()">
      <summary>{{ t('Panel del contador', 'Accountant view') }}</summary>
      @if (balance(); as b) {
        <table><thead><tr><th>{{ t('Cuenta', 'Account') }}</th><th>{{ t('Nombre', 'Name') }}</th><th>{{ t('Debe', 'Debit') }}</th><th>{{ t('Haber', 'Credit') }}</th></tr></thead>
          <tbody>@for (c of b.cuentas; track c.cuenta) {
            <tr><td>{{ c.cuenta }}</td><td>{{ nombre(c.cuenta) }}</td><td>{{ c.debe | number: '1.2-2' }}</td><td>{{ c.haber | number: '1.2-2' }}</td></tr>
          }</tbody></table>
        <p role="status"><b>{{ b.cuadra ? t('El libro cuadra: debe y haber suman lo mismo.', 'The books balance: debits equal credits.') : t('El libro no cuadra: hay que revisarlo.', 'The books do not balance: they need a review.') }}</b></p>
        <button type="button" (click)="leer()">{{ t('Actualizar', 'Refresh') }}</button>
      }
      @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
    </details>`,
})
export class Contador {
  protected readonly t = t;
  balance = signal<Balance | null>(null);
  error = signal('');

  nombre(cuenta: string) { return NOMBRES[cuenta] ?? ''; }

  async leer() {
    this.error.set('');
    try {
      const r = await fetch('/api/balance');
      if (!r.ok) throw new Error();
      this.balance.set(await r.json());
    } catch { this.error.set(t('No se pudo leer el balance. Intenta de nuevo.', 'The balance could not be read. Try again.')); }
  }
}
