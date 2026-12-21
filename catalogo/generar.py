"""Genera el catalogo sintetico de una cadena ferretera ficticia (marcas inventadas, precios en soles con IGV)."""
import json
import random
from pathlib import Path

PRODUCTOS = {
    "Herramientas eléctricas": [("Taladro percutor", "W", [550, 650, 750, 850]), ("Taladro inalámbrico", "V", [12, 18, 20]),
                                ("Amoladora angular", "W", [720, 900, 2000]), ("Sierra circular", "W", [1200, 1400]),
                                ("Lijadora orbital", "W", [240, 300]), ("Rotomartillo", "W", [800, 1050])],
    "Herramientas manuales": [("Martillo de carpintero", "oz", [16, 20]), ("Destornillador plano", "mm", [3, 5, 6]),
                              ("Alicate universal", "pulg", [7, 8]), ("Llave francesa", "pulg", [8, 10, 12]),
                              ("Serrucho", "pulg", [18, 22]), ("Wincha", "m", [3, 5, 8])],
    "Pinturas": [("Pintura látex", "gal", [1, 4]), ("Esmalte sintético", "gal", [0.25, 1]), ("Imprimante", "gal", [1, 4]),
                 ("Rodillo", "pulg", [9]), ("Brocha", "pulg", [2, 3, 4])],
    "Gasfitería": [("Tubo PVC", "pulg", [0.5, 0.75, 1]), ("Codo PVC", "pulg", [0.5, 0.75]), ("Llave de paso", "pulg", [0.5, 0.75]),
                   ("Grifo de cocina", "", [0]), ("Cinta teflon", "m", [10, 25])],
    "Electricidad": [("Cable eléctrico", "mm2", [2.5, 4, 6]), ("Interruptor simple", "", [0]), ("Tomacorriente doble", "", [0]),
                     ("Foco LED", "W", [9, 12, 18]), ("Extensión eléctrica", "m", [3, 5])],
    "Jardín": [("Manguera", "m", [15, 25, 50]), ("Tijera de podar", "pulg", [8]), ("Pala", "", [0]), ("Carretilla", "pies3", [3, 5])],
}
MARCAS = ["Kondor", "Pucará", "Vilca", "Huari", "Andes Pro", "Titan Sur"]
COLORES = ["blanco", "negro", "rojo", "azul", "gris", "verde"]


def generar(semilla: int = 7) -> list[dict]:
    rnd = random.Random(semilla)
    productos, n = [], 0
    for categoria, tipos in PRODUCTOS.items():
        for nombre, unidad, medidas in tipos:
            base = rnd.uniform(5, 400)
            for medida in medidas:
                for marca in rnd.sample(MARCAS, 4):
                    color = rnd.choice(COLORES) if categoria in ("Pinturas", "Electricidad", "Jardín") else ""
                    n += 1
                    titulo = " ".join(x for x in [nombre, f"{medida:g} {unidad}" if unidad else "", color, marca] if x)
                    productos.append({
                        "sku": f"FER-{n:05d}", "nombre": titulo, "marca": marca, "categoria": categoria,
                        "descripcion": f"{nombre} {marca} para uso doméstico y profesional. Garantía de {rnd.choice([6, 12, 24])} meses.",
                        "precio": round(int(base * rnd.uniform(0.85, 1.25) * (1 + medidas.index(medida) * 0.3)) + 0.9, 2),
                    })
    return productos


if __name__ == "__main__":
    datos = generar()
    Path(__file__).with_name("catalogo.json").write_text(json.dumps(datos, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(datos), "productos")
