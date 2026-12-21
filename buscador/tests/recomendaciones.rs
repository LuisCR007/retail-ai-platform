use axum::{
    body::{Body, to_bytes},
    http::{Request, StatusCode},
};
use buscador::{Producto, recomendaciones::rutas};
use tower::ServiceExt;

#[tokio::test]
async fn resuelve_productos_en_orden_y_distingue_sku_desconocido() {
    let productos: Vec<Producto> =
        serde_json::from_str(include_str!("../../catalogo/catalogo.json")).unwrap();
    let reglas = serde_json::from_value(serde_json::json!({
        "FER-00001": [{"sku":"FER-00003"}, {"sku":"FER-00002"}]
    }))
    .unwrap();
    let app = rutas(&productos, reglas);
    for (id, esperados) in [
        ("FER-00001", vec![2, 1]),
        ("FER-00002", vec![]),
        ("ausente", vec![]),
    ] {
        let req = Request::get(format!("/recomendaciones/{id}"))
            .body(Body::empty())
            .unwrap();
        let resp = app.clone().oneshot(req).await.unwrap();
        if id == "ausente" {
            assert_eq!(resp.status(), StatusCode::NOT_FOUND);
        } else {
            assert_eq!(resp.status(), StatusCode::OK);
            let datos = to_bytes(resp.into_body(), 10000).await.unwrap();
            let lista: serde_json::Value = serde_json::from_slice(&datos).unwrap();
            let esperados: Vec<_> = esperados
                .into_iter()
                .map(|i: usize| &productos[i])
                .collect();
            assert_eq!(lista, serde_json::to_value(esperados).unwrap());
        }
    }
}
