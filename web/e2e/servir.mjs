// Sirve dist/web/browser en 127.0.0.1:4200 (solo local). Mas rapido y estable que `ng serve` para las pruebas E2E.
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, join, normalize } from 'node:path';

const raiz = join(import.meta.dirname, '..', 'dist', 'web', 'browser');
const tipos = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.ico': 'image/x-icon' };

createServer(async (req, res) => {
  const ruta = normalize(new URL(req.url, 'http://x').pathname).replace(/^(\.\.[/\\])+/, '');
  const archivo = extname(ruta) ? join(raiz, ruta) : join(raiz, 'index.html');
  try {
    res.writeHead(200, { 'Content-Type': tipos[extname(archivo)] ?? 'application/octet-stream' }).end(await readFile(archivo));
  } catch {
    res.writeHead(404).end();
  }
}).listen(4200, '127.0.0.1');
