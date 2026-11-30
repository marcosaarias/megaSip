"""Regresión del mapeo de Cenefas/PROMO sobre el procesador real, sin BD/Redis.

Se sustituyen solo los enriquecimientos EAN/departamento, ajenos al mapeo.
CENEFAS_REGRESSION_FILE habilita la comparación con un archivo real de referencia.
"""
import ast
import contextlib
import hashlib
import io
import os
import re
import unicodedata
import unittest
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook, load_workbook
from werkzeug.datastructures import FileStorage

ROOT = Path(__file__).resolve().parent
if not (ROOT/'compras.py').is_file():
    ROOT = ROOT.parent


def processor():
    tree = ast.parse((ROOT/'compras.py').read_text(encoding='utf-8'))
    namespace = dict(pd=pd, np=np, re=re, unicodedata=unicodedata, datetime=datetime,
                     Decimal=Decimal, InvalidOperation=InvalidOperation, ROUND_DOWN=ROUND_DOWN,
                     BytesIO=io.BytesIO, load_workbook=load_workbook)
    functions = {'normalizar_texto', 'crear_dataframe_solo_valores', 'limpiar_precio',
                 'validar_precios_obligatorios', 'completar_precios_combinados', 'procesar_archivo_cenefas'}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in ('HEADERS', 'ALIAS', 'SUCURSAL_MAP'):
                    namespace[target.id] = ast.literal_eval(node.value)
        elif isinstance(node, ast.FunctionDef) and node.name in functions:
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(ROOT/'compras.py'), 'exec'), namespace)
    for name in ('completar_ean', 'completar_departamento', 'completar_dep'):
        namespace[name] = lambda df: df
    return namespace['procesar_archivo_cenefas']


class ColumnasCenefas(unittest.TestCase):
    def setUp(self):
        self.process = processor()

    def run_excel(self, headers, rows, tipo='minorista'):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Cenefas'
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
        stream = io.BytesIO()
        workbook.save(stream)
        stream.seek(0)
        with contextlib.redirect_stdout(io.StringIO()):
            df, _, error, total = self.process(FileStorage(stream=stream,filename='prueba.xlsx'),tipo,'2026-10-26','2026-11-01')
        self.assertIsNone(error)
        self.assertEqual(total,len(rows))
        return df

    def test_promo_before_cenefas_does_not_replace_explicit_labels(self):
        for tipo in ('minorista','mayorista'):
            with self.subTest(tipo=tipo):
                df=self.run_excel(['CODIGO','DESCRIPCION','NORMAL','OFERTA','PROMO','Cenefas'],[
                    [1,'Primero',100,75,'25%Desc','25% DE DESC. Ud PAGA $....'],
                    [2,'Segundo',100,80,None,'OFERTA'],
                    [3,'Tercero',100,70,'30%Desc','Oferta'],
                ],tipo)
                self.assertEqual(df['cenefa'].tolist(),['25% DE DESC. Ud PAGA $....','OFERTA','Oferta'])
                self.assertEqual(df['CODIGO'].tolist(),[1,2,3])
                self.assertEqual(df['Oferta'].tolist(),[75,80,70])

    def test_cenefas_before_promo_also_works(self):
        df=self.run_excel(['CODIGO','DESCRIPCION','NORMAL','OFERTA','Cenefas','PROMO'],[[1,'Producto',100,75,'OFERTA por 25% desc','25%Desc']])
        self.assertEqual(df.iloc[0]['cenefa'],'OFERTA por 25% desc')

    def test_singular_and_plural_have_priority_over_aliases(self):
        for header in ('CENEFA','Cenefas'):
            df=self.run_excel(['CODIGO','DESCRIPCION','NORMAL','OFERTA','PROMO',header],[[1,'Producto',100,80,'20%Desc','Oferta']])
            self.assertEqual(df.iloc[0]['cenefa'],'Oferta')

    def test_exact_cenefa_takes_priority_when_both_explicit_headers_exist(self):
        df=self.run_excel(['CODIGO','DESCRIPCION','NORMAL','OFERTA','PROMO','Cenefas','Cenefa'],[[1,'Producto',100,80,'20%Desc','Plural','Singular']])
        self.assertEqual(df.iloc[0]['cenefa'],'Singular')

    def test_promo_remains_a_fallback_if_explicit_column_absent(self):
        df=self.run_excel(['CODIGO','DESCRIPCION','NORMAL','OFERTA','PROMO'],[
            [1,'Primero',100,75,'25%Desc'],[2,'Segundo',100,75,None]])
        self.assertEqual(df['cenefa'].tolist(),['25%Desc','25%Desc'])

    def test_no_label_column_retains_oferta_default(self):
        df=self.run_excel(['CODIGO','DESCRIPCION','NORMAL','OFERTA'],[[1,'Producto',100,80]])
        self.assertEqual(df.iloc[0]['cenefa'],'OFERTA')

    def test_empty_explicit_values_keep_existing_fill_policy_without_using_promo(self):
        df=self.run_excel(['CODIGO','DESCRIPCION','NORMAL','OFERTA','PROMO','Cenefas'],[
            [1,'Primero',100,80,'20%Desc',None],
            [2,'Segundo',100,80,'30%Desc','Oferta'],
            [3,'Tercero',100,80,'25%Desc',None]])
        self.assertEqual(df['cenefa'].tolist(),['OFERTA','Oferta','Oferta'])

    def test_real_reference_file_preserves_all_rows_and_labels(self):
        name=os.environ.get('CENEFAS_REGRESSION_FILE')
        if not name:
            self.skipTest('Sin archivo de referencia configurado')
        path=Path(name)
        before=hashlib.sha256(path.read_bytes()).hexdigest()
        workbook=load_workbook(path,read_only=True,data_only=True)
        sheet=workbook['Hoja1']
        original=[row for row in sheet.iter_rows(min_row=2,values_only=True) if isinstance(row[1],(int,float))]
        workbook.close()
        for tipo in ('minorista','mayorista'):
            with self.subTest(tipo=tipo),path.open('rb') as stream,contextlib.redirect_stdout(io.StringIO()):
                df,_,error,total=self.process(FileStorage(stream=stream,filename=path.name),tipo,'2026-10-26','2026-11-01')
                self.assertIsNone(error)
                self.assertEqual(total,len(original))
                self.assertEqual(df['CODIGO'].tolist(),[int(row[1]) for row in original])
                self.assertEqual(df['cenefa'].tolist(),[row[6] for row in original])
                self.assertEqual(Counter(df['cenefa']),Counter(row[6] for row in original))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),before)


if __name__=='__main__':
    unittest.main()