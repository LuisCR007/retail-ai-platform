using StackExchange.Redis;

namespace Pedidos;

/// <summary>Almacen clave-valor con TTL y una generacion por clave. Borrar sube la generacion; GuardarSiGeneracion solo guarda
/// si la generacion sigue siendo la leida antes de consultar la base (evita que una lectura lenta deshaga una invalidacion).
/// Hoy lo implementa Redis; en pruebas, uno en memoria o uno que falla.</summary>
public interface IAlmacen
{
    Task<string?> Leer(string clave);
    Task<long> Generacion(string clave);
    Task<bool> GuardarSiGeneracion(string clave, string valor, TimeSpan ttl, long generacion);
    Task Borrar(IEnumerable<string> claves);
}

public sealed class AlmacenRedis(IDatabase db) : IAlmacen
{
    static string Gen(string clave) => clave + ":gen";   // la generacion vive un dia desde su ultimo cambio

    public async Task<string?> Leer(string clave) => await db.StringGetAsync(clave);

    public async Task<long> Generacion(string clave) => (long?)await db.StringGetAsync(Gen(clave)) ?? 0;

    public async Task<bool> GuardarSiGeneracion(string clave, string valor, TimeSpan ttl, long generacion) =>
        (long)await db.ScriptEvaluateAsync(
            "local g = redis.call('GET', KEYS[2]) or '0' " +
            "if g ~= ARGV[2] then return 0 end " +
            "redis.call('SET', KEYS[1], ARGV[1], 'PX', ARGV[3]) return 1",
            [clave, Gen(clave)], [valor, generacion, (long)ttl.TotalMilliseconds]) == 1;

    public async Task Borrar(IEnumerable<string> claves)
    {
        foreach (var c in claves)
            await db.ScriptEvaluateAsync(
                "redis.call('INCR', KEYS[2]) redis.call('PEXPIRE', KEYS[2], 86400000) return redis.call('DEL', KEYS[1])",
                [c, Gen(c)]);
    }
}

/// <summary>Cache del stock por tienda y producto. Es solo una optimizacion: sin almacen, o con el almacen caido o lento,
/// cada lectura va a PostgreSQL y el servicio responde igual. La verdad siempre es la base de datos; el TTL corto acota
/// cuanto tiempo puede verse un valor viejo si otra instancia vende y su invalidacion no llega.</summary>
public sealed class CacheStock(IAlmacen? almacen, TimeSpan ttl)
{
    public static string Clave(string tienda, string sku) => $"stock:{tienda}:{sku}";

    public async Task<int?> Leer(string tienda, string sku, Func<Task<int?>> cargar)
    {
        var clave = Clave(tienda, sku);
        if (almacen is not null)
            try { if (await almacen.Leer(clave) is { } v && int.TryParse(v, out var n)) return n; }
            catch (Exception) { /* cache caida: se sigue sin ella */ }
        long? generacion = null;   // se lee antes de consultar la base: si alguien invalida mientras tanto, no se guarda
        if (almacen is not null)
            try { generacion = await almacen.Generacion(clave); }
            catch (Exception) { /* idem */ }
        var disponible = await cargar();
        if (disponible is int d && generacion is long g)
            try { await almacen!.GuardarSiGeneracion(clave, d.ToString(), ttl, g); }
            catch (Exception) { /* idem */ }
        return disponible;
    }

    /// <summary>Se llama despues de confirmar la transaccion (venta o nota de credito) con los productos que cambiaron.</summary>
    public async Task Invalidar(string tienda, IEnumerable<string> skus)
    {
        if (almacen is null) return;
        try { await almacen.Borrar(skus.Distinct().Select(s => Clave(tienda, s))); }
        catch (Exception) { /* sin invalidar, el TTL corto limita el desfase */ }
    }
}
