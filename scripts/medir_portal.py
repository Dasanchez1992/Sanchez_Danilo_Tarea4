"""Control operativo del portal de pedidos (adaptado de scripts/medir_portal.py de clase).

Realiza N solicitudes secuenciales alternando /salud y /pedidos/limite y evalúa:

  Indicador                      Criterio de aceptación
  Disponibilidad /salud          HTTP 200 en todas las solicitudes
  Funcionalidad /pedidos/limite  límite igual al esperado (por defecto 5)
  Tasa de errores                <= 1 %
  Latencia p90                   <= 500 ms

Se considera error cualquier respuesta HTTP incorrecta o resultado funcional distinto
del esperado. Las métricas reales se registran siempre, aunque no cumplan los umbrales.
Código de salida: 0 = ACEPTADA, 1 = RECHAZADA.
"""
import argparse
import json
import math
import time
from urllib.error import HTTPError
from urllib.request import urlopen

parser = argparse.ArgumentParser()
parser.add_argument("--url", required=True)
parser.add_argument("--version", required=True)
parser.add_argument("--entorno", default="test")
parser.add_argument("--limite-esperado", type=int, default=5)
parser.add_argument("--solicitudes", type=int, default=20)
parser.add_argument("--max-errores-pct", type=float, default=1.0)
parser.add_argument("--max-p90-ms", type=float, default=500.0)
parser.add_argument("--escenario", default="sin nombre")
parser.add_argument("--salida-json", help="Archivo donde guardar el resultado en JSON")
parser.add_argument("--salida-md", help="Archivo donde guardar el reporte en Markdown")
args = parser.parse_args()

if args.solicitudes < 20:
    parser.error("Se requieren al menos 20 solicitudes por escenario")

RUTAS = ("/salud", "/pedidos/limite")


def validar(ruta, estado, datos):
    """Devuelve None si la respuesta es correcta, o la descripción del error."""
    if estado != 200:
        return f"HTTP {estado} (se esperaba 200)"
    if datos.get("version") != args.version or datos.get("entorno") != args.entorno:
        return f"versión/entorno inesperados: {datos.get('version')}/{datos.get('entorno')}"
    if ruta == "/salud" and datos.get("estado") != "activo":
        return f"estado '{datos.get('estado')}' (se esperaba 'activo')"
    if ruta == "/pedidos/limite" and datos.get("limite_pedidos") != args.limite_esperado:
        return f"límite {datos.get('limite_pedidos')} (se esperaba {args.limite_esperado})"
    return None


registros = []
for i in range(args.solicitudes):
    ruta = RUTAS[i % 2]
    inicio = time.perf_counter()
    try:
        with urlopen(args.url.rstrip("/") + ruta, timeout=3) as r:
            estado, datos = r.status, json.load(r)
    except HTTPError as e:
        estado, datos = e.code, {}
    except Exception as e:  # sin respuesta: conexión rechazada, timeout, JSON inválido...
        estado, datos = 0, {"_excepcion": str(e)}
    latencia = (time.perf_counter() - inicio) * 1000
    error = validar(ruta, estado, datos) if estado else f"sin respuesta: {datos['_excepcion']}"
    if error:
        print(f"Error en {ruta}: {error}")
    registros.append({"ruta": ruta, "http": estado, "latencia_ms": latencia, "error": error,
                      "limite": datos.get("limite_pedidos")})


def p90(valores):
    ordenadas = sorted(valores)
    return ordenadas[math.ceil(len(ordenadas) * 0.9) - 1]  # rango más próximo, como en clase


salud = [r for r in registros if r["ruta"] == "/salud"]
limite = [r for r in registros if r["ruta"] == "/pedidos/limite"]
errores = sum(1 for r in registros if r["error"])
tasa = errores / len(registros) * 100
latencia_p90 = p90([r["latencia_ms"] for r in registros])

indicadores = {
    "disponibilidad_salud": {
        "valor": f"{sum(r['http'] == 200 for r in salud)}/{len(salud)} HTTP 200",
        "criterio": "HTTP 200",
        "cumple": all(r["http"] == 200 for r in salud),
    },
    "funcionalidad_limite": {
        "valor": "límites observados: " + ", ".join(sorted({str(r["limite"]) for r in limite})),
        "criterio": f"límite = {args.limite_esperado}",
        "cumple": all(r["error"] is None for r in limite),
    },
    "tasa_errores": {
        "valor": f"{tasa:.1f} % ({errores}/{len(registros)})",
        "criterio": f"<= {args.max_errores_pct:g} %",
        "cumple": tasa <= args.max_errores_pct,
    },
    "latencia_p90": {
        "valor": f"{latencia_p90:.2f} ms",
        "criterio": f"<= {args.max_p90_ms:g} ms",
        "cumple": latencia_p90 <= args.max_p90_ms,
    },
}
aceptada = all(i["cumple"] for i in indicadores.values())

resultado = {
    "escenario": args.escenario,
    "url": args.url,
    "solicitudes": len(registros),
    "solicitudes_por_ruta": {ruta: sum(r["ruta"] == ruta for r in registros) for ruta in RUTAS},
    "errores": errores,
    "tasa_errores_pct": round(tasa, 2),
    "latencia_p90_ms": round(latencia_p90, 2),
    "latencia_max_ms": round(max(r["latencia_ms"] for r in registros), 2),
    "indicadores": indicadores,
    "decision": "ACEPTADA" if aceptada else "RECHAZADA",
}
print(json.dumps(resultado, indent=2, ensure_ascii=False))

if args.salida_json:
    with open(args.salida_json, "w", encoding="utf-8") as f:
        json.dump({**resultado, "detalle": registros}, f, indent=2, ensure_ascii=False)

if args.salida_md:
    filas = "\n".join(
        f"| {nombre.replace('_', ' ')} | {i['valor']} | {i['criterio']} | {'✅' if i['cumple'] else '❌'} |"
        for nombre, i in indicadores.items()
    )
    with open(args.salida_md, "w", encoding="utf-8") as f:
        f.write(
            f"### Control operativo — {args.escenario}: **{resultado['decision']}**\n\n"
            f"{len(registros)} solicitudes ({len(salud)} a /salud y {len(limite)} a /pedidos/limite) contra `{args.url}`\n\n"
            f"| Indicador | Valor real | Criterio | Cumple |\n|---|---|---|---|\n{filas}\n"
        )

exit(0 if aceptada else 1)
