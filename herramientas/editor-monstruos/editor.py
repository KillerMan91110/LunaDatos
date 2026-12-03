# Editor de monstruos de Luna (LunaDatos). Servidor local: python editor.py  ->  http://localhost:8767
# Edita MonsterList.txt (estadisticas, oro y los 15 drops de cada monstruo) y config/droprate.txt (multiplicadores
# globales). Los monstruos se agrupan por el mapa donde aparecen (Monster_<mapa>*.txt del servidor).
# Al guardar valida y compila solo los archivos tocados al servidor y a los clientes; si algo falla no cambia nada.
# Deshacer devuelve los .txt y el juego a como estaban.
#
# Probabilidades (servidor, ItemDrop.cpp): cada drop se tira por separado. Sale si  valor * #ITEM > azar(0..99 999 999),
# es decir valor / 1 000 000 = %. El oro igual con #MONEY: sale entre el 50 % y el 100 % de la cantidad maxima.
import os, sys, re, json, time, shutil, threading, traceback
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

AQUI = os.path.dirname(os.path.abspath(__file__))
HERR = os.path.dirname(AQUI)
sys.path.insert(0, os.path.join(HERR, 'editor-tiendas')); sys.path.insert(0, HERR)
import luna
os.environ.setdefault('TIENDAS_HISTORIAL', os.path.join(AQUI, 'historial', 'tiendas'))
import servidor as T            # editor de tiendas: objetos, mapas, iconos y compilar

PUERTO = int(os.environ.get('PUERTO_MONSTRUOS', '8767'))
HIST = os.path.join(AQUI, 'historial'); os.makedirs(HIST, exist_ok=True)
BLOQUEO = threading.RLock()
NL = '\r\n'
F_ML = 'comun/System/Resource/MonsterList.txt'
F_DR = 'config/droprate.txt'
VALORES = 125
DROPS = 15; COL_DROP = 65
CIEN = 100000000                # 100 %

# columna -> (clave, tipo). tipo: i entero, f decimal (el juego lee muchos como entero y corta los decimales)
CAMPOS = {
    'nivel': (13, 'i'), 'exp': (14, 'i'), 'vida': (15, 'i'), 'escala': (17, 'f'),
    'precision': (22, 'f'), 'evasion': (23, 'f'), 'ataque': (24, 'i'), 'magia': (26, 'i'), 'critico': (28, 'f'),
    'defensa': (30, 'f'), 'defmagia': (32, 'f'), 'andar': (34, 'i'), 'correr': (35, 'i'),
    'agresivo': (42, 'b'), 'oro': (63, 'i'), 'oro_prob': (64, 'i'),
}

def num(x, d=0):
    try: return int(float(x))
    except (TypeError, ValueError): return d
def numf(x, d=0.0):
    try: return float(x)
    except (TypeError, ValueError): return d
def leer(f): return luna.texto(open(luna.fuente_abs(f), 'rb').read())
def limpio(s): return (s or '').replace('^s', ' ')
def con_s(s): return re.sub(r'\s+', '^s', (s or '').strip())
def fmt(v):
    """como escribe el juego los numeros: sin decimales si es entero"""
    v = float(v)
    return str(int(v)) if v == int(v) else ('%.9g' % v)

# ---------------------------------------------------------------- datos
class Datos:
    def cargar(self):
        with BLOQUEO:
            T.DATOS.cargar()
            self.items = T.DATOS.items
            self.mapas = dict(T.DATOS.mapas)
            self.t = {F_ML: leer(F_ML), F_DR: leer(F_DR)}
            self.filas = {}; self.monstruos = {}
            for k, l in enumerate(self.t[F_ML].split(NL)):
                c = re.split(r'[ \t]+', l.strip())
                if not c[0].isdigit(): continue
                i = int(c[0])
                if i in self.filas: continue
                self.filas[i] = k
                self.monstruos[i] = self.leer_monstruo(c)
            # donde aparece cada monstruo y cuantas veces
            self.spawns = {}            # id -> {mapa: n}
            self.archivos_mapa = {}     # mapa -> [fuente]
            for e in luna.leer_mapa():
                m = re.search(r'/Monster_(\d+)[^/]*\.txt$', e['fuente'])
                if not m or e['fuente'].startswith('cliente/'): continue
                mapa = int(m.group(1)); self.archivos_mapa.setdefault(mapa, []).append(e['fuente'])
                for k in re.findall(r'#ADD\s+\d+\s+\d+\s+(\d+)', leer(e['fuente'])):
                    s = self.spawns.setdefault(int(k), {}); s[mapa] = s.get(mapa, 0) + 1
            self.rates = {}
            for l in self.t[F_DR].split('\n'):
                c = l.split()
                if len(c) >= 2 and c[0].startswith('#'): self.rates[c[0][1:]] = numf(c[1], 1.0)

    def leer_monstruo(self, c):
        m = dict(id=int(c[0]), nombre=limpio(c[1]), nombre2=limpio(c[2]), chx=c[3], tipo_obj=num(c[8]), valores=len(c))
        for k, (col, t) in CAMPOS.items():
            v = c[col] if col < len(c) else '0'
            m[k] = numf(v) if t == 'f' else num(v)
        m['drops'] = []
        for s in range(DROPS):
            b = COL_DROP + s * 4
            if b + 3 >= len(c): m['drops'].append(dict(objeto=0, cantidad=0, prob=0)); continue
            m['drops'].append(dict(objeto=num(c[b + 1]), cantidad=num(c[b + 2]), prob=num(c[b + 3])))
        return m

    def nombre_mapa(self, m): return limpio(self.mapas.get(m, '')) or ('Mapa %d' % m)

    def lista(self):
        grupos = {}
        for i, m in self.monstruos.items():
            sp = self.spawns.get(i) or {0: 0}
            for mapa, n in sp.items():
                grupos.setdefault(mapa, []).append(dict(id=i, nombre=m['nombre'], nivel=m['nivel'], n=n, jefe=m['tipo_obj'] in (33, 35, 36)))
        out = []
        for mapa in sorted(grupos, key=lambda x: (x == 0, x)):
            ms = sorted(grupos[mapa], key=lambda x: (x['nivel'], x['id']))
            out.append(dict(mapa=mapa, nombre='Sin aparición en mapas' if mapa == 0 else self.nombre_mapa(mapa), monstruos=ms,
                            nivel=[min(x['nivel'] for x in ms), max(x['nivel'] for x in ms)]))
        return dict(grupos=out, rates=self.rates)

    def objeto(self, i):
        o = self.items.get(i)
        return dict(id=i, nombre=o['nombre'], icono=o['icono']) if o else (dict(id=i, nombre='(no existe)', icono=0, falta=True) if i else None)

    def detalle(self, i):
        m = self.monstruos.get(i)
        if not m: raise KeyError('no existe el monstruo %d' % i)
        d = dict(m)
        d['drops'] = [dict(x, info=self.objeto(x['objeto'])) for x in m['drops']]
        d['mapas'] = [dict(mapa=k, nombre=self.nombre_mapa(k), n=v) for k, v in sorted((self.spawns.get(i) or {}).items())]
        d['avisos'] = self.avisos(m)
        return d

    def avisos(self, m):
        av = []
        if m['valores'] != VALORES: av.append('La fila tiene %d valores (deben ser %d).' % (m['valores'], VALORES))
        for s, x in enumerate(m['drops']):
            if x['objeto'] and x['objeto'] not in self.items: av.append('Drop %d: el objeto %d no existe.' % (s + 1, x['objeto']))
            if x['objeto'] and not x['prob']: av.append('Drop %d: tiene objeto pero 0 %% de probabilidad.' % (s + 1))
        if not self.spawns.get(m['id']): av.append('No aparece en ningún mapa (no tiene spawns).')
        return av

    def quien(self, item):
        out = []
        for i, m in self.monstruos.items():
            for x in m['drops']:
                if x['objeto'] == item:
                    out.append(dict(id=i, nombre=m['nombre'], nivel=m['nivel'], prob=x['prob'], cantidad=x['cantidad'],
                                    mapas=[self.nombre_mapa(k) for k in sorted(self.spawns.get(i) or {})]))
        return sorted(out, key=lambda x: -x['prob'])

    def de_mapa(self, mapa):
        return sorted([i for i, s in self.spawns.items() if mapa in s and i in self.monstruos])

DATOS = Datos()

# ---------------------------------------------------------------- escribir
def fila_de(texto, i):
    lineas = texto.split(NL); k = DATOS.filas[i]
    c = re.split(r'[ \t]+', lineas[k].strip())
    if len(c) != VALORES: raise ValueError('la fila del monstruo %d tiene %d valores (deben ser %d): arréglala antes' % (i, len(c), VALORES))
    return lineas, k, c

def aplicar(c, d):
    """d: datos del monstruo como los manda la página. Cambia c (tokens de la fila)."""
    if 'nombre' in d:
        n = con_s(d['nombre'])
        if not n: raise ValueError('el nombre no puede estar vacío')
        if len(limpio(n)) > 32: raise ValueError('el nombre es demasiado largo (máx. 32)')
        c[1] = n; c[2] = n
    for k, (col, t) in CAMPOS.items():
        if k not in d: continue
        v = numf(d[k], None) if d[k] not in ('', None) else None
        if v is None: raise ValueError('falta el valor de %s' % k)
        if v < 0: raise ValueError('%s no puede ser negativo' % k)
        if t == 'b': v = 1 if v else 0
        if k == 'nivel' and not 1 <= v <= 200: raise ValueError('el nivel debe estar entre 1 y 200')
        if k == 'oro_prob' and v > CIEN: raise ValueError('la probabilidad del oro no puede pasar del 100 %')
        if t in 'ib' and v > 4294967295: raise ValueError('%s es demasiado grande' % k)
        if t == 'i' and col in (22, 23, 24, 26, 30, 32, 34, 35) and v > 65535: raise ValueError('%s no puede pasar de 65535' % k)
        if abs(numf(c[col]) - v) < 1e-9: continue      # sin cambios: se deja el texto original (decimales incluidos)
        c[col] = fmt(int(v) if t in 'ib' else v)
    if 'drops' in d:
        ds = d['drops']
        if len(ds) > DROPS: raise ValueError('máximo %d drops' % DROPS)
        ds = list(ds) + [dict(objeto=0)] * (DROPS - len(ds))
        for s, x in enumerate(ds):
            b = COL_DROP + s * 4
            o = num(x.get('objeto'))
            if not o:
                c[b:b + 4] = ['0', '0', '0', '0']; continue
            if o not in DATOS.items: raise ValueError('drop %d: el objeto %d no existe' % (s + 1, o))
            n = num(x.get('cantidad'), 1); p = num(x.get('prob'))
            if not 1 <= n <= 255: raise ValueError('drop %d: la cantidad debe estar entre 1 y 255' % (s + 1))
            if not 0 <= p <= CIEN: raise ValueError('drop %d: la probabilidad debe estar entre 0 y 100 %%' % (s + 1))
            viejo = num(c[b + 1])
            nombre = c[b] if viejo == o and c[b] not in ('0', '') else (con_s(DATOS.items[o]['nombre']) or 'item')
            c[b:b + 4] = [nombre, str(o), str(n), str(p)]

def poner_fila(lineas, k, c): lineas[k] = '\t'.join(c)

def guardar_textos(nuevos, desc):
    """nuevos: {fuente: texto}. Escribe los .txt que cambian, compila y apunta en el historial; si falla, lo deja como estaba."""
    cambia = {f: t for f, t in nuevos.items() if t != DATOS.t[f]}
    if not cambia: raise ValueError('No hay cambios que guardar.')
    e = dict(id=time.strftime('%Y%m%d_%H%M%S') + '_%03d' % (int(time.time() * 1000) % 1000), desc=desc, hora=time.strftime('%Y-%m-%d %H:%M:%S'), archivos=[])
    copias = []
    for f, t in cambia.items():
        p = luna.fuente_abs(f); c = os.path.join(HIST, '%s_%s' % (e['id'], os.path.basename(p)))
        shutil.copy2(p, c); copias.append([p, c])
        open(p, 'wb').write(t.encode('latin-1', errors='replace'))
    try: T.compilar_fuentes(list(cambia))
    except Exception:
        for p, c in copias: shutil.copy2(c, p)
        raise
    e['archivos'] = copias
    with open(os.path.join(HIST, 'historial.jsonl'), 'a', encoding='utf-8') as fh: fh.write(json.dumps(e, ensure_ascii=False) + '\n')
    DATOS.cargar()
    return e

def historial():
    p = os.path.join(HIST, 'historial.jsonl')
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []

def deshacer():
    h = historial()
    if not h: raise ValueError('No hay nada que deshacer.')
    e = h[-1]; fuentes = []
    for p, c in reversed(e['archivos']):
        if os.path.exists(c): shutil.copy2(c, p)
        fuentes.append(os.path.relpath(p, luna.RAIZ).replace('\\', '/'))
    T.compilar_fuentes(fuentes, forzar=True)
    with open(os.path.join(HIST, 'historial.jsonl'), 'w', encoding='utf-8') as fh:
        for x in h[:-1]: fh.write(json.dumps(x, ensure_ascii=False) + '\n')
    DATOS.cargar(); return e

def guardar_monstruo(d):
    with BLOQUEO:
        i = int(d['id'])
        if i not in DATOS.monstruos: raise ValueError('no existe el monstruo %d' % i)
        lineas, k, c = fila_de(DATOS.t[F_ML], i)
        aplicar(c, d); poner_fila(lineas, k, c)
        return guardar_textos({F_ML: NL.join(lineas)}, 'Monstruo %d (%s) guardado' % (i, limpio(c[1])))

def cambiar_mapa(d):
    """acciones sobre todos los monstruos de un mapa: multiplicar probabilidades, poner o quitar un objeto"""
    with BLOQUEO:
        mapa = int(d['mapa']); ids = [int(x) for x in d.get('ids') or DATOS.de_mapa(mapa)]
        if not ids: raise ValueError('ese mapa no tiene monstruos')
        accion = d['accion']; lineas = DATOS.t[F_ML].split(NL); hechos = 0; llenos = []
        for i in ids:
            k = DATOS.filas[i]; c = re.split(r'[ \t]+', lineas[k].strip())
            if len(c) != VALORES: raise ValueError('la fila del monstruo %d tiene %d valores: arréglala antes' % (i, len(c)))
            drops = [dict(objeto=num(c[COL_DROP + s * 4 + 1]), cantidad=num(c[COL_DROP + s * 4 + 2]), prob=num(c[COL_DROP + s * 4 + 3])) for s in range(DROPS)]
            cambio = {}
            if accion == 'multiplicar':
                f = numf(d['factor'], -1)
                if not 0 <= f <= 1000: raise ValueError('el multiplicador debe estar entre 0 y 1000')
                for x in drops:
                    if x['objeto'] and (not d.get('objeto') or x['objeto'] == int(d['objeto'])): x['prob'] = min(CIEN, int(round(x['prob'] * f)))
                cambio['drops'] = drops
                if d.get('oro'): cambio['oro_prob'] = min(CIEN, int(round(num(c[64]) * f)))
            elif accion == 'poner':
                o = int(d['objeto']); p = num(d['prob']); n = num(d.get('cantidad'), 1)
                hay = [x for x in drops if x['objeto'] == o]
                if hay: hay[0].update(prob=p, cantidad=n)
                else:
                    libre = [x for x in drops if not x['objeto']]
                    if not libre: llenos.append(DATOS.monstruos[i]['nombre']); continue
                    libre[0].update(objeto=o, prob=p, cantidad=n)
                cambio['drops'] = drops
            elif accion == 'quitar':
                o = int(d['objeto'])
                if not any(x['objeto'] == o for x in drops): continue
                drops = [x for x in drops if x['objeto'] != o]
                cambio['drops'] = drops
            else: raise ValueError('acción desconocida')
            aplicar(c, cambio); poner_fila(lineas, k, c); hechos += 1
        if llenos and not hechos: raise ValueError('Ningún monstruo tiene huecos libres de drop: ' + ', '.join(llenos))
        txt = {'multiplicar': 'drops ×%s' % d.get('factor'), 'poner': 'poner objeto %s' % d.get('objeto'), 'quitar': 'quitar objeto %s' % d.get('objeto')}[accion]
        e = guardar_textos({F_ML: NL.join(lineas)}, '%s: %s (%d monstruos)' % (DATOS.nombre_mapa(mapa), txt, hechos))
        e['hechos'] = hechos; e['llenos'] = llenos
        return e

def guardar_rates(d):
    with BLOQUEO:
        lineas = DATOS.t[F_DR].split('\n')
        for k, l in enumerate(lineas):
            c = l.split()
            if len(c) >= 2 and c[0].startswith('#') and c[0][1:] in d:
                v = numf(d[c[0][1:]], -1)
                if not 0 <= v <= 100: raise ValueError('%s debe estar entre 0 y 100' % c[0])
                fin = '\r' if l.endswith('\r') else ''
                lineas[k] = '%s\t%.6f%s' % (c[0], v, fin)
        return guardar_textos({F_DR: '\n'.join(lineas)}, 'Multiplicadores globales: ' + ', '.join('%s ×%s' % (k, v) for k, v in d.items()))

# ---------------------------------------------------------------- HTTP
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, obj, code=200):
        d = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(d))); self.end_headers(); self.wfile.write(d)
    def _err(self, msg, code=400): self._json({'error': str(msg).strip("'")}, code)
    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        try:
            if u.path in ('/', '/index.html'):
                d = open(os.path.join(AQUI, 'index.html'), 'rb').read()
                self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(d))); self.end_headers(); self.wfile.write(d); return
            if u.path == '/api/lista': return self._json(DATOS.lista())
            if u.path.startswith('/api/monstruo/'): return self._json(DATOS.detalle(int(u.path.rsplit('/', 1)[1])))
            if u.path == '/api/buscar_objeto':
                t = (q.get('q', [''])[0]).strip().lower(); out = []
                if t:
                    for o in DATOS.items.values():
                        if str(o['id']).startswith(t) or t in o['nombre'].lower():
                            out.append(o)
                            if len(out) >= 40: break
                return self._json(out)
            if u.path == '/api/quien': return self._json(DATOS.quien(int(q.get('objeto', ['0'])[0])))
            if u.path.startswith('/icono/'):
                d = T.ICONOS.png(u.path.rsplit('/', 1)[1].split('.')[0])
                if d is None: self.send_response(404); self.end_headers(); return
                self.send_response(200); self.send_header('Content-Type', 'image/png'); self.send_header('Cache-Control', 'max-age=3600'); self.send_header('Content-Length', str(len(d))); self.end_headers(); self.wfile.write(d); return
            if u.path == '/api/historial': return self._json(list(reversed(historial()))[:50])
            if u.path == '/api/estado': return self._json(T.estado())
            self.send_response(404); self.end_headers()
        except (KeyError, ValueError) as ex: self._err(ex, 404)
        except Exception as ex: traceback.print_exc(); self._err(ex, 500)
    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = int(self.headers.get('Content-Length') or 0); d = json.loads(self.rfile.read(n) or b'{}')
            if u.path == '/api/guardar': return self._json(guardar_monstruo(d))
            if u.path == '/api/mapa': return self._json(cambiar_mapa(d))
            if u.path == '/api/rates': return self._json(guardar_rates(d))
            if u.path == '/api/deshacer': return self._json(deshacer())
            if u.path == '/api/recargar': DATOS.cargar(); return self._json({'ok': True})
            self.send_response(404); self.end_headers()
        except (ValueError, KeyError) as ex: self._err(ex)
        except Exception as ex: traceback.print_exc(); self._err(ex, 500)

if __name__ == '__main__':
    print('Cargando monstruos...'); DATOS.cargar(); T.ICONOS.cargar()
    print('%d monstruos, %d mapas con monstruos, %d objetos' % (len(DATOS.monstruos), len(DATOS.archivos_mapa), len(DATOS.items)))
    print('Editor de monstruos en http://localhost:%d' % PUERTO)
    ThreadingHTTPServer(('127.0.0.1', PUERTO), H).serve_forever()
