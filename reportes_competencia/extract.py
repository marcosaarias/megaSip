"""Detección de candidatos. Nunca confirma precios ni modifica precios internos."""
import csv
import io
import re
import statistics
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

PRICE=re.compile(r'^\$?\s*(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}$')
MARKETING=re.compile(r'^(?:FINAL|PRECIO|PRECIOS|IVA|C[ÓO]D|C[ÓO]DIGO|OFERTA|OFERTAS|EXCLUSIVO|AHORRO|PAGANDO|TRANSFERENCIA|QR|MAYORISTA|M[ÍI]NIMO|CONTADO|CON|SIN|EL|LA|DE|EN|POR|AL|UNIDAD|UNITARIO)$',re.I)
def money(text):
 s=str(text).strip().replace('$','').replace(' ','')
 if not re.fullmatch(r'(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}',s):raise ValueError('Usá un precio con dos decimales, por ejemplo 1.579,90.')
 try:value=int(Decimal(s.replace('.','').replace(',','.'))*100)
 except InvalidOperation:raise ValueError('Precio inválido.') from None
 if not 0<value<=10_000_000_000:raise ValueError('Precio fuera de rango.')
 return value

def text_words(xml):
 root=ET.fromstring(xml);page=next((p for p in root.iter() if p.tag.rsplit('}',1)[-1]=='page'),None)
 if page is None:return []
 width=float(page.attrib['width']);height=float(page.attrib['height'])
 result=[]
 for n in page.iter():
  if n.tag.rsplit('}',1)[-1]!='word' or not n.text:continue
  a=n.attrib;result.append(dict(text=n.text.strip(),x=float(a['xMin'])/width*1000,y=float(a['yMin'])/height*1000,
   w=(float(a['xMax'])-float(a['xMin']))/width*1000,h=(float(a['yMax'])-float(a['yMin']))/height*1000,confidence=100))
 return result

def ocr_words(tsv,width,height):
 result=[]
 for r in csv.DictReader(io.StringIO(tsv),delimiter='\t'):
  try:
   confidence=float(r['conf']);s=r['text'].strip()
   if int(r['level'])!=5 or confidence<35 or not s:continue
   result.append(dict(text=s,x=int(r['left'])/width*1000,y=int(r['top'])/height*1000,w=int(r['width'])/width*1000,h=int(r['height'])/height*1000,confidence=confidence))
  except (ValueError,KeyError):continue
 return result

def candidates(words,source=''):
 if not words:return []
 median=statistics.median(w['h'] for w in words if w['h']>0)
 result=[];used=set()
 for index,w in enumerate(words):
  raw=w['text'].strip(' *;:()');amount=None;box=dict(w)
  if PRICE.fullmatch(raw):
   try:amount=money(raw)
   except ValueError:continue
  elif re.fullmatch(r'\$\d+\.\d{2}',raw):
   amount=money(raw.replace('.',','))
  elif re.fullmatch(r'\$?(?:\d{1,3}(?:\.\d{3})+|\d{2,7})[,]?',raw) and (w['h']>=median*1.2 or raw.startswith('$')):
   # Some leaflets print the cents in a separate, smaller text element.
   options=[]
   for j,c in enumerate(words):
    if j==index or j in used:continue
    cents=c['text'].strip(' ,.;')
    if re.fullmatch(r'\d{2}',cents) and -2<=c['x']-(w['x']+w['w'])<=max(25,w['h']*1.3) and abs(c['y']-w['y'])<=w['h']*.8 and c['h']<=w['h']*1.15:
     options.append((c['x']-(w['x']+w['w']),j,c,cents))
   if options:
    _,j,c,cents=min(options,key=lambda x:abs(x[0]));raw=raw.rstrip(',')+','+cents
    try:amount=money(raw)
    except ValueError:continue
    used.add(j);box['w']=max(w['x']+w['w'],c['x']+c['w'])-w['x'];box['h']=max(w['y']+w['h'],c['y']+c['h'])-w['y']
   elif raw.startswith('$') and not raw.endswith(','):
    amount=money(raw+',00') # Kept as incomplete; UI/export require cents to be checked.
  if amount is None or index in used:continue
  if amount<10000 and not raw.startswith('$'):
   if any(re.fullmatch(r'(?:kg|gr|g|lt|l|ml|cc)\.?',n['text'],re.I) and 0<=n['x']-(w['x']+w['w'])<20 and abs(n['y']-w['y'])<w['h'] for n in words):continue
  cx=w['x']+w['w']/2;cy=w['y']+w['h']/2
  nearby=[n for n in words if abs(n['x']+n['w']/2-cx)<135 and cy-105<n['y']<cy+80]
  nearby.sort(key=lambda n:(round(n['y']/6),n['x']))
  context=' '.join(n['text'] for n in nearby)[:1200]
  descriptions=[n for n in nearby if re.search('[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]',n['text']) and not MARKETING.fullmatch(n['text'].strip(' .:$')) and n['text'] not in ('$',)]
  before=[n for n in descriptions if n['y']<cy and cy-n['y']<85]
  after=[n for n in descriptions if n['y']>=cy and n['y']-cy<65]
  selected=before if len(before)>=2 else after
  if source=='maxiconsumo':
   # This supplier commonly places the price at the upper right of the product.
   band=cx-80
   below=[n for n in words if abs(n['x']+n['w']/2-band)<135 and cy+25<n['y']<cy+185 and re.search('[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]',n['text']) and not MARKETING.fullmatch(n['text'].strip(' .:$'))]
   if below:
    first=min(n['y'] for n in below)
    selected=sorted([n for n in words if abs(n['x']+n['w']/2-band)<135 and first-2<=n['y']<=first+18 and not re.match(r'C[ÓO]D[:.]',n['text'],re.I)],key=lambda n:(round(n['y']/6),n['x']))
    nearby=sorted([n for n in words if abs(n['x']+n['w']/2-band)<155 and cy-25<n['y']<first+30],key=lambda n:(round(n['y']/6),n['x']))
    context=' '.join(n['text'] for n in nearby)[:1200]
  title=' '.join(n['text'] for n in selected).strip()[:240] or 'Descripción pendiente de revisión'
  result.append(dict(product=title,amount_cents=amount,raw_price=raw,context=context,box=[round(box[k],2) for k in ('x','y','w','h')]))
 # Eliminate duplicate text layers without merging different prices or conditions.
 unique={}
 for r in result:unique.setdefault((r['amount_cents'],round(r['box'][0]/4),round(r['box'][1]/4)),r)
 return list(unique.values())[:250]

def validity(text):
 m=re.search(r'(?:v[áa]lid[oa]\s+)?(?:desde\s+el\s+|del\s+)?(\d{1,2}[/.]\d{1,2}(?:[/.]\d{2,4})?)\s*(?:al|hasta(?:\s+el)?)\s*(\d{1,2}[/.]\d{1,2}(?:[/.]\d{2,4})?)',text,re.I)
 return m.group(0)[:100] if m else ''
