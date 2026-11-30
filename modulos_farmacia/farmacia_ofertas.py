"""Carga, revisión y transmisión de ofertas de Farmacia por tipo de cenefa."""
from utils.revision_precios import revisar_precios_transmision
from datetime import date
import hmac
import json
import math
import secrets
import uuid

import pandas as pd
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for

from farmacia_folder import redis_client, guardar_farmacia_folder_en_db
from modulos_farmacia.farmacia_diarios import normalizar_columnas, generar_preview
from modulos_farmacia.farmacia_logs import registrar_evento_farmacia
from modulos_farmacia.tipos_cenefa import TIPOS_OFERTA_FARMACIA
from modulos_farmacia.destinos import FARMACIAS, farmacias_del_formulario, validar_farmacias

farmacia_ofertas_bp = Blueprint("farmacia_ofertas", __name__, url_prefix="/farmacia/cenefas/ofertas")
CACHE_TTL = 3600


def cache_session_key(tipo):
    return f"farmacia_ofertas_{tipo}_cache_id"


def cache_key(tipo, token):
    return f"farmacia_ofertas:{tipo}:{token}"


def propietario():
    return str(session.get("usuario_id") or session.get("usuario_nombre") or "")


def validar_fechas(desde, hasta):
    try:
        inicio, fin = date.fromisoformat(desde), date.fromisoformat(hasta)
    except (TypeError, ValueError) as error:
        raise ValueError("Debe indicar fechas de vigencia válidas.") from error
    if inicio > fin:
        raise ValueError("La fecha Desde no puede ser posterior a Hasta.")
    return inicio.isoformat(), fin.isoformat()


def cargar_preview(tipo):
    token = session.get(cache_session_key(tipo))
    raw = redis_client.get(cache_key(tipo, token)) if token else None
    if not raw:
        return token, None
    data = json.loads(raw)
    if data.get("tipo_cenefa") != tipo or data.get("propietario") != propietario():
        raise ValueError("La previsualización no corresponde al usuario o tipo de cenefa actual.")
    return token, data


def limpiar_preview(tipo):
    token = session.pop(cache_session_key(tipo), None)
    if token:
        redis_client.delete(cache_key(tipo, token))


def validar_dataframe(frame):
    original = frame.dropna(how="all")
    normalized = normalizar_columnas(original)
    if normalized.empty:
        raise ValueError("El archivo no contiene registros válidos.")
    if len(original) != len(normalized):
        raise ValueError("Hay filas sin troquel o descripción. Corrija el archivo completo antes de transmitir.")
    for index, row in normalized.iterrows():
        for field in ("normal", "oferta"):
            value = row[field]
            if value is None or not math.isfinite(float(value)) or float(value) < 0:
                raise ValueError(f"Fila {index + 2}: precio {field} inválido o ausente.")
    return normalized


@farmacia_ofertas_bp.route("/<tipo>/", methods=["GET", "POST"])
def index(tipo):
    if session.get("usuario_rol") != "adm-farmacia":
        return redirect(url_for("sistemas.login"))
    if tipo not in TIPOS_OFERTA_FARMACIA:
        abort(404)
    session.setdefault("farmacia_ofertas_csrf", secrets.token_urlsafe(32))
    titulo = TIPOS_OFERTA_FARMACIA[tipo]
    mensaje_error = None
    fecha_desde = request.form.get("fecha_desde", "").strip()
    fecha_hasta = request.form.get("fecha_hasta", "").strip()
    grupo_farmacias = request.form.get("grupo_farmacias", "total_empresa")
    seleccionadas = request.form.getlist("farmacias")
    if request.method == "POST":
        expected = session["farmacia_ofertas_csrf"]
        received = request.form.get("csrf_token", "")
        if not hmac.compare_digest(expected.encode(), received.encode()):
            abort(400, "El formulario venció. Actualice la página antes de continuar.")
        accion = request.form.get("accion", "").strip().lower()
        if accion == "procesar":
            token = None
            archivo = request.files.get("archivo")
            try:
                limpiar_preview(tipo)
                fecha_desde, fecha_hasta = validar_fechas(fecha_desde, fecha_hasta)
                grupo_farmacias, seleccionadas = farmacias_del_formulario(request.form)
                if not archivo or not archivo.filename:
                    raise ValueError("Debe seleccionar un archivo Excel.")
                if not archivo.filename.lower().endswith((".xlsx", ".xls")):
                    raise ValueError("Seleccione un archivo .xlsx o .xls.")
                frame = validar_dataframe(pd.read_excel(archivo, dtype=object))
                token = str(uuid.uuid4())
                data = {"registros": frame.to_dict(orient="records"), "fecha_desde": fecha_desde,
                        "fecha_hasta": fecha_hasta, "archivo": archivo.filename,
                        "tipo_cenefa": tipo, "propietario": propietario(),
                        "grupo_farmacias": grupo_farmacias, "sucursales_destino": seleccionadas}
                redis_client.setex(cache_key(tipo, token), CACHE_TTL,
                                   json.dumps(data, ensure_ascii=False, allow_nan=False))
                session[cache_session_key(tipo)] = token
                registrar_evento_farmacia(tipo, "procesar", "exitoso", archivo=archivo.filename,
                    cache_id=token, total_registros=len(frame), fecha_desde=fecha_desde, fecha_hasta=fecha_hasta,
                    detalle="Farmacias: " + ", ".join(seleccionadas))
                flash(f"Se procesaron correctamente {len(frame)} registros de {titulo}.", "success")
                return redirect(url_for("farmacia_ofertas.index", tipo=tipo))
            except Exception as error:
                current_app.logger.exception("Error procesando ofertas de Farmacia: %s", tipo)
                registrar_evento_farmacia(tipo, "procesar", "error", archivo=archivo.filename if archivo else None,
                    cache_id=token, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta, error=str(error))
                mensaje_error = str(error)
        elif accion == "transmitir":
            token = session.get(cache_session_key(tipo))
            lock = cache_key(tipo, token) + ":transmitir" if token else None
            acquired = False
            data = None
            lote = None
            committed = False
            try:
                if not token:
                    raise ValueError("No existen datos procesados para transmitir.")
                acquired = bool(redis_client.set(lock, "1", nx=True, ex=300))
                if not acquired:
                    flash("La transmisión de este archivo ya está en curso.", "warning")
                    return redirect(url_for("farmacia_ofertas.index", tipo=tipo))
                _, data = cargar_preview(tipo)
                if not data or not data.get("registros"):
                    raise ValueError("La previsualización expiró. Vuelva a procesar el archivo.")
                if "sucursales_destino" not in data:
                    raise ValueError("Vuelva a procesar el archivo para confirmar las farmacias destinatarias.")
                seleccionadas = validar_farmacias(data["sucursales_destino"])
                fecha_desde, fecha_hasta = validar_fechas(data.get("fecha_desde"), data.get("fecha_hasta"))
                frame = validar_dataframe(pd.DataFrame(data["registros"]))
                revision_precios = revisar_precios_transmision(frame, contexto=[fecha_desde, fecha_hasta, seleccionadas])
                if revision_precios is not None:
                    return revision_precios

                lote = str(uuid.uuid4())
                guardar_farmacia_folder_en_db(frame, usuario=session.get("usuario_nombre", "sistema"),
                    lote_carga=lote, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta,
                    tipo_cenefa=tipo, reemplazar=True, sucursales_destino=seleccionadas)
                committed = True
                registrar_evento_farmacia(tipo, "transmitir", "exitoso", archivo=data.get("archivo"),
                    cache_id=token, lote_carga=lote, total_registros=len(frame),
                    fecha_desde=fecha_desde, fecha_hasta=fecha_hasta,
                    detalle="Farmacias: " + ", ".join(seleccionadas))
                # Consume the session first so a Redis cleanup failure cannot let
                # the same browser re-submit a successfully committed batch.
                session.pop(cache_session_key(tipo), None)
                redis_client.delete(cache_key(tipo, token))
                flash(f"Se transmitieron correctamente {len(frame)} registros de {titulo} a {', '.join(seleccionadas)}.", "success")
            except Exception as error:
                current_app.logger.exception("Error transmitiendo ofertas de Farmacia: %s", tipo)
                if not committed:
                    registrar_evento_farmacia(tipo, "transmitir", "error", cache_id=token, lote_carga=lote,
                        archivo=data.get("archivo") if data else None, error=str(error))
                    flash(f"No se transmitió el archivo: {error}", "danger")
                else:
                    flash("La transmisión se guardó correctamente. No es necesario repetirla.", "success")
            finally:
                if acquired:
                    try:
                        redis_client.delete(lock)
                    except Exception:
                        current_app.logger.exception("No se pudo limpiar el bloqueo de transmisión de Farmacia")
            return redirect(url_for("farmacia_ofertas.index", tipo=tipo))
        else:
            abort(400, "Acción inválida.")
    data = None
    try:
        _, data = cargar_preview(tipo)
    except Exception as error:
        current_app.logger.exception("No se pudo recuperar la previsualización de Farmacia")
        mensaje_error = mensaje_error or str(error)
    return render_template("farmacia/ofertas.html", tipo=tipo, titulo=titulo, mensaje_error=mensaje_error,
        farmacias=FARMACIAS,
        grupo_farmacias=data.get("grupo_farmacias", "total_empresa") if data else grupo_farmacias,
        seleccionadas=data.get("sucursales_destino", []) if data else seleccionadas,
        destinos_preview=data.get("sucursales_destino", []) if data else [],
        fecha_desde=data["fecha_desde"] if data else fecha_desde,
        fecha_hasta=data["fecha_hasta"] if data else fecha_hasta,
        archivo=data.get("archivo") if data else None,
        total_registros=len(data["registros"]) if data else 0,
        preview=generar_preview(pd.DataFrame(data["registros"]), columnas_adicionales={
            "Farmacias": ", ".join(data.get("sucursales_destino", [])) or "Pendiente de confirmar"
        }) if data else None)
