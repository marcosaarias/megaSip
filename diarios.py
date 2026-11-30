from utils.revision_precios import revisar_precios_transmision
import re
import uuid
import traceback
import pandas as pd
from io import StringIO
from flask import session
import io


from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file

from compras import (
    redis_client,
    ALIAS,
    completar_ean,
    completar_departamento,
    completar_dep,
    normalizar_texto,
    guardar_cenefas_en_db
)


diarios_bp = Blueprint("diarios", __name__, url_prefix="/compras/diario")


@diarios_bp.route("/editar/<hoja>", methods=["GET", "POST"])
def editar_diario(hoja):
    from diarios_edicion import editar_hoja
    return editar_hoja(redis_client, hoja)



def formatear_moneda(valor):
    try:
        if valor == "" or pd.isna(valor):
            return ""

        valor_str = str(valor).replace(",", "").strip()

        num = float(valor_str)

        num_formateado = "{:,.2f}".format(num)
        return num_formateado.replace(",", "X").replace(".", ",").replace("X", ".")

    except (ValueError, TypeError):
        return valor


def limpiar_precio(valor):
    if pd.isna(valor):
        return None

    valor = str(valor).strip()

    if valor.lower() in ["", "none", "nan"]:
        return None

    if "," in valor and "." in valor:
        valor = valor.replace(".", "").replace(",", ".")
    elif "," in valor:
        valor = valor.replace(",", ".")

    try:
        return float(valor)
    except:
        return None

def detectar_sucursales(nombre_hoja):
    hoja = normalizar_texto(nombre_hoja)

    if "jujuy" in hoja and "salta" in hoja:
        return "CO01,CO02,CO04,CO05,CO06,CO07,CO08,CO09,CO10,CO11,CO12,CO14,CO15,CO16,CO17,CO18,CO19,CO20,CO21,CO22,CO23,CO28,CO29,MA02"

    if "jujuy" in hoja:
        if "mayorista" in hoja:
            return "CO05,CO12,CO15,MA02"
        return "CO01,CO02,CO04,CO05,CO06,CO07,CO08,CO10,CO11,CO12,CO14,CO15,CO16,CO17,CO19,CO20,CO22,CO28,MA02"

    if "salta" in hoja:
        if "mayorista" in hoja:
            return "CO09,CO29,CO21"
        return "CO18,CO23,CO09,CO29,CO21"

    if "tucuman" in hoja:
        return "CO24,CO25,CO26,CO27"

    return ""


def normalizar_sucursales(valor, nombre_hoja):
    if not valor or str(valor).strip() == "":
        return detectar_sucursales(nombre_hoja)

    valor_str = str(valor).strip()

    if re.search(r"\b(CO\d+|MA\d+)\b", valor_str):
        return valor_str

    texto = normalizar_texto(valor_str)

    es_mayorista = "mayorista" in texto
    es_minorista = "minorista" in texto

    regiones = []
    if "jujuy" in texto:
        regiones.append("jujuy")
    if "salta" in texto:
        regiones.append("salta")
    if "oran" in texto:
        regiones.append("oran")
    if "tucuman" in texto:
        regiones.append("tucuman")

    if set(regiones) == {"jujuy", "salta"} and not es_mayorista and not es_minorista:
        return "CO01,CO02,CO04,CO05,CO06,CO07,CO08,CO09,CO10,CO11,CO12,CO14,CO15,CO16,CO17,CO18,CO19,CO20,CO21,CO22,CO23,CO28,CO29,MA02"

    if set(regiones) == {"jujuy", "salta", "tucuman"}:
        return "CO01,CO02,CO04,CO05,CO06,CO07,CO08,CO09,CO10,CO11,CO12,CO14,CO15,CO16,CO17,CO18,CO19,CO20,CO21,CO22,CO23,CO24,CO25,CO26,CO27,CO28,CO29,MA02"

    resultado = []

    for region in regiones:
        if region == "tucuman":
            resultado.append("CO24,CO25,CO26,CO27")
            continue

        if region == "oran":
            resultado.append("CO21")
            continue

        if es_mayorista and not es_minorista:
            if region == "jujuy":
                resultado.append("CO05,CO12,CO15,MA02")
            elif region == "salta":
                resultado.append("CO09,CO29,CO21")

        elif es_minorista and not es_mayorista:
            if region == "jujuy":
                resultado.append("CO01,CO02,CO04,CO06,CO07,CO08,CO10,CO11,CO14,CO16,CO17,CO19,CO20,CO22,CO28")
            elif region == "salta":
                resultado.append("CO18,CO23")

        else:
            if region == "jujuy":
                resultado.append("CO01,CO02,CO04,CO05,CO06,CO07,CO08,CO10,CO11,CO12,CO14,CO15,CO16,CO17,CO19,CO20,CO22,CO28,MA02")
            elif region == "salta":
                resultado.append("CO18,CO23,CO09,CO29,CO21")

    if resultado:
        codigos = ",".join(resultado).split(",")
        codigos_unicos = sorted(set(c.strip() for c in codigos if c.strip()))
        return ",".join(codigos_unicos)

    return detectar_sucursales(nombre_hoja)


@diarios_bp.route("/", methods=["GET", "POST"])
def diario():
    preview = {}
    total_registros = {}
    hojas_orden = []
    cache_id = None
    mensaje_error = None

    HEADERS_DIARIO = [
        "CODIGO", "DESCRIPCION", "EAN",
        "departamento", "dep",
        "Normal", "Oferta",
        "desde", "hasta",
        "sucursales", "cenefa"
    ]

    if request.method == "POST":

        # ================= PROCESAR ARCHIVO =================
        archivo = request.files.get("archivo")
        fecha_desde_raw = request.form.get("fecha_desde")
        fecha_hasta_raw = request.form.get("fecha_hasta")

        if archivo:
            try:
                cache_id = str(uuid.uuid4())

                f_desde = pd.to_datetime(fecha_desde_raw).strftime("%d/%m/%Y") if fecha_desde_raw else ""
                f_hasta = pd.to_datetime(fecha_hasta_raw).strftime("%d/%m/%Y") if fecha_hasta_raw else ""

                xls = pd.read_excel(archivo, sheet_name=None, header=None)

                for nombre_hoja, df in xls.items():

                    fila_header = None

                    for i, row in df.iterrows():
                        valores = [normalizar_texto(x) for x in row.values]

                        if "codigo" in valores:
                            fila_header = i
                            break

                    if fila_header is None:
                        continue

                    df = pd.read_excel(
                        archivo,
                        sheet_name=nombre_hoja,
                        header=fila_header
                    )

                    df_check = df.replace(r"^\s*$", pd.NA, regex=True)

                    if df_check.dropna(how="all").empty:
                        continue

                    #df.columns = [
                    #    normalizar_texto(col).strip()
                    #    for col in df.columns
                    #]

                    # Reconocer encabezados utilizados en los archivos Diario
                    #df = df.rename(columns={
                    #    "cenefas": "cenefa",
                    #    "cenefa": "cenefa",
                    #})

                    df.columns = [
                        normalizar_texto(col).strip()
                        for col in df.columns
                    ]

                    # ==================================================
                    # ELIMINAR COLUMNAS UTIL
                    # No son necesarias para generar cenefas
                    # ==================================================
                    df = df.loc[
                        :,
                        df.columns.astype(str).str.strip().str.lower() != "util"
                    ].copy()

                    # Reconocer encabezados utilizados en los archivos Diario
                    df = df.rename(columns={
                        "cenefas": "cenefa",
                        "cenefa": "cenefa",
                    })

                    column_mapping = {}

                    for header in HEADERS_DIARIO:
                        header_norm = normalizar_texto(header)
                        posibles = ALIAS.get(header, [])
                        posibles_norm = [normalizar_texto(p) for p in posibles]

                        for col in df.columns:
                            if col == header_norm or col in posibles_norm:
                                column_mapping[col] = header
                                break

                    df = df.rename(columns=column_mapping)

                    # ==================================================
                    # RESOLVER DUPLICADOS DE CENEFA
                    # ==================================================
                    if list(df.columns).count("cenefa") > 1:
                        columnas_cenefa = df.loc[:, df.columns == "cenefa"]

                        # Conservar el primer valor no vacío de cada fila
                        columnas_cenefa = columnas_cenefa.replace(
                            r"^\s*$", pd.NA, regex=True
                        )

                        cenefa_unificada = columnas_cenefa.bfill(axis=1).iloc[:, 0]

                        # Eliminar todas las columnas cenefa duplicadas
                        df = df.loc[:, df.columns != "cenefa"].copy()

                        # Incorporar la columna unificada
                        df["cenefa"] = cenefa_unificada

                    # Verificar que no queden encabezados duplicados
                    duplicadas = df.columns[df.columns.duplicated()].tolist()

                    if duplicadas:
                        raise ValueError(
                            f"Hoja '{nombre_hoja}': columnas duplicadas "
                            f"después del mapeo: {duplicadas}"
                        )

                    if "CODIGO" in df.columns:
                        df["CODIGO"] = (
                            df["CODIGO"]
                            .astype(str)
                            .str.strip()
                            .str.replace(".0", "", regex=False)
                            .str.lstrip("0")
                        )

                        df["CODIGO"] = pd.to_numeric(
                            df["CODIGO"],
                            errors="coerce"
                        )

                        df = df.dropna(subset=["CODIGO"])
                        df["CODIGO"] = df["CODIGO"].astype(int)


                    if df.empty:
                        continue

                    # ================================================
                    # EXCLUIR COMBO FERNET + COCA
                    # ================================================
                    CODIGO_FERNET = 2697
                    CODIGO_COCA = 99029

                    codigos = df["CODIGO"]

                    es_combo = (
                        (
                            codigos.eq(CODIGO_FERNET)
                            & (
                                codigos.shift(1).eq(CODIGO_COCA)
                                | codigos.shift(-1).eq(CODIGO_COCA)
                            )
                        )
                        |
                        (
                            codigos.eq(CODIGO_COCA)
                            & (
                                codigos.shift(1).eq(CODIGO_FERNET)
                                | codigos.shift(-1).eq(CODIGO_FERNET)
                            )
                        )
                    )

                    if es_combo.any():
                        print(
                            f"COMBO EXCLUIDO - Hoja: {nombre_hoja}",
                            df.loc[es_combo, ["CODIGO", "DESCRIPCION"]].to_string(index=False),
                            flush=True
                        )

                    df = df.loc[~es_combo].copy()

                    if df.empty:
                        continue


                    # Primero EAN, después departamento y dep
                    df = completar_ean(df)

                    for col in ["departamento", "dep"]:
                        if col in df.columns:
                            df[col] = df[col].replace(
                                ["None", "none", "nan", "NaN", None],
                                ""
                            )

                    df = completar_departamento(df)
                    df = completar_dep(df)

                    print(
                        df[["CODIGO", "EAN", "departamento", "dep"]]
                        .head(20)
                        .to_string(),
                        flush=True
                    )

                    df["desde"] = f_desde
                    df["hasta"] = f_hasta

                    # IMPORTANTE:
                    # En Diario las sucursales se determinan EXCLUSIVAMENTE
                    # por el nombre de la hoja (Jujuy / Salta / Tucuman).
                    sucursales_hoja = detectar_sucursales(nombre_hoja)

                    if not sucursales_hoja:
                        print(
                            "HOJA OMITIDA - NO SE PUDO DETERMINAR REGION:",
                            repr(nombre_hoja),
                            flush=True
                        )
                        continue

                    df["sucursales"] = sucursales_hoja

                    df = df.replace(r"^\s*$", pd.NA, regex=True).dropna(how="all")

                    if "cenefa" in df.columns:
                        df["cenefa"] = (
                            df["cenefa"]
                            .replace(r"^\s*$", pd.NA, regex=True)
                            .replace("nan", pd.NA)
                        )

                        df = df[
                            df["cenefa"].notna()
                            & (
                                ~df["cenefa"]
                                .astype(str)
                                .str.lower()
                                .str.contains("ya esta activo", na=False)
                            )
                        ]

                    if df.empty:
                        continue

                    for col in ["Normal", "Oferta"]:
                        if col in df.columns:
                            df[col] = df[col].apply(limpiar_precio)

                    # Garantizar que todas las columnas esperadas existan.
                    # Así todas las hojas se previsualizan con la misma estructura.
                    for col in HEADERS_DIARIO:
                        if col not in df.columns:
                            df[col] = ""

                    df = df[HEADERS_DIARIO]
                    df = df.fillna("")

                    redis_client.set(
                        f"diario:{cache_id}:{nombre_hoja}",
                        df.to_json(orient="records"),
                        ex=3600
                    )

                    preview[nombre_hoja] = df.to_html(
                        classes="table table-sm table-striped",
                        index=False
                    )

                    total_registros[nombre_hoja] = len(df)

                hojas_orden = list(preview.keys())

                if not preview:
                    mensaje_error = "No se encontraron hojas válidas para Diario."

            except Exception as e:
                mensaje_error = f"Error procesando diario: {repr(e)}"
                traceback.print_exc()

    return render_template(
        "diario.html",
        preview=preview,
        total_registros=total_registros,
        hojas_orden=hojas_orden,
        cache_id=cache_id,
        mensaje_error=mensaje_error
    )

@diarios_bp.route("/descargar/<hoja>")
def descargar_diario(hoja):
    cache_id = request.args.get("cache_id")

    if not cache_id:
        return "Cache inválido", 400

    data = redis_client.get(f"diario:{cache_id}:{hoja}")

    if not data:
        return "No hay datos", 404

    df = pd.read_json(StringIO(data), orient="records")

    output = io.BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Hoja1")

    output.seek(0)

    return send_file(
        output,
        download_name=f"{hoja}.xlsx",
        as_attachment=True
    )


@diarios_bp.route("/transmitir/<hoja>", methods=["POST"])
def transmitir_diario(hoja):
    cache_id = request.form.get("cache_id")

    if not cache_id:
        flash("Cache inválido", "danger")
        return redirect(url_for("diarios.diario"))

    # ==========================================================
    # NORMALIZAR VALORES RECUPERADOS DESDE REDIS
    # ==========================================================
    def normalizar_valor_redis(valor):
        if valor is None:
            return ""

        if isinstance(valor, bytes):
            valor = valor.decode("utf-8")

        return str(valor).strip().lower()

    # ==========================================================
    # RECONSTRUIR TODAS LAS HOJAS
    # ==========================================================
    def reconstruir_preview(hoja_transmitida=None):
        preview = {}
        total_registros = {}
        hojas_orden = []
        estados_hojas = {}

        patron = f"diario:{cache_id}:*"

        for key in redis_client.scan_iter(match=patron):

            if isinstance(key, bytes):
                key_str = key.decode("utf-8")
            else:
                key_str = str(key)

            # Clave esperada:
            # diario:<cache_id>:<nombre_hoja>
            partes = key_str.split(":", 2)

            if len(partes) != 3:
                continue

            nombre_hoja = partes[2]

            data_hoja = redis_client.get(key_str)

            if not data_hoja:
                continue

            df_hoja = pd.read_json(
                StringIO(data_hoja),
                orient="records"
            )

            preview[nombre_hoja] = df_hoja.to_html(
                classes="table table-sm table-striped",
                index=False
            )

            total_registros[nombre_hoja] = len(df_hoja)
            hojas_orden.append(nombre_hoja)

            # ==================================================
            # RECUPERAR ESTADO DE LA HOJA
            # ==================================================
            clave_estado = (
                f"diario_estado:{cache_id}:{nombre_hoja}"
            )

            estado = redis_client.get(clave_estado)

            estado_normalizado = normalizar_valor_redis(
                estado
            )

            transmitida = (
                estado_normalizado == "transmitida"
            )

            # Reaseguro para la hoja recién transmitida
            if (
                hoja_transmitida
                and nombre_hoja == hoja_transmitida
            ):
                transmitida = True

            estados_hojas[nombre_hoja] = transmitida

            # DEBUG TEMPORAL
            print(
                "ESTADO HOJA:",
                repr(nombre_hoja),
                "clave:",
                repr(clave_estado),
                "valor:",
                repr(estado),
                "normalizado:",
                repr(estado_normalizado),
                "hoja_transmitida:",
                repr(hoja_transmitida),
                "transmitida:",
                transmitida,
                flush=True
            )

        # ======================================================
        # MANTENER ORDEN VISUAL
        # ======================================================
        orden_preferido = {
            "jujuy": 1,
            "salta": 2,
            "tucuman": 3,
        }

        hojas_orden.sort(
            key=lambda nombre: orden_preferido.get(
                normalizar_texto(nombre),
                99
            )
        )

        return (
            preview,
            total_registros,
            hojas_orden,
            estados_hojas
        )

    # ==========================================================
    # RECUPERAR HOJA DESDE REDIS
    # ==========================================================
    clave_hoja = f"diario:{cache_id}:{hoja}"

    data = redis_client.get(clave_hoja)

    if not data:
        flash(
            f"No hay datos para transmitir en la hoja {hoja}",
            "danger"
        )
        return redirect(
            url_for("diarios.diario")
        )

    # ==========================================================
    # EVITAR DOBLE TRANSMISION
    # ==========================================================
    clave_estado_actual = (
        f"diario_estado:{cache_id}:{hoja}"
    )

    estado_actual = redis_client.get(
        clave_estado_actual
    )

    estado_actual = normalizar_valor_redis(
        estado_actual
    )

    if estado_actual == "transmitida":

        flash(
            f"La hoja {hoja} ya fue transmitida.",
            "warning"
        )

        (
            preview,
            total_registros,
            hojas_orden,
            estados_hojas
        ) = reconstruir_preview(
            hoja_transmitida=hoja
        )

        return render_template(
            "diario.html",
            preview=preview,
            total_registros=total_registros,
            hojas_orden=hojas_orden,
            estados_hojas=estados_hojas,
            cache_id=cache_id,
            mensaje_error=None
        )

    # ==========================================================
    # RECUPERAR DATAFRAME
    # ==========================================================
    df = pd.read_json(
        StringIO(data),
        orient="records"
    )

    # ==========================================================
    # COMPLETAR EAN
    # ==========================================================
    df = completar_ean(df)

    # ==========================================================
    # LIMPIAR DEPARTAMENTO / DEP
    # ==========================================================
    for col in ["departamento", "dep"]:
        if col in df.columns:
            df[col] = df[col].replace(
                [
                    "None",
                    "none",
                    "nan",
                    "NaN",
                    None
                ],
                ""
            )

    df = completar_departamento(df)
    df = completar_dep(df)

    # ==========================================================
    # LIMPIAR PRECIOS
    # ==========================================================
    for col in ["Normal", "Oferta"]:
        if col in df.columns:
            df[col] = df[col].apply(
                limpiar_precio
            )

    # ==========================================================
    # DEBUG EAN / DEPARTAMENTO
    # ==========================================================
    columnas_debug = [
        "CODIGO",
        "EAN",
        "departamento",
        "dep"
    ]

    if all(
        col in df.columns
        for col in columnas_debug
    ):
        print(
            df[columnas_debug]
            .head(20)
            .to_string(),
            flush=True
        )

    # ==========================================================
    # DEBUG SUCURSALES
    # ==========================================================
    print(
        "TRANSMITIENDO DIARIO:",
        "hoja=",
        repr(hoja),
        "sucursales=",
        (
            df["sucursales"]
            .drop_duplicates()
            .tolist()
            if "sucursales" in df.columns
            else []
        ),
        flush=True
    )

    # ==========================================================
    # DATOS DE TRANSMISION
    # ==========================================================
    usuario = session.get(
        "usuario_nombre",
        "desconocido"
    )

    tipo_cenefa = "diario"

    # ==========================================================
    # GUARDAR EN POSTGRESQL
    # ==========================================================
    print(
        "TRANSMITIENDO DIARIO:",
        "hoja=", repr(hoja),
        "registros=", len(df),
        "sucursales=",
        (
            df["sucursales"].drop_duplicates().tolist()
            if "sucursales" in df.columns
            else []
        ),
        flush=True
    )

    print("\n=== VERIFICACION ANTES DE TRANSMITIR ===", flush=True)
    print("Total registros:", len(df), flush=True)
    print(
        df[df["CODIGO"].astype(str).isin(["2697", "99029"])][
            ["CODIGO", "DESCRIPCION", "Normal", "Oferta", "cenefa"]
        ].to_string(index=False),
        flush=True
    )
    print("=====================================\n", flush=True)

    revision_precios = revisar_precios_transmision(df)
    if revision_precios is not None:
        return revision_precios

    guardar_cenefas_en_db(
        df,
        tipo_cenefa,
        usuario=usuario,
        sobrescribir=False
    )

    # ==========================================================
    # MARCAR LA HOJA COMO TRANSMITIDA
    # ==========================================================
    ttl = redis_client.ttl(
        clave_hoja
    )

    if ttl is None or ttl <= 0:
        ttl = 3600

    clave_estado = (
        f"diario_estado:{cache_id}:{hoja}"
    )

    redis_client.set(
        clave_estado,
        "transmitida",
        ex=ttl
    )

    # ==========================================================
    # VERIFICAR QUE REDIS GUARDO EL ESTADO
    # ==========================================================
    estado_guardado = redis_client.get(
        clave_estado
    )

    print(
        "ESTADO GUARDADO:",
        "hoja=",
        repr(hoja),
        "clave=",
        repr(clave_estado),
        "valor=",
        repr(estado_guardado),
        flush=True
    )

    # ==========================================================
    # RECONSTRUIR TODAS LAS HOJAS
    # ==========================================================
    (
        preview,
        total_registros,
        hojas_orden,
        estados_hojas
    ) = reconstruir_preview(
        hoja_transmitida=hoja
    )

    flash(
        f"{hoja} transmitido correctamente",
        "success"
    )

    # ==========================================================
    # VOLVER A MOSTRAR TODAS LAS HOJAS
    # ==========================================================
    return render_template(
        "diario.html",
        preview=preview,
        total_registros=total_registros,
        hojas_orden=hojas_orden,
        estados_hojas=estados_hojas,
        cache_id=cache_id,
        mensaje_error=None
    )