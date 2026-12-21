using System.Globalization;
using System.Xml.Linq;

namespace Pedidos;

/// <summary>Boleta de venta electronica en UBL 2.1 con la estructura que pide SUNAT (catalogos 01, 05, 07).
/// Se genera sin firma: la firma digital y el envio los hace el OSE con el certificado de la empresa.</summary>
public static class Comprobante
{
    static readonly XNamespace Inv = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2";
    static readonly XNamespace Cac = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2";
    static readonly XNamespace Cbc = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2";

    public static XDocument Boleta(PedidoGuardado p, IReadOnlyDictionary<string, Producto> catalogo, string rucEmisor, string razonSocial)
    {
        // Valor de cada linea sin IGV. El IGV del pedido se separo una vez sobre el total; la ultima linea absorbe
        // el centimo de redondeo para que la suma de lineas sea exactamente el valor de venta declarado.
        var valores = p.Lineas.Select(l => Math.Round(l.Importe * p.ValorVenta / p.Total, 2, MidpointRounding.AwayFromZero)).ToList();
        valores[^1] += p.ValorVenta - valores.Sum();

        XElement Monto(XName n, decimal v) => new(n, new XAttribute("currencyID", "PEN"), v.ToString("0.00", CultureInfo.InvariantCulture));
        XElement Impuesto(decimal baseImponible, decimal igv, bool conCategoria) => new(Cac + "TaxTotal",
            Monto(Cbc + "TaxAmount", igv),
            new XElement(Cac + "TaxSubtotal", Monto(Cbc + "TaxableAmount", baseImponible), Monto(Cbc + "TaxAmount", igv),
                new XElement(Cac + "TaxCategory",
                    conCategoria ? new XElement(Cbc + "Percent", "18") : null,
                    conCategoria ? new XElement(Cbc + "TaxExemptionReasonCode", "10") : null,   // catalogo 07: gravado - operacion onerosa
                    new XElement(Cac + "TaxScheme", new XElement(Cbc + "ID", "1000"), new XElement(Cbc + "Name", "IGV"),
                        new XElement(Cbc + "TaxTypeCode", "VAT")))));

        var lineas = p.Lineas.Select((l, i) => new XElement(Cac + "InvoiceLine",
            new XElement(Cbc + "ID", i + 1),
            new XElement(Cbc + "InvoicedQuantity", new XAttribute("unitCode", "NIU"), l.Cantidad),
            Monto(Cbc + "LineExtensionAmount", valores[i]),
            new XElement(Cac + "PricingReference", new XElement(Cac + "AlternativeConditionPrice",
                Monto(Cbc + "PriceAmount", l.PrecioUnitario), new XElement(Cbc + "PriceTypeCode", "01"))),   // precio con IGV
            Impuesto(valores[i], l.Importe - valores[i], conCategoria: true),
            new XElement(Cac + "Item", new XElement(Cbc + "Description", catalogo.TryGetValue(l.Sku, out var pr) ? pr.Nombre : l.Sku),
                new XElement(Cac + "SellersItemIdentification", new XElement(Cbc + "ID", l.Sku))),
            new XElement(Cac + "Price", Monto(Cbc + "PriceAmount", Math.Round(valores[i] / l.Cantidad, 2, MidpointRounding.AwayFromZero)))));

        return new XDocument(new XDeclaration("1.0", "utf-8", null), new XElement(Inv + "Invoice",
            new XAttribute(XNamespace.Xmlns + "cac", Cac), new XAttribute(XNamespace.Xmlns + "cbc", Cbc),
            new XElement(Cbc + "UBLVersionID", "2.1"),
            new XElement(Cbc + "CustomizationID", "2.0"),
            new XElement(Cbc + "ID", $"B001-{p.Id}"),
            new XElement(Cbc + "IssueDate", p.Creado.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)),
            new XElement(Cbc + "InvoiceTypeCode", new XAttribute("listID", "0101"), "03"),   // catalogo 01: boleta de venta
            new XElement(Cbc + "DocumentCurrencyCode", "PEN"),
            new XElement(Cac + "AccountingSupplierParty", new XElement(Cac + "Party",
                new XElement(Cac + "PartyIdentification", new XElement(Cbc + "ID", new XAttribute("schemeID", "6"), rucEmisor)),
                new XElement(Cac + "PartyLegalEntity", new XElement(Cbc + "RegistrationName", razonSocial)))),
            new XElement(Cac + "AccountingCustomerParty", new XElement(Cac + "Party",   // boleta sin documento del cliente
                new XElement(Cac + "PartyIdentification", new XElement(Cbc + "ID", new XAttribute("schemeID", "0"), "-")),
                new XElement(Cac + "PartyLegalEntity", new XElement(Cbc + "RegistrationName", "CLIENTES VARIOS")))),
            Impuesto(p.ValorVenta, p.Igv, conCategoria: false),
            new XElement(Cac + "LegalMonetaryTotal", Monto(Cbc + "LineExtensionAmount", p.ValorVenta),
                Monto(Cbc + "TaxInclusiveAmount", p.Total), Monto(Cbc + "PayableAmount", p.Total)),
            lineas));
    }
}
