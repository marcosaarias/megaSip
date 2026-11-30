"""Descarga de valores procesados sin transmitir ni alterar la previsualización."""
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import importlib
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd
from flask import Flask, Blueprint
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class DescargarOfertasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporal = tempfile.TemporaryDirectory()
        with patch.dict(os.environ, {'RUTA_TEMP_FOLDER_TUCUMAN': cls.temporal.name}), \
                patch.dict(sys.modules, {'logs': MagicMock()}):
            cls.modulo = importlib.import_module('sucursales.descargar_ofertas')
            cls.compras = importlib.import_module('compras')

    @classmethod
    def tearDownClass(cls):
        cls.temporal.cleanup()

    def setUp(self):
        self.df = pd.DataFrame([{
            'CODIGO': 99029, 'EAN': '07790895006418', 'DESCRIPCION': '=1+1',
            'Normal': Decimal('6500.00'), 'Oferta': Decimal('4875.00'),
            'cenefa': 'OFERTA', 'desde': '2026-10-30', 'hasta': '2026-11-01',
            'sucursales': 'CO01,CO24',
        }])
        self.original = self.df.copy(deep=True)
        self.recuperar = MagicMock(return_value=self.df)
        a = Flask(__name__)
        a.config.update(SECRET_KEY='solo-prueba', TESTING=True)
        bp = Blueprint('compras', __name__, url_prefix='/compras')
        self.modulo.registrar_rutas_descarga_ofertas(bp, self.recuperar,
            self.compras.normalizar_cambios_preview, self.compras.aplicar_cambios_preview,
            self.compras.validar_precios_obligatorios)
        a.register_blueprint(bp)
        a.add_url_rule('/login', endpoint='sistemas.login', view_func=lambda:'Login')
        self.client = a.test_client()
        self.sesion()

    def sesion(self, modo='competencia', rol='compras'):
        with self.client.session_transaction() as s:
            s.clear()
            s.update(usuario_id=1,usuario_rol=rol,ofertas_lote_id='lote-prueba',ofertas_preview_modo=modo)

    def descargar(self, modo='competencia', **data):
        return self.client.post('/compras/ofertas/'+modo+'/descargar', data={
            'lote_id':'lote-prueba','cambios':'[]',**data,
        })

    def test_ambos_modos_descargan_numeros_y_ean_textual_sin_formulas(self):
        for modo in ['competencia','interna']:
            with self.subTest(modo=modo):
                self.sesion(modo)
                r=self.descargar(modo)
                self.assertEqual(r.status_code,200)
                self.assertIn('oferta_'+modo+'_procesada.xlsx',r.headers['Content-Disposition'])
                wb=load_workbook(BytesIO(r.data),data_only=False)
                ws=wb.active
                self.assertEqual(ws.cell(2,2).value,'07790895006418')
                self.assertEqual(ws.cell(2,2).data_type,'s')
                self.assertEqual(ws.cell(2,3).value,'=1+1')
                self.assertEqual(ws.cell(2,3).data_type,'s')
                self.assertEqual(ws.cell(2,5).value,4875)
                self.assertEqual(ws.cell(2,5).data_type,'n')
                self.assertEqual(ws.cell(2,5).number_format,'#,##0.00')
                self.assertEqual(ws.cell(2,9).value,'CO01,CO24')
                wb.close()

    def test_incluye_ediciones_sin_modificar_df_ni_sesion(self):
        cambios=[{'fila':0,'columna':'Oferta','valor':'4500,50'},
                 {'fila':0,'columna':'sucursales','valor':'CO25, CO26'}]
        r=self.descargar(cambios=json.dumps(cambios))
        self.assertEqual(r.status_code,200)
        wb=load_workbook(BytesIO(r.data));ws=wb.active
        self.assertEqual(ws.cell(2,5).value,4500.5)
        self.assertEqual(ws.cell(2,9).value,'CO25,CO26')
        wb.close()
        pd.testing.assert_frame_equal(self.df,self.original)
        with self.client.session_transaction() as s:
            self.assertEqual(s['ofertas_lote_id'],'lote-prueba')

    def test_modalidad_de_otra_pestana_no_descarga_otro_lote(self):
        self.assertEqual(self.descargar('interna').status_code,409)
        self.recuperar.assert_not_called()

    def test_lote_obsoleto_no_descarga_el_nuevo(self):
        self.assertEqual(self.descargar(lote_id='otro-lote').status_code,409)
        self.recuperar.assert_not_called()

    def test_preview_vencido_devuelve_error(self):
        self.recuperar.return_value=None
        self.assertEqual(self.descargar().status_code,400)

    def test_otros_roles_no_pueden_descargar(self):
        self.sesion(rol='sucursal')
        self.assertEqual(self.descargar().status_code,302)
        self.recuperar.assert_not_called()

    def test_sin_preview_no_puede_descargar(self):
        with self.client.session_transaction() as s:s.pop('ofertas_lote_id')
        self.assertEqual(self.descargar().status_code,400)

    def test_edicion_no_permitida_no_genera_archivo(self):
        r=self.descargar(cambios=json.dumps([{'fila':0,'columna':'EAN','valor':'123'}]))
        self.assertEqual(r.status_code,400)
        pd.testing.assert_frame_equal(self.df,self.original)

    def test_vencimientos_no_expone_descarga(self):
        self.sesion('vencimientos')
        self.assertEqual(self.descargar('vencimientos').status_code,404)


if __name__=='__main__':unittest.main()
