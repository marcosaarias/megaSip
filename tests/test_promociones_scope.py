import unittest
from unittest.mock import patch
import promociones_reader as reader

class PromotionScopeTests(unittest.TestCase):
    def promo(self,name='Promo Desc 20 % Frutas y Verduras',expressions='eval1 = D = VENTA_DEP_MONTO(017)\neval2 = E = VENTA_LISTA(3)\neval3 = V = D - E',prefix='; RECURRENTE\n',target='V'):
        return reader.parse_promotions(prefix+'[promo1]\nactiva=si\n'+expressions+'\naccion=MENSAJE("'+name+'",1) Y DESC_TOTAL(2000,'+target+',123)')[0]
    def test_basket_200_is_not_a_fair(self):
        p=self.promo(name='Promo Desc 20% Mermelada Dulcor',expressions='eval1=V=VENTA_LISTA(200)',prefix='')
        self.assertEqual(reader.promotion_type(p),'Descuento Total')
        self.assertEqual(reader.resolve_materials(p,{'200':{'12','13'}},{}),({'12','13'},'Canasta 200'))
    def test_recurring_chicken_uses_actual_basket_one(self):
        p=self.promo(name='Promo 20 % Desc Pollo Trozado 1',expressions='eval1=V=VENTA_LISTA(1)')
        self.assertEqual(reader.promotion_type(p),'Feria Pollo Trozado')
        self.assertEqual(reader.resolve_materials(p,{'1':{'5441','5442'},'201':{'bad'}},{} )[0],{'5441','5442'})
    def test_department_excludes_basket_instead_of_including_it(self):
        p=self.promo()
        materials,scope=reader.resolve_materials(p,{'3':{'11','outside'}},{'17':{'10','11','12'},'1':{'other'}})
        self.assertEqual(materials,{'10','12'})
        self.assertIn('excluye',scope)
        self.assertEqual(reader.promotion_type(p),'Feria de Frutas y Verduras')
    def test_bakery_without_basket(self):
        p=self.promo(name='Promo Desc 20 % Panaderia - Dep 001',expressions='eval1=V=VENTA_DEP_MONTO(001)')
        self.assertIsNone(p['canasta'])
        self.assertEqual(reader.resolve_materials(p,{}, {'1':{'123','456'}})[0],{'123','456'})
        self.assertEqual(reader.promotion_type(p),'Feria de Panadería')
    def test_missing_department_cannot_be_guessed(self):
        with self.assertRaises(reader.UnknownScope):reader.resolve_materials(self.promo(),{'3':{'bad'}},None)
    def test_missing_exclusion_cannot_be_ignored(self):
        with self.assertRaises(reader.UnknownScope):reader.resolve_materials(self.promo(),{},{'17':{'a'}})
    def test_unknown_conditions_never_return_exclusion_materials(self):
        p=self.promo(name='Jubilados',expressions='eval1=V=VENTA_IVA(2)-VENTA_LISTA(1000)')
        with self.assertRaises(reader.UnknownScope):reader.resolve_materials(p,{'1000':{'bad'}},{})
    def test_sum_of_known_lists(self):
        p=self.promo(expressions='eval1=A=VENTA_LISTA(1)\neval2=B=VENTA_LISTA(2)\neval3=V=A+B')
        self.assertEqual(reader.resolve_materials(p,{'1':{'a'},'2':{'b'}},{})[0],{'a','b'})
    def test_unsafe_expressions_are_not_executed(self):
        p=self.promo(expressions='eval1=V=__import__("os")')
        with self.assertRaises(reader.UnknownScope):reader.resolve_materials(p,{},{})
    def test_next_promotion_comments_do_not_relabel_previous(self):
        text='[promo1]\nactiva=si\nVENTA_LISTA(200)\nMENSAJE("Mermelada",1)\n; RECURRENTE\n; Feria Frutas y Verduras\n[promo2]\nactiva=si\nVENTA_LISTA(1)\nMENSAJE("Promo Frutas y Verduras",1)'
        a,b=reader.parse_promotions(text)
        self.assertFalse(a['recurrente']);self.assertEqual(reader.promotion_type(a),'Descuento Total')
        self.assertTrue(b['recurrente']);self.assertEqual(reader.promotion_type(b),'Feria de Frutas y Verduras')
    def test_utf8_bom_and_legacy_latin1(self):
        self.assertEqual(reader.decode_ini('Panadería'.encode('utf-8-sig')),'Panadería')
        self.assertEqual(reader.decode_ini('Panadería'.encode('latin-1')),'Panadería')
    def test_department_scope_is_used_in_load_branch(self):
        content=b'; RECURRENTE\n[promo1]\nactiva=si\neval1=D=VENTA_DEP_MONTO(017)\neval2=E=VENTA_LISTA(3)\neval3=V=D-E\naccion=MENSAJE("Frutas y Verduras",1) Y DESC_TOTAL(2000,V,123)'
        cfg={'IP_CAJAS_CO01':'192.0.2.1','MATERIALES_DESCRIPCION_CO01':r'192.0.2.1\cajas\diego'}
        with patch.object(reader,'configuration',return_value=cfg),patch.object(reader,'read_remote',side_effect=[content,b'basket',b'mplu']),patch.object(reader,'read_dbf',side_effect=[[{'ID':3,'COD':11}],[{'COD':'000010','DEP':17,'DES':'Apple'},{'COD':'000011','DEP':17,'DES':'Excluded'},{'COD':'12','DEP':1,'DES':'Bread'}]]):
            rows,warnings=reader.load_branch('CO01')
        self.assertEqual([r['material'] for r in rows],['10']);self.assertTrue(rows[0]['detalle']);self.assertEqual(warnings,[])
    def test_unknown_scope_shows_summary_without_wrong_materials(self):
        content=b'[promo1]\nactiva=si\neval1=V=VENTA_IVA(2)-VENTA_LISTA(1000)\naccion=DESC_TOTAL(1000,V,123)'
        with patch.object(reader,'configuration',return_value={'IP_CAJAS_CO01':'192.0.2.1'}),patch.object(reader,'read_remote',side_effect=[content,b'basket']),patch.object(reader,'read_dbf',return_value=[{'ID':1000,'COD':999}]):
            rows,warnings=reader.load_branch('CO01')
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['material'],'—');self.assertFalse(rows[0]['detalle'])
        self.assertTrue(warnings)

if __name__=='__main__':unittest.main()