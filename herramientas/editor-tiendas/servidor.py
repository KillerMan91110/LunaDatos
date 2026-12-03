# Editor de tiendas de Luna (LunaDatos). Servidor local: python servidor.py  ->  http://localhost:8765
# Lee y escribe los .txt de LunaDatos y, al guardar, compila solo esos archivos al juego (valida antes; si falla no
# copia nada). Los archivos que no están en LunaDatos se siguen leyendo del juego (los AES con luna-bin.ps1):
#   Dealitem.bin  que vende cada tienda (una fila por pestana: mapa, nombre de mapa, tipo de NPC, nombre, numero de NPC,
#                 x, z, giro, pestana, y hasta 36 pares nombre/objeto)
#   StaticNpc.bin los NPC de cada mapa (mapa, tipo, nombre, numero, x, z, giro, 0): el numero enlaza con la tienda
#   ItemList.bin  precio de compra (col 20) y venta (col 21) e icono (col 4) de cada objeto: son globales
#   NpcList.bin   tipos de NPC (col 4 = 1: comerciante)
# Cada guardado escribe el servidor y las copias del cliente (ClientePrueba y datos-qol) y guarda lo anterior en
# historial\ para poder deshacer.
import os, sys, json, struct, threading, subprocess, shutil, time, re, io, tempfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

AQUI = os.path.dirname(os.path.abspath(__file__))
LUNADATOS = os.path.dirname(os.path.dirname(AQUI))
sys.path.insert(0, os.path.join(LUNADATOS, 'herramientas'))
import luna as LD, compilar as LDC
_R = LD.rutas()                                            # carpetas del juego: LunaDatos\rutas.txt
SRV = os.environ.get('TIENDAS_SERVIDOR', os.path.join(_R['servidor'], 'System', 'Resource'))
CLIENTES = os.environ['TIENDAS_CLIENTES'].split(';') if os.environ.get('TIENDAS_CLIENTES') else [_R['cliente'], _R['qol']]
CLI_RES = _R['cliente']                                    # de aqui salen los iconos
LUNABIN = r'D:\World\Scripts\luna-bin.ps1'
HIST = os.environ.get('TIENDAS_HISTORIAL', os.path.join(AQUI, 'historial')); os.makedirs(HIST, exist_ok=True)
CACHE = os.path.join(AQUI, 'cache'); os.makedirs(CACHE, exist_ok=True)
PUERTO = int(os.environ.get('PUERTO_TIENDAS', '8765'))
MAX_PESTANAS = 6; CASILLAS = 36; VALORES_ITEM = 65
BLOQUEO = threading.RLock()

# ---------------- formato .bin ----------------
try: import numpy as np
except ImportError: np = None

def _claves(n, t):
    k = np.arange(n, dtype=np.int64); k[::t] += t
    return (k & 255).astype(np.uint8)

def tipo_bin(ruta):
    with open(ruta, 'rb') as f: return struct.unpack('<III', f.read(12))[1]
def fuentes_de(ruta):
    """entradas de LunaDatos cuyo destino es este archivo del juego"""
    ruta = os.path.normcase(os.path.abspath(ruta))
    return [e for e in LD.leer_mapa() if any(os.path.normcase(LD.destino_abs(d, _R)) == ruta for d in e['destinos'])]

def leer_bin(ruta):
    es = fuentes_de(ruta)
    if es: return es[0]['tipo'] or 0, open(LD.fuente_abs(es[0]['fuente']), 'rb').read()      # el .txt de LunaDatos
    b = open(ruta, 'rb').read()
    v, t, n = struct.unpack_from('<III', b, 0)
    if v == (20040308 + t + n) & 0xFFFFFFFF and len(b) == n + 14:
        return t, bytes((np.frombuffer(b, np.uint8, n, 13) - _claves(n, t)).astype(np.uint8)) if np else bytes((b[13 + j] - j - (t if j % t == 0 else 0)) & 255 for j in range(n))
    # AES (clientes de 2013 / Steam): lo descifra luna-bin.ps1
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.txt'); tmp.close()
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', LUNABIN, 'decode', ruta, tmp.name],
                   capture_output=True, check=False)
    d = open(tmp.name, 'rb').read(); os.unlink(tmp.name)
    if not d: raise RuntimeError('no se pudo leer ' + ruta)
    return t, d

def cifrar(datos, t):
    n = len(datos); v = (20040308 + t + n) & 0xFFFFFFFF
    if np: e = bytes((np.frombuffer(datos, np.uint8) + _claves(n, t)).astype(np.uint8))
    else: e = bytes((datos[j] + j + (t if j % t == 0 else 0)) & 255 for j in range(n))
    crc = (sum(e) + t) & 255
    return struct.pack('<III', v, t, n) + bytes([crc]) + bytes(e) + bytes([crc])

def texto(datos): return datos.decode('latin-1')
def a_bytes(s): return s.encode('latin-1', errors='replace')

# ---------------- copias, historial y deshacer ----------------
def rutas(nombre, sub='System\\Resource'):
    out = [os.path.join(SRV, nombre)] if sub == 'System\\Resource' else []
    for c in CLIENTES:
        p = os.path.join(c, sub, nombre)
        if os.path.exists(p): out.append(p)
    return out

def compilar_fuentes(fuentes, forzar=False):
    """compila esos .txt de LunaDatos al juego; si falla lanza ValueError con lo que dijo el compilador"""
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): ok, _ = LDC.compilar(forzar=forzar, solo=set(fuentes))
    if not ok: raise ValueError('No se guardó en el juego:\n' + '\n'.join(l for l in buf.getvalue().splitlines() if l.strip())[-3000:])

def escribir(nombre, contenido, entrada, sub='System\\Resource'):
    """contenido: texto. Si el archivo está en LunaDatos escribe su .txt y lo compila (servidor y clientes a la vez);
    si no, escribe el servidor y las copias del cliente como antes. Lo anterior queda en la entrada de historial."""
    es = {}
    for p in rutas(nombre, sub):
        for e in fuentes_de(p): es[e['fuente']] = e
    if es:
        copias = []
        for f in es:
            p = LD.fuente_abs(f); copia = os.path.join(HIST, '%s_%s_%d' % (entrada['id'], os.path.basename(p), len(entrada['archivos'])))
            shutil.copy2(p, copia); copias.append([p, copia]); open(p, 'wb').write(a_bytes(contenido))
        try: compilar_fuentes(list(es))
        except Exception:
            for p, copia in copias: shutil.copy2(copia, p)      # deja el .txt como estaba
            raise
        entrada['archivos'] += copias; return
    for p in rutas(nombre, sub):
        t = tipo_bin(p) if os.path.exists(p) else 55
        if os.path.exists(p):
            copia = os.path.join(HIST, '%s_%s_%d' % (entrada['id'], nombre, len(entrada['archivos'])))
            shutil.copy2(p, copia); entrada['archivos'].append([p, copia])
        open(p, 'wb').write(cifrar(a_bytes(contenido), t))

def nueva_entrada(desc):
    return {'id': time.strftime('%Y%m%d_%H%M%S') + '_%03d' % (int(time.time() * 1000) % 1000), 'desc': desc, 'hora': time.strftime('%Y-%m-%d %H:%M:%S'), 'archivos': []}

def guardar_entrada(e):
    with open(os.path.join(HIST, 'historial.jsonl'), 'a', encoding='utf-8') as f: f.write(json.dumps(e, ensure_ascii=False) + '\n')

def historial():
    p = os.path.join(HIST, 'historial.jsonl')
    if not os.path.exists(p): return []
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()]

def deshacer():
    h = historial()
    if not h: return None
    e = h[-1]
    fuentes = []
    for destino, copia in reversed(e['archivos']):
        if os.path.exists(copia): shutil.copy2(copia, destino)
        rel = os.path.relpath(destino, LUNADATOS).replace('\\', '/')
        if not rel.startswith('..'): fuentes.append(rel)
    if fuentes: compilar_fuentes(fuentes, forzar=True)       # vuelve a dejar el juego como el .txt restaurado
    with open(os.path.join(HIST, 'historial.jsonl'), 'w', encoding='utf-8') as f:
        for x in h[:-1]: f.write(json.dumps(x, ensure_ascii=False) + '\n')
    return e

# ---------------- datos ----------------
class Datos:
    def cargar(self):
        with BLOQUEO:
            self.items = {}; self.item_lineas = None
            t, d = leer_bin(os.path.join(SRV, 'ItemList.bin')); self.item_tipo = t
            self.item_texto = texto(d)
            self.item_malas = []      # filas que no tienen los 65 valores que lee el juego: descuadran todo lo que va detras
            for l in self.item_texto.split('\n'):
                c = re.split(r'[ \t]+', l.strip())     # como el juego: separa por espacios/tabuladores, los vacios no cuentan
                if c[0].isdigit() and len(c) != VALORES_ITEM: self.item_malas.append([int(c[0]), len(c)])
                if len(c) > 21 and c[0].isdigit():
                    try: self.items[int(c[0])] = dict(id=int(c[0]), nombre=c[1].replace('^s', ' '), icono=int(float(c[3] or 0)), compra=int(float(c[19] or 0)), venta=int(float(c[20] or 0)))
                    except ValueError: pass
            self.npc_tipos = {}
            for l in texto(leer_bin(os.path.join(SRV, 'NpcList.bin'))[1]).split('\n'):
                c = l.rstrip('\r').split('\t')
                if len(c) > 3 and c[0].strip().isdigit():
                    self.npc_tipos[int(c[0])] = dict(tipo=int(c[0]), nombre=c[1].replace('^s', ' '), trabajo=int(float(c[3] or 0)))
            self.mapas = {}
            for f in ('MapChange.bin', 'MapMoveList.bin'):
                p = os.path.join(SRV, f)
                if not os.path.exists(p): continue
                for l in texto(leer_bin(p)[1]).split('\n'):
                    c = l.rstrip('\r').split('\t')
                    if len(c) > 4 and c[3].strip().isdigit() and c[4].strip().isdigit():
                        self.mapas.setdefault(int(c[3]), c[1].replace('^s', ' ')); self.mapas.setdefault(int(c[4]), c[2].replace('^s', ' '))
            self.npcs = []
            for l in texto(leer_bin(os.path.join(SRV, 'StaticNpc.bin'))[1]).split('\n'):
                c = l.rstrip('\r').split('\t')
                if len(c) >= 7 and c[0].strip().isdigit():
                    self.npcs.append(dict(mapa=int(c[0]), tipo=int(c[1]), nombre=c[2].replace('^s', ' '), uid=int(c[3]), x=int(float(c[4])), z=int(float(c[5])), giro=int(float(c[6])), extra=c[7] if len(c) > 7 else '0'))
            self.tiendas = {}; self.orden = []
            for l in texto(leer_bin(os.path.join(SRV, 'Dealitem.bin'))[1]).split('\n'):
                # como el juego (strtok con "\t\n"): los campos vacios (tabuladores seguidos) no cuentan
                c = [x for x in l.rstrip('\r').split('\t') if x != '']
                if len(c) < 9 or not c[0].strip().isdigit(): continue
                uid = int(c[4]); tab = int(c[8] or 1)
                if uid not in self.tiendas:
                    self.tiendas[uid] = dict(uid=uid, mapa=int(c[0]), mapa_txt=c[1], tipo=int(c[2] or 0), nombre_txt=c[3], x=int(float(c[5] or 0)), z=int(float(c[6] or 0)), giro=int(float(c[7] or 0)), pestanas={})
                    self.orden.append(uid)
                ids = []
                resto = c[9:]
                for i in range(0, len(resto) - 1, 2):
                    v = resto[i + 1].strip()
                    ids.append(int(v) if v.isdigit() else 0)
                ids += [0] * (CASILLAS - len(ids))     # puede haber mas de 36: se conservan (el juego no los muestra)
                self.tiendas[uid]['pestanas'][tab] = ids

    def npc_de(self, uid, mapa=None):
        c = [n for n in self.npcs if n['uid'] == uid]
        if mapa is not None:
            m = [n for n in c if n['mapa'] == mapa]
            if m: return m[0]
        return c[0] if c else None

    def resumen(self):
        out = []
        for uid in self.orden:
            t = self.tiendas[uid]; n = self.npc_de(uid, t['mapa'])
            nombre = n['nombre'] if n else ''
            out.append(dict(uid=uid, mapa=t['mapa'], mapa_nombre=self.mapas.get(t['mapa'], ''), nombre=nombre, tiene_npc=bool(n),
                            tipo=n['tipo'] if n else t['tipo'], x=n['x'] if n else t['x'], z=n['z'] if n else t['z'], giro=n['giro'] if n else t['giro'],
                            pestanas={str(k): v for k, v in sorted(t['pestanas'].items())}))
        return out

    def objeto(self, i):
        o = self.items.get(int(i))
        return dict(o) if o else None

    # ---- escritura ----
    def _dealitem_texto(self):
        filas = []
        for uid in self.orden:
            t = self.tiendas[uid]
            for tab in sorted(t['pestanas']):
                ids = t['pestanas'][tab]
                ult = max([i + 1 for i, v in enumerate(ids) if v] or [0])
                pares = []
                for v in ids[:max(ult, 1)]:
                    o = self.items.get(v)
                    pares += [(o['nombre'].replace(' ', '^s') if o else '0') if v else '0', str(v)]
                filas.append('\t'.join([str(t['mapa']), t['mapa_txt'] or '0', str(t['tipo']), t['nombre_txt'] or '0', str(uid), str(t['x']), str(t['z']), str(t['giro']), str(tab)] + pares))
        return '\r\n'.join(filas) + '\r\n'

    def _staticnpc_texto(self):
        return '\r\n'.join('\t'.join([str(n['mapa']), str(n['tipo']), n['nombre'].replace(' ', '^s'), str(n['uid']), str(n['x']), str(n['z']), str(n['giro']), str(n.get('extra', '0'))]) for n in self.npcs) + '\r\n'

    def guardar_tienda(self, d):
        with BLOQUEO:
            uid = int(d['uid']); mapa = int(d['mapa']); tipo = int(d.get('tipo') or 0)
            x, z, giro = int(d.get('x') or 0), int(d.get('z') or 0), int(d.get('giro') or 0)
            nombre = (d.get('nombre') or '').strip()
            pest = {}
            for k, ids in (d.get('pestanas') or {}).items():
                k = int(k)
                if k < 1 or k > MAX_PESTANAS: raise ValueError('pestana %d fuera de 1..%d' % (k, MAX_PESTANAS))
                ids = [int(v or 0) for v in ids][:64]; ids += [0] * (CASILLAS - len(ids))
                for v in ids:
                    if v and v not in self.items: raise ValueError('el objeto %d no existe' % v)
                pest[k] = ids
            if not pest: pest = {1: [0] * CASILLAS}
            nueva = uid not in self.tiendas
            if nueva:
                if any(n['uid'] == uid for n in self.npcs) and not d.get('usar_npc_existente'): raise ValueError('el numero %d ya lo usa otro NPC' % uid)
                ejemplo = next((self.tiendas[u] for u in self.orden if self.tiendas[u]['mapa'] == mapa), None)
                self.tiendas[uid] = dict(uid=uid, mapa=mapa, mapa_txt=ejemplo['mapa_txt'] if ejemplo else '0', tipo=tipo, nombre_txt=nombre.replace(' ', '^s') or '0', x=x, z=z, giro=giro, pestanas={})
                self.orden.append(uid)
            t = self.tiendas[uid]
            t.update(mapa=mapa, tipo=tipo, x=x, z=z, giro=giro); t['pestanas'] = pest
            if nombre and t['nombre_txt'] in ('0', ''): t['nombre_txt'] = nombre.replace(' ', '^s')
            e = nueva_entrada(('Nueva tienda %d' if nueva else 'Tienda %d guardada') % uid)
            escribir('Dealitem.bin', self._dealitem_texto(), e)
            # NPC: se crea o se actualiza si se pidio (las tiendas sin NPC se abren desde otro sitio)
            if d.get('con_npc'):
                n = self.npc_de(uid, mapa)
                if n: n.update(tipo=tipo, x=x, z=z, giro=giro, nombre=nombre or n['nombre'])
                else: self.npcs.append(dict(mapa=mapa, tipo=tipo, nombre=nombre or 'Merchant', uid=uid, x=x, z=z, giro=giro, extra='0'))
                escribir('StaticNpc.bin', self._staticnpc_texto(), e)
            guardar_entrada(e)
            return e

    def borrar_tienda(self, uid, con_npc):
        with BLOQUEO:
            uid = int(uid)
            if uid not in self.tiendas: raise ValueError('no existe la tienda %d' % uid)
            mapa = self.tiendas[uid]['mapa']
            del self.tiendas[uid]; self.orden.remove(uid)
            e = nueva_entrada('Tienda %d borrada' % uid)
            escribir('Dealitem.bin', self._dealitem_texto(), e)
            if con_npc:
                antes = len(self.npcs); self.npcs = [n for n in self.npcs if not (n['uid'] == uid and n['mapa'] == mapa)]
                if len(self.npcs) != antes: escribir('StaticNpc.bin', self._staticnpc_texto(), e)
            guardar_entrada(e); return e

    def guardar_objeto(self, d):
        with BLOQUEO:
            i = int(d['id'])
            if i not in self.items: raise ValueError('el objeto %d no existe' % i)
            compra, venta, icono = int(d['compra']), int(d['venta']), int(d['icono'])
            if min(compra, venta, icono) < 0: raise ValueError('valores negativos')
            lineas = self.item_texto.split('\n'); hecho = False
            for k, l in enumerate(lineas):
                if l.startswith(str(i) + '\t'):
                    fin = '\r' if l.endswith('\r') else ''
                    c = re.split(r'[ \t]+', l.strip())
                    if c[0] != str(i): continue
                    if len(c) != VALORES_ITEM: raise ValueError('la fila del objeto %d tiene %d valores (deben ser %d): arreglala antes' % (i, len(c), VALORES_ITEM))
                    c[3] = str(icono); c[19] = str(compra); c[20] = str(venta)
                    lineas[k] = '\t'.join(c) + '\t' + fin; hecho = True; break
            if not hecho: raise ValueError('no encontre la fila del objeto %d' % i)
            self.item_texto = '\n'.join(lineas)
            self.items[i].update(icono=icono, compra=compra, venta=venta)
            e = nueva_entrada('Objeto %d: compra %d, venta %d, icono %d' % (i, compra, venta, icono))
            escribir('ItemList.bin', self.item_texto, e)
            guardar_entrada(e); return e

    def uid_libre(self):
        usados = set(self.tiendas) | {n['uid'] for n in self.npcs}
        u = 9000
        while u in usados: u += 1
        return u

DATOS = Datos()

# ---------------- iconos ----------------
class Iconos:
    def __init__(self):
        self.ok = False
    def cargar(self):
        def lineas(nombre):
            p = os.path.join(CLI_RES, 'Data', 'Interface', 'Windows', nombre)
            return texto(leer_bin(p)[1]).split('\n')
        self.texturas = {}
        for l in lineas('image_path.bin'):
            c = l.rstrip('\r').split('\t')
            if len(c) >= 2 and c[0].strip().isdigit(): self.texturas[int(c[0])] = c[1].strip()
        self.iconos = {}
        for l in lineas('image_item_path.bin'):
            c = l.rstrip('\r').split('\t')
            if len(c) >= 6 and c[0].strip().isdigit():
                try:
                    n, tex, x1, y1, x2, y2 = (int(float(v)) for v in c[:6])
                    if x2 > x1 and y2 > y1: self.iconos[n] = (tex, x1, y1, x2, y2)
                except ValueError: pass
        self.imgs = {}; self.ok = True
    def png(self, n):
        n = int(n); p = os.path.join(CACHE, '%d.png' % n)
        if os.path.exists(p): return open(p, 'rb').read()
        from PIL import Image
        info = self.iconos.get(n)
        if not info: return None
        tex, x1, y1, x2, y2 = info
        ruta = self.texturas.get(tex)
        if not ruta: return None
        if tex not in self.imgs:
            f = os.path.join(CLI_RES, ruta.replace('./', '').replace('/', os.sep))
            if not os.path.exists(f):
                # mayusculas/minusculas distintas en Windows no importan; si no esta, sin icono
                self.imgs[tex] = None
            else:
                try: self.imgs[tex] = Image.open(f).convert('RGBA')
                except Exception: self.imgs[tex] = None
        img = self.imgs[tex]
        if img is None: return None
        rec = img.crop((x1, y1, x2, y2)).resize((36, 36))
        buf = io.BytesIO(); rec.save(buf, 'PNG'); d = buf.getvalue()
        open(p, 'wb').write(d); return d

ICONOS = Iconos()

def estado():
    try:
        out = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout.lower()
        return dict(mapas=out.count('mapserver'), cliente='lunaclient.exe' in out)
    except Exception:
        return dict(mapas=-1, cliente=False)

# ---------------- HTTP ----------------
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, obj, code=200):
        d = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(d))); self.end_headers(); self.wfile.write(d)
    def _err(self, msg, code=400): self._json({'error': str(msg)}, code)
    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        try:
            if u.path in ('/', '/index.html'):
                d = open(os.path.join(AQUI, 'index.html'), 'rb').read()
                self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(d))); self.end_headers(); self.wfile.write(d); return
            if u.path == '/api/datos':
                return self._json(dict(tiendas=DATOS.resumen(), mapas={str(k): v for k, v in sorted(DATOS.mapas.items())},
                                       npc_tipos=sorted(DATOS.npc_tipos.values(), key=lambda n: (n['trabajo'] != 1, n['tipo'])),
                                       max_pestanas=MAX_PESTANAS, casillas=CASILLAS, uid_libre=DATOS.uid_libre(), estado=estado(), item_malas=DATOS.item_malas[:50], n_item_malas=len(DATOS.item_malas)))
            if u.path.startswith('/api/objeto/'):
                o = DATOS.objeto(u.path.rsplit('/', 1)[1])
                return self._json(o) if o else self._err('no existe ese objeto', 404)
            if u.path == '/api/objetos':      # varios a la vez: ?ids=1,2,3
                ids = [int(x) for x in (q.get('ids', [''])[0]).split(',') if x.strip().isdigit()]
                return self._json({str(i): DATOS.objeto(i) for i in ids})
            if u.path == '/api/buscar':
                t = (q.get('q', [''])[0]).strip().lower(); out = []
                if t:
                    for o in DATOS.items.values():
                        if str(o['id']).startswith(t) or t in o['nombre'].lower():
                            out.append(o)
                            if len(out) >= 60: break
                return self._json(out)
            if u.path == '/api/iconos':
                desde = int(q.get('desde', ['0'])[0]); n = int(q.get('n', ['120'])[0])
                ks = sorted(ICONOS.iconos); return self._json(dict(total=len(ks), iconos=ks[desde:desde + n]))
            if u.path.startswith('/icono/'):
                d = ICONOS.png(u.path.rsplit('/', 1)[1].split('.')[0])
                if d is None: self.send_response(404); self.end_headers(); return
                self.send_response(200); self.send_header('Content-Type', 'image/png'); self.send_header('Cache-Control', 'max-age=3600'); self.send_header('Content-Length', str(len(d))); self.end_headers(); self.wfile.write(d); return
            if u.path == '/api/historial': return self._json(list(reversed(historial()))[:50])
            if u.path == '/api/estado': return self._json(estado())
            self.send_response(404); self.end_headers()
        except Exception as ex: self._err(ex, 500)
    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = int(self.headers.get('Content-Length') or 0); d = json.loads(self.rfile.read(n) or b'{}')
            if u.path == '/api/tienda': return self._json(DATOS.guardar_tienda(d))
            if u.path == '/api/borrar_tienda': return self._json(DATOS.borrar_tienda(d['uid'], d.get('con_npc')))
            if u.path == '/api/objeto': return self._json(DATOS.guardar_objeto(d))
            if u.path == '/api/deshacer':
                e = deshacer()
                if not e: return self._err('no hay nada que deshacer')
                DATOS.cargar(); shutil.rmtree(CACHE, ignore_errors=True); os.makedirs(CACHE, exist_ok=True)
                return self._json(e)
            if u.path == '/api/recargar': DATOS.cargar(); return self._json({'ok': True})
            self.send_response(404); self.end_headers()
        except (ValueError, KeyError) as ex: self._err(ex)
        except Exception as ex: self._err(ex, 500)

if __name__ == '__main__':
    print('Cargando datos del juego...'); DATOS.cargar(); ICONOS.cargar()
    print('%d tiendas, %d NPC, %d objetos, %d iconos' % (len(DATOS.tiendas), len(DATOS.npcs), len(DATOS.items), len(ICONOS.iconos)))
    print('Editor de tiendas en http://localhost:%d' % PUERTO)
    ThreadingHTTPServer(('127.0.0.1', PUERTO), H).serve_forever()
