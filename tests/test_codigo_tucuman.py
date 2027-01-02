"""Regresión de comparación de códigos TEXT en Folder Mayorista Tucumán."""
import ast
import os
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DESTINOS = "CO24,CO25,CO27"
DESDE = date(2027, 1, 2)
HASTA = date(2027, 1, 31)


def load_function():
    path = ROOT / "sucursales/folder_mayorista_tucuman.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                and n.name == "existen_repetidos_folder_tucuman")
    ns = {"SUCURSALES_MAYORISTA_TUCUMAN": DESTINOS,
          "TIPO_CENEFA_MAYORISTA_TUCUMAN": "mayorista"}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), ns)
    return ns[node.name]


def lote(codigo=47449):
    return pd.DataFrame([{"CODIGO": codigo, "desde": DESDE, "hasta": HASTA}])


class CodigoTucumanTests(unittest.TestCase):
    def test_codigo_entero_y_texto_con_filtros(self):
        for codigo in (47449, "47449", "0047449"):
            with self.subTest(codigo=codigo):
                conn = MagicMock()
                cursor = conn.cursor.return_value
                cursor.fetchone.return_value = (1,)
                self.assertEqual(load_function()(lote(codigo), lambda: conn), [codigo])
                query, params = cursor.execute.call_args.args
                self.assertIn("WHERE codigo = CAST(%s AS TEXT)", query)
                self.assertEqual(params, (codigo, "mayorista", DESDE, HASTA, DESTINOS))
                for condition in ("AND tipo_cenefa = %s", "AND desde = %s",
                                  "AND hasta = %s", "AND sucursales = %s"):
                    self.assertIn(condition, query)
                cursor.close.assert_called_once()
                conn.close.assert_called_once()

    @unittest.skipUnless(os.getenv("TEST_CENEFAS_POSTGRES") == "1",
                         "Ejecutar explícitamente contra PostgreSQL del sandbox")
    def test_postgres_codigo_texto_y_aislamiento_regional(self):
        import psycopg2
        conn = psycopg2.connect(host=os.environ["DB_HOST"],
                                port=os.getenv("DB_PORT", "5432"),
                                dbname=os.environ["DB_NAME"],
                                user=os.environ["DB_USER"],
                                password=os.environ["DB_PASSWORD"])

        class TestConnection:
            def cursor(self):
                return conn.cursor()

            def close(self):
                pass

        try:
            with conn.cursor() as cur:
                cur.execute("""CREATE TEMP TABLE cenefas (
                    codigo TEXT, tipo_cenefa TEXT, desde DATE, hasta DATE, sucursales TEXT)""")
                cur.executemany("INSERT INTO cenefas VALUES (%s,%s,%s,%s,%s)", [
                    ("47449", "mayorista", DESDE, HASTA, "CO05,CO12,CO15,MA02"),
                    ("47449", "minorista", DESDE, HASTA, DESTINOS),
                    ("47449", "mayorista", date(2027, 1, 1), HASTA, DESTINOS),
                ])
            fn = load_function()
            self.assertEqual(fn(lote(), TestConnection), [])
            with conn.cursor() as cur:
                cur.execute("INSERT INTO cenefas VALUES (%s,%s,%s,%s,%s)",
                            ("47449", "mayorista", DESDE, HASTA, DESTINOS))
            self.assertEqual(fn(lote(), TestConnection), [47449])
            self.assertEqual(fn(lote("47449"), TestConnection), ["47449"])
            self.assertEqual(fn(lote("0047449"), TestConnection), [])
        finally:
            conn.rollback()
            conn.close()


if __name__ == "__main__":
    unittest.main()
