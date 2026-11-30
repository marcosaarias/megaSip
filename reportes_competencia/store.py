import os
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

SOURCES = {
 'yaguar':dict(name='Yaguar',branch='Salta',url='https://yaguar.com.ar/salta/catalogos-y-ofertas/',note='Catálogos publicados para Salta.'),
 'maxiconsumo':dict(name='Maxiconsumo',branch='Moreno / alcance del folleto',url='https://www.maxiconsumo.com/sucursal_moreno/ofertas',note='El enlace corresponde a Moreno. Revisá la zona, el canal de venta y las condiciones de cada folleto.'),
 'vital':dict(name='Vital',branch='Salta',url='https://www.vital.com.ar/ofertas/',note='Sólo folletos que la fuente identifica para la sucursal Salta.')}

def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def directory():return Path(os.environ.get('COMPETENCIA_DATA_DIR',Path(__file__).resolve().parents[1]/'.local'/'reportes-competencia'))
def connect():
 p=directory();p.mkdir(parents=True,exist_ok=True,mode=0o770)
 if os.name!='nt':
  if os.geteuid()==0:os.chown(p,-1,int(os.environ.get('COMPETENCIA_GID','1001')))
  try:os.chmod(p,0o2770)
  except PermissionError:pass
 c=sqlite3.connect(str(p/'reportes.sqlite3'),timeout=10);c.row_factory=sqlite3.Row
 if os.name!='nt':
  try:os.chmod(p/'reportes.sqlite3',0o660)
  except PermissionError:pass
 c.execute('PRAGMA busy_timeout=10000')
 c.executescript('''
 CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,source TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,started_at TEXT,finished_at TEXT,message TEXT NOT NULL DEFAULT '',done INTEGER NOT NULL DEFAULT 0,total INTEGER NOT NULL DEFAULT 0,author TEXT);
 CREATE INDEX IF NOT EXISTS jobs_source_time ON jobs(source,created_at DESC);
 CREATE UNIQUE INDEX IF NOT EXISTS jobs_one_active ON jobs(source) WHERE status IN ('queued','running');
 CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,job_id TEXT NOT NULL,source TEXT NOT NULL,title TEXT NOT NULL,url TEXT NOT NULL,sha256 TEXT NOT NULL,pdf_file TEXT NOT NULL,pages INTEGER NOT NULL,validity TEXT NOT NULL DEFAULT '',captured_at TEXT NOT NULL,branch TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS documents_job ON documents(job_id);
 CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY,job_id TEXT NOT NULL,document_id TEXT NOT NULL,source TEXT NOT NULL,page INTEGER NOT NULL,product TEXT NOT NULL,amount_cents INTEGER NOT NULL,raw_price TEXT NOT NULL,context TEXT NOT NULL,conditions TEXT NOT NULL DEFAULT 'Condiciones sin verificar',image_file TEXT NOT NULL,box TEXT NOT NULL,method TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',revision INTEGER NOT NULL DEFAULT 1,reviewed_by TEXT,reviewed_at TEXT);
 CREATE INDEX IF NOT EXISTS observations_job ON observations(job_id);
 CREATE INDEX IF NOT EXISTS observations_source ON observations(source,status);
 ''')
 c.commit();return c

def filters(c,source='',query='',status='',history=False):
 clauses=[];params=[]
 if not history:
  clauses.append("o.job_id IN (SELECT j.id FROM jobs j WHERE j.status IN ('complete','partial') AND j.id=(SELECT j2.id FROM jobs j2 WHERE j2.source=j.source AND j2.status IN ('complete','partial') ORDER BY (j2.status='complete') DESC,j2.finished_at DESC,j2.id DESC LIMIT 1))")
 if source:clauses.append('o.source=?');params.append(source)
 if status:clauses.append('o.status=?');params.append(status)
 if query:clauses.append("(o.product LIKE ? ESCAPE '\\' OR o.context LIKE ? ESCAPE '\\')");q='%'+query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%';params.extend([q,q])
 return (' WHERE '+' AND '.join(clauses) if clauses else ''),params

def rows(c,**kwargs):
 where,params=filters(c,**kwargs)
 return '''SELECT o.*,d.title AS document_title,d.url AS source_url,d.validity,d.captured_at,d.branch FROM observations o JOIN documents d ON d.id=o.document_id'''+where,params
