"""Acceso exclusivo de lectura a promociones SMB; nunca escribe en las cajas."""
import os
import re
import tempfile
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from dotenv import dotenv_values
from dbfread import DBF


class PromotionReadError(Exception):
    pass


def configuration():
    values = dict(dotenv_values(Path(__file__).with_name('.env')))
    values.update(os.environ)
    return values


def normalize_code(value):
    return str(value).strip().lstrip('0') or '0'


def read_remote(path, config, branch):
    # No API of writing, deleting, renaming or creating remote files is used.
    import smbclient
    username = config.get('PROMOCIONES_SMB_USERNAME_' + branch) or config.get('PROMOCIONES_SMB_USERNAME')
    password = config.get('PROMOCIONES_SMB_PASSWORD_' + branch) or config.get('PROMOCIONES_SMB_PASSWORD')
    if not username or not password:
        raise PromotionReadError('Faltan las credenciales de lectura SMB para consultar las promociones.')
    try:
        with smbclient.open_file(path, mode='rb', username=username, password=password,
                                 connection_timeout=5, share_access='rwd') as stream:
            data = stream.read(64 * 1024 * 1024 + 1)
        if len(data) > 64 * 1024 * 1024:
            raise PromotionReadError('El archivo de promociones supera el limite de lectura.')
        return data
    except PromotionReadError:
        raise
    except Exception as error:
        raise PromotionReadError('No se pudo leer el archivo compartido. Verifique conexion, permisos y existencia del archivo.') from error


def decode_ini(data):
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('latin-1')


def parse_promotions(content):
    content = content.lstrip('\ufeff').replace('\r\n', '\n')
    headers = list(re.finditer(r'^[ \t]*\[(promo\d+)\][ \t]*$', content, re.M | re.I))
    result = []
    for i, header in enumerate(headers):
        block = content[header.end():headers[i+1].start() if i+1<len(headers) else len(content)]
        # Comments before the NEXT header must not become this promotion's name.
        lines = [line for line in block.splitlines() if not line.lstrip().startswith((';','#'))]
        block = '\n'.join(lines)
        if not re.search(r'^\s*activa\s*=\s*si\s*(?:[;#].*)?$', block, re.I | re.M):
            continue
        comments = []
        for line in reversed(content[:header.start()].splitlines()):
            if not line.strip():
                continue
            if not line.lstrip().startswith(';'):
                break
            comments.append(line.lstrip()[1:].strip())
        message = re.search(r'MENSAJE\s*\(\s*"((?:[^"\\]|\\.)*)"', block, re.I)
        name = message.group(1) if message else next((s for s in comments if s.upper()!='RECURRENTE'),header.group(1))
        lists = re.findall(r'VENTA_LISTA\s*\(\s*(\d+)\s*\)', block, re.I)
        departments = re.findall(r'VENTA_DEP_MONTO\s*\(\s*(\d+)\s*\)', block, re.I)
        dates = re.search(r'EN_FECHA\s*\(\s*(\d{8})\s*,\s*(\d{8})\s*\)', block, re.I)
        discount = re.search(r'DESC_TOTAL\s*\(\s*(\d+)\s*,\s*([^,]+)\s*,\s*(\d+)\s*\)', block, re.I)
        evaluations = []
        for expression in re.findall(r'^\s*eval\d+\s*=\s*(.+)$', block, re.I | re.M):
            assignment = re.fullmatch(r'\s*([A-Z_][A-Z_0-9]*)\s*=\s*(.*?)\s*', expression, re.I)
            if assignment:
                evaluations.append((assignment.group(1).upper(), assignment.group(2)))
        result.append(dict(canasta=lists[0] if lists else None, listas=lists, departamentos=departments,
                           desde=dates.group(1) if dates else None, hasta=dates.group(2) if dates else None,
                           porcentaje=int(discount.group(1))/100 if discount else None,
                           descarga=discount.group(3) if discount else None,
                           target=discount.group(2).strip() if discount else None,
                           evaluations=evaluations, nombre=name, id=header.group(1),
                           recurrente=any(s.upper()=='RECURRENTE' for s in comments)))
    return result

def read_dbf(data, filename):
    # dbfread only receives a temporary local file. The SMB share is never modified.
    with tempfile.TemporaryDirectory(prefix='megasip-promociones-') as directory:
        path = Path(directory) / filename
        path.write_bytes(data)
        return list(DBF(str(path), encoding='latin-1', load=True))


def period_status(promotion, today=None):
    if not promotion['desde'] or not promotion['hasta']:
        return 'Sin fecha', '-'
    try:
        start = datetime.strptime(promotion['desde'], '%Y%m%d').date()
        end = datetime.strptime(promotion['hasta'], '%Y%m%d').date()
        if end < start:
            raise ValueError('range')
    except ValueError:
        return 'Fecha invalida', '-'
    today = today or datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).date()
    state = 'Vigente' if start <= today <= end else 'Proxima' if today < start else 'Vencido'
    return state, f'{start:%d/%m/%Y} - {end:%d/%m/%Y}'


class UnknownScope(Exception):
    pass


def promotion_type(promo):
    import unicodedata
    name = ''.join(c for c in unicodedata.normalize('NFKD',promo['nombre']) if not unicodedata.combining(c)).casefold()
    # Basket numbers are local identifiers, never business categories.
    if 'feria' in name or promo['recurrente']:
        categories = [('frutas y verduras','Feria de Frutas y Verduras'),('pollo trozado','Feria Pollo Trozado'),
                      ('carnes de cerdo','Feria de Carnes de Cerdo'),('panaderia','Feria de Panadería'),
                      ('vinos','Feria de Vinos'),('perfumeria','Feria de Perfumería y Limpieza'),
                      ('limpieza','Feria de Perfumería y Limpieza')]
        for token, label in categories:
            if token in name:
                return label
        if 'feria' in name:
            return 'Feria · '+promo['nombre']
    return 'Vencimientos' if 'vencimiento' in name else 'Descuento Total'


def resolve_materials(promo, baskets, departments):
    import ast
    variables = {}
    def evaluate(expression):
        # A small set-expression interpreter. No Python eval or arbitrary function calls.
        expression = re.sub(r'\b(VENTA_LISTA|VENTA_DEP_MONTO)\s*\(\s*(\d+)\s*\)',
                            lambda m:m.group(1).upper()+'('+str(int(m.group(2)))+')',expression,flags=re.I)
        try:
            tree = ast.parse(expression,mode='eval').body
        except (SyntaxError,ValueError) as error:
            raise UnknownScope from error
        def visit(node):
            if isinstance(node,ast.Name) and node.id.upper() in variables:
                return variables[node.id.upper()]
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and len(node.args)==1 and not node.keywords:
                arg=node.args[0]
                if not isinstance(arg,ast.Constant) or type(arg.value) is not int:
                    raise UnknownScope
                code=str(arg.value); function=node.func.id.upper()
                if function=='VENTA_LISTA' and code in baskets:
                    return set(baskets[code]),'Canasta '+code
                if function=='VENTA_DEP_MONTO' and departments is not None:
                    return set(departments.get(code,set())),'Departamento '+code
                raise UnknownScope
            if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub)):
                left,left_name=visit(node.left);right,right_name=visit(node.right)
                if isinstance(node.op,ast.Sub):
                    return left-right,left_name+' · excluye '+right_name
                return left|right,left_name+' + '+right_name
            raise UnknownScope
        return visit(tree)
    for name,expression in promo['evaluations']:
        try:
            variables[name]=evaluate(expression)
        except UnknownScope:
            variables.pop(name,None)
    if promo['target']:
        return evaluate(promo['target'])
    # Old INI files without eval assignments may contain a single simple list.
    if not promo['evaluations'] and len(set(promo['listas']))==1 and not promo['departamentos']:
        return evaluate('VENTA_LISTA('+promo['listas'][0]+')')
    raise UnknownScope


def load_branch(branch, kind=None):
    config = configuration()
    ip = config.get('IP_CAJAS_' + branch)
    if not re.fullmatch(r'(?:CO|MA)\d{2}', branch) or not ip:
        raise PromotionReadError('Sucursal no configurada. Ingrese un codigo valido, por ejemplo CO01.')
    ip = ip.strip()
    if not re.fullmatch(r'[\w.:-]+', ip):
        raise PromotionReadError('La direccion configurada para la sucursal es invalida.')
    root = '\\\\' + ip + '\\cajas\\diego\\'
    promotions = parse_promotions(decode_ini(read_remote(root + 'promo.ini', config, branch)))
    if not promotions:
        return [], []
    baskets = {}
    if any(p['listas'] for p in promotions):
        for record in read_dbf(read_remote(root + 'canastas.dbf', config, branch), 'canastas.dbf'):
            record = {k.upper(): v for k,v in record.items()}
            if record.get('ID') is not None and record.get('COD') is not None:
                baskets.setdefault(normalize_code(record['ID']),set()).add(normalize_code(record['COD']))
    descriptions, warnings, departments = {}, [], None
    base = config.get('MATERIALES_DESCRIPCION_' + branch) or config.get('MATERIALES_DESCRIPCION_MA02')
    if base:
        try:
            path = '\\\\' + base.strip().strip('\\/') + '\\mplu.dbf'
            records=read_dbf(read_remote(path, config, branch), 'mplu.dbf')
            has_departments=bool(records) and all(any(k.upper()=='DEP' for k in r) for r in records)
            if config.get('MATERIALES_DESCRIPCION_'+branch) and has_departments:
                departments={}
            for record in records:
                record = {k.upper(): v for k,v in record.items()}
                if record.get('COD') is not None:
                    code=normalize_code(record['COD'])
                    descriptions[code] = str(record.get('DES') or '').strip()
                    if departments is not None and record.get('DEP') is not None:
                        departments.setdefault(normalize_code(record['DEP']),set()).add(code)
        except PromotionReadError:
            warnings.append('No se pudieron leer las descripciones. Se muestran los codigos de material; las promociones por departamento se muestran sin detalle.')
    else:
        warnings.append('No se configuro el archivo de descripciones de la sucursal.')
    rows, special = [], 0
    for promo in promotions:
        state, period = period_status(promo)
        common=dict(vigencia=period, estado=state, promocion=f"{promo['porcentaje']:g} %" if promo['porcentaje'] is not None else '-',
                    tipo_promocion=promotion_type(promo), descarga=promo['descarga'] or '-', sucursal=branch,
                    nombre_promocion=promo['nombre'], promocion_id=promo['id'])
        try:
            materials, scope=resolve_materials(promo,baskets,departments)
        except UnknownScope:
            special+=1
            rows.append(dict(common,material='—',descripcion=promo['nombre'],alcance='Condiciones específicas; sin detalle de materiales',detalle=False))
            continue
        if not materials:
            rows.append(dict(common,material='—',descripcion=promo['nombre'],alcance=scope+' · sin materiales disponibles',detalle=False))
        for material in sorted(materials,key=lambda value:(len(value),value)):
            rows.append(dict(common,material=material,descripcion=descriptions.get(material) or 'Material '+material,alcance=scope,detalle=True))
    if special:
        warnings.append(f'{special} promociones tienen condiciones específicas y se muestran sin asignar materiales. No se interpretan las listas de exclusión como productos promocionados.')
    return rows, warnings