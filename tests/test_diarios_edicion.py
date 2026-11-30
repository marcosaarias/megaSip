import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
import openpyxl
from pandas.io.formats.excel import ExcelFormatter
from flask import Flask

ROOT = Path(__file__).resolve().parent
if not (ROOT / 'diarios.py').is_file():
    ROOT = ROOT.parent
TEMPLATES = ROOT if (ROOT / 'diario.html').is_file() else ROOT / 'templates'
sys.path.insert(0, str(ROOT))
import diarios_edicion as edicion

ROW = dict(CODIGO=123, DESCRIPCION='Artículo original', EAN='7791234567890', departamento='Almacén', dep='1', Normal=1234.5, Oferta=999.9, desde='22/10/2026', hasta='25/10/2026', sucursales='CO01,CO02', cenefa='OFERTA')
CACHE = '12345678-1234-1234-1234-123456789abc'
KEY = f'diario:{CACHE}:Jujuy'
STATE = f'diario_estado:{CACHE}:Jujuy'

class RedisFake:
    def __init__(self):
        self.values = {KEY: json.dumps([ROW])}
        self.keep_ttl = None
    def get(self, key): return self.values.get(key)
    def set(self, key, value, ex=None, keepttl=False):
        self.values[key] = value
        self.keep_ttl = keepttl
    def pipeline(self): return self
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def watch(self, *args): pass
    def multi(self): pass
    def execute(self): pass
    def scan_iter(self, match): return iter([KEY])
    def ttl(self, key): return 1800

class EdicionTest(unittest.TestCase):
    def setUp(self):
        self.redis = RedisFake()
        self.compras = types.ModuleType('compras')
        self.compras.redis_client = self.redis
        self.compras.ALIAS = {}
        self.compras.normalizar_texto = lambda x: str(x).lower()
        for name in ('completar_ean', 'completar_departamento', 'completar_dep'):
            setattr(self.compras, name, lambda df: df)
        self.compras.guardar_cenefas_en_db = Mock()
        with patch.dict(sys.modules, compras=self.compras):
            spec = importlib.util.spec_from_file_location('diarios_prueba', ROOT / 'diarios.py')
            self.diarios = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.diarios)
        self.app = Flask(__name__)
        self.app.secret_key = 'solo-pruebas'
        self.app.register_blueprint(self.diarios.diarios_bp)
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session['usuario_id'] = 1
            session['usuario_nombre'] = 'Prueba'
        self.url = f'/compras/diario/editar/Jujuy?cache_id={CACHE}'
    def save(self, **changes):
        data = self.client.get(self.url).get_json()
        row = dict(data['filas'][0], **changes)
        return self.client.post(self.url, json=dict(version=data['version'], filas=[row]))
    def test_edits_reach_transmission(self):
        response = self.save(DESCRIPCION='Artículo corregido', Normal='1.500,25', Oferta='1200.50', sucursales='co24, co25', desde='23/10/2026')
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(self.redis.keep_ttl)
        with patch.object(self.diarios, 'render_template', return_value='ok'):
            response = self.client.post('/compras/diario/transmitir/Jujuy', data={'cache_id': CACHE})
        self.assertEqual(response.status_code, 200)
        df = self.compras.guardar_cenefas_en_db.call_args.args[0]
        self.assertEqual(df.iloc[0]['DESCRIPCION'], 'Artículo corregido')
        self.assertEqual(df.iloc[0]['Normal'], 1500.25)
        self.assertEqual(df.iloc[0]['Oferta'], 1200.5)
        self.assertEqual(df.iloc[0]['sucursales'], 'CO24,CO25')
        self.assertEqual(df.iloc[0]['desde'], '23/10/2026')
        self.assertEqual(self.redis.values[STATE], 'transmitida')
    def test_invalid_prices_leave_cache_unchanged(self):
        for price in ('', '-1', 'nan', 'inf', 'precio', []):
            with self.subTest(price=price):
                before = self.redis.values[KEY]
                self.assertEqual(self.save(Normal=price).status_code, 400)
                self.assertEqual(self.redis.values[KEY], before)
        self.compras.guardar_cenefas_en_db.assert_not_called()
    def test_invalid_dates_and_fields(self):
        for changes in (dict(desde='31/02/2026'), dict(desde='26/10/2026'), dict(sucursales='todas'), dict(CODIGO='x'), dict(EAN='x'), dict(DESCRIPCION=''), dict(cenefa='')):
            with self.subTest(changes=changes):
                self.assertEqual(self.save(**changes).status_code, 400)
    def test_stale_version(self):
        data = self.client.get(self.url).get_json()
        self.assertEqual(self.save(Oferta=777).status_code, 200)
        response = self.client.post(self.url, json=dict(version=data['version'], filas=data['filas']))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(json.loads(self.redis.values[KEY])[0]['Oferta'], 777)
    def test_already_transmitted(self):
        self.redis.values[STATE] = b'transmitida'
        self.assertEqual(self.client.get(self.url).status_code, 409)
        self.assertEqual(self.client.post(self.url, json={}).status_code, 409)
    def test_expired_and_invalid_cache(self):
        del self.redis.values[KEY]
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(self.url.replace(CACHE, '*')).status_code, 400)
    def test_requires_login_and_json(self):
        self.assertEqual(self.client.post(self.url, data='bad').status_code, 400)
        with self.client.session_transaction() as session: session.clear()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.post(self.url, json={}).status_code, 401)
    def test_cannot_change_shape(self):
        for rows in ([], [ROW, ROW], [{'CODIGO': 123}], 'bad'):
            data = self.client.get(self.url).get_json()
            response = self.client.post(self.url, json=dict(version=data['version'], filas=rows))
            self.assertEqual(response.status_code, 400)
    def test_template_edit_controls_and_readonly_transmitted(self):
        from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader
        self.app.jinja_loader = ChoiceLoader([DictLoader({'base.html': '{% block content %}{% endblock %}'}), FileSystemLoader(str(TEMPLATES))])
        with self.app.test_request_context('/'):
            from flask import render_template
            html = render_template('diario.html', preview={'Jujuy':'<table></table>'}, hojas_orden=['Jujuy'], total_registros={'Jujuy':1}, cache_id=CACHE)
            self.assertIn('Editar hoja', html)
            self.assertIn('Guardar cambios', html)
            self.assertNotIn('DEBUG', html)
            self.assertIn('diarios-edicion.js', html)
            html = render_template('diario.html', preview={'Jujuy':'<table></table>'}, hojas_orden=['Jujuy'], total_registros={'Jujuy':1}, cache_id=CACHE, estados_hojas={'Jujuy':True})
            self.assertNotIn('Editar hoja', html)
            self.assertIn('Ya transmitida', html)
    def test_download_uses_edited_cache(self):
        import pandas as pd
        from io import BytesIO
        self.assertEqual(self.save(DESCRIPCION='Corrección exportada', Oferta='789,25').status_code, 200)
        response = self.client.get(f'/compras/diario/descargar/Jujuy?cache_id={CACHE}')
        self.assertEqual(response.status_code, 200)
        df = pd.read_excel(BytesIO(response.data))
        self.assertEqual(df.iloc[0]['DESCRIPCION'], 'Corrección exportada')
        self.assertEqual(df.iloc[0]['Oferta'], 789.25)

if __name__ == '__main__': unittest.main()