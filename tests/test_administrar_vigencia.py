"""Regresión: editar sucursales con vigencias históricas DD/MM/YYYY."""
from datetime import date, datetime
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

from flask import Blueprint, Flask

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
with patch.dict(sys.modules, {'logs': MagicMock()}):
    spec = importlib.util.spec_from_file_location('admin_vigencia_test', ROOT/'sucursales/administrar_cenefas.py')
    admin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(admin)


class VigenciaTest(unittest.TestCase):
    def test_vigencia_valida_al_cambiar_mes_y_anio(self):
        for desde, hasta in [
            ('28/10/2026', '01/11/2026'), ('30/12/2026', '02/01/2027'),
            ('2026-10-28', '2026-11-01'), ('28/10/2026', '2026-11-01'),
            (date(2026,10,28), date(2026,11,1)),
            (datetime(2026,10,28), datetime(2026,11,1)),
            (None,None), ('',''),
        ]:
            with self.subTest(desde=desde,hasta=hasta):
                admin.validar_vigencia(57226, desde, hasta)

    def test_fechas_invertidas_o_invalidas_se_rechazan(self):
        for desde, hasta in [
            ('01/11/2026','28/10/2026'),('2026-11-01','2026-10-28'),
            ('31/02/2026','01/11/2026'),('invalida','01/11/2026'),
        ]:
            with self.subTest(desde=desde,hasta=hasta), self.assertRaises(ValueError):
                admin.validar_vigencia(57226, desde, hasta)

    def test_editar_solo_sucursales_no_rechaza_vigencia_entre_meses(self):
        conn=MagicMock()
        cur=conn.cursor.return_value
        cur.rowcount=1
        cur.fetchall.return_value=[(57226,'28/10/2026','01/11/2026')]
        app=Flask(__name__)
        app.config.update(SECRET_KEY='prueba',TESTING=True)
        bp=Blueprint('compras',__name__,url_prefix='/compras')
        admin.registrar_rutas_administrar_cenefas(bp,lambda:conn,lambda x:x)
        app.register_blueprint(bp)
        client=app.test_client()
        with client.session_transaction() as s:
            s.update(usuario_id=1,usuario_rol='compras',usuario_nombre='prueba')
        r=client.post('/compras/cenefas/administrar/actualizar',data={
            'cambios':json.dumps([{'id':57226,'columna':'sucursales','valor':'CO01,CO02'}]),
        })
        self.assertEqual(r.status_code,200)
        conn.commit.assert_called_once()
        conn.rollback.assert_not_called()
        sql,params=cur.execute.call_args_list[0].args
        self.assertIn('SET sucursales = %s',sql)
        self.assertEqual(params,('CO01,CO02',57226))


if __name__=='__main__':
    unittest.main()
