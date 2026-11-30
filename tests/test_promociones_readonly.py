import unittest
import tempfile
import sys
import types
from datetime import date
from unittest.mock import patch, MagicMock
import promociones_reader as reader

class PromotionsReadOnlyTests(unittest.TestCase):
    def test_active_spacing_and_disabled(self):
        content='[promo1]\nACTIVA=SI\nVENTA_LISTA(200)\n[promo2]\nactiva = no\nVENTA_LISTA(201)\n[promo3]\nactiva   =   si ;ok\nVENTA_LISTA(206)'
        self.assertEqual([p['canasta'] for p in reader.parse_promotions(content)],['200','206'])
    def test_dates_and_discount(self):
        promo=reader.parse_promotions('[promo1]\nactiva=si\nVENTA_LISTA(200)\nEN_FECHA(20261001,20261027)\nDESC_TOTAL(2550,0,123)')[0]
        self.assertEqual(promo['porcentaje'],25.5)
        self.assertEqual(promo['descarga'],'123')
        self.assertEqual(reader.period_status(promo,date(2026,10,27))[0],'Vigente')
        self.assertEqual(reader.period_status(promo,date(2026,10,28))[0],'Vencido')
        self.assertEqual(reader.period_status(promo,date(2026,9,30))[0],'Proxima')
    def test_invalid_and_missing_dates(self):
        self.assertEqual(reader.period_status(dict(desde=None,hasta=None))[0],'Sin fecha')
        self.assertEqual(reader.period_status(dict(desde='20261301',hasta='20261001'))[0],'Fecha invalida')
        self.assertEqual(reader.period_status(dict(desde='20261002',hasta='20261001'))[0],'Fecha invalida')
    def test_only_read_binary_remote(self):
        smb=types.ModuleType('smbclient');smb.open_file=MagicMock()
        smb.open_file.return_value.__enter__.return_value.read.return_value=b'content'
        with patch.dict(sys.modules,{'smbclient':smb}):
            self.assertEqual(reader.read_remote(r'\\server\cajas\diego\promo.ini',dict(PROMOCIONES_SMB_USERNAME='reader',PROMOCIONES_SMB_PASSWORD='unused'),'CO01'),b'content')
        kwargs=smb.open_file.call_args.kwargs
        self.assertEqual(kwargs['mode'],'rb');self.assertEqual(kwargs['connection_timeout'],5)
        self.assertNotIn('write',kwargs)
    def test_missing_credentials_never_connects(self):
        smb=types.ModuleType('smbclient');smb.open_file=MagicMock()
        with patch.dict(sys.modules,{'smbclient':smb}),self.assertRaises(reader.PromotionReadError):reader.read_remote('path',{},'CO01')
        smb.open_file.assert_not_called()
    def test_transport_errors_are_clear(self):
        smb=types.ModuleType('smbclient');smb.open_file=MagicMock(side_effect=OSError('private details'))
        with patch.dict(sys.modules,{'smbclient':smb}),self.assertRaises(reader.PromotionReadError) as caught:
            reader.read_remote('path',dict(PROMOCIONES_SMB_USERNAME='reader',PROMOCIONES_SMB_PASSWORD='secret'),'CO01')
        self.assertNotIn('secret',str(caught.exception));self.assertNotIn('private',str(caught.exception))
    def test_no_promotions_does_not_read_dbfs(self):
        with patch.object(reader,'configuration',return_value={'IP_CAJAS_CO01':'192.0.2.1'}),patch.object(reader,'read_remote',return_value=b'[promo1]\nactiva=no') as read:
            self.assertEqual(reader.load_branch('CO01',lambda b:'type'),([],[]))
            self.assertEqual(read.call_count,1)
            self.assertEqual(read.call_args.args[0],r'\\192.0.2.1\cajas\diego\promo.ini')
    def test_bad_branch(self):
        with patch.object(reader,'configuration',return_value={}),patch.object(reader,'read_remote') as read,self.assertRaises(reader.PromotionReadError):reader.load_branch('../bad',str)
        read.assert_not_called()
    def test_full_lookup_reads_baskets_once(self):
        config={'IP_CAJAS_CO01':'192.0.2.1','MATERIALES_DESCRIPCION_CO01':r'192.0.2.1\cajas\diego'}
        content=b'[promo1]\nactiva=si\nVENTA_LISTA(200)\n[promo2]\nactiva=si\nVENTA_LISTA(200)'
        with patch.object(reader,'configuration',return_value=config),patch.object(reader,'read_remote',side_effect=[content,b'baskets',b'descriptions']) as read,patch.object(reader,'read_dbf',side_effect=[[{'Id':200,'Cod':'0012'}],[{'COD':'12','DES':'Producto'}]]) as dbf:
            rows,warnings=reader.load_branch('CO01',lambda b:'Feria')
        self.assertEqual(len(rows),2);self.assertEqual(rows[0]['descripcion'],'Producto');self.assertEqual(warnings,[])
        self.assertEqual(dbf.call_count,2)
        self.assertEqual(read.call_args_list[-1].args[0],r'\\192.0.2.1\cajas\diego\mplu.dbf')
    def test_local_dbf_temporary_file_cleaned(self):
        paths=[]
        def fake(path,**kwargs):
            from pathlib import Path
            paths.append(Path(path));self.assertEqual(Path(path).read_bytes(),b'dbf bytes');return [{'COD':1}]
        with patch.object(reader,'DBF',side_effect=fake):self.assertEqual(reader.read_dbf(b'dbf bytes','canastas.dbf'),[{'COD':1}])
        self.assertFalse(paths[0].exists())

if __name__=='__main__':unittest.main()