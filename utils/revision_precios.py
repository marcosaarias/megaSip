"""Revisión explícita de precios elevados; no modifica los valores del lote."""
from decimal import Decimal, InvalidOperation
import hashlib
import json
import secrets
from urllib.parse import urlsplit

from flask import current_app, jsonify, render_template, request, session
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

LIMITE_REVISION = Decimal("1000000")
CAMPO_CONFIRMACION = "_confirmacion_revision_precios"
CAMPO_REVISION_PREVIA = "_revision_precios_previa"


def _numero(valor):
    try:
        numero = Decimal(str(valor).strip())
        return numero if numero.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _importe(valor):
    if valor is None:
        return ""
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def precios_sospechosos(frame):
    columnas = {str(c).strip().lower(): c for c in frame.columns}
    codigo = next((columnas[k] for k in ("codigo", "troquel") if k in columnas), None)
    afectados = []
    for indice, (_, row) in enumerate(frame.iterrows(), 1):
        codigo_valor = row[codigo] if codigo else indice
        codigo_texto = str(codigo_valor)
        if not isinstance(codigo_valor, str):
            numero_codigo = _numero(codigo_valor)
            if numero_codigo is not None and numero_codigo == numero_codigo.to_integral_value():
                codigo_texto = str(int(numero_codigo))
        precios = {campo: _numero(row[columnas[campo]]) if campo in columnas else None
                   for campo in ("normal", "oferta")}
        base = {"fila": indice, "codigo": codigo_texto,
                "normal": _importe(precios["normal"]), "oferta": _importe(precios["oferta"])}
        aviso_oferta = None
        for campo, valor in precios.items():
            if valor is not None and valor > LIMITE_REVISION and valor == valor.to_integral_value():
                aviso = dict(base, campo=campo.capitalize(), importe=_importe(valor),
                             motivos=["importe_elevado"], detalle=campo.capitalize() + " superior al l\u00edmite de revisi\u00f3n de $1.000.000,00.")
                afectados.append(aviso)
                if campo == "oferta":
                    aviso_oferta = aviso
        normal, oferta = precios["normal"], precios["oferta"]
        if normal is not None and oferta is not None and oferta > normal:
            detalle = "Oferta superior al precio Normal."
            if aviso_oferta is not None:
                aviso_oferta["motivos"].append("oferta_superior")
                aviso_oferta["detalle"] += " " + detalle
            else:
                afectados.append(dict(base, campo="Oferta", importe=_importe(oferta),
                                      motivos=["oferta_superior"], detalle=detalle))
    return afectados


def mensaje_revision(afectados):
    motivos = {motivo for item in afectados for motivo in item["motivos"]}
    if motivos == {"oferta_superior"}:
        return ("Precio de oferta posiblemente incorrecto",
                "El precio de oferta supera al precio normal. Verific\u00e1 los importes antes de transmitir.")
    if motivos == {"importe_elevado"}:
        return ("Precio posiblemente inconsistente",
                "Se detectaron precios enteros superiores al l\u00edmite de revisi\u00f3n de $1.000.000,00. Verific\u00e1 los separadores decimales del archivo antes de transmitir.")
    return ("Precios que requieren revisi\u00f3n",
            "Se detectaron importes elevados y ofertas superiores al precio normal. Verific\u00e1 los importes y los separadores decimales antes de transmitir.")


def revisar_precios_transmision(frame, contexto=None):
    """Devuelve una respuesta de revisión o None si puede continuar el flujo normal."""
    afectados = precios_sospechosos(frame)
    revision_previa = request.form.get(CAMPO_REVISION_PREVIA) == "1"
    if not afectados:
        return jsonify(afectados=[], token=None) if revision_previa else None
    owner = session.setdefault("revision_precios_owner", secrets.token_urlsafe(24))
    campos = [(k, v) for k, v in request.form.items(multi=True)
              if k not in (CAMPO_CONFIRMACION, CAMPO_REVISION_PREVIA)]
    contenido = {
        "ruta": request.path, "owner": owner, "usuario": session.get("usuario_id"),
        "columnas": list(map(str, frame.columns)),
        "filas": [[str(v) for v in row] for row in frame.itertuples(index=False, name=None)],
        "formulario": sorted(campos), "contexto": contexto,
    }
    digest = hashlib.sha256(json.dumps(contenido, sort_keys=True, default=str).encode()).hexdigest()
    serializer = URLSafeTimedSerializer(current_app.secret_key, salt="revision-precios-v2")
    titulo, descripcion = mensaje_revision(afectados)
    if revision_previa:
        return jsonify(afectados=afectados, token=serializer.dumps(digest), titulo=titulo, descripcion=descripcion)
    token = request.form.get(CAMPO_CONFIRMACION, "")
    if token:
        try:
            if serializer.loads(token, max_age=1800) == digest:
                return None
        except (BadSignature, SignatureExpired):
            pass  # Si cambió el lote o venció el aviso, requiere una confirmación nueva.
    anterior = urlsplit(request.referrer or "")
    volver = anterior.path + ("?" + anterior.query if anterior.query else "") if anterior.netloc == request.host and not anterior.path.startswith("//") else "/"
    return render_template("revision_precios.html", afectados=afectados, campos=campos,
                           accion=request.path, volver=volver, campo_confirmacion=CAMPO_CONFIRMACION,
                           token=serializer.dumps(digest), titulo_revision=titulo, descripcion_revision=descripcion), 409
