namespace Pedidos;

public record Producto(string Sku, string Nombre, decimal Precio);
public record Item(string Sku, int Cantidad);
public record Linea(string Sku, string Nombre, int Cantidad, decimal PrecioUnitario, decimal Importe);
public record LineaAsiento(string Cuenta, string Glosa, decimal Debe, decimal Haber);
public record Calculo(IReadOnlyList<Linea> Lineas, decimal ValorVenta, decimal Igv, decimal Total, IReadOnlyList<LineaAsiento> Asiento);

/// <summary>Reglas de negocio puras: precios del catalogo (nunca del cliente), IGV incluido en el precio y asiento de partida doble.</summary>
public static class Contabilidad
{
    // Plan Contable General Empresarial (PCGE): cuentas del asiento de una venta al credito.
    public const string CuentasPorCobrar = "1212", IgvPorPagar = "40111", Ventas = "70121";

    public static Calculo Calcular(IReadOnlyList<Item> items, IReadOnlyDictionary<string, Producto> catalogo, decimal tasaIgv)
    {
        if (items.Count is 0 or > 50) throw new ArgumentException("El pedido debe tener entre 1 y 50 productos.");
        var lineas = items.Select(i =>
        {
            if (i.Cantidad is < 1 or > 999) throw new ArgumentException($"Cantidad invalida para {i.Sku}.");
            if (!catalogo.TryGetValue(i.Sku, out var p)) throw new ArgumentException($"El producto {i.Sku} no existe.");
            return new Linea(p.Sku, p.Nombre, i.Cantidad, p.Precio, p.Precio * i.Cantidad);
        }).ToList();
        var total = lineas.Sum(l => l.Importe);
        // El precio al publico ya incluye IGV: se separa del total una sola vez para no acumular redondeos por linea.
        var valorVenta = Math.Round(total / (1 + tasaIgv), 2, MidpointRounding.AwayFromZero);
        var igv = total - valorVenta;
        var asiento = new List<LineaAsiento>
        {
            new(CuentasPorCobrar, "Facturas por cobrar", total, 0),
            new(IgvPorPagar, "IGV por pagar", 0, igv),
            new(Ventas, "Venta de mercaderias", 0, valorVenta),
        };
        if (asiento.Sum(a => a.Debe) != asiento.Sum(a => a.Haber)) throw new InvalidOperationException("Asiento descuadrado.");
        return new Calculo(lineas, valorVenta, igv, total, asiento);
    }
}
