import hashlib
import json
import logging
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time
import uuid
from .store import connect,directory,now,SOURCES
from .sources import discover,fetch
from .extract import text_words,ocr_words,candidates,validity

def command(args,timeout=90):
 result=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=True,env={**os.environ,'OMP_THREAD_LIMIT':'1'})
 return result.stdout

def claim():
 c=connect()
 try:
  c.execute('BEGIN IMMEDIATE')
  row=c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at,id LIMIT 1").fetchone()
  if row:c.execute("UPDATE jobs SET status='running',started_at=?,message='Consultando folletos públicos' WHERE id=?",(now(),row['id']))
  c.commit();return dict(row) if row else None
 finally:c.close()

def progress(job,message,done=None,total=None):
 c=connect()
 try:
  c.execute('UPDATE jobs SET message=?,done=COALESCE(?,done),total=COALESCE(?,total) WHERE id=?',(message,done,total,job));c.commit()
 finally:c.close()

def run(job):
 root=directory();started=time.monotonic();job_id=job['id'];source=job['source'];count=0;pages_done=0;errors=[]
 if sum(p.stat().st_size for p in root.rglob('*') if p.is_file())>2_000_000_000:raise ValueError('El almacenamiento del reporte alcanzó su límite. Contactá a Sistemas.')
 docs=discover(source,fetch(SOURCES[source]['url']))
 (root/'pdfs').mkdir(exist_ok=True);(root/'images').mkdir(exist_ok=True)
 for number,doc in enumerate(docs,1):
  progress(job_id,f'Descargando folleto {number} de {len(docs)}')
  try:
   data=fetch(doc['url'],32_000_000)
   if not data.startswith(b'%PDF-'):raise ValueError('La fuente no entregó un PDF válido.')
   sha=hashlib.sha256(data).hexdigest();pdf_file='pdfs/'+sha+'.pdf';pdf=root/pdf_file
   if not pdf.exists():pdf.write_bytes(data)
   info=command(['pdfinfo',str(pdf)],30).decode('utf-8','replace');m=re.search(r'^Pages:\s*(\d+)',info,re.M)
   if not m:raise ValueError('No se pudo leer el número de páginas.')
   pages=int(m.group(1))
   if pages>60 or pages_done+pages>90:raise ValueError('El folleto supera el límite de páginas por consulta.')
   doc_id=uuid.uuid4().hex;captured=now();c=connect()
   try:
    c.execute('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?)',(doc_id,job_id,source,doc['title'],doc['url'],sha,pdf_file,pages,doc.get('validity',''),captured,doc['branch']));c.commit()
   finally:c.close()
   with tempfile.TemporaryDirectory(prefix='competencia-') as scratch:
    temp=Path(scratch)
    for page in range(1,pages+1):
     if time.monotonic()-started>1800:raise ValueError('Se alcanzó el límite de tiempo de la recopilación.')
     progress(job_id,f'Folleto {number}/{len(docs)} · página {page}/{pages}',pages_done, pages_done+(pages-page+1))
     xml=temp/'text.html';command(['pdftotext','-f',str(page),'-l',str(page),'-bbox','-enc','UTF-8',str(pdf),str(xml)],30)
     words=text_words(xml.read_text(encoding='utf-8'));found=candidates(words,source);method='Texto del folleto'
     if not found:
      prefix=temp/'ocr';command(['pdftoppm','-f',str(page),'-l',str(page),'-singlefile','-r','180','-scale-to','2600','-png',str(pdf),str(prefix)])
      image=prefix.with_suffix('.png');raw=image.read_bytes();w,h=struct.unpack('>II',raw[16:24])
      tsv=command(['tesseract',str(image),'stdout','-l','spa','--psm','11','tsv']).decode('utf-8','replace')
      words=ocr_words(tsv,w,h);found=candidates(words,source);method='Lectura automática de imagen'
     if not doc.get('validity'):
      v=validity(' '.join(w['text'] for w in words))
      if v:
       doc['validity']=v;c=connect();c.execute('UPDATE documents SET validity=? WHERE id=?',(v,doc_id));c.commit();c.close()
     if found:
      image_key=uuid.uuid4().hex;prefix=root/'images'/image_key
      command(['pdftoppm','-f',str(page),'-l',str(page),'-singlefile','-r','120','-scale-to','2000','-jpeg','-jpegopt','quality=78',str(pdf),str(prefix)])
      c=connect()
      try:
       for item in found:
        if count>=5000:break
        c.execute('''INSERT INTO observations(id,job_id,document_id,source,page,product,amount_cents,raw_price,context,image_file,box,method) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
         (uuid.uuid4().hex,job_id,doc_id,source,page,item['product'],item['amount_cents'],item['raw_price'],item['context'],'images/'+image_key+'.jpg',json.dumps(item['box']),method));count+=1
       c.commit()
      finally:c.close()
     pages_done+=1
  except Exception as error:
   errors.append(type(error).__name__+': '+str(error)[:180]);logging.exception('source=%s document=%s failed',source,number)
 c=connect()
 try:
  # A failed/partial collection never replaces the last complete one.
  status=('partial' if count else 'failed') if errors else ('complete' if count else 'failed')
  message=(f'Recopilación incompleta: {count} candidatos. '+ '; '.join(errors)) if errors else (f'{count} precios detectados; pendientes de revisión. {pages_done} páginas consultadas.' if count else 'No se detectaron precios con suficiente información. Revisá los folletos originales; se conserva la consulta anterior.')
  c.execute('UPDATE jobs SET status=?,finished_at=?,message=?,done=?,total=? WHERE id=?',(status,now(),message[:900],pages_done,pages_done,job_id));c.commit()
 finally:c.close()
 print(json.dumps(dict(source=source,status=status,candidates=count,pages=pages_done)),flush=True)

def main():
 logging.basicConfig(level=logging.WARNING)
 c=connect()
 # The collector has exactly one replica. Interrupted work can be retried manually.
 c.execute("UPDATE jobs SET status='failed',finished_at=?,message='La recopilación se interrumpió. Podés volver a actualizar.' WHERE status='running'",(now(),));c.commit();c.close()
 while True:
  job=claim()
  if job:
   try:run(job)
   except Exception as error:
    logging.exception('job failed');c=connect();c.execute("UPDATE jobs SET status='failed',finished_at=?,message=? WHERE id=?",(now(),str(error)[:500],job['id']));c.commit();c.close()
  if os.environ.get('COMPETENCIA_ONCE')=='1':break
  if not job:time.sleep(3)
if __name__=='__main__':main()
