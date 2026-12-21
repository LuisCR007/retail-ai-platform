using Npgsql;

namespace Pedidos;

/// <summary>Libro contable en PostgreSQL. Pedido y asiento van en la misma transaccion: no existe venta sin contabilizar.</summary>
public sealed class Libro(NpgsqlDataSource bd)
{
    public const string Esquema = """
        CREATE TABLE IF NOT EXISTS cuenta (codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL);
        INSERT INTO cuenta VALUES ('1212', 'Emitidas en cartera (facturas por cobrar)'), ('40111', 'IGV - Cuenta propia'),
          ('70121', 'Mercaderias - Venta local') ON CONFLICT DO NOTHING;
        CREATE TABLE IF NOT EXISTS pedido (
          id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          clave_idempotencia TEXT UNIQUE,
          creado TIMESTAMPTZ NOT NULL DEFAULT now(),
          valor_venta NUMERIC(12,2) NOT NULL CHECK (valor_venta >= 0),
          igv NUMERIC(12,2) NOT NULL CHECK (igv >= 0),
          total NUMERIC(12,2) NOT NULL CHECK (total = valor_venta + igv));
        CREATE TABLE IF NOT EXISTS linea_pedido (
          pedido_id BIGINT NOT NULL REFERENCES pedido(id),
          linea SMALLINT NOT NULL,
          sku TEXT NOT NULL,
          cantidad INT NOT NULL CHECK (cantidad BETWEEN 1 AND 999),
          precio_unitario NUMERIC(12,2) NOT NULL,
          importe NUMERIC(12,2) NOT NULL CHECK (importe = precio_unitario * cantidad),
          PRIMARY KEY (pedido_id, linea));
        CREATE TABLE IF NOT EXISTS asiento (
          id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          pedido_id BIGINT NOT NULL UNIQUE REFERENCES pedido(id),
          fecha TIMESTAMPTZ NOT NULL DEFAULT now());
        CREATE TABLE IF NOT EXISTS linea_asiento (
          asiento_id BIGINT NOT NULL REFERENCES asiento(id),
          linea SMALLINT NOT NULL,
          cuenta TEXT NOT NULL REFERENCES cuenta(codigo),
          glosa TEXT NOT NULL,
          debe NUMERIC(12,2) NOT NULL CHECK (debe >= 0),
          haber NUMERIC(12,2) NOT NULL CHECK (haber >= 0),
          PRIMARY KEY (asiento_id, linea));
        """;

    public void Crear()
    {
        using var cmd = bd.CreateCommand(Esquema);
        cmd.ExecuteNonQuery();
    }

    /// <summary>Devuelve el id del pedido; si la clave ya se uso (doble clic, reintento), devuelve el pedido existente.</summary>
    public async Task<(long Id, bool Nuevo)> Registrar(Calculo k, string? clave)
    {
        await using var c = await bd.OpenConnectionAsync();
        await using var tx = await c.BeginTransactionAsync();
        var id = await Escalar(c, "INSERT INTO pedido (clave_idempotencia, valor_venta, igv, total) VALUES ($1,$2,$3,$4) ON CONFLICT (clave_idempotencia) DO NOTHING RETURNING id",
            (object?)clave ?? DBNull.Value, k.ValorVenta, k.Igv, k.Total);
        if (id is not long nuevo)
            return ((long)(await Escalar(c, "SELECT id FROM pedido WHERE clave_idempotencia = $1", clave!))!, false);
        foreach (var (l, n) in k.Lineas.Select((l, n) => (l, (short)(n + 1))))
            await Escalar(c, "INSERT INTO linea_pedido VALUES ($1,$2,$3,$4,$5,$6)", nuevo, n, l.Sku, l.Cantidad, l.PrecioUnitario, l.Importe);
        var asiento = (long)(await Escalar(c, "INSERT INTO asiento (pedido_id) VALUES ($1) RETURNING id", nuevo))!;
        foreach (var (a, n) in k.Asiento.Select((a, n) => (a, (short)(n + 1))))
            await Escalar(c, "INSERT INTO linea_asiento VALUES ($1,$2,$3,$4,$5,$6)", asiento, n, a.Cuenta, a.Glosa, a.Debe, a.Haber);
        await tx.CommitAsync();
        return (nuevo, true);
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

    static async Task<object?> Escalar(NpgsqlConnection c, string sql, params object[] valores)
    {
        await using var cmd = new NpgsqlCommand(sql, c);
        foreach (var v in valores) cmd.Parameters.Add(new NpgsqlParameter { Value = v });
        return await cmd.ExecuteScalarAsync();
    }
}
