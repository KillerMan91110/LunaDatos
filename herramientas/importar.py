# Importar del juego: descifra los .bin del servidor y del cliente a los .txt de LunaDatos.
#   python importar.py --crear   crea el mapa (herramientas/mapa.json) y todos los txt desde cero
#   python importar.py           vuelve a traer los archivos del mapa (si alguien cambió el juego a mano)
# No toca los archivos del juego.
import os, sys, glob, hashlib, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import luna

# Qué se importa del cliente (relativo a la carpeta del cliente). ServerList.bin y GameDesc.bin no: llevan la IP\n# del servidor y la configuración de pantalla de cada PC.
CLIENTE_BIN = [r'System\Resource', r'Data\Interface\Windows', r'Data\Interface\2DImage\Minimap',
               r'Data\Script\NPC', r'Data\Script\Tutorial', r'System', '']
CLIENTE_EXCLUIR = {'system/serverlist.bin', 'system/gamedesc.bin'}
# Archivos de configuración en texto plano (se copian tal cual)
TXT_SERVIDOR = r'System\Resource'
TXT_CLIENTE = [r'System\Resource\droprate.txt', r'System\Resource\qol.txt', r'Data\Interface\Windows\qol_font.txt']

def rel(p, raiz): return os.path.relpath(p, raiz).replace('\\', '/')

def bins(raiz, subs, excluir=()):
    out = {}
    for sub in subs:
        for p in glob.glob(os.path.join(raiz, sub, '*.bin')):
            r = rel(p, raiz)
            if r.lower() in excluir: continue
            b = open(p, 'rb').read()
            if luna.es_clasico(b): out[r.lower()] = (r, b)
    return out

def crear():
    R = luna.rutas()
    srv = bins(R['servidor'], [r'System\Resource'])
    cli = bins(R['cliente'], CLIENTE_BIN, CLIENTE_EXCLUIR)
    qol = bins(R['qol'], CLIENTE_BIN, CLIENTE_EXCLUIR)
    mapa = []; malos = []
    def nueva(fuente, tipo, contenido, destinos, original):
        p = luna.fuente_abs(fuente)
        if any(e['fuente'].lower() == fuente.lower() for e in mapa): sys.exit('nombre repetido: ' + fuente)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'wb').write(contenido)
        if tipo is not None and luna.cifrar(contenido, tipo) != original: malos.append(fuente)
        mapa.append(dict(fuente=fuente, tipo=tipo, destinos=destinos))
    for k in sorted(set(srv) | set(cli)):
        d_srv = 'servidor:' + srv[k][0] if k in srv else None
        d_cli = ['cliente:' + cli[k][0]] + (['qol:' + qol[k][0]] if k in qol else []) if k in cli else []
        if k in qol and k in cli and qol[k][1] != cli[k][1]: print('AVISO: datos-qol y ClientePrueba distintos en', k, '(se usa ClientePrueba)')
        base = (srv.get(k) or cli.get(k))[0][:-4] + '.txt'
        if k in srv and k in cli and srv[k][1] == cli[k][1]:
            t, txt = luna.descifrar(srv[k][1]); nueva('comun/' + base, t, txt, [d_srv] + d_cli, srv[k][1]); continue
        if k in srv:
            t, txt = luna.descifrar(srv[k][1]); nueva('servidor/' + srv[k][0][:-4] + '.txt', t, txt, [d_srv], srv[k][1])
        if k in cli:
            t, txt = luna.descifrar(cli[k][1]); nueva('cliente/' + cli[k][0][:-4] + '.txt', t, txt, d_cli, cli[k][1])
    # configuración en texto plano
    planos = {}
    for p in glob.glob(os.path.join(R['servidor'], TXT_SERVIDOR, '*.txt')):
        planos.setdefault(os.path.basename(p).lower(), []).append(('servidor', rel(p, R['servidor'])))
    for r in TXT_CLIENTE:
        for k in ('cliente', 'qol'):
            if os.path.exists(os.path.join(R[k], r)): planos.setdefault(os.path.basename(r).lower(), []).append((k, r.replace('\\', '/')))
    for nombre, donde in sorted(planos.items()):
        cont = {k: open(luna.destino_abs(k + ':' + r, R), 'rb').read() for k, r in donde}
        grupos = {}
        for k, r in donde: grupos.setdefault(cont[k], []).append(k + ':' + r)
        for i, (c, dest) in enumerate(grupos.items()):
            sub = '' if len(grupos) == 1 else (dest[0].split(':')[0] + '/')
            nueva('config/' + sub + os.path.basename(dest[0].split(':')[1]), None, c, dest, c)
    luna.guardar_mapa(mapa)
    print('archivos en el mapa:', len(mapa), '| comun:', sum(e['fuente'].startswith('comun/') for e in mapa),
          '| servidor:', sum(e['fuente'].startswith('servidor/') for e in mapa), '| cliente:', sum(e['fuente'].startswith('cliente/') for e in mapa),
          '| config:', sum(e['fuente'].startswith('config/') for e in mapa))
    print('no vuelven idénticos al cifrar:', malos or 'ninguno')

def reimportar():
    """Trae al repo lo que haya en el juego. Si las copias del juego no coinciden entre sí, avisa y no toca ese txt."""
    R = luna.rutas(); cambiados = []; conflictos = []
    for e in luna.leer_mapa():
        versiones = {}
        for d in e['destinos']:
            p = luna.destino_abs(d, R)
            if not os.path.exists(p): continue
            b = open(p, 'rb').read()
            txt = b if e['tipo'] is None else luna.descifrar(b)[1]
            versiones.setdefault(txt, []).append(d)
        if not versiones: continue
        if len(versiones) > 1:
            conflictos.append((e['fuente'], [v for v in versiones.values()])); continue
        txt = next(iter(versiones)); f = luna.fuente_abs(e['fuente'])
        if not os.path.exists(f) or open(f, 'rb').read() != txt:
            open(f, 'wb').write(txt); cambiados.append(e['fuente'])
    for f in cambiados: print('actualizado:', f)
    for f, v in conflictos: print('CONFLICTO (las copias del juego no coinciden, no se tocó):', f, v)
    print('%d actualizados, %d conflictos' % (len(cambiados), len(conflictos)))

if __name__ == '__main__':
    crear() if '--crear' in sys.argv else reimportar()
