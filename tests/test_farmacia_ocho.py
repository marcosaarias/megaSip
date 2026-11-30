import base64
import struct
import zlib
import test_publicidad_cenefas as base

class OchoTests(base.PublicidadTests):
    def setUp(self):
        super().setUp()
        self.doc['template']='farmacia-8-horizontal'
    def test_landscape_metadata(self):
        from publicidad_cenefas import TEMPLATES
        t=TEMPLATES[self.doc['template']]
        self.assertTrue(t['landscape']);self.assertEqual(t['variant'],8)
        self.assertEqual((t['pageWidth'],t['pageHeight']),(1123,794))
    def test_frame_and_dimensions_persist(self):
        def chunk(kind,data):
            return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
        png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',827,983,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\x00'+b'\xff'*827*3)*983))+chunk(b'IEND',b'')
        self.doc.update(artwork='data:image/png;base64,'+base64.b64encode(png).decode(),labelWidthMm=70.02)
        row=self.save().get_json()
        loaded=self.c.get('/publicidad/cenefas/api/borradores/'+row['id']).get_json()
        self.assertEqual(loaded['document'],self.doc)
    def test_invalid_frame_dimensions(self):
        for width in (0,49.99,70.26,float('inf'),'70'):
            self.doc['labelWidthMm']=width;self.assertEqual(self.save().status_code,400)
        self.doc.pop('labelWidthMm')
        for image in ('https://external/image.png','data:image/svg+xml;base64,abcd',''):
            self.doc['artwork']=image
            if image:self.assertEqual(self.save().status_code,400)
    def test_new_properties_rejected_for_old_formats(self):
        self.doc.update(template='farmacia-4',labelWidthMm=70.02)
        self.assertEqual(self.save().status_code,400)
    def test_unicode_csrf_rejected(self):
        self.assertEqual(self.c.post('/publicidad/cenefas/api/borradores',json={},headers={'X-CSRF-Token':'inválido'}).status_code,403)
