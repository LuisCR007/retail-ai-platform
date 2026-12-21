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
// La cadena de conexion llega por variable de entorno (Secret en Kubernetes); nunca esta en el codigo.
var libro = new Libro(NpgsqlDataSource.Create(cfg["BD"] ?? throw new InvalidOperationException("Falta la variable BD.")));
libro.Crear();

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
    Calculo k;
    try { k = Contabilidad.Calcular(s.Items, catalogo, tasaIgv); }
    catch (ArgumentException e) { return Results.Problem(e.Message, statusCode: 400); }
    var clave = req.Headers["Idempotency-Key"].FirstOrDefault();
    var (id, nuevo) = await libro.Registrar(k, clave is { Length: > 0 and <= 100 } ? clave : null);
    return nuevo ? Results.Created($"/pedidos/{id}", new { id, k.Total, k.Asiento }) : Results.Ok(new { id, duplicado = true });
});
app.MapGet("/balance", async () =>
{
    var filas = await libro.Balance();
    return new { cuentas = filas.Select(f => new { f.Cuenta, f.Debe, f.Haber }), cuadra = filas.Sum(f => f.Debe) == filas.Sum(f => f.Haber) };
});
app.Run();

public record Solicitud(List<Item> Items);
public partial class Program;
