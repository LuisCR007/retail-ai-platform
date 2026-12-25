namespace Pedidos;

public record Producto(string Sku, string Nombre, decimal Precio);
public record Item(string Sku, int Cantidad);
public record Linea(string Sku, string Nombre, int Cantidad, decimal PrecioUnitario, decimal Importe);
public record LineaAsiento(string Cuenta, string Glosa, decimal Debe, decimal Haber);
/// <param name="TotalLista">Lo que costaria sin descuento por canasta; <c>TotalLista - Total</c> es el ahorro real, con sus redondeos.</param>
public record Calculo(IReadOnlyList<Linea> Lineas, decimal ValorVenta, decimal Igv, decimal Total, IReadOnlyList<LineaAsiento> Asiento,
                      decimal TotalLista, decimal DescuentoPct);

/// <summary>Reglas de negocio puras: precios del catalogo (nunca del cliente), IGV incluido en el precio y asiento de partida doble.</summary>
public static class Contabilidad
{
    // Plan Contable General Empresarial (PCGE): cuentas del asiento de una venta al credito.
    public const string CuentasPorCobrar = "1212", IgvPorPagar = "40111", Ventas = "70121";

    // Descuento por llevar productos distintos (tope 10 %). Se aplica al precio unitario: pedido, asiento, devolucion y boleta usan ese precio
    // y cuadran sin casos especiales. shortcut: reglas en codigo; pasarlas a una tabla cuando marketing deba cambiarlas sin desplegar.
    static readonly (int Productos, decimal Pct)[] ReglasCanasta = [(5, 10m), (4, 8m), (3, 5m), (2, 3m)];

    public static decimal DescuentoCanasta(int productosDistintos) => ReglasCanasta.FirstOrDefault(r => productosDistintos >= r.Productos).Pct;

    public static Calculo Calcular(IReadOnlyList<Item> items, IReadOnlyDictionary<string, Producto> catalogo, decimal tasaIgv)
    {
        if (items.Count is 0 or > 50) throw new ArgumentException("El pedido debe tener entre 1 y 50 productos.");
        var pct = DescuentoCanasta(items.Select(i => i.Sku).Distinct().Count());
        var lista = 0m;
        var lineas = items.Select(i =>
        {
            if (i.Cantidad is < 1 or > 999) throw new ArgumentException($"Cantidad invalida para {i.Sku}.");
            if (!catalogo.TryGetValue(i.Sku, out var p)) throw new ArgumentException($"El producto {i.Sku} no existe.");
            lista += p.Precio * i.Cantidad;
            var precio = Math.Round(p.Precio * (1 - pct / 100), 2, MidpointRounding.AwayFromZero);
            return new Linea(p.Sku, p.Nombre, i.Cantidad, precio, precio * i.Cantidad);
        }).ToList();
        return ConAsiento(lineas, tasaIgv, venta: true) with { TotalLista = lista, DescuentoPct = pct };
    }

    /// <summary>Nota de credito por devolucion: al precio PAGADO, sin devolver mas de lo vendido (descontando devoluciones previas).
    /// Regla de negocio (conocimiento/devoluciones.md): una devolucion parcial no recalcula el descuento de lo que el cliente conserva;
    /// lo que se arriesga por pedido es como maximo el 10 % de lo conservado. Su asiento es el extorno exacto del de la venta.</summary>
    public static Calculo NotaCredito(IReadOnlyList<Item> devoluciones, IReadOnlyList<Linea> vendidas,
                                      IReadOnlyDictionary<string, int> yaDevuelto, decimal tasaIgv)
    {
        if (devoluciones.Count is 0 or > 50) throw new ArgumentException("La nota debe tener entre 1 y 50 productos.");
        var vendido = vendidas.GroupBy(l => l.Sku).ToDictionary(g => g.Key, g => (Cantidad: g.Sum(l => l.Cantidad), Linea: g.First()));
        var lineas = devoluciones.GroupBy(d => d.Sku).Select(g =>
        {
            var cantidad = g.Sum(d => d.Cantidad);
            if (g.Any(d => d.Cantidad < 1)) throw new ArgumentException($"Cantidad invalida para {g.Key}.");
            if (!vendido.TryGetValue(g.Key, out var v)) throw new ArgumentException($"El producto {g.Key} no esta en el pedido.");
            var disponible = v.Cantidad - yaDevuelto.GetValueOrDefault(g.Key);
            if (cantidad > disponible) throw new ArgumentException($"Solo quedan {disponible} unidades de {g.Key} por devolver.");
            return new Linea(g.Key, v.Linea.Nombre, cantidad, v.Linea.PrecioUnitario, v.Linea.PrecioUnitario * cantidad);
        }).ToList();
        return ConAsiento(lineas, tasaIgv, venta: false);
    }

    static Calculo ConAsiento(List<Linea> lineas, decimal tasaIgv, bool venta)
    {
        var total = lineas.Sum(l => l.Importe);
        // El precio al publico ya incluye IGV: se separa del total una sola vez para no acumular redondeos por linea.
        var valorVenta = Math.Round(total / (1 + tasaIgv), 2, MidpointRounding.AwayFromZero);
        var igv = total - valorVenta;
        var asiento = venta
            ? new List<LineaAsiento>
            {
                new(CuentasPorCobrar, "Facturas por cobrar", total, 0),
                new(IgvPorPagar, "IGV por pagar", 0, igv),
                new(Ventas, "Venta de mercaderias", 0, valorVenta),
            }
            : new List<LineaAsiento>
            {
                new(Ventas, "Devolucion de mercaderias", valorVenta, 0),
                new(IgvPorPagar, "IGV de la devolucion", igv, 0),
                new(CuentasPorCobrar, "Nota de credito al cliente", 0, total),
            };
        if (asiento.Sum(a => a.Debe) != asiento.Sum(a => a.Haber)) throw new InvalidOperationException("Asiento descuadrado.");
        return new Calculo(lineas, valorVenta, igv, total, asiento, total, 0);
    }
}
