use buscador::{Indice, Producto, distancia, tokens};

fn indice() -> Indice {
    let datos = std::fs::read_to_string("../catalogo/catalogo.json").unwrap();
    Indice::nuevo(serde_json::from_str::<Vec<Producto>>(&datos).unwrap())
}

#[test]
fn normaliza_tildes_y_plurales() {
    assert_eq!(
        tokens("Taladros INALÁMBRICOS, brochas"),
        ["taladro", "inalambrico", "brocha"]
    );
    assert_eq!(tokens("interruptores"), ["interruptor"]);
}

#[test]
fn transposicion_cuenta_como_un_error() {
    assert_eq!(distancia("talador", "taladro"), 1);
    assert_eq!(distancia("pala", "pala"), 0);
}

#[test]
fn encuentra_lo_que_se_pidio_primero() {
    let i = indice();
    let (r, corregida) = i.buscar("taladro percutor", 5);
    assert!(corregida.is_none());
    assert!(
        r.iter().all(|x| x.nombre.starts_with("Taladro percutor")),
        "{:?}",
        r.iter().map(|x| x.nombre).collect::<Vec<_>>()
    );
}

#[test]
fn corrige_errores_de_tipeo_y_tildes() {
    let i = indice();
    let (r, corregida) = i.buscar("talador inalanbrico", 3);
    assert_eq!(corregida.as_deref(), Some("taladro inalambrico"));
    assert!(r[0].nombre.starts_with("Taladro inalámbrico"));
}

#[test]
fn consulta_sin_coincidencias_devuelve_vacio() {
    let i = indice();
    let (r, _) = i.buscar("zzzzzz", 5);
    assert!(r.is_empty());
}
