using System.Globalization;
using System.Text.Json;
using Npgsql;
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
    if (!await libro.ExisteTienda(tienda)) return Results.Problem($"La tienda {tienda} no existe.", statusCode: 400);
    Calculo k;
    try { k = Contabilidad.Calcular(s.Items, catalogo, tasaIgv); }
    catch (ArgumentException e) { return Results.Problem(e.Message, statusCode: 400); }
    var clave = req.Headers["Idempotency-Key"].FirstOrDefault();
    try
    {
        var (id, nuevo) = await libro.Registrar(k, tienda, clave is { Length: > 0 and <= 100 } ? clave : null);
        return nuevo ? Results.Created($"/pedidos/{id}", new { id, k.Total, k.Asiento }) : Results.Ok(new { id, duplicado = true });
    }
    catch (SinStockException e) { return Results.Problem(e.Message, statusCode: 409); }
});
app.MapPost("/pedidos/{id:long}/notas-credito", async (long id, Devolucion d) =>
{
    try
    {
        return await libro.RegistrarNotaCredito(id, d.Items, tasaIgv) is { } nota
            ? Results.Created($"/pedidos/{id}/notas-credito/{nota.Id}", new { id = nota.Id, nota.Calculo.Total, nota.Calculo.Asiento })
            : Results.NotFound();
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
    await libro.Stock(tienda, sku) is int n ? Results.Ok(new { tienda, sku, disponible = n }) : Results.NotFound());
app.MapGet("/balance", async () =>
{
    var filas = await libro.Balance();
    return new { cuentas = filas.Select(f => new { f.Cuenta, f.Debe, f.Haber }), cuadra = filas.Sum(f => f.Debe) == filas.Sum(f => f.Haber) };
});
app.Run();

public record Solicitud(List<Item> Items, string? Tienda = null);
public record Devolucion(List<Item> Items);
public partial class Program;
