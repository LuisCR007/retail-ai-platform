// Español por defecto; /#en muestra la tienda en inglés.
export const en = location.hash === '#en';
export const t = (es: string, ingles: string) => en ? ingles : es;
addEventListener('hashchange', () => location.reload());
