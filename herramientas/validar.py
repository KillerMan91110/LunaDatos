# Validador de LunaDatos. Lo usa compilar.py antes de tocar nada; también se puede lanzar solo (Validar.bat).
# Dos clases de fallo:
#   - errores de formato (finales de línea, número de valores por fila, BOM): siempre paran la compilación
#   - problemas de referencias e ids repetidos: paran solo si son NUEVOS. Los que ya venían del juego
#     original están en herramientas/problemas_conocidos.txt (python validar.py --aceptar los vuelve a apuntar).
import os, re, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import luna

CONOCIDOS = os.path.join(luna.RAIZ, 'herramientas', 'problemas_conocidos.txt')
VALORES = {'itemlist.txt': 65, 'monsterlist.txt': 125}       # valores por fila que espera el juego
IDS_UNICOS = ('itemlist.txt', 'monsterlist.txt', 'npclist.txt', 'skilllist.txt')

def nombre(f): return f.rsplit('/', 1)[-1].lower()

def filas(txt):
    """(número de línea, valores) como lee el juego: separa por espacios/tabuladores, los vacíos no cuentan"""
    for i, l in enumerate(txt.split('\n'), 1):
        c = l.split()
        if c: yield i, c

def validar(textos):
    """textos: {fuente: bytes}. Devuelve (errores, problemas) con problemas = {clave: mensaje}"""
    errores = []; problemas = {}
    def prob(clave, msg): problemas.setdefault(clave, msg)
    por_nombre = collections.defaultdict(list)
    for f, b in textos.items(): por_nombre[nombre(f)].append(f)
    for f, b in textos.items():
        if b.startswith(b'\xef\xbb\xbf'): errores.append('%s: se guardó como UTF-8 con BOM; guárdalo como ANSI / Latin-1' % f)
        # el juego (CMHFile::GetLine) solo corta en \r\n: un \n o un \r sueltos juntan líneas
        sueltos = len(re.findall(rb'(?<!\r)\n', b)) + len(re.findall(rb'\r(?!\n)', b))
        if sueltos:
            linea = luna.texto(b[:re.search(rb'(?<!\r)\n|\r(?!\n)', b).start()]).count('\n') + 1
            errores.append('%s: %d finales de línea que no son CRLF (el primero en la línea %d). Guarda el archivo con finales Windows (CRLF)' % (f, sueltos, linea))
        n = nombre(f)
        if n in VALORES:
            for i, c in filas(luna.texto(b)):
                if c[0].isdigit() and len(c) != VALORES[n]:
                    errores.append('%s línea %d (id %s): tiene %d valores y el juego espera %d' % (f, i, c[0], len(c), VALORES[n]))
        if n in IDS_UNICOS:
            vistos = {}
            for i, c in filas(luna.texto(b)):
                if not c[0].isdigit(): continue
                if c[0] in vistos: prob('repetido|%s|%s' % (f, c[0]), '%s: el id %s está repetido (líneas %d y %d)' % (f, c[0], vistos[c[0]], i))
                else: vistos[c[0]] = i
    # ---------- referencias ----------
    def ids(n, col=0):
        out = set()
        for f in por_nombre.get(n, []):
            for i, c in filas(luna.texto(textos[f])):
                if len(c) > col and c[col].isdigit(): out.add(int(c[col]))
        return out
    items = ids('itemlist.txt'); monstruos = ids('monsterlist.txt'); npc_tipos = ids('npclist.txt')
    npcs = ids('staticnpc.txt', 3) | ids('questnpclist.txt', 3)
    for f in por_nombre.get('dealitem.txt', []):
        for i, l in enumerate(luna.texto(textos[f]).split('\n'), 1):
            c = [x for x in l.rstrip('\r').split('\t') if x != '']
            if len(c) < 9 or not c[0].strip().isdigit(): continue
            for k in range(10, len(c), 2):
                v = c[k].strip()
                if v.isdigit() and int(v) and int(v) not in items:
                    prob('tienda|%s|%s|%s' % (c[4], c[8], v), '%s línea %d: la tienda %s (pestaña %s) vende el objeto %s, que no existe en ItemList' % (f, i, c[4], c[8], v))
    for f in por_nombre.get('staticnpc.txt', []):
        for i, c in filas(luna.texto(textos[f])):
            if len(c) > 3 and c[1].isdigit() and int(c[1]) not in npc_tipos:
                prob('npctipo|%s|%s' % (c[3], c[1]), '%s línea %d: el NPC %s usa el tipo %s, que no existe en NpcList' % (f, i, c[3], c[1]))
    for f in por_nombre.get('questscript.txt', []):
        quest = '?'
        for i, l in enumerate(luna.texto(textos[f]).split('\n'), 1):
            m = re.match(r'\s*\$QUEST\s+(\d+)', l)
            if m: quest = m.group(1)
            for m in re.finditer(r'\*TAKEITEM\s+(\d+)', l):
                if int(m.group(1)) not in items:
                    prob('quest-objeto|%s|%s' % (quest, m.group(1)), '%s línea %d: la misión %s da el objeto %s, que no existe en ItemList' % (f, i, quest, m.group(1)))
            for m in re.finditer(r'@HUNT\s+(\d+)', l):
                if int(m.group(1)) not in monstruos:
                    prob('quest-monstruo|%s|%s' % (quest, m.group(1)), '%s línea %d: la misión %s pide cazar el monstruo %s, que no existe en MonsterList' % (f, i, quest, m.group(1)))
            for m in re.finditer(r'@TALKTONPC\s+(\d+)', l):
                if int(m.group(1)) not in npcs:
                    prob('quest-npc|%s|%s' % (quest, m.group(1)), '%s línea %d: la misión %s pide hablar con el NPC %s, que no está en StaticNpc ni en QuestNpcList' % (f, i, quest, m.group(1)))
    return errores, problemas

def conocidos():
    if not os.path.exists(CONOCIDOS): return set()
    return {l.split('\t', 1)[0] for l in open(CONOCIDOS, encoding='utf-8') if l.strip() and not l.startswith('#')}

def leer_todo():
    return {e['fuente']: open(luna.fuente_abs(e['fuente']), 'rb').read() for e in luna.leer_mapa()}

def comprobar(textos=None, mostrar=True):
    """True si se puede compilar"""
    textos = textos if textos is not None else leer_todo()
    errores, problemas = validar(textos)
    ya = conocidos(); nuevos = {k: v for k, v in problemas.items() if k not in ya}
    if mostrar:
        for e in errores: print('ERROR:', e)
        for v in nuevos.values(): print('ERROR (nuevo):', v)
        print('Validación: %d archivos, %d errores, %d problemas nuevos, %d problemas que ya venían del juego original'
              % (len(textos), len(errores), len(nuevos), len(problemas) - len(nuevos)))
    return not errores and not nuevos

if __name__ == '__main__':
    if '--aceptar' in sys.argv:
        _, p = validar(leer_todo())
        with open(CONOCIDOS, 'w', encoding='utf-8', newline='\n') as f:
            f.write('# Problemas que ya venían del juego original: el validador no los cuenta como error.\n')
            for k in sorted(p): f.write('%s\t%s\n' % (k, p[k]))
        print('apuntados %d problemas conocidos' % len(p))
    else:
        sys.exit(0 if comprobar() else 1)
