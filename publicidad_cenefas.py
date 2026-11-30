"""Editor de borradores de Publicidad. No publica ni accede a datos comerciales."""
import base64
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import struct
import uuid
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import Blueprint, abort, jsonify, render_template, request, session

publicidad_cenefas_bp = Blueprint('publicidad_cenefas', __name__, url_prefix='/publicidad/cenefas')
FIELDS = ['promocion', 'descripcion', 'texto_paga', 'oferta', 'normal', 'datos']
CATALOG = []
for family, variants in [('sucursales', [1, 2, 3, 5]), ('farmacia', [1, 2, 3, 4])]:
    for variant in variants:
        suffix = {1: 'grande', 2: 'media', 3: 'tercio', 5: 'quinto'}.get(variant)
        if family == 'sucursales':
            selectors = dict(zip(FIELDS, [f'.cenefa-titulo-{suffix}', f'.descripcion-{suffix}',
                '.texto-paga' if variant == 1 else f'.texto-paga-{suffix}',
                f'.precio-oferta-{suffix}', '.precio-normal-mediano' if variant == 1 else f'.precio-normal-{suffix}',
                '.datos-finales' if variant == 1 else f'.datos-finales-{suffix}']))
            root = {1: '.cenefa-hoja-completa', 2: '.cenefa-media-hoja', 3: '.cenefa-tercio-hoja', 5: '.cenefa-quinto-hoja'}[variant]
        else:
            selectors = dict(zip(FIELDS + ['vigencia'], ['.farmacia-promocion', '.farmacia-descripcion', '.farmacia-texto-paga',
                '.farmacia-precio-oferta', '.farmacia-precio-normal', '.farmacia-datos', '.farmacia-vigencia']))
            root = '.farmacia-cenefa'
        CATALOG.append(dict(id=f'{family}-{variant}', family=family, variant=variant,
                            name=f'{"Sucursales" if family == "sucursales" else "Farmacia"} · {variant} por hoja',
                            root=root, selectors=selectors))
CATALOG.append(dict(id='farmacia-8-horizontal', family='farmacia', variant=8,
    name='Farmacia · 8 por hoja horizontal', root='.botica-cenefa',
    selectors=dict(zip(FIELDS + ['vigencia'], ['.botica-promocion', '.botica-descripcion',
        '.botica-texto-paga', '.botica-oferta', '.botica-normal', '.botica-datos', '.botica-vigencia'])),
    pageWidth=1123, pageHeight=794, landscape=True))
TEMPLATES = {item['id']: item for item in CATALOG}
LABELS = dict(promocion='Promoción', descripcion='Descripción', texto_paga='Texto por unidad',
              oferta='Precio de oferta', normal='Precio normal / unitario', datos='Código y datos', vigencia='Vigencia')


def restricted(fn):
    @wraps(fn)
    def decorated(*args, **kwargs):
        if not session.get('usuario_id') or session.get('usuario_rol') != 'publicidad':
            abort(403)
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            token = session.get('publicidad_cenefas_csrf', '')
            if not token or not hmac.compare_digest(token.encode(), request.headers.get('X-CSRF-Token', '').encode()):
                abort(403)
        return fn(*args, **kwargs)
    return decorated


def connect():
    directory = Path(os.environ.get('PUBLICIDAD_CENEFAS_DIR', Path(__file__).parent / '.local' / 'publicidad-cenefas'))
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    conn = sqlite3.connect(str(directory / 'disenos.sqlite3'), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute('''CREATE TABLE IF NOT EXISTS drafts (
        id TEXT PRIMARY KEY, title TEXT NOT NULL, template TEXT NOT NULL,
        document TEXT NOT NULL, revision INTEGER NOT NULL, author TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''')
    return conn


def bounded(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError('La medida está fuera del rango permitido.')
    return value


def color(value):
    if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}|transparent', value):
        raise ValueError('Color inválido.')
    return value


def validate_png(src, ratio=None):
    if not isinstance(src, str) or not src.startswith('data:image/png;base64,') or len(src) > 1400000:
        raise ValueError('Usá una imagen PNG de hasta 1 MB.')
    try:
        raw = base64.b64decode(src.split(',', 1)[1], validate=True)
        if raw[:16] != b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR' or not raw.endswith(b'\x00\x00\x00\x00IEND\xaeB`\x82'):
            raise ValueError()
        w, h = struct.unpack('>II', raw[16:24])
        if not (0 < w <= 2048 and 0 < h <= 2048):
            raise ValueError()
        if ratio is not None and abs(w / h - ratio) > .02:
            raise ValueError()
    except (ValueError, TypeError, struct.error):
        raise ValueError('Imagen PNG inválida o demasiado grande.') from None
    return src


def validate_document(data):
    if not isinstance(data, dict) or set(data) - {'template', 'background', 'fields', 'elements', 'artwork', 'labelWidthMm'}:
        raise ValueError('Documento inválido.')
    template = TEMPLATES.get(data.get('template'))
    if not template:
        raise ValueError('Elegí una plantilla disponible.')
    result = dict(template=template['id'], background=color(data.get('background', '#ffffff')), fields={}, elements=[])
    if 'artwork' in data or 'labelWidthMm' in data:
        if template['id'] != 'farmacia-8-horizontal':
            raise ValueError('El marco y las medidas corresponden al formato de ocho cenefas.')
        if data.get('artwork'):
            result['artwork'] = validate_png(data['artwork'], ratio=827 / 983)
        if 'labelWidthMm' in data:
            result['labelWidthMm'] = bounded(data['labelWidthMm'], 50, 70.25)
    fields = data.get('fields', {})
    if not isinstance(fields, dict) or set(fields) - set(template['selectors']):
        raise ValueError('Campo dinámico inválido.')
    def style(source):
        if not isinstance(source, dict):
            raise ValueError('Estilo inválido.')
        clean = {}
        ranges = dict(x=(-800, 1123), y=(-1123, 1123), fontSize=(6, 220), lineHeight=(0.7, 3),
                      letterSpacing=(-5, 30), width=(10, 790), height=(4, 1120), opacity=(0, 1))
        for key, value in source.items():
            if key in ranges:
                clean[key] = bounded(value, *ranges[key])
            elif key in ('color', 'backgroundColor'):
                clean[key] = color(value)
            elif key in ('bold', 'italic', 'underline') and isinstance(value, bool):
                clean[key] = value
            elif key == 'fontFamily' and value in ['Arial', 'Anton', 'Georgia', 'Verdana', 'Tahoma']:
                clean[key] = value
            elif key == 'textAlign' and value in ['left', 'center', 'right']:
                clean[key] = value
            else:
                raise ValueError('Propiedad de diseño no permitida.')
        return clean
    result['fields'] = {key: style(value) for key, value in fields.items()}
    elements = data.get('elements', [])
    if not isinstance(elements, list) or len(elements) > 30:
        raise ValueError('Se permiten hasta 30 elementos por diseño.')
    ids = set()
    images = 0
    for item in elements:
        if not isinstance(item, dict) or set(item) - {'id', 'type', 'text', 'src', 'style'}:
            raise ValueError('Elemento inválido.')
        node_id = item.get('id', '')
        if not isinstance(node_id, str) or not re.fullmatch(r'e[a-zA-Z0-9-]{1,50}', node_id) or node_id in ids:
            raise ValueError('Identificador de elemento inválido.')
        ids.add(node_id)
        kind = item.get('type')
        if kind not in ('text', 'shape', 'image'):
            raise ValueError('Tipo de elemento inválido.')
        node = dict(id=node_id, type=kind, style=style(item.get('style', {})))
        if kind == 'text':
            value = item.get('text', '')
            if not isinstance(value, str) or len(value) > 600:
                raise ValueError('Texto demasiado largo (máximo 600 caracteres).')
            node['text'] = value
        if kind == 'image':
            images += 1
            src = item.get('src', '')
            if images > 4 or not isinstance(src, str) or not src.startswith('data:image/png;base64,') or len(src) > 1400000:
                raise ValueError('Se permiten hasta 4 imágenes PNG de 1 MB.')
            node['src'] = validate_png(src)
        result['elements'].append(node)
    return result


@publicidad_cenefas_bp.errorhandler(sqlite3.Error)
@publicidad_cenefas_bp.errorhandler(OSError)
def storage_unavailable(error):
    return jsonify(error='No se pudo acceder a los borradores. Reintentá; el diseño abierto se conserva en pantalla.'), 503


@publicidad_cenefas_bp.get('/')
@restricted
def index():
    session.setdefault('publicidad_cenefas_csrf', secrets.token_urlsafe(32))
    return render_template('publicidad/cenefas_editor.html', catalog=CATALOG, labels=LABELS,
                           csrf=session['publicidad_cenefas_csrf'])


@publicidad_cenefas_bp.get('/api/borradores')
@restricted
def list_drafts():
    conn = connect()
    try:
        rows = conn.execute('SELECT id,title,template,revision,author,created_at,updated_at FROM drafts ORDER BY updated_at DESC LIMIT 200').fetchall()
        return jsonify([dict(row) for row in rows])
    finally:
        conn.close()


@publicidad_cenefas_bp.get('/api/borradores/<draft_id>')
@restricted
def get_draft(draft_id):
    conn = connect()
    try:
        row = conn.execute('SELECT * FROM drafts WHERE id=?', (draft_id,)).fetchone()
        if not row:
            abort(404)
        result = dict(row)
        result['document'] = json.loads(result['document'])
        return jsonify(result)
    finally:
        conn.close()


@publicidad_cenefas_bp.post('/api/borradores')
@restricted
def save_draft():
    # Limit only this request, without changing upload limits of other modules.
    request.max_content_length = 8000000
    data = request.get_json(silent=True)
    try:
        if not isinstance(data, dict) or set(data) - {'id', 'revision', 'title', 'document'}:
            raise ValueError('Solicitud inválida.')
        title = data.get('title', '').strip()
        if not 1 <= len(title) <= 100:
            raise ValueError('Ingresá un nombre de hasta 100 caracteres.')
        document = validate_document(data.get('document'))
        draft_id = data.get('id')
        revision = data.get('revision', 0)
        if draft_id is not None and (not isinstance(draft_id, str) or not re.fullmatch(r'[a-f0-9]{32}', draft_id)):
            raise ValueError('Borrador inválido.')
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
            raise ValueError('Versión inválida.')
    except (ValueError, TypeError, AttributeError) as error:
        return jsonify(error=str(error)), 400
    conn = connect()
    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    try:
        with conn:
            if draft_id:
                changed = conn.execute('UPDATE drafts SET title=?,document=?,revision=revision+1,updated_at=?,author=? WHERE id=? AND revision=? AND template=?',
                    (title, json.dumps(document), now, str(session['usuario_id']), draft_id, revision, document['template'])).rowcount
                if not changed:
                    return jsonify(error='El borrador cambió en otra ventana. Guardá una copia para conservar tu trabajo.'), 409
            else:
                draft_id = uuid.uuid4().hex
                revision = 0
                conn.execute('INSERT INTO drafts VALUES (?,?,?,?,?,?,?,?)',
                    (draft_id, title, document['template'], json.dumps(document), 1, str(session['usuario_id']), now, now))
        return jsonify(id=draft_id, revision=revision + 1, updated_at=now)
    finally:
        conn.close()
