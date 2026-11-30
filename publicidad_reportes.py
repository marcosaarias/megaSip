"""Reportes de competencia, separados de los datos y transmisiones comerciales."""
import hmac
import io
import json
import re
import secrets
import sqlite3
import uuid
from datetime import datetime,timezone
from functools import wraps
from pathlib import Path
from flask import Blueprint,abort,jsonify,render_template,request,send_file,session,url_for
from reportes_competencia.store import SOURCES,connect,directory,now,rows
from reportes_competencia.extract import money

publicidad_reportes_bp=Blueprint('publicidad_reportes',__name__,url_prefix='/publicidad/reportes')
def restricted(fn):
 @wraps(fn)
 def wrapped(*args,**kwargs):
  if not session.get('usuario_id') or session.get('usuario_rol')!='publicidad':abort(403)
  if request.method not in ('GET','HEAD','OPTIONS'):
   token=session.get('competencia_csrf','')
   if not token or not hmac.compare_digest(token.encode(),request.headers.get('X-CSRF-Token','').encode()):abort(403)
  return fn(*args,**kwargs)
 return wrapped

@publicidad_reportes_bp.errorhandler(sqlite3.Error)
@publicidad_reportes_bp.errorhandler(OSError)
def unavailable(error):return jsonify(error='No se pudo acceder al reporte. Reintentá en unos minutos.'),503

@publicidad_reportes_bp.get('/precios/')
@restricted
def precios():
 session.setdefault('competencia_csrf',secrets.token_urlsafe(32))
 return render_template('publicidad/reportes_precios.html',sources=SOURCES,csrf=session['competencia_csrf'])

def parameters():
 source=request.args.get('source','');status=request.args.get('status','');query=request.args.get('q','').strip()[:120]
 if source and source not in SOURCES:abort(400)
 if status not in ('','pending','confirmed','rejected'):abort(400)
 return dict(source=source,status=status,query=query,history=request.args.get('history')=='1')

@publicidad_reportes_bp.get('/api/precios/fuentes')
@restricted
def fuentes():
 c=connect()
 try:
  result=[]
  for key,value in SOURCES.items():
   latest=c.execute('SELECT * FROM jobs WHERE source=? ORDER BY created_at DESC,id DESC LIMIT 1',(key,)).fetchone()
   good=c.execute("SELECT * FROM jobs WHERE source=? AND status='complete' ORDER BY finished_at DESC,id DESC LIMIT 1",(key,)).fetchone()
   def display(row):
    if not row:return None
    item=dict(row)
    if item['status'] in ('failed','partial') and re.search(r'CalledProcessError|HTTPError|\[Errno|/data/|Command ',item['message']):item['message']='No se pudo completar la recopilación de uno o más folletos. Revisá la fuente original; se conserva la última consulta completa disponible.'
    return item
   result.append(dict(id=key,**value,job=display(latest),last_success=display(good)))
  return jsonify(result)
 finally:c.close()

@publicidad_reportes_bp.post('/api/precios/actualizar')
@restricted
def actualizar():
 request.max_content_length=2000;body=request.get_json(silent=True) or {}
 if not isinstance(body,dict) or not isinstance(body.get('source'),str) or body['source'] not in SOURCES:return jsonify(error='Seleccioná un comercio válido.'),400
 source=body['source'];c=connect()
 try:
  c.execute('BEGIN IMMEDIATE')
  active=c.execute("SELECT id FROM jobs WHERE source=? AND status IN ('queued','running')",(source,)).fetchone()
  if active:return jsonify(id=active['id'],existing=True),200
  latest=c.execute('SELECT status,created_at FROM jobs WHERE source=? ORDER BY created_at DESC LIMIT 1',(source,)).fetchone()
  if latest:
   elapsed=(datetime.now(timezone.utc)-datetime.fromisoformat(latest['created_at'])).total_seconds()
   if elapsed<(300 if latest['status']=='failed' else 3600):return jsonify(error='La fuente se consultó recientemente. Esperá antes de volver a actualizar.'),429
  job_id=uuid.uuid4().hex
  c.execute("INSERT INTO jobs(id,source,status,created_at,message,author) VALUES (?,?,'queued',?,'Esperando recopilación',?)",(job_id,source,now(),str(session['usuario_id'])));c.commit()
  return jsonify(id=job_id,existing=False),202
 finally:c.close()

@publicidad_reportes_bp.get('/api/precios/filas')
@restricted
def filas():
 filters=parameters()
 try:page=max(1,min(10000,int(request.args.get('page','1'))))
 except ValueError:abort(400)
 c=connect()
 try:
  sql,params=rows(c,**filters);total=c.execute('SELECT count(*) FROM ('+sql+')',params).fetchone()[0]
  result=c.execute(sql+' ORDER BY d.captured_at DESC,o.source,d.title,o.page,o.id LIMIT 60 OFFSET ?',params+[(page-1)*60]).fetchall()
  return jsonify(total=total,page=page,rows=[serialize(dict(row)) for row in result])
 finally:c.close()

def serialize(row):
 row.pop('image_file',None);row['box']=json.loads(row['box']);row['incomplete_price']=not bool(re.search(r'[,.]\d{2}$',row['raw_price']));row['image_url']=url_for('publicidad_reportes.imagen',observation_id=row['id']);row['pdf_url']=url_for('publicidad_reportes.documento',document_id=row['document_id'])+'#page='+str(row['page']);row['source_name']=SOURCES[row['source']]['name'];return row

@publicidad_reportes_bp.get('/api/precios/observaciones/<observation_id>')
@restricted
def observacion(observation_id):
 c=connect()
 try:
  row=c.execute('''SELECT o.*,d.title AS document_title,d.url AS source_url,d.validity,d.captured_at,d.branch FROM observations o JOIN documents d ON d.id=o.document_id WHERE o.id=?''',(observation_id,)).fetchone()
  if not row:abort(404)
  return jsonify(serialize(dict(row)))
 finally:c.close()

@publicidad_reportes_bp.post('/api/precios/observaciones/<observation_id>')
@restricted
def revisar(observation_id):
 request.max_content_length=5000;data=request.get_json(silent=True)
 try:
  if not isinstance(data,dict):raise ValueError('Revisión inválida.')
  status=data.get('status');product=data.get('product','').strip();conditions=data.get('conditions','').strip();revision=data.get('revision')
  if status not in ('confirmed','rejected'):raise ValueError('Elegí confirmar o descartar.')
  if not 3<=len(product)<=240:raise ValueError('Ingresá una descripción de 3 a 240 caracteres.')
  if not conditions or len(conditions)>500:raise ValueError('Indicá las condiciones del precio (máximo 500 caracteres).')
  if status=='confirmed' and conditions=='Condiciones sin verificar':raise ValueError('Revisá las condiciones del folleto antes de confirmar.')
  if isinstance(revision,bool) or not isinstance(revision,int):raise ValueError('Versión inválida.')
  amount=money(data.get('price',''))
 except (ValueError,TypeError,AttributeError) as error:return jsonify(error=str(error)),400
 c=connect()
 try:
  with c:
   changed=c.execute('''UPDATE observations SET product=?,conditions=?,amount_cents=?,status=?,revision=revision+1,reviewed_by=?,reviewed_at=? WHERE id=? AND revision=?''',(product,conditions,amount,status,str(session['usuario_id']),now(),observation_id,revision)).rowcount
   if not changed:return jsonify(error='El registro cambió en otra ventana. Volvé a abrirlo para revisar la última versión.'),409
  return jsonify(status='ok',revision=revision+1)
 finally:c.close()

def private_file(relative,folder,suffix):
 if not re.fullmatch(folder+r'/[a-f0-9]{32,64}\.'+suffix,relative or ''):abort(404)
 root=directory().resolve();path=(root/relative).resolve()
 if root not in path.parents or not path.is_file():abort(404)
 return path

@publicidad_reportes_bp.get('/precios/evidencia/<observation_id>.jpg')
@restricted
def imagen(observation_id):
 c=connect()
 try:
  row=c.execute('SELECT image_file FROM observations WHERE id=?',(observation_id,)).fetchone()
  if not row:abort(404)
  return send_file(private_file(row['image_file'],'images','jpg'),mimetype='image/jpeg',max_age=0)
 finally:c.close()

@publicidad_reportes_bp.get('/precios/folletos/<document_id>.pdf')
@restricted
def documento(document_id):
 c=connect()
 try:
  row=c.execute('SELECT pdf_file FROM documents WHERE id=?',(document_id,)).fetchone()
  if not row:abort(404)
  return send_file(private_file(row['pdf_file'],'pdfs','pdf'),mimetype='application/pdf',download_name='folleto-competencia.pdf',max_age=0)
 finally:c.close()

@publicidad_reportes_bp.get('/api/precios/folletos')
@restricted
def folletos():
 c=connect()
 try:
  result=c.execute('''SELECT d.* FROM documents d WHERE d.job_id IN (SELECT j.id FROM jobs j WHERE j.id=(SELECT j2.id FROM jobs j2 WHERE j2.source=j.source ORDER BY j2.created_at DESC LIMIT 1)) ORDER BY d.source,d.title''').fetchall()
  return jsonify([dict(id=r['id'],source=SOURCES[r['source']]['name'],title=r['title'],branch=r['branch'],validity=r['validity'],captured_at=r['captured_at'],pages=r['pages'],url=url_for('publicidad_reportes.documento',document_id=r['id']),source_url=r['url']) for r in result])
 finally:c.close()

@publicidad_reportes_bp.get('/precios/excel')
@restricted
def excel():
 from openpyxl import Workbook
 from openpyxl.styles import Font,PatternFill
 c=connect()
 try:
  sql,params=rows(c,**parameters());result=c.execute(sql+' ORDER BY o.source,d.title,o.page,o.id LIMIT 20001',params).fetchall()
 finally:c.close()
 if len(result)>20000:return jsonify(error='El reporte supera 20.000 registros. Ajustá los filtros para descargarlo completo.'),400
 wb=Workbook();ws=wb.active;ws.title='Competencia'
 ws.append(['Comercio','Sucursal / alcance','Descripción','Precio detectado ARS','Estado','Condiciones','Vigencia informada','Fecha de consulta UTC','Folleto','Página','Fuente','Texto leído','Método','Lectura original del importe'])
 def safe(value):
  text=str(value or '')
  return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text
 for r in result:ws.append([safe(SOURCES[r['source']]['name']),safe(r['branch']),safe(r['product']),(r['amount_cents']/100 if r['status']=='confirmed' or re.search(r'[,.]\d{2}$',r['raw_price']) else None),safe({'pending':'Pendiente de revisión','confirmed':'Confirmado','rejected':'Descartado'}[r['status']]),safe(r['conditions']),safe(r['validity'] or 'No identificada'),safe(r['captured_at']),safe(r['document_title']),r['page'],safe(r['source_url']),safe(r['context']),safe(r['method']),safe(r['raw_price'])])
 for cell in ws[1]:cell.font=Font(bold=True);cell.fill=PatternFill('solid',fgColor='FFC400')
 for row in ws.iter_rows(min_row=2,min_col=4,max_col=4):row[0].number_format='#,##0.00'
 for col in ['A','B','E','G','H']:ws.column_dimensions[col].width=25
 for col in ['C','F','I','K','L']:ws.column_dimensions[col].width=48
 ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
 notes=wb.create_sheet('Leer primero');notes.append(['Los precios pendientes son lecturas automáticas y requieren revisión.']);notes.append(['Los datos no modifican precios internos ni cenefas.']);notes.append(['Verificá sucursal, vigencia, IVA, cantidad mínima y medio de pago en cada folleto.']);notes.append(['Maxiconsumo: enlace Moreno; respetar el alcance geográfico de la fuente.'])
 out=io.BytesIO();wb.save(out);out.seek(0)
 return send_file(out,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',as_attachment=True,download_name='precios-competencia.xlsx')
