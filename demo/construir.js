// Arma la demo completa en demo/dist: buscador en WebAssembly, datos en dos idiomas y la tienda Angular. Uso: node demo/construir.js [--sin-web]
import { execSync } from "node:child_process";
import { cpSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const AQUI = dirname(fileURLToPath(import.meta.url)), RAIZ = join(AQUI, ".."), DIST = join(AQUI, "dist");
const leer = (...p) => readFileSync(join(RAIZ, ...p), "utf8"), correr = (orden, cwd) => execSync(orden, { cwd, stdio: "inherit" });

rmSync(DIST, { recursive: true, force: true });
mkdirSync(DIST);
correr("cargo build --locked --release --target wasm32-unknown-unknown --target-dir target", AQUI);
cpSync(join(AQUI, "target/wasm32-unknown-unknown/release/demo.wasm"), join(DIST, "buscador.wasm"));

const productos = JSON.parse(leer("catalogo/catalogo.json")), { tipos, palabras, categorias, politicas: en } = JSON.parse(leer("demo/ingles.json"));
const enIngles = p => {
  const tipo = Object.keys(tipos).find(x => p.nombre.startsWith(x));
  if (!tipo || !categorias[p.categoria]) throw new Error(`Falta la traduccion de ${p.nombre}`);
  const resto = p.nombre.slice(tipo.length).split(" ").map(x => palabras[x] ?? x).join(" ");
  return { ...p, nombre: tipos[tipo] + resto, categoria: categorias[p.categoria], descripcion: `${tipos[tipo]} ${p.marca} for home and professional use.` };
};
const es = readdirSync(join(RAIZ, "asistente/conocimiento")).flatMap(archivo => {
  const [titulo, ...bloques] = leer("asistente/conocimiento", archivo).split(/\r?\n\s*\r?\n/);
  return bloques.filter(b => b.trim()).map(b => { const [texto, preguntas = ""] = b.trim().split(/\r?\nPreguntas típicas: /); return [archivo, titulo.replace("# ", "").trim(), texto, preguntas]; });
});
const recomendaciones = Object.fromEntries(Object.entries(JSON.parse(leer("recomendador/recomendaciones.json"))).map(([k, v]) => [k, v.slice(0, 5).map(r => r.sku)]));
writeFileSync(join(DIST, "datos.json"), JSON.stringify({ es: { productos, politicas: es, recomendaciones }, en: { productos: productos.map(enIngles), politicas: en, recomendaciones } }));
cpSync(join(AQUI, "tienda.js"), join(DIST, "tienda.js"));

if (!process.argv.includes("--sin-web")) {
  correr("npx ng build --base-href ./", join(RAIZ, "web"));
  cpSync(join(RAIZ, "web/dist/web/browser"), DIST, { recursive: true });
  const html = readFileSync(join(DIST, "index.html"), "utf8"), listo = html.replace(/<script src="main/, '<script src="tienda.js" type="module"></script><script src="main');
  if (listo === html) throw new Error("index.html ya no carga main: revisar donde entra tienda.js");
  writeFileSync(join(DIST, "index.html"), listo);
}
