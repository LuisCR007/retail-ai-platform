using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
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
        Assert.Equal(261.50m, k.Total);                  // 2 x 118.90 + 3 x 7.90
        Assert.Equal(221.61m, k.ValorVenta);             // 261.50 / 1.18 = 221.610... -> 221.61
        Assert.Equal(39.89m, k.Igv);                     // el resto: el total nunca cambia por redondeo
        Assert.Equal(k.Asiento.Sum(a => a.Debe), k.Asiento.Sum(a => a.Haber));
        Assert.Equal(["1212", "40111", "70121"], k.Asiento.Select(a => a.Cuenta));
    }

    [Theory]
    [InlineData("X", 1)]
    [InlineData("A", 0)]
    [InlineData("A", 1000)]
    public void Rechaza_productos_y_cantidades_invalidas(string sku, int cantidad) =>
        Assert.Throws<ArgumentException>(() => Contabilidad.Calcular([new(sku, cantidad)], Catalogo, 0.18m));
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

    [Fact]
    public async Task Producto_inexistente_es_400()
    {
        var r = await Cliente().PostAsJsonAsync("/pedidos", Pedido(("NO-EXISTE", 1)), T);
        Assert.Equal(HttpStatusCode.BadRequest, r.StatusCode);
    }
}
