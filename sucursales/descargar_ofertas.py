"""Exporta la previsualización de Compras sin transmitir ni consumir el lote."""
from decimal import Decimal
from io import BytesIO

import pandas as pd
from flask import request, session, send_file, Response
from openpyxl import Workbook
from openpyxl.styles import Font

from sistemas import login_requerido


def registrar_rutas_descarga_ofertas(
    compras_bp, recuperar_temporal, normalizar_cambios_preview,
    aplicar_cambios_preview, validar_precios_obligatorios,
):
    @compras_bp.route(
        '/ofertas/<modo>/descargar', methods=['POST'], endpoint='descargar_ofertas',
    )
    @login_requerido('compras')
    def descargar_ofertas(modo):
        if modo not in ('competencia', 'interna'):
            return 'Modalidad de oferta no válida.', 404
        lote = session.get('ofertas_lote_id')
        if not lote:
            return 'No hay una previsualización para descargar. Vuelva a cargar el archivo.', 400
        if (session.get('ofertas_preview_modo') != modo
                or request.form.get('lote_id') != lote):
            return 'La previsualización cambió. Vuelva a cargar el archivo de esta oferta.', 409
        df = recuperar_temporal(lote)
        if df is None:
            return 'La previsualización venció. Vuelva a cargar el archivo.', 400
        try:
            cambios = normalizar_cambios_preview(request.form.get('cambios', '[]'))
            df = aplicar_cambios_preview(df, cambios)
            validar_precios_obligatorios(df)
        except ValueError as error:
            return Response(str(error), status=400, mimetype='text/plain')

        wb = Workbook()
        ws = wb.active
        ws.title = 'Datos procesados'
        columnas = list(df.columns)
        for numero, columna in enumerate(columnas, 1):
            cell = ws.cell(1, numero, str(columna))
            cell.data_type = 's'
            cell.font = Font(bold=True)
        for numero_fila, fila in enumerate(df.itertuples(index=False, name=None), 2):
            for numero_columna, valor in enumerate(fila, 1):
                if pd.isna(valor):
                    valor = None
                elif isinstance(valor, Decimal):
                    valor = float(valor)
                cell = ws.cell(numero_fila, numero_columna, valor)
                # Se exportan valores; los textos no se convierten en fórmulas.
                if isinstance(valor, str):
                    cell.data_type = 's'
                if columnas[numero_columna - 1] in ('Normal', 'Oferta'):
                    cell.number_format = '#,##0.00'
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions
        salida = BytesIO()
        wb.save(salida)
        wb.close()
        salida.seek(0)
        return send_file(
            salida, as_attachment=True,
            download_name=f'oferta_{modo}_procesada.xlsx',
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
