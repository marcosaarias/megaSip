"""Fuentes públicas permitidas; no se accede a cuentas ni se eluden bloqueos."""
import html
import ipaddress
import json
import re
import socket
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from .store import SOURCES

HOSTS={'yaguar.com.ar','www.yaguar.com.ar','www.maxiconsumo.com','maxiconsumo.com','www.vital.com.ar','vital.com.ar'}
def allowed(url):
 u=urllib.parse.urlsplit(url)
 if u.scheme!='https' or u.hostname not in HOSTS or u.username or u.password or u.port not in (None,443):raise ValueError('Dirección de fuente no permitida.')
 for item in socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM):
  if not ipaddress.ip_address(item[4][0]).is_global:raise ValueError('La dirección de la fuente no es pública.')
 return url

class Redirects(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  allowed(newurl);return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(url,max_bytes=2_000_000):
 allowed(url)
 req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; MegaSIP-PriceReport/1.0)','Referer':urllib.parse.urlunsplit(('https',urllib.parse.urlsplit(url).netloc,'/','',''))})
 with urllib.request.build_opener(Redirects()).open(req,timeout=25) as response:
  allowed(response.url)
  length=response.headers.get('Content-Length')
  if length and int(length)>max_bytes:raise ValueError('El documento supera el límite de descarga.')
  data=response.read(max_bytes+1)
  if len(data)>max_bytes:raise ValueError('El documento supera el límite de descarga.')
  return data

class Node:
 def __init__(self,tag='',attrs=None,parent=None):self.tag=tag;self.attrs=attrs or {};self.parent=parent;self.children=[];self.text=[]
 def content(self):return ' '.join(self.text+ [c.content() for c in self.children]).strip()
 def walk(self):
  yield self
  for c in self.children:yield from c.walk()
 def has(self,name):return name in self.attrs.get('class','').split()
class Tree(HTMLParser):
 def __init__(self,source):
  super().__init__(convert_charrefs=True);self.root=Node();self.current=self.root;self.feed(source)
 def handle_starttag(self,tag,attrs):
  n=Node(tag,dict(attrs),self.current);self.current.children.append(n)
  if tag not in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):self.current=n
 def handle_endtag(self,tag):
  p=self.current
  while p.parent:
   if p.tag==tag:self.current=p.parent;return
   p=p.parent
 def handle_data(self,data):self.current.text.append(data)

def discover(source,body):
 text=body.decode('utf-8','replace') if isinstance(body,bytes) else body
 found=[]
 if source=='vital':
  def array(name):
   m=re.search(r'var\s+'+name+r'\s*=\s*(\[.*?\]);',text,re.S)
   if not m:raise ValueError('Cambió la estructura de folletos de Vital.')
   return json.loads(m.group(1))
  branches=array('sucursales');branch=next((b for b in branches if b.get('slug')=='salta'),None)
  if not branch:raise ValueError('No se pudo identificar Vital Salta.')
  items=[f for f in array('folletos') if branch['id'] in f.get('sucursales',[]) and f.get('file')]
  items.sort(key=lambda f:(bool(f.get('especial')),0 if 'semana' in f.get('slug','') and 'fin-de' not in f.get('slug','') else 1))
  for f in items[:3]:found.append(dict(url=f['file'],title=f.get('name') or f.get('title','Folleto Vital'),validity=f.get('date',''),branch='Salta (incluida en el folleto)'))
 else:
  tree=Tree(text)
  if source=='yaguar':
   for n in tree.root.walk():
    if n.has('yaguar-especial') and n.attrs.get('data-pdf'):
     labels=[c.content() for c in n.walk() if c.has('yaguar-especial-tipo')]
     found.append(dict(url=n.attrs['data-pdf'],title=(labels[0] if labels else 'Catálogo Yaguar')+' · Salta',validity='',branch='Salta'))
  elif source=='maxiconsumo':
   for n in tree.root.walk():
    if n.has('pdf-item'):
     a=next((c for c in n.walk() if c.tag=='a' and '.pdf' in c.attrs.get('href','').lower() and c.attrs['href'].startswith('https://')),None)
     if not a:continue
     title=next((c.content() for c in n.walk() if c.has('normal-text')),'Folleto Maxiconsumo')
     found.append(dict(url=a.attrs['href'],title=title,validity='',branch='Enlace Moreno · verificar alcance del folleto'))
   # Current weekly catalogue + short weekend catalogue, not old weekly editions.
   weekly=next((f for f in found if 'revista_' in f['url']),None)
   weekend=next((f for f in found if '/f/d/' in f['url'] or 'fds_' in f['url']),None)
   found=[f for f in (weekly,weekend) if f]
 unique={}
 for f in found:
  url=html.unescape(f['url']);u=urllib.parse.urlsplit(url);url=urllib.parse.urlunsplit((u.scheme,u.netloc,u.path,'',''))
  if u.hostname not in HOSTS or not u.path.lower().endswith('.pdf'):continue
  f.update(url=url,title=' '.join(f['title'].split())[:180]);unique.setdefault(url,f)
 if not unique:raise ValueError('No se encontraron folletos públicos. Revisá la fuente original.')
 return list(unique.values())[:3]
