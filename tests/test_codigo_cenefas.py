"""Regresión de códigos de cenefas TEXT en PostgreSQL.

TEST_CENEFAS_POSTGRES=1 habilita la prueba con tabla temporal en el sandbox.
Se extraen las funciones SQL para no cargar Excel ni Redis al importar compras.
"""
import ast
import os
import unittest
from datetime import datetime, date
from pathlib import Path
from unittest.mock import MagicMock
import uuid

import pandas as pd


def load_functions(get_connection):
    path = Path(__file__).resolve().parents[1] / "compras.py"
    names = {"valor_db", "existen_cenefas_repetidas", "guardar_cenefas_en_db"}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    functions = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    ns = {"get_db_connection": get_connection, "pd": pd,
          "datetime": datetime, "uuid": uuid,
          "validar_precios_obligatorios": lambda df: None}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), "exec"), ns)
    return ns


def lote(codigo=51292, oferta=1650):
    return pd.DataFrame([{
        "CODIGO": codigo, "EAN": "7790000000000", "dep": "1",
        "departamento": "Bebidas", "DESCRIPCION": "Producto de prueba",
        "Normal": 2200, "Oferta": oferta, "cenefa": "Oferta",
        "desde": date(2027, 1, 2), "hasta": date(2027, 1, 31),
        "sucursales": "CO01,CO02",
    }])


class CodigoCenefasTests(unittest.TestCase):
    def test_duplicados_codigo_entero_y_texto(self):
        for codigo in (51292, "51292", "0051292"):
            with self.subTest(codigo=codigo):
                conn = MagicMock()
                cur = conn.cursor.return_value
                cur.fetchone.return_value = (1,)
                fn = load_functions(lambda: conn)["existen_cenefas_repetidas"]
                self.assertEqual(fn(lote(codigo), "saltarefrescos"), [codigo])
                query, params = cur.execute.call_args.args
                self.assertIn("WHERE Codigo = CAST(%s AS TEXT)", query)
                self.assertEqual(params[0], codigo)
                self.assertEqual(params[1:], ("saltarefrescos", date(2027, 1, 2),
                                            date(2027, 1, 31), "CO01,CO02"))
                conn.close.assert_called_once()

    def test_sobrescritura_codigo_entero(self):
        conn = MagicMock()
        cur = conn.cursor.return_value
        fn = load_functions(lambda: conn)["guardar_cenefas_en_db"]
        fn(lote(), "saltarefrescos", sobrescribir=True)
        delete, insert = cur.execute.call_args_list
        self.assertIn("WHERE Codigo = CAST(%s AS TEXT)", delete.args[0])
        self.assertEqual(delete.args[1][0], 51292)
        self.assertEqual(delete.args[1][1], "saltarefrescos")
        self.assertIn("INSERT INTO cenefas", insert.args[0])
        conn.commit.assert_called_once()

    @unittest.skipUnless(os.getenv("TEST_CENEFAS_POSTGRES") == "1",
                         "Ejecutar explícitamente contra PostgreSQL del sandbox")
    def test_real_postgres_codigo_texto(self):
        import psycopg2
        conn = psycopg2.connect(host=os.environ["DB_HOST"],
                                port=os.getenv("DB_PORT", "5432"),
                                dbname=os.environ["DB_NAME"], user=os.environ["DB_USER"],
                                password=os.environ["DB_PASSWORD"])

        class TestConnection:
            def cursor(self):
                return conn.cursor()

            def commit(self):
                pass

            def rollback(self):
                conn.rollback()

            def close(self):
                pass

        try:
            with conn.cursor() as cur:
                cur.execute("""CREATE TEMP TABLE cenefas (
                    codigo TEXT, ean TEXT, dep TEXT, departamento TEXT, descripcion TEXT,
                    normal NUMERIC, oferta NUMERIC, cenefa TEXT, desde DATE, hasta DATE,
                    sucursales TEXT, tipo_cenefa TEXT, fecha_carga TIMESTAMP,
                    lote_carga TEXT, usuario_carga TEXT)""")
            ns = load_functions(TestConnection)
            repeated = ns["existen_cenefas_repetidas"]
            save = ns["guardar_cenefas_en_db"]
            self.assertEqual(repeated(lote(), "saltarefrescos"), [])
            save(lote(), "saltarefrescos")
            self.assertEqual(repeated(lote(), "saltarefrescos"), [51292])
            self.assertEqual(repeated(lote("51292"), "saltarefrescos"), ["51292"])
            self.assertEqual(repeated(lote("0051292"), "saltarefrescos"), [])
            save(lote(), "mayorista")
            otro_destino = lote()
            otro_destino["sucursales"] = "CO03"
            save(otro_destino, "saltarefrescos")
            save(lote(oferta=1600), "saltarefrescos", sobrescribir=True)
            with conn.cursor() as cur:
                cur.execute("SELECT tipo_cenefa, sucursales, oferta FROM cenefas ORDER BY 1, 2")
                self.assertEqual(cur.fetchall(), [
                    ("mayorista", "CO01,CO02", 1650),
                    ("saltarefrescos", "CO01,CO02", 1600),
                    ("saltarefrescos", "CO03", 1650),
                ])
        finally:
            conn.rollback()
            conn.close()


if __name__ == "__main__":
    unittest.main()
