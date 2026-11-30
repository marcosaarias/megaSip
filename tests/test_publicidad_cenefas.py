import base64
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from flask import Flask
import publicidad_cenefas
from publicidad_cenefas import publicidad_cenefas_bp, CATALOG, validate_document


class PublicidadTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,PUBLICIDAD_CENEFAS_DIR=self.temp.name);self.env.start()
        self.app=Flask(__name__,template_folder=str(Path(publicidad_cenefas.__file__).parent/'templates'));self.app.secret_key='test';self.app.config['TESTING']=True
        self.app.register_blueprint(publicidad_cenefas_bp)
        self.app.add_url_rule('/volver',endpoint='cupones.index',view_func=lambda:'volver')
        self.c=self.app.test_client();self.login()
        self.c.get('/publicidad/cenefas/')
        with self.c.session_transaction() as s:self.token=s['publicidad_cenefas_csrf']
        self.headers={'X-CSRF-Token':self.token}
        self.doc=dict(template='sucursales-1',background='#ffffff',fields={},elements=[])
    def tearDown(self):
        self.env.stop();self.temp.cleanup()
    def login(self,role='publicidad'):
        with self.c.session_transaction() as s:s.update(usuario_id=42,usuario_rol=role)
    def save(self,**kwargs):
        data=dict(title='Diseño prueba',document=self.doc);data.update(kwargs)
        return self.c.post('/publicidad/cenefas/api/borradores',json=data,headers=self.headers)
    def test_all_eight_templates(self):
        self.assertEqual(len(CATALOG),9)
        for t in CATALOG:
            self.doc['template']=t['id'];self.assertEqual(self.save().status_code,200,t['id'])
    def test_auth_all_routes(self):
        for role in ('compras','sucursales','farmacia','sistemas',None):
            self.login(role)
            for path in ('/','/api/borradores','/api/borradores/abc'):
                self.assertEqual(self.c.get('/publicidad/cenefas'+path).status_code,403)
            self.assertEqual(self.save().status_code,403)
        with self.c.session_transaction() as s:s.clear()
        self.assertEqual(self.c.get('/publicidad/cenefas/').status_code,403)
    def test_csrf(self):
        for headers in ({},{'X-CSRF-Token':'incorrect'}):
            self.assertEqual(self.c.post('/publicidad/cenefas/api/borradores',json={},headers=headers).status_code,403)
    def test_lazy_storage(self):
        self.assertEqual(list(Path(self.temp.name).iterdir()),[])
    def test_persistence_and_revision(self):
        row=self.save().get_json();self.assertEqual(row['revision'],1)
        id=row['id'];self.doc['fields']['oferta']={'color':'#ff0000','fontSize':52,'x':10}
        r=self.save(id=id,revision=1);self.assertEqual(r.get_json()['revision'],2)
        loaded=self.c.get('/publicidad/cenefas/api/borradores/'+id).get_json()
        self.assertEqual(loaded['document'],self.doc)
        self.assertEqual(loaded['author'],'42')
        self.assertEqual(self.save(id=id,revision=1).status_code,409)
        self.assertEqual(len(self.c.get('/publicidad/cenefas/api/borradores').get_json()),1)
        self.assertEqual(sqlite3.connect(str(Path(self.temp.name)/'disenos.sqlite3')).execute('SELECT count(*) FROM drafts').fetchone()[0],1)
    def test_protected_values_and_styles(self):
        for fields in ({'oferta':{'text':'999'}},{'evil':{}},{'oferta':{'position':'fixed'}},{'oferta':{'fontFamily':'url(evil)'}},{'oferta':{'color':'red;display:none'}},{'oferta':{'x':10000}},{'oferta':{'x':float('inf')}},{'oferta':{'bold':1}}):
            self.doc['fields']=fields;self.assertEqual(self.save().status_code,400,fields)
    def test_invalid_payloads(self):
        for payload in ([],None,{'title':[]},{'title':'','document':self.doc},{'title':'x'*101,'document':self.doc}):
            self.assertEqual(self.c.post('/publicidad/cenefas/api/borradores',json=payload,headers=self.headers).status_code,400)
        for k,v in [('template',[]),('elements','bad'),('fields',[]),('background','url(http://evil)')]:
            original=self.doc[k];self.doc[k]=v;self.assertEqual(self.save().status_code,400);self.doc[k]=original
    def test_images_and_custom_elements(self):
        png='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='
        self.doc['elements']=[dict(id='e1',type='image',src=png,style={'width':40,'height':40})]
        self.assertEqual(self.save().status_code,200)
        for src in ('https://external/image.png','data:image/svg+xml;base64,abc','data:image/png;base64,notpng'):
            self.doc['elements'][0]['src']=src;self.assertEqual(self.save().status_code,400)
        self.doc['elements']=[dict(id='e2',type='text',text='<script>alert(1)</script>',style={})]
        self.assertEqual(self.save().status_code,200) # text only, rendered through textContent
    def test_no_publish_route(self):
        for method in ('get','post'):
            self.assertEqual(getattr(self.c,method)('/publicidad/cenefas/publicar',headers=self.headers).status_code,404)
    def test_limit(self):
        self.assertEqual(self.c.post('/publicidad/cenefas/api/borradores',data=b' '*8000001,content_type='application/json',headers=self.headers).status_code,413)
    def test_storage_failure_only_new_module(self):
        with patch('publicidad_cenefas.connect',side_effect=sqlite3.OperationalError('locked')):
            self.assertEqual(self.c.get('/publicidad/cenefas/api/borradores').status_code,503)
            self.assertEqual(self.c.get('/publicidad/cenefas/').status_code,200)
    def test_no_commercial_dependencies(self):
        source=Path(publicidad_cenefas.__file__).read_text(encoding='utf-8')
        for forbidden in ('psycopg','redis','compras','farmacia_folder','logs_bp'):
            self.assertNotIn(forbidden,source)

if __name__=='__main__':unittest.main(verbosity=2)
