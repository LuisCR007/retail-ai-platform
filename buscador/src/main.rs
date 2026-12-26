use axum::{
    Json, Router,
    extract::{Query, State},
    routing::get,
};
use buscador::{Indice, Producto};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{sync::Arc, time::Instant};

struct App {
    indice: Indice,
    version: String,
}

#[derive(Deserialize)]
struct Consulta {
    q: String,
    n: Option<usize>,
}

async fn buscar(State(app): State<Arc<App>>, Query(c): Query<Consulta>) -> Json<Value> {
    let inicio = Instant::now();
    let q: String = c.q.chars().take(200).collect(); // tope a la entrada del usuario
    let (resultados, corregida) = app.indice.buscar(&q, c.n.unwrap_or(10).clamp(1, 50));
    Json(
        json!({"resultados": resultados, "corregida": corregida, "ms": inicio.elapsed().as_secs_f64() * 1000.0}),
    )
}

#[tokio::main]
async fn main() {
    let ruta = std::env::var("CATALOGO").unwrap_or_else(|_| "catalogo.json".into());
    let datos = std::fs::read_to_string(&ruta)
        .unwrap_or_else(|e| panic!("no se pudo leer el catalogo {ruta}: {e}"));
    let productos: Vec<Producto> =
        serde_json::from_str(&datos).expect("catalogo con formato invalido");
    let ruta = std::env::var("RECOMENDACIONES").unwrap_or_else(|_| "recomendaciones.json".into());
    let archivo = std::fs::File::open(&ruta)
        .unwrap_or_else(|e| panic!("no se pudo leer recomendaciones {ruta}: {e}"));
    let reglas = serde_json::from_reader(archivo).expect("recomendaciones con formato invalido");
    let recomendaciones = buscador::recomendaciones::rutas(&productos, reglas);
    let app = Arc::new(App {
        indice: Indice::nuevo(productos),
        version: std::env::var("APP_VERSION").unwrap_or_else(|_| "local".into()),
    });
    let rutas = Router::new()
        .route("/buscar", get(buscar))
        .route("/health", get(|State(a): State<Arc<App>>| async move {
            Json(json!({"ok": true, "version": a.version, "productos": a.indice.productos.len()}))
        }))
        .with_state(app)
        .merge(recomendaciones);
    let puerto = std::env::var("PUERTO").unwrap_or_else(|_| "8080".into());
    let escucha = tokio::net::TcpListener::bind(format!("0.0.0.0:{puerto}"))
        .await
        .expect("puerto ocupado");
    axum::serve(escucha, rutas)
        .await
        .expect("servidor detenido");
}
