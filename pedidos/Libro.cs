using Npgsql;

namespace Pedidos;

public sealed class SinStockException(string sku, string tienda) : Exception($"No hay stock suficiente de {sku} en la tienda {tienda}.");

public record PedidoGuardado(long Id, DateTime Creado, string Tienda, decimal ValorVenta, decimal Igv, decimal Total, List<Linea> Lineas);

/// <summary>Libro contable en PostgreSQL. Cada venta o devolucion se guarda junto con su asiento y su movimiento de stock
/// en una sola transaccion: no existe venta sin contabilizar ni stock que no cuadre con las ventas.</summary>
public sealed class Libro(NpgsqlDataSource bd)
{
    public const string Esquema = """
        CREATE TABLE IF NOT EXISTS cuenta (codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL);
        INSERT INTO cuenta VALUES ('1212', 'Emitidas en cartera (facturas por cobrar)'), ('40111', 'IGV - Cuenta propia'),
          ('70121', 'Mercaderias - Venta local') ON CONFLICT DO NOTHING;
        CREATE TABLE IF NOT EXISTS tienda (codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL);
        INSERT INTO tienda VALUES ('LIM01', 'Lima Centro'), ('LIM02', 'Lima Norte'), ('ARE01', 'Arequipa') ON CONFLICT DO NOTHING;
        CREATE TABLE IF NOT EXISTS stock (
          tienda TEXT NOT NULL REFERENCES tienda(codigo),
          sku TEXT NOT NULL,
          disponible INT NOT NULL CHECK (disponible >= 0),
          PRIMARY KEY (tienda, sku));
        CREATE TABLE IF NOT EXISTS pedido (
          id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          clave_idempotencia TEXT UNIQUE,
          tienda TEXT NOT NULL REFERENCES tienda(codigo),
          creado TIMESTAMPTZ NOT NULL DEFAULT now(),
          valor_venta NUMERIC(12,2) NOT NULL CHECK (valor_venta >= 0),
          igv NUMERIC(12,2) NOT NULL CHECK (igv >= 0),
          total NUMERIC(12,2) NOT NULL CHECK (total = valor_venta + igv));
        -- cliente sintetico opcional (codigo, no datos personales): alimenta la segmentacion RFM
        ALTER TABLE pedido ADD COLUMN IF NOT EXISTS cliente TEXT;
        CREATE TABLE IF NOT EXISTS linea_pedido (
          pedido_id BIGINT NOT NULL REFERENCES pedido(id),
          linea SMALLINT NOT NULL,
          sku TEXT NOT NULL,
          cantidad INT NOT NULL CHECK (cantidad BETWEEN 1 AND 999),
          precio_unitario NUMERIC(12,2) NOT NULL,
          importe NUMERIC(12,2) NOT NULL CHECK (importe = precio_unitario * cantidad),
          PRIMARY KEY (pedido_id, linea));
        CREATE TABLE IF NOT EXISTS nota_credito (
          id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          pedido_id BIGINT NOT NULL REFERENCES pedido(id),
          creado TIMESTAMPTZ NOT NULL DEFAULT now(),
          valor_venta NUMERIC(12,2) NOT NULL CHECK (valor_venta >= 0),
          igv NUMERIC(12,2) NOT NULL CHECK (igv >= 0),
          total NUMERIC(12,2) NOT NULL CHECK (total = valor_venta + igv));
        CREATE TABLE IF NOT EXISTS linea_nota_credito (
          nota_credito_id BIGINT NOT NULL REFERENCES nota_credito(id),
          linea SMALLINT NOT NULL,
          sku TEXT NOT NULL,
          cantidad INT NOT NULL CHECK (cantidad >= 1),
          importe NUMERIC(12,2) NOT NULL,
          PRIMARY KEY (nota_credito_id, linea));
        CREATE TABLE IF NOT EXISTS asiento (
          id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          pedido_id BIGINT NOT NULL REFERENCES pedido(id),
          nota_credito_id BIGINT UNIQUE REFERENCES nota_credito(id),
          fecha TIMESTAMPTZ NOT NULL DEFAULT now());
        -- una venta tiene exactamente un asiento propio; cada nota de credito, el suyo
        CREATE UNIQUE INDEX IF NOT EXISTS asiento_de_la_venta ON asiento (pedido_id) WHERE nota_credito_id IS NULL;
        CREATE TABLE IF NOT EXISTS linea_asiento (
          asiento_id BIGINT NOT NULL REFERENCES asiento(id),
          linea SMALLINT NOT NULL,
          cuenta TEXT NOT NULL REFERENCES cuenta(codigo),
          glosa TEXT NOT NULL,
          debe NUMERIC(12,2) NOT NULL CHECK (debe >= 0),
          haber NUMERIC(12,2) NOT NULL CHECK (haber >= 0),
          PRIMARY KEY (asiento_id, linea));
        """;

    /// <summary>Crea el esquema y siembra un stock sintetico por tienda (solo si la tienda aun no tiene ese producto).</summary>
    public void Crear(IEnumerable<string> skus)
    {
        using (var cmd = bd.CreateCommand(Esquema)) cmd.ExecuteNonQuery();
        using var sembrar = bd.CreateCommand("""
            INSERT INTO stock (tienda, sku, disponible)
            SELECT t.codigo, s.sku, 20 + (abs(hashtext(t.codigo || s.sku)) % 40)
            FROM tienda t CROSS JOIN unnest($1::text[]) AS s(sku)
            ON CONFLICT DO NOTHING
            """);
        sembrar.Parameters.Add(new NpgsqlParameter { Value = skus.ToArray() });
        sembrar.ExecuteNonQuery();
    }

    public async Task<bool> ExisteTienda(string codigo) =>
        await Escalar(bd, "SELECT 1 FROM tienda WHERE codigo = $1", codigo) is not null;

    public async Task<int?> Stock(string tienda, string sku) =>
        await Escalar(bd, "SELECT disponible FROM stock WHERE tienda = $1 AND sku = $2", tienda, sku) as int?;

    /// <summary>Devuelve el id del pedido; si la clave ya se uso (doble clic, reintento), devuelve el pedido existente.
    /// Si alguna linea no tiene stock, no se guarda nada (SinStockException).</summary>
    public async Task<(long Id, bool Nuevo)> Registrar(Calculo k, string tienda, string? clave, string? cliente = null)
    {
        await using var c = await bd.OpenConnectionAsync();
        await using var tx = await c.BeginTransactionAsync();
        var id = await Escalar(c, "INSERT INTO pedido (clave_idempotencia, tienda, valor_venta, igv, total, cliente) VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT (clave_idempotencia) DO NOTHING RETURNING id",
            (object?)clave ?? DBNull.Value, tienda, k.ValorVenta, k.Igv, k.Total, (object?)cliente ?? DBNull.Value);
        if (id is not long nuevo)
            return ((long)(await Escalar(c, "SELECT id FROM pedido WHERE clave_idempotencia = $1", clave!))!, false);
        foreach (var (l, n) in k.Lineas.Select((l, n) => (l, (short)(n + 1))))
        {
            await Ejecutar(c, "INSERT INTO linea_pedido VALUES ($1,$2,$3,$4,$5,$6)", nuevo, n, l.Sku, l.Cantidad, l.PrecioUnitario, l.Importe);
            // descuento atomico: dos cajas que venden la ultima unidad a la vez no pueden dejar el stock en negativo
            var tocadas = await Ejecutar(c, "UPDATE stock SET disponible = disponible - $3 WHERE tienda = $1 AND sku = $2 AND disponible >= $3",
                tienda, l.Sku, l.Cantidad);
            if (tocadas == 0) throw new SinStockException(l.Sku, tienda);
        }
        await Asentar(c, k, nuevo, null);
        await tx.CommitAsync();
        return (nuevo, true);
    }

    /// <summary>Registra una nota de credito por devolucion: nota, asiento de extorno y reposicion de stock, juntos.
    /// Devuelve null si el pedido no existe.</summary>
    public async Task<(long Id, Calculo Calculo, string Tienda)?> RegistrarNotaCredito(long pedidoId, IReadOnlyList<Item> devoluciones, decimal tasaIgv)
    {
        await using var c = await bd.OpenConnectionAsync();
        await using var tx = await c.BeginTransactionAsync();
        // bloquea el pedido: dos devoluciones simultaneas del mismo pedido no pueden devolver mas de lo vendido
        if (await Escalar(c, "SELECT tienda FROM pedido WHERE id = $1 FOR UPDATE", pedidoId) is not string tienda) return null;
        var vendidas = await Lineas(c, pedidoId);
        var yaDevuelto = new Dictionary<string, int>();
        await using (var cmd = Comando(new NpgsqlCommand("""
            SELECT l.sku, sum(l.cantidad)::int FROM linea_nota_credito l JOIN nota_credito n ON n.id = l.nota_credito_id
            WHERE n.pedido_id = $1 GROUP BY l.sku
            """, c), [pedidoId]))
        await using (var r = await cmd.ExecuteReaderAsync())
            while (await r.ReadAsync()) yaDevuelto[r.GetString(0)] = r.GetInt32(1);
        var k = Contabilidad.NotaCredito(devoluciones, vendidas, yaDevuelto, tasaIgv);
        var nota = (long)(await Escalar(c, "INSERT INTO nota_credito (pedido_id, valor_venta, igv, total) VALUES ($1,$2,$3,$4) RETURNING id",
            pedidoId, k.ValorVenta, k.Igv, k.Total))!;
        foreach (var (l, n) in k.Lineas.Select((l, n) => (l, (short)(n + 1))))
        {
            await Ejecutar(c, "INSERT INTO linea_nota_credito VALUES ($1,$2,$3,$4,$5)", nota, n, l.Sku, l.Cantidad, l.Importe);
            await Ejecutar(c, "UPDATE stock SET disponible = disponible + $3 WHERE tienda = $1 AND sku = $2", tienda, l.Sku, l.Cantidad);
        }
        await Asentar(c, k, pedidoId, nota);
        await tx.CommitAsync();
        return (nota, k, tienda);
    }

    public async Task<PedidoGuardado?> Pedido(long id)
    {
        await using var c = await bd.OpenConnectionAsync();
        DateTime creado; string tienda; decimal valor, igv, total;
        await using (var cmd = Comando(new NpgsqlCommand("SELECT creado, tienda, valor_venta, igv, total FROM pedido WHERE id = $1", c), [id]))
        await using (var r = await cmd.ExecuteReaderAsync())
        {
            if (!await r.ReadAsync()) return null;
            (creado, tienda, valor, igv, total) = (r.GetDateTime(0), r.GetString(1), r.GetDecimal(2), r.GetDecimal(3), r.GetDecimal(4));
        }
        return new PedidoGuardado(id, creado, tienda, valor, igv, total, await Lineas(c, id));
    }

    /// <summary>Balance de comprobacion: sumas del debe y del haber por cuenta (NUMERIC: sin errores de coma flotante).</summary>
    public async Task<List<(string Cuenta, decimal Debe, decimal Haber)>> Balance()
    {
        await using var cmd = bd.CreateCommand("SELECT cuenta, sum(debe), sum(haber) FROM linea_asiento GROUP BY cuenta ORDER BY cuenta");
        await using var r = await cmd.ExecuteReaderAsync();
        var filas = new List<(string, decimal, decimal)>();
        while (await r.ReadAsync()) filas.Add((r.GetString(0), r.GetDecimal(1), r.GetDecimal(2)));
        return filas;
    }

    static async Task Asentar(NpgsqlConnection c, Calculo k, long pedidoId, long? notaCreditoId)
    {
        var asiento = (long)(await Escalar(c, "INSERT INTO asiento (pedido_id, nota_credito_id) VALUES ($1,$2) RETURNING id",
            pedidoId, (object?)notaCreditoId ?? DBNull.Value))!;
        foreach (var (a, n) in k.Asiento.Select((a, n) => (a, (short)(n + 1))))
            await Ejecutar(c, "INSERT INTO linea_asiento VALUES ($1,$2,$3,$4,$5,$6)", asiento, n, a.Cuenta, a.Glosa, a.Debe, a.Haber);
    }

    static async Task<List<Linea>> Lineas(NpgsqlConnection c, long pedidoId)
    {
        await using var cmd = Comando(new NpgsqlCommand("SELECT sku, cantidad, precio_unitario, importe FROM linea_pedido WHERE pedido_id = $1 ORDER BY linea", c), [pedidoId]);
        await using var r = await cmd.ExecuteReaderAsync();
        var lineas = new List<Linea>();
        while (await r.ReadAsync()) lineas.Add(new Linea(r.GetString(0), r.GetString(0), r.GetInt32(1), r.GetDecimal(2), r.GetDecimal(3)));
        return lineas;
    }

    static NpgsqlCommand Comando(NpgsqlCommand cmd, object[] valores)
    {
        foreach (var v in valores) cmd.Parameters.Add(new NpgsqlParameter { Value = v });
        return cmd;
    }

    static async Task<object?> Escalar(NpgsqlConnection c, string sql, params object[] valores)
    {
        await using var cmd = Comando(new NpgsqlCommand(sql, c), valores);
        return await cmd.ExecuteScalarAsync();
    }

    static async Task<object?> Escalar(NpgsqlDataSource bd, string sql, params object[] valores)
    {
        await using var cmd = Comando(bd.CreateCommand(sql), valores);
        return await cmd.ExecuteScalarAsync();
    }

    static async Task<int> Ejecutar(NpgsqlConnection c, string sql, params object[] valores)
    {
        await using var cmd = Comando(new NpgsqlCommand(sql, c), valores);
        return await cmd.ExecuteNonQueryAsync();
    }
}
