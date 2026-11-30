"""Pruebas aisladas: ningún acceso a PostgreSQL, Redis ni cajas reales."""
from datetime import date
import importlib
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

from flask import Flask
from openpyxl import Workbook
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Cache:
    def __init__(self): self.data = {}
    def get(self, key): return self.data.get(key)
    def setex(self, key, ttl, value): self.data[key] = value
    def delete(self, key): self.data.pop(key, None)
    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.data: return False
        self.data[key] = value
        return True


def workbook(missing=False):
    book = Workbook()
    book.active.append(['Troquel', 'EAN', 'Descripción', 'Normal', 'Oferta', 'Promo'])
    book.active.append(['00123', '0779123', '<script>Producto</script>', 100, 90, 'Oferta'])
    if missing:
        book.active.append([None, '779999', 'Producto sin código', 100, 80, 'Oferta'])
    stream = BytesIO()
    book.save(stream)
    stream.seek(0)
    return stream


class FarmaciaOfertasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.imports = patch.dict(sys.modules, {'compras': MagicMock(redis_client=Cache())})
        cls.imports.start()
        with patch('database.db.get_db_connection', return_value=MagicMock()):
            cls.folder = importlib.import_module('farmacia_folder')
            cls.mod = importlib.import_module('modulos_farmacia.farmacia_ofertas')
            cls.farmacia = importlib.import_module('farmacia')
            cls.admin = importlib.import_module('modulos_farmacia.administrar_cenefas_farmacia')
            cls.logs = importlib.import_module('modulos_farmacia.farmacia_logs')

    @classmethod
    def tearDownClass(cls): cls.imports.stop()

    def setUp(self):
        self.cache = Cache()
        self.cache_patch = patch.object(self.mod, 'redis_client', self.cache)
        self.cache_patch.start(); self.addCleanup(self.cache_patch.stop)
        self.writer_patch = patch.object(self.mod, 'guardar_farmacia_folder_en_db')
        self.writer = self.writer_patch.start(); self.addCleanup(self.writer_patch.stop)
        self.log_patch = patch.object(self.mod, 'registrar_evento_farmacia')
        self.log = self.log_patch.start(); self.addCleanup(self.log_patch.stop)
        self.app = Flask(__name__, template_folder=str(ROOT/'templates'))
        self.app.config.update(SECRET_KEY='farmacia-ofertas-test', TESTING=True)
        self.app.register_blueprint(self.mod.farmacia_ofertas_bp)
        self.app.register_blueprint(self.farmacia.farmacia_bp, url_prefix='/farmacia')
        self.app.add_url_rule('/login', endpoint='sistemas.login', view_func=lambda:'login')
        self.app.url_build_error_handlers.append(lambda error, endpoint, values:'/test/'+endpoint)
        self.client = self.app.test_client()
        self.login('adm-farmacia')

    def login(self, role, user_id=1):
        with self.client.session_transaction() as session:
            session.clear()
            session.update(usuario_id=user_id, usuario_nombre='Usuario farmacia', usuario_rol=role,
                           farmacia_ofertas_csrf='csrf-test')

    def post(self, tipo, action='procesar', **extra):
        data={'csrf_token':'csrf-test', 'accion':action}
        if action=='procesar':
            data.update(archivo=(workbook(), 'ofertas.xlsx'), fecha_desde='2026-11-12', fecha_hasta='2026-11-19')
        data.update(extra)
        return self.client.post(f'/farmacia/cenefas/ofertas/{tipo}/', data=data)

    def token(self, tipo):
        with self.client.session_transaction() as session:
            return session.get(self.mod.cache_session_key(tipo))

    def test_admin_has_both_menu_options_and_operator_cannot_upload(self):
        html=self.client.get('/farmacia/cenefas/ofertas/competencia/').get_data(as_text=True)
        for tipo in ('competencia','interna'):
            self.assertIn(f'/farmacia/cenefas/ofertas/{tipo}/',html)
        self.login('farmacia')
        self.assertEqual(self.post('competencia').status_code,302)
        self.writer.assert_not_called()

    def test_each_type_processes_real_excel_and_refresh_preserves_preview(self):
        for tipo in ('competencia','interna'):
            with self.subTest(tipo=tipo):
                response=self.post(tipo)
                self.assertEqual(response.status_code,302)
                html=self.client.get(response.location).get_data(as_text=True)
                self.assertIn('00123',html)
                self.assertIn('0779123',html)
                self.assertIn('&lt;script&gt;',html)
                self.assertNotIn('<script>Producto</script>',html)
                self.assertIn('Confirmar transmisión',html)
                self.assertEqual(self.log.call_args.args,(tipo,'procesar','exitoso'))
                self.assertIsNotNone(self.token(tipo))
        self.assertNotEqual(self.token('competencia'),self.token('interna'))
        self.writer.assert_not_called()

    def test_transmission_uses_cached_dates_real_lot_and_correct_type_only(self):
        self.post('competencia'); self.post('interna')
        other_token=self.token('interna')
        token=self.token('competencia')
        self.assertEqual(self.post('competencia','transmitir',fecha_desde='2099-01-01').status_code,302)
        self.assertEqual(self.writer.call_count,1)
        kwargs=self.writer.call_args.kwargs
        self.assertEqual(kwargs['tipo_cenefa'],'competencia')
        self.assertEqual(kwargs['fecha_desde'],'2026-11-12')
        self.assertTrue(kwargs['reemplazar'])
        self.assertEqual(kwargs['usuario'],'Usuario farmacia')
        self.assertTrue(kwargs['lote_carga'])
        self.assertEqual(self.log.call_args.args,('competencia','transmitir','exitoso'))
        self.assertEqual(self.log.call_args.kwargs['cache_id'],token)
        self.assertEqual(self.log.call_args.kwargs['lote_carga'],kwargs['lote_carga'])
        self.assertIsNone(self.token('competencia'))
        self.assertEqual(self.token('interna'),other_token)
        self.assertIsNotNone(self.cache.get(self.mod.cache_key('interna',other_token)))
        self.post('competencia','transmitir')
        self.assertEqual(self.writer.call_count,1)

    def test_expired_preview_or_wrong_owner_cannot_transmit(self):
        self.post('competencia')
        token=self.token('competencia')
        with self.client.session_transaction() as session: session['usuario_id']=2
        self.post('competencia','transmitir')
        self.writer.assert_not_called()
        self.cache.delete(self.mod.cache_key('competencia',token))
        self.post('competencia','transmitir')
        self.writer.assert_not_called()
        self.assertEqual(self.log.call_args.args,('competencia','transmitir','error'))

    def test_cache_from_other_type_cannot_be_transmitted(self):
        self.post('competencia')
        token=self.token('competencia')
        data=json.loads(self.cache.get(self.mod.cache_key('competencia',token)))
        data['tipo_cenefa']='interna'
        self.cache.setex(self.mod.cache_key('competencia',token),3600,json.dumps(data))
        self.post('competencia','transmitir')
        self.writer.assert_not_called()

    def test_double_submission_is_blocked_while_batch_is_in_progress(self):
        self.post('interna')
        lock=self.mod.cache_key('interna',self.token('interna'))+':transmitir'
        self.cache.set(lock,'1')
        self.post('interna','transmitir')
        self.writer.assert_not_called()
        self.assertIsNotNone(self.cache.get(lock))

    def test_transmission_failure_keeps_preview_for_retry_and_logs_error(self):
        self.post('interna'); token=self.token('interna')
        self.writer.side_effect=RuntimeError('fallo simulado')
        self.post('interna','transmitir')
        self.assertEqual(self.token('interna'),token)
        self.assertEqual(self.log.call_args.args,('interna','transmitir','error'))
        self.assertIsNone(self.cache.get(self.mod.cache_key('interna',token)+':transmitir'))

    def test_invalid_upload_does_not_leave_old_preview_or_drop_incomplete_products(self):
        self.post('competencia')
        self.post('competencia',archivo=(workbook(missing=True),'incompleto.xlsx'))
        self.assertIsNone(self.token('competencia'))
        self.writer.assert_not_called()
        self.assertEqual(self.log.call_args.args,('competencia','procesar','error'))

    def test_invalid_dates_prices_missing_columns_and_empty_workbook(self):
        self.assertEqual(self.post('interna',fecha_desde='2026-02-30').status_code,200)
        self.assertIsNone(self.token('interna'))
        self.assertEqual(self.post('interna',fecha_hasta='2020-01-01').status_code,200)
        for prices in [(None,90),(-1,90),(100,float('inf'))]:
            frame=pd.DataFrame([dict(troquel='1',cod_barra='77',descripcion='Producto',normal=prices[0],oferta=prices[1],promo='Oferta')])
            with self.subTest(prices=prices), self.assertRaises(ValueError): self.mod.validar_dataframe(frame)
        with self.assertRaises(ValueError): self.mod.validar_dataframe(pd.DataFrame({'otro':[1]}))

    def test_csrf_unknown_type_and_action(self):
        self.assertEqual(self.post('interna',csrf_token='bad').status_code,400)
        self.assertEqual(self.post('invalid').status_code,404)
        self.assertEqual(self.post('interna','invalid').status_code,400)
        self.writer.assert_not_called()

    def test_operator_queries_and_prints_each_new_type_without_falling_back_to_folder(self):
        self.login('farmacia')
        with self.client.session_transaction() as session:
            session['usuario_nombre'] = 'botica01'
        rows=[('00123','779123','Producto visible',100,90,'Oferta',date(2026,11,12),date(2026,11,19))]
        with patch.object(self.farmacia,'get_db_connection',return_value=MagicMock()), patch.object(self.farmacia,'obtener_datos_farmacia_folder',return_value=rows) as read:
            for tipo in ('competencia','interna'):
                html=self.client.get('/farmacia/cenefas-farmacia?tipo_cenefa='+tipo).get_data(as_text=True)
                read.assert_called_with(tipo, sucursal='BO01')
                self.assertIn('Producto visible',html)
                self.assertIn('imprimirTabla()',html)
                self.assertIn('tipo_cenefa=competencia',html)
                self.assertIn('tipo_cenefa=interna',html)

    def test_admin_and_log_filters_accept_new_and_original_types(self):
        for tipo in ('folder','diarios','nutricia','competencia','interna'):
            self.assertEqual(self.admin.validar_tipo_cenefa(tipo),tipo)
            self.assertIn(tipo,self.logs.MODULOS_VALIDOS)

    def test_shared_reader_uses_new_type_as_sql_parameter(self):
        conn=MagicMock();cur=conn.cursor.return_value
        cur.fetchall.return_value=[]
        with patch.object(self.folder,'get_db_connection',return_value=conn):
            for tipo in ('competencia','interna'):
                self.folder.obtener_datos_farmacia_folder(tipo)
                self.assertEqual(cur.execute.call_args.args[1],(tipo,))

    def test_atomic_storage_replaces_only_requested_type_and_rolls_back_on_failure(self):
        frame=pd.DataFrame([dict(troquel='00123',cod_barra='779123',descripcion='Producto',normal=100,oferta=90,promo='Oferta')])
        conn=MagicMock();cur=conn.cursor.return_value
        with patch.object(self.folder,'get_db_connection',return_value=conn):
            self.folder.guardar_farmacia_folder_en_db(frame,tipo_cenefa='competencia',reemplazar=True)
            calls=cur.execute.call_args_list
            deletes=[call for call in calls if 'DELETE' in call.args[0]]
            self.assertEqual(len(deletes),1)
            self.assertIn('WHERE tipo_cenefa = %s',deletes[0].args[0])
            self.assertEqual(deletes[0].args[1],('competencia',))
            conn.commit.assert_called_once()
        conn=MagicMock();cur=conn.cursor.return_value
        def fail(sql, params):
            if 'INSERT INTO' in sql: raise RuntimeError('insert failed')
        cur.execute.side_effect=fail
        with patch.object(self.folder,'get_db_connection',return_value=conn), self.assertRaises(RuntimeError):
            self.folder.guardar_farmacia_folder_en_db(frame,tipo_cenefa='interna',reemplazar=True)
        conn.rollback.assert_called_once();conn.commit.assert_not_called()

    def test_empty_replacement_is_rejected_before_opening_a_transaction(self):
        with patch.object(self.folder,'get_db_connection') as connect, self.assertRaises(ValueError):
            self.folder.guardar_farmacia_folder_en_db(pd.DataFrame(),tipo_cenefa='interna',reemplazar=True)
        connect.assert_not_called()

    def test_selector_has_all_six_pharmacies_in_both_offer_views(self):
        for tipo in ('competencia', 'interna'):
            html = self.client.get('/farmacia/cenefas/ofertas/' + tipo + '/').get_data(as_text=True)
            self.assertIn('Total empresa', html)
            self.assertIn('Selección personalizada', html)
            for numero in range(1, 7):
                self.assertIn(f'value="BO{numero:02d}"', html)
                self.assertIn(f'botica{numero:02d}', html)

    def test_custom_recipients_survive_refresh_and_cannot_be_changed_at_transmission(self):
        for tipo in ('competencia', 'interna'):
            response = self.post(tipo, grupo_farmacias='personalizada', farmacias=['BO06', 'bo01', 'BO06'])
            self.assertEqual(response.status_code, 302)
            token = self.token(tipo)
            cached = json.loads(self.cache.get(self.mod.cache_key(tipo, token)))
            self.assertEqual(cached['sucursales_destino'], ['BO01', 'BO06'])
            html = self.client.get(response.location).get_data(as_text=True)
            self.assertIn('BO01, BO06', html)
            self.post(tipo, 'transmitir', grupo_farmacias='total_empresa', farmacias=['BO02'])
            self.assertEqual(self.writer.call_args.kwargs['sucursales_destino'], ['BO01', 'BO06'])
            self.assertEqual(self.log.call_args.kwargs['detalle'], 'Farmacias: BO01, BO06')

    def test_total_company_has_all_six_destinations_even_with_stale_checkboxes(self):
        self.post('interna', grupo_farmacias='total_empresa', farmacias=['BO02'])
        self.post('interna', 'transmitir')
        self.assertEqual(self.writer.call_args.kwargs['sucursales_destino'], [f'BO{i:02d}' for i in range(1, 7)])

    def test_empty_unknown_or_invalid_custom_destination_cannot_create_preview(self):
        cases = [dict(grupo_farmacias='personalizada'),
                 dict(grupo_farmacias='personalizada', farmacias=['BO07']),
                 dict(grupo_farmacias='personalizada', farmacias=['CO01']),
                 dict(grupo_farmacias='personalizada', farmacias=['BO01', 'BO99']),
                 dict(grupo_farmacias='unknown')]
        for case in cases:
            self.assertEqual(self.post('competencia', **case).status_code, 200)
            self.assertIsNone(self.token('competencia'))
        self.writer.assert_not_called()

    def test_preview_from_before_destination_selection_requires_reprocessing(self):
        for invalid in (None, [], ['BO99']):
            self.post('competencia')
            key = self.mod.cache_key('competencia', self.token('competencia'))
            cached = json.loads(self.cache.get(key))
            if invalid is None:
                cached.pop('sucursales_destino')
            else:
                cached['sucursales_destino'] = invalid
            self.cache.setex(key, 3600, json.dumps(cached))
            self.post('competencia', 'transmitir')
        self.writer.assert_not_called()

    def test_each_botica_uses_its_own_branch_ignoring_query_string(self):
        self.login('farmacia')
        with patch.object(self.farmacia, 'get_db_connection', return_value=MagicMock()), patch.object(self.farmacia, 'obtener_datos_farmacia_folder', return_value=[]) as read:
            for numero in range(1, 7):
                with self.client.session_transaction() as session:
                    session['usuario_nombre'] = f'botica{numero:02d}'
                for tipo in ('competencia', 'interna'):
                    response = self.client.get('/farmacia/cenefas-farmacia?tipo_cenefa=' + tipo + '&sucursal=BO99')
                    self.assertEqual(response.status_code, 200)
                    read.assert_called_with(tipo, sucursal=f'BO{numero:02d}')

    def test_unmapped_or_unauthorized_user_cannot_see_all_pharmacy_offers(self):
        with patch.object(self.farmacia, 'get_db_connection', return_value=MagicMock()), patch.object(self.farmacia, 'obtener_datos_farmacia_folder', return_value=[]) as read:
            for role in ('farmacia', 'compras', ''):
                self.login(role)
                self.assertEqual(self.client.get('/farmacia/cenefas-farmacia?tipo_cenefa=interna').status_code, 403)
            read.assert_not_called()
            self.login('adm-farmacia')
            self.assertEqual(self.client.get('/farmacia/cenefas-farmacia?tipo_cenefa=interna').status_code, 200)
            read.assert_called_with('interna')

    def test_reader_restricts_destinations_in_sql_and_rejects_invalid_branch(self):
        conn = MagicMock(); cur = conn.cursor.return_value
        with patch.object(self.folder, 'get_db_connection', return_value=conn) as connect:
            self.folder.obtener_datos_farmacia_folder('interna', sucursal='BO02')
            sql, params = cur.execute.call_args.args
            self.assertIn('ANY(COALESCE(sucursales_destino', sql)
            self.assertEqual(params, ('interna', 'BO02', [f'BO{i:02d}' for i in range(1, 7)]))
            connect.reset_mock()
            with self.assertRaises(ValueError):
                self.folder.obtener_datos_farmacia_folder('interna', sucursal='BO99')
            connect.assert_not_called()

    def test_writer_rejects_invalid_scope_before_connecting(self):
        frame = pd.DataFrame([dict(troquel='00123', descripcion='Producto', normal=100, oferta=90)])
        with patch.object(self.folder, 'get_db_connection') as connect:
            for destinos in ([], ['BO99'], ['CO01'], 'BO01'):
                with self.assertRaises(ValueError):
                    self.folder.guardar_farmacia_folder_en_db(frame, tipo_cenefa='interna', reemplazar=True, sucursales_destino=destinos)
            connect.assert_not_called()

    def test_each_preview_row_includes_the_confirmed_destinations(self):
        for tipo in ('competencia', 'interna'):
            for grupo, farmacias in [('personalizada', ['BO01', 'BO06']),
                                     ('total_empresa', [f'BO{i:02d}' for i in range(1, 7)])]:
                response = self.post(tipo, grupo_farmacias=grupo, farmacias=farmacias)
                self.assertEqual(response.status_code, 302)
                html = self.client.get(response.location).get_data(as_text=True)
                self.assertIn('<th>Farmacias</th>', html)
                self.assertIn('<td>' + ', '.join(farmacias) + '</td>', html)
                cached = json.loads(self.cache.get(self.mod.cache_key(tipo, self.token(tipo))))
                self.assertNotIn('Farmacias', cached['registros'][0])
        self.writer.assert_not_called()

    def test_botica_listing_displays_shared_and_legacy_destinations(self):
        self.login('farmacia')
        with self.client.session_transaction() as session:
            session['usuario_nombre'] = 'botica01'
        row = dict(troquel='00123', cod_barra='779123', descripcion='Producto compartido',
                   normal=100, oferta=90, promo='Oferta', fecha_desde='2026-11-12',
                   fecha_hasta='2026-11-20', sucursales_destino=['BO01', 'BO06'])
        rows = [row, dict(row, troquel='00456', sucursales_destino=None)]
        with patch.object(self.farmacia, 'get_db_connection', return_value=MagicMock()), patch.object(self.farmacia, 'obtener_datos_farmacia_folder', return_value=rows) as read:
            for tipo in ('competencia', 'interna'):
                html = self.client.get('/farmacia/cenefas-farmacia?tipo_cenefa=' + tipo).get_data(as_text=True)
                self.assertIn('<th>Farmacias</th>', html)
                self.assertIn('<td>BO01, BO06</td>', html)
                self.assertIn('<td>BO01, BO02, BO03, BO04, BO05, BO06</td>', html)
                read.assert_called_with(tipo, sucursal='BO01')
                self.assertIn('FarmaciaImpresion.imprimir', html)

    def test_other_pharmacy_views_keep_their_existing_table_format(self):
        frame = pd.DataFrame([dict(troquel='1', cod_barra='779', descripcion='Producto', normal=100, oferta=90, promo='Oferta')])
        html = self.mod.generar_preview(frame)
        self.assertNotIn('<th>Farmacias</th>', html)
        self.assertEqual(html.count('<th>'), 6)
        self.login('farmacia')
        with patch.object(self.farmacia, 'get_db_connection', return_value=MagicMock()), patch.object(self.farmacia, 'obtener_datos_farmacia_folder', return_value=[]):
            for tipo in ('folder', 'diarios', 'nutricia'):
                html = self.client.get('/farmacia/cenefas-farmacia?tipo_cenefa=' + tipo).get_data(as_text=True)
                self.assertNotIn('<th>Farmacias</th>', html)


if __name__=='__main__': unittest.main()
