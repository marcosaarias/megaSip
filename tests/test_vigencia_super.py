"""Regression tests for the supermarket folder dates in Farmacia.

Run normal tests: python -m unittest discover -s tests -p test_vigencia_super.py -v
PostgreSQL sandbox test: TEST_VIGENCIA_POSTGRES=1 python -m unittest discover -s tests -p test_vigencia_super.py -v
The integration test uses a temporary table and rolls back all changes.
"""
import ast
import os
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd


def load_function(get_connection):
    path = Path(__file__).resolve().parents[1] / "farmacia.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    func = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                and node.name == "obtener_vigencia_super")
    ns = {"get_db_connection": get_connection, "pd": pd}
    exec(compile(ast.Module(body=[func], type_ignores=[]), str(path), "exec"), ns)
    return ns[func.name]


class VigenciaSuperTests(unittest.TestCase):
    def test_native_and_text_dates_supported(self):
        conn = MagicMock()
        cur = conn.cursor.return_value
        cur.fetchone.return_value = {"desde_min": date(2027, 1, 1),
                                     "hasta_max": date(2027, 1, 31)}
        self.assertEqual(load_function(lambda: conn)(), ("01/01/2027", "31/01/2027"))
        query = cur.execute.call_args.args[0]
        for col in ("desde", "hasta"):
            self.assertNotIn(f"TRIM({col})", query)
            self.assertIn(f"pg_typeof({col}) = 'date'::regtype", query)
            self.assertIn(f"THEN {col}::date", query)
            self.assertIn(f"TRIM({col}::text)", query)
        cur.close.assert_called_once()
        conn.close.assert_called_once()

    def test_empty_lot_preserves_placeholder(self):
        conn = MagicMock()
        conn.cursor.return_value.fetchone.return_value = {"desde_min": None, "hasta_max": None}
        self.assertEqual(load_function(lambda: conn)(), ("-", "-"))

    @unittest.skipUnless(os.getenv("TEST_VIGENCIA_POSTGRES") == "1",
                         "Run explicitly against the sandbox PostgreSQL")
    def test_real_postgres_date_and_text(self):
        import psycopg2
        from psycopg2.extras import RealDictCursor
        conn = psycopg2.connect(host=os.environ["DB_HOST"], port=os.getenv("DB_PORT", "5432"),
                                dbname=os.environ["DB_NAME"], user=os.environ["DB_USER"],
                                password=os.environ["DB_PASSWORD"], cursor_factory=RealDictCursor)

        class TestConnection:
            def cursor(self):
                return conn.cursor()

            def close(self):
                pass  # Keep the temporary table in this session.

        try:
            for datatype in ("date", "text"):
                with conn.cursor() as cur:
                    cur.execute("CREATE TEMP TABLE cenefas (tipo_cenefa TEXT, lote_carga TEXT, fecha_carga TIMESTAMP, desde "
                                + datatype + ", hasta " + datatype + ")")
                    cur.execute("""INSERT INTO cenefas VALUES
                        ('minorista','old','2026-12-01','2026-12-01','2026-12-31'),
                        ('minorista','new','2027-01-01','2027-01-02','2027-01-15'),
                        ('minorista','new','2027-01-01','2027-01-01','2027-01-31'),
                        ('mayorista','other','2027-01-02','2027-02-01','2027-02-28')""")
                    if datatype == "text":
                        cur.execute("UPDATE cenefas SET desde = '01/01/2027', hasta = '31/01/2027' WHERE lote_carga = 'new' AND desde = '2027-01-01'")
                self.assertEqual(load_function(TestConnection)(), ("01/01/2027", "31/01/2027"))
                with conn.cursor() as cur:
                    cur.execute("DROP TABLE pg_temp.cenefas")
        finally:
            conn.rollback()
            conn.close()


if __name__ == "__main__":
    unittest.main()
