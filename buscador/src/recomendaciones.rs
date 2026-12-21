use crate::Producto;
use axum::{
    Json, Router,
    extract::{Path, State},
    http::StatusCode,
    routing::get,
};
use serde::Deserialize;
use std::{collections::HashMap, sync::Arc};

#[derive(Deserialize)]
pub struct Regla {
    sku: String,
}

pub fn rutas(productos: &[Producto], reglas: HashMap<String, Vec<Regla>>) -> Router {
    let catalogo: HashMap<_, _> = productos.iter().map(|p| (p.sku.as_str(), p)).collect();
    let mut listas = HashMap::new();
    for p in productos {
        let lista: Vec<Producto> = reglas
            .get(&p.sku)
            .into_iter()
            .flatten()
            .filter_map(|r| catalogo.get(r.sku.as_str()).copied().cloned())
            .take(5)
            .collect();
        listas.insert(p.sku.clone(), lista);
    }
    Router::new()
        .route("/recomendaciones/{id}", get(recomendar))
        .with_state(Arc::new(listas))
}

async fn recomendar(
    State(listas): State<Arc<HashMap<String, Vec<Producto>>>>,
    Path(id): Path<String>,
) -> Result<Json<Vec<Producto>>, StatusCode> {
    listas
        .get(&id)
        .cloned()
        .map(Json)
        .ok_or(StatusCode::NOT_FOUND)
}
