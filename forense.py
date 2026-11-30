import argparse
import csv
import hashlib
import json
import re
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path("/datos/comercio.sqlite3")
EVIDENCIA = Path("/evidencia")
DIA = datetime(2026, 11, 30, tzinfo=timezone.utc)
TOTAL = 5000
LOTE = "lote-0900"
ARCHIVOS = ("pedidos.csv", "pagos.csv", "eventos.csv", "captura.json")
ESTADO_PAGO = "requires_payment_method"


class ErrorDeCaso(Exception):
    pass


def utc(fecha):
    return fecha.isoformat(timespec="seconds").replace("+00:00", "Z")


def ahora():
    return utc(datetime.now(timezone.utc))


def registrar(db, pedido, tipo, detalle):
    db.execute(
        "INSERT INTO eventos VALUES (?, ?, ?, ?)", (pedido, ahora(), tipo, detalle)
    )


def iniciar(db, _args):
    if db.execute("SELECT count(*) FROM pedidos").fetchone()[0]:
        print(f"Datos del caso ya disponibles: {TOTAL} pedidos.")
        return

    pedidos, pagos, eventos = [], [], []
    for numero in range(1, TOTAL + 1):
        fecha = utc(DIA + timedelta(seconds=(numero - 1) * 17))
        afectado = 1907 <= numero < 1919
        id_pedido = {1907: "LAB-101", 1919: "LAB-102"}.get(numero, f"PED-{numero:05}")
        id_pago = "pi_demo_101" if numero == 1907 else f"pi_demo_{numero:05}"
        importe = 4990 if id_pedido == "LAB-101" else 1099 + numero * 237 % 42000
        confirmado = not afectado and numero % 29 != 0
        pagado = confirmado or afectado
        lote = LOTE if afectado else None
        pedidos.append(
            (id_pedido, id_pago, fecha, importe, "USD", "pagado" if pagado else "pendiente",
             "en_cola" if pagado else "pendiente_pago", lote)
        )
        pagos.append(
            (id_pago, fecha, importe, "USD", "succeeded" if confirmado else ESTADO_PAGO)
        )
        evento = "importacion_historica" if afectado else "registro_de_pedido"
        eventos.append((id_pedido, fecha, evento, lote or "flujo_normal"))

    db.executemany("INSERT INTO pedidos VALUES (?, ?, ?, ?, ?, ?, ?, ?)", pedidos)
    db.executemany("INSERT INTO pagos VALUES (?, ?, ?, ?, ?)", pagos)
    db.executemany("INSERT INTO eventos VALUES (?, ?, ?, ?)", eventos)
    db.execute("INSERT INTO lotes VALUES (?, 1)", (LOTE,))
    print(f"Caso listo: {len(pedidos)} pedidos y {len(pagos)} registros de pago sintéticos.")


def carpeta(nombre):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,59}", nombre):
        raise ErrorDeCaso("Usa un nombre de captura con letras, números, guiones o guiones bajos.")
    return EVIDENCIA / nombre


def fecha_utc(texto):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", texto):
        raise ValueError("Usa una fecha UTC con formato AAAA-MM-DDTHH:MM:SSZ.")
    return utc(datetime.fromisoformat(texto))


def guardar_csv(ruta, consulta):
    filas = consulta.fetchall()
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow([columna[0] for columna in consulta.description])
        escritor.writerows(filas)
    return len(filas)


def hashes(directorio):
    return "".join(
        f"{hashlib.sha256((directorio / nombre).read_bytes()).hexdigest()}  {nombre}\n"
        for nombre in ARCHIVOS
    )


def exportar(db, args):
    desde, hasta = fecha_utc(args.desde), fecha_utc(args.hasta)
    if desde >= hasta:
        raise ErrorDeCaso("El inicio debe ser anterior al final del intervalo.")
    destino = carpeta(args.captura)
    if destino.exists():
        raise ErrorDeCaso(f"La captura {args.captura} ya existe. Usa otro nombre.")

    with tempfile.TemporaryDirectory(prefix=".captura-", dir=EVIDENCIA) as temporal:
        temporal = Path(temporal)
        rango = (desde, hasta)
        cantidad = guardar_csv(
            temporal / "pedidos.csv",
            db.execute("SELECT * FROM pedidos WHERE creado_utc >= ? AND creado_utc < ? ORDER BY creado_utc", rango),
        )
        if cantidad == 0:
            raise ErrorDeCaso("El intervalo no contiene pedidos.")
        guardar_csv(
            temporal / "pagos.csv",
            db.execute("SELECT * FROM pagos WHERE registrado_utc >= ? AND registrado_utc < ? ORDER BY registrado_utc", rango),
        )
        guardar_csv(
            temporal / "eventos.csv",
            db.execute("SELECT * FROM eventos WHERE hora_utc >= ? AND hora_utc < ? ORDER BY hora_utc", rango),
        )
        metadata = {"desde": desde, "hasta_exclusivo": hasta, "capturado_utc": ahora(), "pedidos": cantidad}
        (temporal / "captura.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        (temporal / "SHA256SUMS").write_text(hashes(temporal), encoding="utf-8")
        temporal.chmod(0o755)
        temporal.rename(destino)
    print(f"Captura {args.captura}: {cantidad} pedidos. Evidencia en evidencia/{args.captura}/.")


def verificar_archivos(captura):
    directorio = carpeta(captura)
    if (directorio / "SHA256SUMS").read_text(encoding="utf-8") != hashes(directorio):
        raise ErrorDeCaso(f"Falló SHA-256 para {captura}. Conserva la captura y revisa sus archivos.")
    return directorio


def leer_csv(directorio, nombre):
    with (directorio / nombre).open(encoding="utf-8", newline="") as archivo:
        return list(csv.DictReader(archivo))


def discrepancias(captura):
    directorio = verificar_archivos(captura)
    pedidos = leer_csv(directorio, "pedidos.csv")
    pagos = {pago["pago_id"]: pago for pago in leer_csv(directorio, "pagos.csv")}
    eventos = {evento["pedido_id"]: evento for evento in leer_csv(directorio, "eventos.csv")}
    hallazgos = []
    for pedido in pedidos:
        if pedido["estado_pago"] != "pagado":
            continue
        pago = pagos.get(pedido["pago_id"])
        if pago is None:
            motivo = "pago_ausente_en_exportacion"
        elif pago["estado"] != "succeeded":
            motivo = pago["estado"]
        elif any(pedido[campo] != pago[campo] for campo in ("importe_centavos", "moneda")):
            motivo = "importe_o_moneda_distintos"
        else:
            continue
        hallazgos.append((pedido, motivo, eventos.get(pedido["id"], {}).get("tipo", "sin_evento")))
    return len(pedidos), hallazgos


def analizar(_db, args):
    cantidad, hallazgos = discrepancias(args.captura)
    print(f"Pedidos analizados: {cantidad}. Discrepancias: {len(hallazgos)}.")
    for pedido, motivo, origen in hallazgos:
        print(
            f'{pedido["creado_utc"]} {pedido["id"]} {pedido["pago_id"]} '
            f'local=pagado proveedor={motivo} origen={origen} lote={pedido["lote"] or "-"}'
        )


def contener(db, args):
    _, hallazgos = discrepancias(args.captura)
    retenidos = 0
    for pedido, _, _ in hallazgos:
        cambio = db.execute(
            """UPDATE pedidos SET estado_despacho = 'retenido'
               WHERE id = ? AND pago_id = ? AND estado_pago = 'pagado'
                 AND estado_despacho = 'en_cola'
                 AND NOT EXISTS (
                     SELECT 1 FROM pagos q WHERE q.pago_id = pedidos.pago_id
                       AND q.estado = 'succeeded' AND q.importe_centavos = pedidos.importe_centavos
                       AND q.moneda = pedidos.moneda
                 )""",
            (pedido["id"], pedido["pago_id"]),
        ).rowcount
        if cambio:
            registrar(db, pedido["id"], "contencion", "despacho_retenido")
            retenidos += cambio
    print(f"Pedidos retenidos en esta ejecución: {retenidos}.")


def erradicar(db, _args):
    activo = db.execute("SELECT activo FROM lotes WHERE id = ?", (LOTE,)).fetchone()["activo"]
    if not activo:
        print(f"{LOTE} ya está deshabilitado.")
        return

    pedidos = db.execute(
        """SELECT p.id, p.estado_despacho, q.estado
           FROM pedidos p JOIN pagos q USING (pago_id) WHERE p.lote = ? ORDER BY p.id""",
        (LOTE,),
    ).fetchall()
    if any(p["estado_despacho"] != "retenido" for p in pedidos):
        raise ErrorDeCaso(f"Contén todo el {LOTE} antes de corregir los pedidos.")
    if any(p["estado"] != ESTADO_PAGO for p in pedidos):
        raise ErrorDeCaso("Revisa los estados del proveedor antes de aplicar esta corrección.")

    db.execute("UPDATE lotes SET activo = 0 WHERE id = ?", (LOTE,))
    db.execute("UPDATE pedidos SET estado_pago = 'pendiente' WHERE lote = ?", (LOTE,))
    for pedido in pedidos:
        registrar(db, pedido["id"], "erradicacion", f"{LOTE}_deshabilitado_estado_corregido")
    print(f"{LOTE} deshabilitado. Pedidos corregidos a pendiente: {len(pedidos)}.")


def recuperar(db, args):
    verificar_archivos(args.captura)
    activo = db.execute("SELECT activo FROM lotes WHERE id = ?", (LOTE,)).fetchone()["activo"]
    if activo:
        raise ErrorDeCaso(f"Deshabilita {LOTE} y corrige los pedidos antes de recuperar.")

    pedidos = db.execute(
        """SELECT p.id FROM pedidos p JOIN pagos q USING (pago_id)
           WHERE p.lote = ? AND p.estado_despacho = 'retenido'
             AND p.estado_pago = 'pendiente' AND q.estado = ?
             AND p.importe_centavos = q.importe_centavos AND p.moneda = q.moneda""",
        (LOTE, ESTADO_PAGO),
    ).fetchall()
    for pedido in pedidos:
        db.execute("UPDATE pedidos SET estado_despacho = 'pendiente_pago' WHERE id = ?", (pedido["id"],))
        registrar(db, pedido["id"], "recuperacion", "conciliado_pendiente_pago")
    pendientes = db.execute(
        "SELECT count(*) FROM pedidos WHERE lote = ? AND estado_despacho = 'retenido'", (LOTE,)
    ).fetchone()[0]
    print(f"SHA-256: OK. Conciliados como pendientes de pago: {len(pedidos)}. Retenidos sin resolver: {pendientes}.")


def consultar_pedido(db, id_pedido):
    fila = db.execute(
        """SELECT p.*, q.estado AS proveedor, q.importe_centavos AS importe_proveedor,
                  q.moneda AS moneda_proveedor
           FROM pedidos p JOIN pagos q USING (pago_id) WHERE p.id = ?""",
        (id_pedido,),
    ).fetchone()
    if fila is None:
        raise ErrorDeCaso(f"Pedido desconocido: {id_pedido}.")
    return fila


def pedido(db, args):
    fila = consultar_pedido(db, args.id_pedido)
    print(
        f'{fila["id"]} {fila["pago_id"]} local={fila["estado_pago"]} '
        f'proveedor={fila["proveedor"]} despacho={fila["estado_despacho"]}'
    )
    for evento in db.execute(
        "SELECT hora_utc, tipo, detalle FROM eventos WHERE pedido_id = ? ORDER BY hora_utc, rowid",
        (args.id_pedido,),
    ):
        print(" ".join(evento))


def despachar(db, args):
    fila = consultar_pedido(db, args.id_pedido)
    if fila["estado_despacho"] == "despachado":
        print(f'{fila["id"]} ya está despachado. Entregas adicionales: 0.')
        return
    if (
        fila["estado_despacho"] != "en_cola"
        or fila["estado_pago"] != "pagado"
        or fila["proveedor"] != "succeeded"
        or fila["importe_centavos"] != fila["importe_proveedor"]
        or fila["moneda"] != fila["moneda_proveedor"]
    ):
        raise ErrorDeCaso(f'{fila["id"]} retenido por el control de despacho. Entregas: 0.')
    db.execute("UPDATE pedidos SET estado_despacho = 'despachado' WHERE id = ?", (args.id_pedido,))
    registrar(db, args.id_pedido, "despacho", "entrega_registrada")
    print(f'{fila["id"]} despachado. Entregas registradas: 1.')


def verificar(_db, args):
    verificar_archivos(args.captura)
    print(f"{args.captura}: SHA-256 OK.")


def crear_tablas(db):
    db.execute("""CREATE TABLE IF NOT EXISTS pedidos (
        id TEXT PRIMARY KEY, pago_id TEXT UNIQUE, creado_utc TEXT, importe_centavos INTEGER,
        moneda TEXT, estado_pago TEXT, estado_despacho TEXT, lote TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS pagos (
        pago_id TEXT PRIMARY KEY, registrado_utc TEXT, importe_centavos INTEGER, moneda TEXT, estado TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS eventos (
        pedido_id TEXT, hora_utc TEXT, tipo TEXT, detalle TEXT
    )""")
    db.execute("CREATE TABLE IF NOT EXISTS lotes (id TEXT PRIMARY KEY, activo INTEGER NOT NULL)")


def main():
    parser = argparse.ArgumentParser(description="Ejercicio forense con pagos sintéticos.")
    subcomandos = parser.add_subparsers(dest="comando", required=True)
    for accion in (iniciar, exportar, analizar, contener, erradicar, recuperar, pedido, despachar, verificar):
        comando = subcomandos.add_parser(accion.__name__)
        comando.set_defaults(accion=accion)
        if accion in (exportar, analizar, contener, recuperar, verificar):
            comando.add_argument("captura")
        if accion is exportar:
            comando.add_argument("--desde", required=True)
            comando.add_argument("--hasta", required=True)
        if accion in (pedido, despachar):
            comando.add_argument("id_pedido")

    args = parser.parse_args()
    try:
        if args.accion in (analizar, verificar):
            args.accion(None, args)
            return 0
        if args.accion is not iniciar and not BASE.is_file():
            raise ErrorDeCaso("Ejecuta iniciar para preparar los datos del caso.")
        with sqlite3.connect(BASE, timeout=15) as db:
            db.row_factory = sqlite3.Row
            escritura = args.accion in (iniciar, contener, erradicar, recuperar, despachar)
            db.execute("BEGIN IMMEDIATE" if escritura else "BEGIN")
            if args.accion is iniciar:
                crear_tablas(db)
            args.accion(db, args)
        return 0
    except (ErrorDeCaso, OSError, ValueError, sqlite3.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
