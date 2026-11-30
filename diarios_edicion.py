"""Edición de la precarga temporal de diarios; no modifica el Excel ni transmite."""
import hashlib
import json
import math
import re
from datetime import datetime

from flask import jsonify, request, session
from redis.exceptions import WatchError

CAMPOS = ("CODIGO", "DESCRIPCION", "EAN", "departamento", "dep", "Normal", "Oferta", "desde", "hasta", "sucursales", "cenefa")


def version(data):
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def validar_filas(filas, originales):
    if not isinstance(filas, list) or len(filas) != len(originales) or not filas:
        raise ValueError("Debe conservar la cantidad de registros de la hoja.")
    resultado = []
    for numero, fila in enumerate(filas, 1):
        if not isinstance(fila, dict) or set(fila) != set(CAMPOS):
            raise ValueError(f"Fila {numero}: las columnas no son válidas.")
        row = {}
        for campo in CAMPOS:
            valor = fila[campo]
            if valor is None:
                valor = ""
            if not isinstance(valor, (str, int, float)) or isinstance(valor, bool):
                raise ValueError(f"Fila {numero}: valor inválido en {campo}.")
            row[campo] = str(valor).strip()
            if len(row[campo]) > 2000:
                raise ValueError(f"Fila {numero}: el campo {campo} es demasiado largo.")
        if not re.fullmatch(r"[0-9]+", row["CODIGO"]) or int(row["CODIGO"]) <= 0:
            raise ValueError(f"Fila {numero}: el código debe ser un número entero positivo.")
        if not row["DESCRIPCION"] or not row["cenefa"]:
            raise ValueError(f"Fila {numero}: complete descripción y cenefa.")
        if row["EAN"] and not re.fullmatch(r"[0-9]+", row["EAN"]):
            raise ValueError(f"Fila {numero}: el EAN debe contener solo números.")
        for campo in ("Normal", "Oferta"):
            precio = row[campo]
            if "," in precio:
                precio = precio.replace(".", "").replace(",", ".")
            try:
                precio = float(precio)
            except (ValueError, OverflowError):
                raise ValueError(f"Fila {numero}: ingrese un precio válido en {campo}.") from None
            if not math.isfinite(precio) or precio < 0:
                raise ValueError(f"Fila {numero}: {campo} debe ser un precio mayor o igual a cero.")
            row[campo] = precio
        fechas = []
        for campo in ("desde", "hasta"):
            try:
                fecha = datetime.strptime(row[campo], "%d/%m/%Y")
            except ValueError:
                raise ValueError(f"Fila {numero}: ingrese {campo} con formato DD/MM/AAAA.") from None
            fechas.append(fecha)
            row[campo] = fecha.strftime("%d/%m/%Y")
        if fechas[0] > fechas[1]:
            raise ValueError(f"Fila {numero}: la fecha desde no puede ser posterior a hasta.")
        sucursales = [v.strip().upper() for v in row["sucursales"].split(",") if v.strip()]
        if not sucursales or any(not re.fullmatch(r"(?:CO|MA)[0-9]{2}", v) for v in sucursales):
            raise ValueError(f"Fila {numero}: ingrese sucursales como CO01,CO02,MA02.")
        row["sucursales"] = ",".join(dict.fromkeys(sucursales))
        resultado.append(row)
    return resultado


def editar_hoja(redis_client, hoja):
    if not session.get("usuario_id"):
        return jsonify(error="La sesión venció. Ingrese nuevamente al sistema."), 401
    cache_id = request.args.get("cache_id", "")
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", cache_id):
        return jsonify(error="La precarga no es válida. Vuelva a cargar el archivo."), 400
    clave = f"diario:{cache_id}:{hoja}"
    estado = f"diario_estado:{cache_id}:{hoja}"
    with redis_client.pipeline() as pipe:
        try:
            pipe.watch(clave, estado)
            data = pipe.get(clave)
            if not data:
                return jsonify(error="La precarga venció. Vuelva a cargar el archivo."), 404
            valor_estado = pipe.get(estado)
            if isinstance(valor_estado, bytes):
                valor_estado = valor_estado.decode("utf-8")
            if str(valor_estado or "").strip().lower() == "transmitida":
                return jsonify(error="La hoja ya fue transmitida y no puede editarse."), 409
            actuales = json.loads(data)
            if request.method == "GET":
                return jsonify(filas=actuales, columnas=CAMPOS, version=version(data))
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict):
                return jsonify(error="Los cambios deben enviarse en formato JSON."), 400
            if payload.get("version") != version(data):
                return jsonify(error="La hoja cambió en otra ventana. Recargue la precarga antes de editar."), 409
            try:
                filas = validar_filas(payload.get("filas"), actuales)
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            nuevo = json.dumps(filas, ensure_ascii=False, allow_nan=False)
            pipe.multi()
            pipe.set(clave, nuevo, keepttl=True)
            pipe.execute()
            return jsonify(filas=filas, version=version(nuevo), mensaje="Cambios guardados para la transmisión.")
        except WatchError:
            return jsonify(error="La precarga cambió mientras guardaba. Intente nuevamente."), 409