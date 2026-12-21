using StackExchange.Redis;

namespace Pedidos;

/// <summary>Almacen clave-valor con TTL. Hoy lo implementa Redis; en pruebas, uno en memoria o uno que falla.</summary>
public interface IAlmacen
{
    Task<string?> Leer(string clave);
    Task Guardar(string clave, string valor, TimeSpan ttl);
    Task Borrar(IEnumerable<string> claves);
}

public sealed class AlmacenRedis(IDatabase db) : IAlmacen
{
    public async Task<string?> Leer(string clave) => await db.StringGetAsync(clave);
    public Task Guardar(string clave, string valor, TimeSpan ttl) => db.StringSetAsync(clave, valor, ttl);
    public Task Borrar(IEnumerable<string> claves) => db.KeyDeleteAsync(claves.Select(c => (RedisKey)c).ToArray());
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
        var disponible = await cargar();
        if (disponible is int d && almacen is not null)
            try { await almacen.Guardar(clave, d.ToString(), ttl); }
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
