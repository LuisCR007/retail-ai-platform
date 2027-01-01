//! Motor de busqueda BM25 en memoria con normalizacion en espanol y correccion de errores de tipeo.
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[cfg(not(target_arch = "wasm32"))] // la demo del navegador solo usa el motor, sin servidor web
pub mod recomendaciones;

#[derive(Clone, Deserialize, Serialize)]
pub struct Producto {
    pub sku: String,
    pub nombre: String,
    pub marca: String,
    pub categoria: String,
    pub descripcion: String,
    pub precio: f64,
}

#[derive(Serialize)]
pub struct Resultado<'a> {
    pub sku: &'a str,
    pub nombre: &'a str,
    pub precio: f64,
    pub puntaje: f64,
}

const K1: f64 = 1.2;
const B: f64 = 0.75;

/// Minusculas, sin tildes, sin signos; plural simple ("taladros" -> "taladro", "brochas" -> "brocha").
pub fn tokens(texto: &str) -> Vec<String> {
    texto
        .to_lowercase()
        .chars()
        .map(|c| match c {
            'á' => 'a',
            'é' => 'e',
            'í' => 'i',
            'ó' => 'o',
            'ú' | 'ü' => 'u',
            'ñ' => 'n',
            c if c.is_alphanumeric() => c,
            _ => ' ',
        })
        .collect::<String>()
        .split_whitespace()
        .map(|t| {
            if t.len() > 4
                && t.ends_with("es")
                && !t[..t.len() - 2].ends_with(['a', 'e', 'i', 'o', 'u'])
            {
                t[..t.len() - 2].to_string()
            } else if t.len() > 3 && t.ends_with('s') {
                t[..t.len() - 1].to_string()
            } else {
                t.to_string()
            }
        })
        .collect()
}

/// Distancia de Damerau (OSA): una transposicion ("talador" / "taladro") cuenta como un solo error.
pub fn distancia(a: &str, b: &str) -> usize {
    let (a, b): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
    let mut d = vec![vec![0usize; b.len() + 1]; a.len() + 1];
    for (i, fila) in d.iter_mut().enumerate() {
        fila[0] = i;
    }
    d[0] = (0..=b.len()).collect();
    for i in 1..=a.len() {
        for j in 1..=b.len() {
            let c = usize::from(a[i - 1] != b[j - 1]);
            d[i][j] = (d[i - 1][j] + 1)
                .min(d[i][j - 1] + 1)
                .min(d[i - 1][j - 1] + c);
            if i > 1 && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1] {
                d[i][j] = d[i][j].min(d[i - 2][j - 2] + 1);
            }
        }
    }
    d[a.len()][b.len()]
}

pub struct Indice {
    pub productos: Vec<Producto>,
    docs: Vec<HashMap<String, f64>>, // frecuencia de cada termino por producto
    largos: Vec<f64>,
    promedio: f64,
    df: HashMap<String, usize>,
}

impl Indice {
    pub fn nuevo(productos: Vec<Producto>) -> Self {
        let mut df: HashMap<String, usize> = HashMap::new();
        let mut docs = Vec::with_capacity(productos.len());
        let mut largos = Vec::with_capacity(productos.len());
        for p in &productos {
            let mut tf: HashMap<String, f64> = HashMap::new();
            // el nombre pesa el doble: quien busca "taladro" quiere el taladro, no la broca que lo menciona
            for t in tokens(&p.nombre) {
                *tf.entry(t).or_default() += 2.0;
            }
            for t in tokens(&format!("{} {} {}", p.marca, p.categoria, p.descripcion)) {
                *tf.entry(t).or_default() += 1.0;
            }
            for t in tf.keys() {
                *df.entry(t.clone()).or_default() += 1;
            }
            largos.push(tf.values().sum());
            docs.push(tf);
        }
        let promedio = largos.iter().sum::<f64>() / largos.len().max(1) as f64;
        Self {
            productos,
            docs,
            largos,
            promedio,
            df,
        }
    }

    /// Cambia cada termino desconocido por el mas parecido del vocabulario (1 error hasta 5 letras, 2 si es mas largo).
    pub fn corregir(&self, consulta: &[String]) -> Vec<String> {
        consulta
            .iter()
            .map(|t| {
                if self.df.contains_key(t) {
                    return t.clone();
                }
                let tope = if t.chars().count() <= 5 { 1 } else { 2 };
                self.df
                    .iter()
                    .map(|(v, n)| (distancia(t, v), std::cmp::Reverse(*n), v))
                    .filter(|(d, _, _)| *d <= tope)
                    .min()
                    .map_or_else(|| t.clone(), |(_, _, v)| v.clone())
            })
            .collect()
    }

    pub fn buscar(&self, consulta: &str, n: usize) -> (Vec<Resultado<'_>>, Option<String>) {
        let original = tokens(consulta);
        let terminos = self.corregir(&original);
        let corregida = (terminos != original).then(|| terminos.join(" "));
        let total = self.productos.len() as f64;
        let mut puntajes: Vec<(f64, usize)> = self
            .docs
            .iter()
            .enumerate()
            .map(|(i, tf)| {
                let s = terminos
                    .iter()
                    .filter_map(|t| {
                        let f = *tf.get(t)?;
                        let df = self.df[t] as f64;
                        let idf = ((total - df + 0.5) / (df + 0.5) + 1.0).ln();
                        Some(
                            idf * f * (K1 + 1.0)
                                / (f + K1 * (1.0 - B + B * self.largos[i] / self.promedio)),
                        )
                    })
                    .sum::<f64>();
                (s, i)
            })
            .filter(|(s, _)| *s > 0.0)
            .collect();
        puntajes.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
        let resultados = puntajes
            .into_iter()
            .take(n)
            .map(|(s, i)| {
                let p = &self.productos[i];
                Resultado {
                    sku: &p.sku,
                    nombre: &p.nombre,
                    precio: p.precio,
                    puntaje: (s * 1000.0).round() / 1000.0,
                }
            })
            .collect();
        (resultados, corregida)
    }
}
