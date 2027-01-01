//! El mismo motor de busqueda de produccion, compilado a WebAssembly para que corra en el navegador.
//! Los textos cruzan la frontera como (puntero, largo) en UTF-8; la respuesta es JSON con los 4 primeros bytes de largo.
use buscador::Indice;
use std::cell::RefCell;

thread_local! { static INDICES: RefCell<Vec<Indice>> = const { RefCell::new(Vec::new()) }; }

#[unsafe(no_mangle)]
pub extern "C" fn reservar(largo: usize) -> *mut u8 {
    Box::leak(vec![0u8; largo].into_boxed_slice()).as_mut_ptr()
}

/// # Safety
/// `p` debe venir de `reservar(largo)` y no usarse despues: aqui se libera.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn liberar(p: *mut u8, largo: usize) {
    drop(unsafe { Box::from_raw(std::ptr::slice_from_raw_parts_mut(p, largo)) });
}

/// # Safety
/// `p` y `largo` describen un bloque de `reservar` con el JSON del catalogo.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn crear(p: *const u8, largo: usize) -> usize {
    let datos = unsafe { std::slice::from_raw_parts(p, largo) };
    let indice = Indice::nuevo(serde_json::from_slice(datos).expect("catalogo invalido"));
    INDICES.with_borrow_mut(|v| {
        v.push(indice);
        v.len() - 1
    })
}

/// # Safety
/// `p` y `largo` describen un bloque de `reservar` con la consulta. Quien llama libera la respuesta (4 + largo bytes).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn buscar(id: usize, p: *const u8, largo: usize, n: usize) -> *mut u8 {
    let consulta = String::from_utf8_lossy(unsafe { std::slice::from_raw_parts(p, largo) });
    let json = INDICES.with_borrow(|v| {
        let (resultados, corregida) = v[id].buscar(&consulta, n);
        serde_json::json!({"resultados": resultados, "corregida": corregida}).to_string()
    });
    let mut salida = (json.len() as u32).to_le_bytes().to_vec();
    salida.extend(json.as_bytes());
    Box::leak(salida.into_boxed_slice()).as_mut_ptr()
}
