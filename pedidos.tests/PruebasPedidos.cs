using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using System.Xml.Linq;
using Microsoft.AspNetCore.Mvc.Testing;
using Pedidos;
using Xunit;

public class ReglasContables
{
    static readonly Dictionary<string, Producto> Catalogo = new()
    {
        ["A"] = new("A", "Taladro", 118.90m),
        ["B"] = new("B", "Brocha", 7.90m),
    };

    [Fact]
    public void Separa_el_IGV_incluido_y_el_asiento_cuadra()
    {
        var k = Contabilidad.Calcular([new("A", 2), new("B", 3)], Catalogo, 0.18m);
        Assert.Equal(261.50m, k.TotalLista);             // 2 x 118.90 + 3 x 7.90
        Assert.Equal(3m, k.DescuentoPct);                // dos productos distintos
        Assert.Equal(253.64m, k.Total);                  // 2 x 115.33 + 3 x 7.66: el descuento baja el precio unitario
        Assert.Equal(214.95m, k.ValorVenta);             // 253.64 / 1.18 = 214.949... -> 214.95
        Assert.Equal(38.69m, k.Igv);                     // el resto: el total nunca cambia por redondeo
        Assert.Equal(k.Asiento.Sum(a => a.Debe), k.Asiento.Sum(a => a.Haber));
        Assert.Equal(["1212", "40111", "70121"], k.Asiento.Select(a => a.Cuenta));
    }

    [Fact]
    public void La_nota_de_credito_es_el_extorno_y_no_devuelve_de_mas()
    {
        var venta = Contabilidad.Calcular([new("A", 2), new("B", 3)], Catalogo, 0.18m);
        var nota = Contabilidad.NotaCredito([new("A", 1)], venta.Lineas, new Dictionary<string, int>(), 0.18m);
        Assert.Equal(115.33m, nota.Total);               // se devuelve lo pagado, no el precio de lista
        Assert.Equal(["70121", "40111", "1212"], nota.Asiento.Select(a => a.Cuenta));   // debe ventas e IGV, haber cuentas por cobrar
        Assert.Equal(nota.Asiento.Sum(a => a.Debe), nota.Asiento.Sum(a => a.Haber));
        Assert.Throws<ArgumentException>(() =>   // ya se devolvio 1 de 2: pedir 2 mas es devolver de mas
            Contabilidad.NotaCredito([new("A", 2)], venta.Lineas, new Dictionary<string, int> { ["A"] = 1 }, 0.18m));
        Assert.Throws<ArgumentException>(() => Contabilidad.NotaCredito([new("Z", 1)], venta.Lineas, new Dictionary<string, int>(), 0.18m));
    }

    /// <summary>Regla de negocio de conocimiento/devoluciones.md: se devuelve lo pagado y lo conservado mantiene su precio.</summary>
    [Fact]
    public void Una_devolucion_parcial_reembolsa_lo_pagado_y_no_recalcula_el_descuento()
    {
        var venta = Contabilidad.Calcular([new("A", 1), new("B", 1)], Catalogo, 0.18m);
        var nota = Contabilidad.NotaCredito([new("B", 1)], venta.Lineas, new Dictionary<string, int>(), 0.18m);
        Assert.Equal((122.99m, 7.66m, 115.33m), (venta.Total, nota.Total, venta.Total - nota.Total));
    }

    [Theory]
    [InlineData(1, 0)]
    [InlineData(2, 3)]
    [InlineData(3, 5)]
    [InlineData(4, 8)]
    [InlineData(5, 10)]
    [InlineData(50, 10)]   // tope
    public void El_descuento_depende_de_los_productos_distintos_y_tiene_tope(int productos, int pct) =>
        Assert.Equal(pct, Contabilidad.DescuentoCanasta(productos));

    [Fact]
    public void Repetir_el_mismo_producto_en_dos_lineas_no_da_descuento()
    {
        var k = Contabilidad.Calcular([new("A", 1), new("A", 1)], Catalogo, 0.18m);
        Assert.Equal((0m, 237.80m, 237.80m), (k.DescuentoPct, k.Total, k.TotalLista));
    }

    [Theory]
    [InlineData("X", 1)]
    [InlineData("A", 0)]
    [InlineData("A", 1000)]
    public void Rechaza_productos_y_cantidades_invalidas(string sku, int cantidad) =>
        Assert.Throws<ArgumentException>(() => Contabilidad.Calcular([new(sku, cantidad)], Catalogo, 0.18m));
}

public class CacheDeStock
{
    sealed class Memoria : IAlmacen
    {
        public readonly Dictionary<string, string> Datos = [];
        public TimeSpan? UltimoTtl;
        public Task<string?> Leer(string clave) => Task.FromResult(Datos.GetValueOrDefault(clave));
        readonly Dictionary<string, long> gens = [];
        public Task<long> Generacion(string clave) => Task.FromResult(gens.GetValueOrDefault(clave));
        public Task<bool> GuardarSiGeneracion(string clave, string valor, TimeSpan ttl, long generacion)
        {
            if (gens.GetValueOrDefault(clave) != generacion) return Task.FromResult(false);
            Datos[clave] = valor; UltimoTtl = ttl; return Task.FromResult(true);
        }
        public Task Borrar(IEnumerable<string> claves)
        {
            foreach (var c in claves) { Datos.Remove(c); gens[c] = gens.GetValueOrDefault(c) + 1; }
            return Task.CompletedTask;
        }
    }

    sealed class Caido : IAlmacen
    {
        public Task<string?> Leer(string clave) => throw new InvalidOperationException("Redis caido");
        public Task<long> Generacion(string clave) => throw new InvalidOperationException("Redis caido");
        public Task<bool> GuardarSiGeneracion(string clave, string valor, TimeSpan ttl, long generacion) => throw new InvalidOperationException("Redis caido");
        public Task Borrar(IEnumerable<string> claves) => throw new InvalidOperationException("Redis caido");
    }

    [Fact]
    public async Task Una_lectura_lenta_no_deshace_una_invalidacion_concurrente()
    {
        var m = new Memoria();
        var cache = new CacheStock(m, TimeSpan.FromSeconds(30));
        // El GET lee 10 de la base; antes de guardarlo, una venta deja 9 e invalida.
        Assert.Equal(10, await cache.Leer("LIM01", "A", async () => { await cache.Invalidar("LIM01", ["A"]); return 10; }));
        Assert.Empty(m.Datos);   // el 10 viejo no quedo en cache
        Assert.Equal(9, await cache.Leer("LIM01", "A", () => Task.FromResult<int?>(9)));
    }

    [Fact]
    public async Task La_segunda_lectura_sale_de_la_cache_con_TTL_y_se_invalida()
    {
        var m = new Memoria();
        var cache = new CacheStock(m, TimeSpan.FromSeconds(30));
        var cargas = 0;
        Task<int?> Cargar() { cargas++; return Task.FromResult<int?>(7 + cargas); }
        Assert.Equal(8, await cache.Leer("LIM01", "A", Cargar));
        Assert.Equal(8, await cache.Leer("LIM01", "A", Cargar));   // cacheado: no vuelve a cargar
        Assert.Equal(1, cargas);
        Assert.Equal(TimeSpan.FromSeconds(30), m.UltimoTtl);
        await cache.Invalidar("LIM01", ["A", "A"]);
        Assert.Equal(9, await cache.Leer("LIM01", "A", Cargar));   // tras vender o devolver, se relee de la base
    }

    [Fact]
    public async Task Sin_cache_o_con_cache_caida_el_servicio_responde_igual()
    {
        foreach (var cache in new[] { new CacheStock(null, TimeSpan.FromSeconds(5)), new CacheStock(new Caido(), TimeSpan.FromSeconds(5)) })
        {
            Assert.Equal(5, await cache.Leer("LIM01", "A", () => Task.FromResult<int?>(5)));
            await cache.Invalidar("LIM01", ["A"]);   // no lanza
        }
    }

    [Fact]
    public async Task Un_producto_inexistente_no_se_cachea()
    {
        var m = new Memoria();
        Assert.Null(await new CacheStock(m, TimeSpan.FromSeconds(5)).Leer("LIM01", "Z", () => Task.FromResult<int?>(null)));
        Assert.Empty(m.Datos);
    }
}

public class Api(WebApplicationFactory<Program> f) : IClassFixture<WebApplicationFactory<Program>>
{
    // PostgreSQL real: en CI es un servicio del job; en local, cualquier base de prueba (nunca una productiva).
    static readonly string? Bd = Environment.GetEnvironmentVariable("PRUEBAS_BD");
    static CancellationToken T => TestContext.Current.CancellationToken;

    HttpClient Cliente()
    {
        Assert.SkipWhen(Bd is null, "Definir PRUEBAS_BD con una base PostgreSQL de prueba.");
        Environment.SetEnvironmentVariable("BD", Bd);
        Environment.SetEnvironmentVariable("CATALOGO", Path.Combine(AppContext.BaseDirectory, "catalogo.json"));
        return f.CreateClient();
    }

    static object Pedido(params (string, int)[] items) => new { items = items.Select(i => new { sku = i.Item1, cantidad = i.Item2 }) };

    [Fact]
    public async Task El_precio_lo_pone_el_catalogo_no_el_cliente()
    {
        var r = await Cliente().PostAsJsonAsync("/cotizaciones", new { items = new[] { new { sku = "FER-00001", cantidad = 1, precio = 0.01 } } }, T);
        var k = await r.Content.ReadFromJsonAsync<JsonElement>(T);
        Assert.Equal(117.90m, k.GetProperty("total").GetDecimal());
    }

    /// <summary>Lo que se promete en la cotizacion (y repite el asesor) es exactamente lo que se cobra, se contabiliza y se factura.</summary>
    [Fact]
    public async Task El_descuento_cotizado_es_el_que_se_cobra_y_se_factura()
    {
        var c = Cliente();
        var canasta = Pedido(("FER-00001", 1), ("FER-00010", 1), ("FER-00020", 1));
        var k = await (await c.PostAsJsonAsync("/cotizaciones", canasta, T)).Content.ReadFromJsonAsync<JsonElement>(T);
        var total = k.GetProperty("total").GetDecimal();
        Assert.Equal(5m, k.GetProperty("descuentoPct").GetDecimal());
        Assert.True(total < k.GetProperty("totalLista").GetDecimal());
        var p = await (await c.PostAsJsonAsync("/pedidos", canasta, T)).Content.ReadFromJsonAsync<JsonElement>(T);
        Assert.Equal(total, p.GetProperty("total").GetDecimal());
        var xml = XDocument.Parse(await c.GetStringAsync($"/pedidos/{p.GetProperty("id").GetInt64()}/comprobante", T));
        var pagado = xml.Descendants().Single(e => e.Name.LocalName == "PayableAmount").Value;
        Assert.Equal(total, decimal.Parse(pagado, System.Globalization.CultureInfo.InvariantCulture));
        Assert.True((await c.GetFromJsonAsync<JsonElement>("/balance", T)).GetProperty("cuadra").GetBoolean());
    }

    [Fact]
    public async Task Un_doble_clic_no_cobra_dos_veces()
    {
        var clave = $"carrito-{Guid.NewGuid():N}";
        var cliente = Cliente();
        HttpRequestMessage Mensaje() => new(HttpMethod.Post, "/pedidos") { Content = JsonContent.Create(Pedido(("FER-00001", 1))), Headers = { { "Idempotency-Key", clave } } };
        var a = await cliente.SendAsync(Mensaje(), T);
        var b = await cliente.SendAsync(Mensaje(), T);
        Assert.Equal(HttpStatusCode.Created, a.StatusCode);
        Assert.Equal(HttpStatusCode.OK, b.StatusCode);
        Assert.True((await b.Content.ReadFromJsonAsync<JsonElement>(T)).GetProperty("duplicado").GetBoolean());
    }

    [Fact]
    public async Task El_balance_cuadra_despues_de_vender()
    {
        await Cliente().PostAsJsonAsync("/pedidos", Pedido(("FER-00001", 2), ("FER-00010", 5)), T);
        var b = await Cliente().GetFromJsonAsync<JsonElement>("/balance", T);
        Assert.True(b.GetProperty("cuadra").GetBoolean());
    }

    async Task<long> Comprar(HttpClient c, string tienda, params (string, int)[] items)
    {
        var r = await c.PostAsJsonAsync("/pedidos", new { items = items.Select(i => new { sku = i.Item1, cantidad = i.Item2 }), tienda }, T);
        Assert.Equal(HttpStatusCode.Created, r.StatusCode);
        return (await r.Content.ReadFromJsonAsync<JsonElement>(T)).GetProperty("id").GetInt64();
    }

    async Task<int> Stock(HttpClient c, string tienda, string sku) =>
        (await c.GetFromJsonAsync<JsonElement>($"/stock?tienda={tienda}&sku={sku}", T)).GetProperty("disponible").GetInt32();

    [Fact]
    public async Task Devolver_repone_stock_y_el_libro_sigue_cuadrando()
    {
        var c = Cliente();
        var antes = await Stock(c, "LIM02", "FER-00002");
        var id = await Comprar(c, "LIM02", ("FER-00002", 2));
        Assert.Equal(antes - 2, await Stock(c, "LIM02", "FER-00002"));
        var nota = await c.PostAsJsonAsync($"/pedidos/{id}/notas-credito", new { items = new[] { new { sku = "FER-00002", cantidad = 1 } } }, T);
        Assert.Equal(HttpStatusCode.Created, nota.StatusCode);
        Assert.Equal(antes - 1, await Stock(c, "LIM02", "FER-00002"));
        var demas = await c.PostAsJsonAsync($"/pedidos/{id}/notas-credito", new { items = new[] { new { sku = "FER-00002", cantidad = 2 } } }, T);
        Assert.Equal(HttpStatusCode.BadRequest, demas.StatusCode);
        Assert.True((await c.GetFromJsonAsync<JsonElement>("/balance", T)).GetProperty("cuadra").GetBoolean());
    }

    [Fact]
    public async Task Sin_stock_no_se_vende_ni_se_toca_nada()
    {
        var c = Cliente();
        var disponible = await Stock(c, "ARE01", "FER-00003");
        var r = await c.PostAsJsonAsync("/pedidos", new { items = new[] { new { sku = "FER-00003", cantidad = disponible + 1 } }, tienda = "ARE01" }, T);
        Assert.Equal(HttpStatusCode.Conflict, r.StatusCode);
        Assert.Equal(disponible, await Stock(c, "ARE01", "FER-00003"));
    }

    [Fact]
    public async Task La_boleta_electronica_cuadra_con_el_pedido()
    {
        var c = Cliente();
        var id = await Comprar(c, "LIM01", ("FER-00001", 3), ("FER-00010", 1), ("FER-00020", 2));
        var xml = XDocument.Parse(await c.GetStringAsync($"/pedidos/{id}/comprobante", T));
        XNamespace cbc = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2";
        decimal Valor(XElement e) => decimal.Parse(e.Value, System.Globalization.CultureInfo.InvariantCulture);
        var total = xml.Root!.Descendants(cbc + "PayableAmount").Single();
        var valorVenta = xml.Root.Element(XName.Get("LegalMonetaryTotal", "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"))!
            .Element(cbc + "LineExtensionAmount")!;
        var lineas = xml.Root.Elements(XName.Get("InvoiceLine", "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2")).ToList();
        Assert.Equal("03", xml.Root.Element(cbc + "InvoiceTypeCode")!.Value);   // boleta
        Assert.Equal($"B001-{id}", xml.Root.Element(cbc + "ID")!.Value);
        Assert.Equal(3, lineas.Count);
        Assert.Equal(Valor(valorVenta), lineas.Sum(l => Valor(l.Element(cbc + "LineExtensionAmount")!)));   // las lineas suman el valor de venta exacto
        Assert.Equal(Valor(total), Valor(valorVenta) + Valor(xml.Root.Elements().First(e => e.Name.LocalName == "TaxTotal").Element(cbc + "TaxAmount")!));
    }

    [Fact]
    public async Task Rechaza_un_codigo_de_cliente_con_caracteres_raros()
    {
        var r = await Cliente().PostAsJsonAsync("/pedidos", new { items = new[] { new { sku = "FER-00001", cantidad = 1 } }, cliente = "x'; DROP TABLE pedido;--" }, T);
        Assert.Equal(HttpStatusCode.BadRequest, r.StatusCode);
    }

    [Fact]
    public async Task Producto_inexistente_es_400()
    {
        var r = await Cliente().PostAsJsonAsync("/pedidos", Pedido(("NO-EXISTE", 1)), T);
        Assert.Equal(HttpStatusCode.BadRequest, r.StatusCode);
    }
}
