# Funciones comunes de LunaDatos: formato .bin de Luna (cifrado clásico MHFile), rutas y el mapa de archivos.
import os, struct, json

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAPA = os.path.join(RAIZ, 'herramientas', 'mapa.json')
RUTAS = os.path.join(RAIZ, 'rutas.txt')
ESTADO = os.path.join(RAIZ, '.estado.json')        # huellas de lo último compilado (no va a git)

try: import numpy as np
except ImportError: np = None

# ---------------- formato .bin ----------------
# Cabecera: [versión = 20040308 + tipo + n][tipo][n][crc] + n bytes + [crc]
# Cada byte j se guarda como dato + j (+ tipo si j % tipo == 0).
def _claves(n, t):
    k = np.arange(n, dtype=np.int64); k[::t] += t
    return (k & 255).astype(np.uint8)

def es_clasico(b):
    if len(b) < 14: return False
    v, t, n = struct.unpack_from('<III', b, 0)
    return t > 0 and v == (20040308 + t + n) & 0xFFFFFFFF and len(b) == n + 14

def descifrar(b):
    """bytes del .bin -> (tipo, bytes de texto)"""
    if not es_clasico(b): raise ValueError('no es un .bin clásico de Luna')
    v, t, n = struct.unpack_from('<III', b, 0)
    if np: return t, bytes((np.frombuffer(b, np.uint8, n, 13) - _claves(n, t)).astype(np.uint8))
    return t, bytes((b[13 + j] - j - (t if j % t == 0 else 0)) & 255 for j in range(n))

def cifrar(datos, t):
    n = len(datos); v = (20040308 + t + n) & 0xFFFFFFFF
    if np: e = bytes((np.frombuffer(datos, np.uint8) + _claves(n, t)).astype(np.uint8)) if n else b''
    else: e = bytes((datos[j] + j + (t if j % t == 0 else 0)) & 255 for j in range(n))
    crc = (sum(e) + t) & 255
    return struct.pack('<III', v, t, n) + bytes([crc]) + e + bytes([crc])

# ---------------- rutas de los juegos ----------------
def rutas():
    """rutas.txt: destino = carpeta (servidor, cliente, qol). Las líneas con # son comentarios."""
    r = {}
    for l in open(RUTAS, encoding='utf-8'):
        l = l.split('#', 1)[0].strip()
        if '=' in l:
            k, v = l.split('=', 1); r[k.strip()] = v.strip()
    return r

def destino_abs(dest, r=None):
    """'servidor:System/Resource/ItemList.bin' -> ruta completa"""
    r = r or rutas(); k, rel = dest.split(':', 1)
    if k not in r: raise KeyError('rutas.txt no tiene "%s"' % k)
    return os.path.join(r[k], *rel.split('/'))

# ---------------- mapa de archivos ----------------
# Cada entrada: fuente (txt dentro del repo), tipo (número de cifrado; null = se copia tal cual) y destinos.
def leer_mapa():
    return json.load(open(MAPA, encoding='utf-8'))

def guardar_mapa(m):
    json.dump(m, open(MAPA, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=1)

def fuente_abs(f): return os.path.join(RAIZ, *f.split('/'))

def texto(b): return b.decode('latin-1')
