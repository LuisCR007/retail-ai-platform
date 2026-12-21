using System.Globalization;
using System.Text.Json;
using Npgsql;
using StackExchange.Redis;
using Pedidos;

var builder = WebApplication.CreateBuilder(args);
var cfg = builder.Configuration;
var catalogo = JsonSerializer.Deserialize<List<Producto>>(File.ReadAllText(cfg["CATALOGO"] ?? "catalogo.json"),
    new JsonSerializerOptions(JsonSerializerDefaults.Web))!.ToDictionary(p => p.Sku);
var tasaIgv = decimal.Parse(cfg["IGV_TASA"] ?? "0.18", CultureInfo.InvariantCulture);   // la tasa la fija SUNAT y puede cambiar por ley
var version = cfg["APP_VERSION"] ?? "local";
// RUC y razon social ficticios por defecto: en un despliegue real llegan por configuracion.
var (ruc, razonSocial) = (cfg["RUC_EMISOR"] ?? "20999999991", cfg["RAZON_SOCIAL"] ?? "FERRETERIA DEMO S.A.C.");
// La cadena de conexion llega por variable de entorno (Secret en Kubernetes); nunca esta en el codigo.
var libro = new Libro(NpgsqlDataSource.Create(cfg["BD"] ?? throw new InvalidOperationException("Falta la variable BD.")));
libro.Crear(catalogo.Keys);
// Redis es opcional: sin la variable REDIS (o con Redis caido) el servicio funciona igual, sin cache.
IAlmacen? almacen = null;
if (cfg["REDIS"] is { Length: > 0 } redis)
{
    var opciones = ConfigurationOptions.Parse(redis);
    (opciones.AbortOnConnectFail, opciones.ConnectTimeout, opciones.AsyncTimeout) = (false, 500, 300);
    almacen = new AlmacenRedis(ConnectionMultiplexer.Connect(opciones).GetDatabase());
}
var cache = new CacheStock(almacen, TimeSpan.FromSeconds(int.Parse(cfg["CACHE_TTL_SEGUNDOS"] ?? "30", CultureInfo.InvariantCulture)));

var app = builder.Build();

app.MapGet("/health", () => new { ok = true, version, productos = catalogo.Count });
// Cotizacion: el mismo calculo sin registrar nada. La usan el carrito y las pruebas de cada ambiente.
app.MapPost("/cotizaciones", (Solicitud s) =>
{
    try { return Results.Ok(Contabilidad.Calcular(s.Items, catalogo, tasaIgv)); }
    catch (ArgumentException e) { return Results.Problem(e.Message, statusCode: 400); }
});
app.MapPost("/pedidos", async (Solicitud s, HttpRequest req) =>
{
    var tienda = s.Tienda ?? "LIM01";
    if (s.Cliente is not null && !Program.CodigoCliente().IsMatch(s.Cliente))
        return Results.Problem("Cliente invalido (A-Z, 0-9 y guion, hasta 40).", statusCode: 400);
    if (!await libro.ExisteTienda(tienda)) return Results.Problem($"La tienda {tienda} no existe.", statusCode: 400);
    Calculo k;
    try { k = Contabilidad.Calcular(s.Items, catalogo, tasaIgv); }
    catch (ArgumentException e) { return Results.Problem(e.Message, statusCode: 400); }
    var clave = req.Headers["Idempotency-Key"].FirstOrDefault();
    try
    {
        var (id, nuevo) = await libro.Registrar(k, tienda, clave is { Length: > 0 and <= 100 } ? clave : null, s.Cliente);
        if (nuevo) await cache.Invalidar(tienda, k.Lineas.Select(l => l.Sku));
        return nuevo ? Results.Created($"/pedidos/{id}", new { id, k.Total, k.Asiento }) : Results.Ok(new { id, duplicado = true });
    }
    catch (SinStockException e) { return Results.Problem(e.Message, statusCode: 409); }
});
app.MapPost("/pedidos/{id:long}/notas-credito", async (long id, Devolucion d) =>
{
    try
    {
        if (await libro.RegistrarNotaCredito(id, d.Items, tasaIgv) is not { } nota) return Results.NotFound();
        await cache.Invalidar(nota.Tienda, nota.Calculo.Lineas.Select(l => l.Sku));
        return Results.Created($"/pedidos/{id}/notas-credito/{nota.Id}", new { id = nota.Id, nota.Calculo.Total, nota.Calculo.Asiento });
    }
    catch (ArgumentException e) { return Results.Problem(e.Message, statusCode: 400); }
});
app.MapGet("/pedidos/{id:long}/comprobante", async (long id) =>
{
    if (await libro.Pedido(id) is not { } p) return Results.NotFound();
    var xml = Comprobante.Boleta(p, catalogo, ruc, razonSocial);
    return Results.Text($"{xml.Declaration}\n{xml.Root}", "application/xml; charset=utf-8");
});
app.MapGet("/stock", async (string tienda, string sku) =>
    await cache.Leer(tienda, sku, () => libro.Stock(tienda, sku)) is int n ? Results.Ok(new { tienda, sku, disponible = n }) : Results.NotFound());
app.MapGet("/balance", async () =>
{
    var filas = await libro.Balance();
    return new { cuentas = filas.Select(f => new { f.Cuenta, f.Debe, f.Haber }), cuadra = filas.Sum(f => f.Debe) == filas.Sum(f => f.Haber) };
});
app.Run();

public record Solicitud(List<Item> Items, string? Tienda = null, string? Cliente = null);
public record Devolucion(List<Item> Items);
public partial class Program
{
    // codigo de cliente sintetico (p. ej. CLI-0007); sin datos personales
    [System.Text.RegularExpressions.GeneratedRegex("^[A-Za-z0-9-]{1,40}$")]
    internal static partial System.Text.RegularExpressions.Regex CodigoCliente();
}
