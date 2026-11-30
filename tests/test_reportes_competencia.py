import io,json,os,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from flask import Flask
from openpyxl import load_workbook
import publicidad_reportes
from publicidad_reportes import publicidad_reportes_bp
from reportes_competencia.store import connect,now
from reportes_competencia.extract import candidates,money
from reportes_competencia.sources import discover,allowed

ROOT=Path(publicidad_reportes.__file__).parent
class ReportsTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,COMPETENCIA_DATA_DIR=self.temp.name);self.env.start()
  self.app=Flask(__name__,template_folder=str(ROOT/'templates'),static_folder=str(ROOT/'static'));self.app.secret_key='isolated-tests';self.app.config['TESTING']=True
  self.app.register_blueprint(publicidad_reportes_bp);self.app.url_build_error_handlers.append(lambda error,endpoint,values:'/test/'+endpoint)
  self.c=self.app.test_client()
  with self.c.session_transaction() as s:s.update(usuario_id=42,usuario_rol='publicidad',competencia_csrf='test-token')
  self.headers={'X-CSRF-Token':'test-token'}
 def tearDown(self):self.env.stop();self.temp.cleanup()
 def get(self,path):return self.c.get('/publicidad/reportes'+path)
 def post(self,path,data,headers=None):return self.c.post('/publicidad/reportes'+path,json=data,headers=headers if headers is not None else self.headers)
 def seed(self):
  c=connect();stamp=now();c.execute("INSERT INTO jobs(id,source,status,created_at,finished_at) VALUES ('j1','yaguar','complete',?,?)",(stamp,stamp))
  c.execute("INSERT INTO documents VALUES ('d1','j1','yaguar','Folleto Salta','https://yaguar.com.ar/folleto.pdf','sha',?,1,'21/11 al 22/11',?,'Salta')",('pdfs/'+'a'*64+'.pdf',stamp))
  c.execute("INSERT INTO observations(id,job_id,document_id,source,page,product,amount_cents,raw_price,context,image_file,box,method) VALUES ('o1','j1','d1','yaguar',1,'Arroz ejemplo',157990,'1579,90','Arroz $1579,90',?,'[10,20,30,40]','Texto')",('images/'+'a'*32+'.jpg',))
  c.commit();c.close()
 def test_role_enforcement(self):
  for role in ('compras','sucursal','farmacia','sistemas',None):
   with self.c.session_transaction() as s:s['usuario_rol']=role
   for path in ('/precios/','/api/precios/fuentes','/api/precios/filas','/api/precios/folletos','/precios/excel','/precios/evidencia/o1.jpg','/api/precios/observaciones/o1'):
    self.assertEqual(self.get(path).status_code,403,path)
   self.assertEqual(self.post('/api/precios/actualizar',{'source':'yaguar'}).status_code,403)
 def test_csrf(self):
  for h in ({},{'X-CSRF-Token':'wrong'},{'X-CSRF-Token':'inválido'}):self.assertEqual(self.post('/api/precios/actualizar',{'source':'yaguar'},h).status_code,403)
 def test_no_storage_at_import_or_page(self):
  self.assertEqual(self.get('/precios/').status_code,200)
  self.assertEqual(list(Path(self.temp.name).iterdir()),[])
 def test_sources_exclude_rotonda(self):
  result=self.get('/api/precios/fuentes').get_json();self.assertEqual({x['id'] for x in result},{'yaguar','vital','maxiconsumo'})
  self.assertIn('Moreno',next(x for x in result if x['id']=='maxiconsumo')['branch'])
 def test_queue_deduplication(self):
  a=self.post('/api/precios/actualizar',{'source':'vital'});b=self.post('/api/precios/actualizar',{'source':'vital'})
  self.assertEqual(a.status_code,202);self.assertEqual(a.get_json()['id'],b.get_json()['id']);self.assertTrue(b.get_json()['existing'])
 def test_invalid_queue(self):
  for source in ([],{},'rotonda',None):self.assertEqual(self.post('/api/precios/actualizar',{'source':source}).status_code,400)
 def test_queue_cooldown(self):
  self.seed();self.assertEqual(self.post('/api/precios/actualizar',{'source':'yaguar'}).status_code,429)
 def test_filters_and_pagination(self):
  self.seed();self.assertEqual(self.get('/api/precios/filas?q=arroz').get_json()['total'],1)
  self.assertEqual(self.get('/api/precios/filas?q=%25').get_json()['total'],0)
  self.assertEqual(self.get('/api/precios/filas?source=vital').get_json()['total'],0)
  for path in ('/api/precios/filas?source=rotonda','/api/precios/filas?status=bad','/api/precios/filas?page=bad'):self.assertEqual(self.get(path).status_code,400)
 def test_review_requires_conditions_and_revision(self):
  self.seed();data=dict(status='confirmed',product='Arroz ejemplo',price='1.579,90',conditions='Condiciones sin verificar',revision=1)
  self.assertEqual(self.post('/api/precios/observaciones/o1',data).status_code,400)
  data['conditions']='Precio final por unidad comprando por bulto'
  self.assertEqual(self.post('/api/precios/observaciones/o1',data).status_code,200)
  self.assertEqual(self.post('/api/precios/observaciones/o1',data).status_code,409)
  row=self.get('/api/precios/observaciones/o1').get_json();self.assertEqual(row['amount_cents'],157990);self.assertEqual(row['status'],'confirmed');self.assertEqual(row['raw_price'],'1579,90')
 def test_invalid_prices_not_recalculated(self):
  self.seed()
  for value in ('8279.192','1,234','NaN','-2,00','0,00','1.234'):
   data=dict(status='confirmed',product='Producto ejemplo',price=value,conditions='Final',revision=1)
   self.assertEqual(self.post('/api/precios/observaciones/o1',data).status_code,400,value)
  self.assertEqual(self.get('/api/precios/observaciones/o1').get_json()['amount_cents'],157990)
 def test_spreadsheet_formula_safety(self):
  self.seed();c=connect();c.execute("UPDATE observations SET product='=1+1'");c.commit();c.close()
  response=self.get('/precios/excel');self.assertEqual(response.status_code,200)
  wb=load_workbook(io.BytesIO(response.data));self.assertEqual(wb.active['C2'].value,"'=1+1");self.assertEqual(wb.active['D2'].value,1579.9)
 def test_incomplete_cents_not_exported_as_exact(self):
  self.seed();c=connect();c.execute("UPDATE observations SET raw_price='$1579'");c.commit();c.close()
  row=self.get('/api/precios/observaciones/o1').get_json();self.assertTrue(row['incomplete_price'])
  wb=load_workbook(io.BytesIO(self.get('/precios/excel').data));self.assertIsNone(wb.active['D2'].value)
 def test_private_image_path(self):
  self.seed();c=connect();c.execute("UPDATE observations SET image_file='../secret'");c.commit();c.close()
  self.assertEqual(self.get('/precios/evidencia/o1.jpg').status_code,404)
 def test_reject_needs_no_invented_price(self):
  self.seed()
  self.assertEqual(self.post('/api/precios/observaciones/o1',dict(status='rejected',revision=1,product='Arroz ejemplo',price='1.579,90',conditions='Condiciones sin verificar')).status_code,200)
  row=self.get('/api/precios/observaciones/o1').get_json()
  self.assertEqual(row['status'],'rejected');self.assertEqual(row['amount_cents'],157990);self.assertEqual(row['product'],'Arroz ejemplo');self.assertEqual(row['conditions'],'Condiciones sin verificar')
 def test_last_complete_retained_on_failure(self):
  self.seed();c=connect();c.execute("INSERT INTO jobs(id,source,status,created_at) VALUES ('j2','yaguar','failed','2099-01-01')");c.commit();c.close()
  self.assertEqual(self.get('/api/precios/filas').get_json()['total'],1)
 def test_no_commercial_dependencies(self):
  for source in [ROOT/'publicidad_reportes.py',ROOT/'reportes_competencia/store.py']:
   text=source.read_text(encoding='utf-8')
   for forbidden in ('psycopg','redis','cenefas_archivadas'):self.assertNotIn(forbidden,text)

class AdapterTests(unittest.TestCase):
 def test_vital_salta_mapping(self):
  s='var sucursales = '+json.dumps([dict(id=26,slug='salta')])+';var folletos = '+json.dumps([dict(file='https://www.vital.com.ar/a.pdf',sucursales=[26],name='Salta'),dict(file='https://www.vital.com.ar/b.pdf',sucursales=[13],name='Abasto')])+';'
  self.assertEqual([d['title'] for d in discover('vital',s)],['Salta'])
 def test_price_precision(self):
  self.assertEqual(money('8.279.192,00'),827919200)
  for s in ('8279.192','1,234','-1,00'):self.assertRaises(ValueError,money,s)
 def test_disallowed_sources(self):
  for url in ('http://yaguar.com.ar/a.pdf','https://127.0.0.1/a.pdf','https://www.vital.com.ar@localhost/a.pdf','https://www.vital.com.ar:8080/a.pdf','https://facebook.com/a'):
   self.assertRaises(ValueError,allowed,url)
 def test_real_maxiconsumo_fragments(self):
  words=json.loads((ROOT/'tests/fixtures/maxiconsumo-words.json').read_text());result=candidates(words,'maxiconsumo')
  a=next(r for r in result if r['raw_price']=='1579,90');self.assertIn('PUREZA',a['product']);self.assertEqual(a['amount_cents'],157990)
  self.assertNotIn('1,25',[r['raw_price'] for r in result])

if __name__=='__main__':unittest.main(verbosity=2)
