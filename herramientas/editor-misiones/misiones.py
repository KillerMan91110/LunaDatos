# Modelo de las misiones de Luna sobre los .txt de LunaDatos.
# Lee QuestScript (lógica), QuestString (títulos y textos de cada paso), Npc_Script / Npc_Msg / Npc_HyperText (diálogos y
# listas de misiones de cada NPC) y QuestItemList (objetos de misión). Las ediciones cambian solo los trozos tocados: el
# resto de los archivos queda byte a byte igual.
import os, re, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), ''))
import luna

F_QS = 'comun/System/Resource/QuestScript.txt'
F_QSTR = 'comun/System/Resource/QuestString.txt'
F_QIL = 'comun/System/Resource/QuestItemList.txt'
F_NS = 'cliente/Data/Script/NPC/Npc_Script.txt'
F_MSG = 'cliente/Data/Script/NPC/Npc_Msg.txt'
F_HT = 'cliente/Data/Script/NPC/Npc_HyperText.txt'
ARCHIVOS = (F_QS, F_QSTR, F_QIL, F_NS, F_MSG, F_HT)
NL = '\r\n'

def leer(f): return luna.texto(open(luna.fuente_abs(f), 'rb').read())
def fuente_de(patron):
    for e in luna.leer_mapa():
        if re.search(patron, e['fuente'], re.I): return e['fuente']
    return None
def limpio(s): return (s or '').replace('^s', ' ')
def con_s(s): return (s or '').strip().replace(' ', '^s')

# ---------------------------------------------------------------- tokens de una línea
def partes(linea):
    """[(texto, es_token)] conservando los espacios"""
    return [(p, i % 2 == 0) for i, p in enumerate(re.split(r'(\s+)', linea)) if p != '']

def tokens(linea): return linea.split()

def poner_token(linea, n, valor):
    """cambia el token n (0 = primero) sin tocar los espacios"""
    out = []; k = 0
    for p, es in partes(linea):
        if es:
            if k == n: p = str(valor)
            k += 1
        out.append(p)
    if n >= k: raise ValueError('la línea no tiene el valor %d: %r' % (n, linea))
    return ''.join(out)

def acciones(toks):
    """['*ENDSUB', '*TAKEMONEY', '5', ...] -> [('*ENDSUB', []), ('*TAKEMONEY', ['5'])]"""
    out = []
    for t in toks:
        if t.startswith('*'): out.append((t, []))
        elif out: out[-1][1].append(t)
    return out

# ---------------------------------------------------------------- QuestScript
class Mision:
    def __init__(self, texto):
        self.texto = texto
        self.analizar()

    def analizar(self):
        self.lineas = self.texto.split(NL)
        h = tokens(self.lineas[0])
        if len(h) < 2 or h[0] != '$QUEST': raise ValueError('el bloque no empieza por $QUEST: %r' % self.lineas[0][:60])
        self.id = int(h[1]); self.mapa = int(h[2]) if len(h) > 2 and h[2].isdigit() else 0
        self.npc = int(h[3]) if len(h) > 3 and h[3].isdigit() else 0
        self.repetir = ''; self.subs = {}; self.sub_de = []
        prof = 0; sub = None
        for i, l in enumerate(self.lineas):
            t = tokens(l)
            if t[:1] == ['$REPEAT']: self.repetir = 'repeat'
            if t[:1] == ['$DATELIMIT']: self.repetir = 'daily ' + ' '.join(t[1:])
            m = re.match(r'\s*\$SUBQUEST\s+(\d+)', l)
            if m: sub = int(m.group(1)); self.subs.setdefault(sub, [])
            self.sub_de.append(sub if prof >= 1 or m else None)
            if sub is not None and not m and prof >= 2: self.subs[sub].append(i)
            prof += l.count('{') - l.count('}')
            if prof <= 1 and not m and '}' in l: sub = None
        if prof != 0: raise ValueError('las llaves { } no cuadran en la misión %d' % self.id)

    # ---- lectura
    def limites(self):
        out = dict(nivel=None, previas=[], etapa=[], en_curso=[])
        for i in self.subs.get(0, []):
            t = tokens(self.lineas[i])
            if t[:1] != ['#LIMIT'] or len(t) < 2: continue
            if t[1] == '&LEVEL' and len(t) >= 4: out['nivel'] = [int(t[2]), int(t[3])]
            elif t[1] == '&QUEST': out['previas'] += [int(x) for x in t[2:] if x.isdigit()]
            elif t[1] == '&STAGE': out['etapa'] += t[2:]
            elif t[1] == '&RUNNING_QUEST': out['en_curso'] += [int(x) for x in t[2:] if x.isdigit()]
        return out

    def disparadores(self):
        """cada #TRIGGER / #NPCSCRIPT con sus valores editables: (línea, índice de token)"""
        out = []
        for s, idx in sorted(self.subs.items()):
            for i in idx:
                l = self.lineas[i]; t = tokens(l)
                if not t: continue
                d = dict(sub=s, linea=i, clave=t[0], texto=l.strip())
                if t[0] == '#TRIGGER' and len(t) > 1:
                    d['evento'] = t[1]; ev = []
                    k = 2
                    while k < len(t) and not t[k].startswith('*'): ev.append([k, t[k]]); k += 1
                    d['args'] = ev
                    acc = []; k2 = k; actual = None
                    while k2 < len(t):
                        if t[k2].startswith('*'): actual = [t[k2], []]; acc.append(actual)
                        elif actual: actual[1].append([k2, t[k2]])
                        k2 += 1
                    d['acciones'] = acc
                elif t[0] == '#NPCSCRIPT' and len(t) > 1:
                    d['evento'] = t[1]; d['args'] = [[k, t[k]] for k in range(2, len(t))]
                out.append(d)
        return out

    def lineas_final(self):
        return [i for s in self.subs for i in self.subs[s] if '*ENDQUEST' in tokens(self.lineas[i])]

    def recompensa(self, i):
        acc = acciones(tokens(self.lineas[i]))
        r = dict(linea=i, dinero=0, exp=0, objetos=[], elegir=[], basica=False, otras=[])
        for a, v in acc:
            if a == '*TAKEMONEY' and v: r['dinero'] = int(v[0])
            elif a == '*TAKEEXP' and v: r['exp'] = int(v[0])
            elif a == '*TAKEITEM' and len(v) >= 2: r['objetos'].append([int(v[0]), int(v[1]), int(v[2]) if len(v) > 2 else 10000])
            elif a == '*SELECTITEM' and v: r['elegir'] = [[int(v[k]), int(v[k + 1])] for k in range(1, len(v) - 1, 2)]
            elif a == '*TAKEBASICREWARD': r['basica'] = True
            elif a not in ('*ENDSUB', '*ENDQUEST'): r['otras'].append(' '.join([a] + v))
        return r

    def guiones_npc(self):
        out = []
        for s, idx in self.subs.items():
            for i in idx:
                t = tokens(self.lineas[i])
                if t[:1] == ['#NPCSCRIPT'] and len(t) >= 5 and t[2].isdigit() and t[3].isdigit():
                    out.append(dict(sub=s, evento=t[1], npc=int(t[2]), pagina=int(t[3]), tipo=int(t[4]) if t[4].isdigit() else 0))
        return out

    def npcs_hablar(self):
        out = []
        for s, idx in self.subs.items():
            for i in idx:
                t = tokens(self.lineas[i])
                if t[:2] == ['#TRIGGER', '@TALKTONPC'] and len(t) > 2 and t[2].isdigit(): out.append(int(t[2]))
        return out

    # ---- escritura
    def poner_campos(self, campos):
        for c in campos:
            i, n, v = int(c['l']), int(c['t']), str(c['v']).strip()
            if not re.fullmatch(r'-?\d+(\.\d+)?', v): raise ValueError('valor no numérico: %r' % v)
            self.lineas[i] = poner_token(self.lineas[i], n, v)
        self.texto = NL.join(self.lineas); self.analizar()

    def poner_recompensa(self, r):
        i = int(r['linea']); l = self.lineas[i]
        if '*ENDQUEST' not in l: raise ValueError('esa línea no entrega la misión')
        m = re.search(r'\*', l); cab = l[:m.start()]; fin = re.search(r'\s*$', l).group(0)
        nuevas = []
        for a, v in acciones(tokens(l)):
            if a in ('*TAKEMONEY', '*TAKEEXP', '*TAKEITEM', '*SELECTITEM'): continue
            nuevas.append(' '.join([a] + v))
        if int(r.get('dinero') or 0) > 0: nuevas.append('*TAKEMONEY %d' % int(r['dinero']))
        if int(r.get('exp') or 0) > 0: nuevas.append('*TAKEEXP %d' % int(r['exp']))
        for o in r.get('objetos') or []:
            if int(o[0]) and int(o[1]): nuevas.append('*TAKEITEM %d %d %d' % (int(o[0]), int(o[1]), int(o[2]) if len(o) > 2 and o[2] else 10000))
        el = [o for o in r.get('elegir') or [] if int(o[0]) and int(o[1])]
        if el: nuevas.append('*SELECTITEM %d ' % len(el) + ' '.join('%d %d' % (int(a), int(b)) for a, b in el))
        self.lineas[i] = cab + '\t'.join(nuevas) + fin
        self.texto = NL.join(self.lineas); self.analizar()

    def _sub0_cuerpo(self):
        """índice de la línea '{' de la subquest 0"""
        for i, l in enumerate(self.lineas):
            if re.match(r'\s*\$SUBQUEST\s+0\b', l):
                for j in range(i, len(self.lineas)):
                    if '{' in self.lineas[j]: return j
        raise ValueError('la misión no tiene $SUBQUEST 0')

    def poner_limites(self, nivel=None, previas=None):
        quitar = set()
        for i in self.subs.get(0, []):
            t = tokens(self.lineas[i])
            if t[:2] == ['#LIMIT', '&LEVEL'] and nivel is not None: quitar.add(i)
            if t[:2] == ['#LIMIT', '&QUEST'] and previas is not None: quitar.add(i)
        self.lineas = [l for i, l in enumerate(self.lineas) if i not in quitar]
        self.texto = NL.join(self.lineas); self.analizar()
        j = self._sub0_cuerpo() + 1; nuevas = []
        if nivel is not None: nuevas.append('\t\t#LIMIT\t&LEVEL %d %d' % (int(nivel[0]), int(nivel[1])))
        for p in previas or []: nuevas.append('\t\t#LIMIT\t&QUEST %d' % int(p))
        self.lineas[j:j] = nuevas
        self.texto = NL.join(self.lineas); self.analizar()

    def poner_repetir(self, modo):
        self.lineas = [l for l in self.lineas if tokens(l)[:1] not in (['$REPEAT'], ['$DATELIMIT'])]
        j = next(i for i, l in enumerate(self.lineas) if '{' in l) + 1
        if modo == 'repeat': self.lineas[j:j] = ['\t$REPEAT']
        elif modo == 'daily': self.lineas[j:j] = ['\t$DATELIMIT Daily 06:00']
        self.texto = NL.join(self.lineas); self.analizar()

# ---------------------------------------------------------------- textos con bloques { }
def bloques_qstr(t):
    """(q, s) -> (inicio, fin) en QuestString"""
    out = {}
    pos = [m for m in re.finditer(r'(?m)^\$SUBQUESTSTR\s+(\d+)\s+(\d+)', t)]
    for k, m in enumerate(pos):
        fin = pos[k + 1].start() if k + 1 < len(pos) else len(t)
        out[(int(m.group(1)), int(m.group(2)))] = (m.start(), fin)
    return out

def leer_qstr(trozo):
    m = re.search(r'#TITLE[ \t]*([^\r\n]*)', trozo); titulo = m.group(1).rstrip('\t ') if m else ''
    desc = []; dentro = False; vio_desc = False
    for l in trozo.split(NL):
        s = l.strip('\t ')
        if s.startswith('#DESC'): vio_desc = True; continue
        if vio_desc and not dentro and s.startswith('{'): dentro = True; continue
        if dentro:
            if s.startswith('}'): break
            if s: desc.append(s)
    return titulo, desc

def hacer_qstr(q, s, titulo, desc):
    t = '$SUBQUESTSTR %d %d\t\t\t\r\n{\t\t\t\r\n\t#TITLE\t%s\t\r\n\t#DESC\t\t\r\n\t{\t\t\r\n' % (q, s, titulo.strip())
    for l in desc:
        if l.strip(): t += '\t\t%s\t\r\n' % l.strip()
    return t + '\t}\t\t\r\n}\r\n'

def bloques_msg(t):
    out = {}
    for m in re.finditer(r'(?m)^#Msg (\d+)\r\n\{\r\n(.*?)\r\n\}', t, re.S):
        out[int(m.group(1))] = (m.start(2), m.end(2))
    return out

# ---------------------------------------------------------------- Npc_Script
class Guion:
    def __init__(self, t): self.t = t; self.indexar()
    def indexar(self):
        self.npcs = {}
        pos = [m for m in re.finditer(r'(?m)^\$NPC\b', self.t)]
        for k, m in enumerate(pos):
            fin = pos[k + 1].start() if k + 1 < len(pos) else len(self.t)
            mm = re.search(r'#NPCID\s+(\d+)', self.t[m.start():fin])
            if mm: self.npcs[int(mm.group(1))] = (m.start(), fin)
    def paginas(self, npc):
        if npc not in self.npcs: return {}
        a, b = self.npcs[npc]; blk = self.t[a:b]; out = {}
        for m in re.finditer(r'\$PAGE[^\r\n]*\r\n\s*\{(.*?)\r\n\s*\}', blk, re.S):
            c = m.group(1); pi = re.search(r'#PAGEINFO\s+(\d+)((?:\s+\d+)*)', c)
            if not pi: continue
            out[int(pi.group(1))] = dict(inicio=a + m.start(), fin=a + m.end(), info=pi.group(2).split(),
                                         dialogos=[int(x) for x in re.findall(r'#DIALOGUE\s+(\d+)', c)],
                                         enlaces=[[int(x), int(y), int(z)] for x, y, z in re.findall(r'#HYPERLINK\s+(\d+)\s+(\d+)\s+(\d+)', c)])
        return out
    def listas_de(self, q):
        """NPC que ofrecen la misión q (enlace tipo 4)"""
        out = []
        for npc, (a, b) in self.npcs.items():
            for m in re.finditer(r'#HYPERLINK\s+(\d+)\s+4\s+%d\b' % q, self.t[a:b]): out.append([npc, int(m.group(1))])
        return out
    def _cambiar(self, a, b, nuevo):
        self.t = self.t[:a] + nuevo + self.t[b:]; self.indexar()
    def quitar_de_lista(self, npc, q):
        a, b = self.npcs[npc]; blk = self.t[a:b]
        nuevo = re.sub(r'[ \t]*#HYPERLINK\s+\d+\s+4\s+%d\b[^\r\n]*\r\n' % q, '', blk)
        self._cambiar(a, b, nuevo)
    def agregar_a_lista(self, npc, q, ht):
        if npc not in self.npcs: raise ValueError('el NPC %d no tiene diálogos en Npc_Script' % npc)
        if any(n == npc for n, _ in self.listas_de(q)): return
        ps = self.paginas(npc)
        if 5 not in ps:
            self.agregar_pagina(npc, '\t$PAGE\t\t\r\n\t{\t\t\r\n\t\t#PAGEINFO 5 0 10 0\t\r\n\t}\t\t\r\n')
            p1 = self.paginas(npc).get(1)
            if p1 and not any(e[1] == 3 and e[2] == 5 for e in p1['enlaces']):
                c = self.t[p1['inicio']:p1['fin']]; k = c.rfind('}')
                self._cambiar(p1['inicio'], p1['fin'], c[:k].rstrip('\t ') + '\t#HYPERLINK 2 3 5\t\r\n\t' + c[k:])
            ps = self.paginas(npc)
        p = ps[5]; c = self.t[p['inicio']:p['fin']]; k = c.rfind('}')
        antes = c[:k].rstrip('\t ')
        if not antes.endswith('\r\n'): antes += '\r\n'
        self._cambiar(p['inicio'], p['fin'], antes + '\t\t#HYPERLINK %d 4 %d\t\r\n\t' % (ht, q) + c[k:])
    def agregar_pagina(self, npc, texto):
        a, b = self.npcs[npc]; blk = self.t[a:b]; k = blk.rstrip().rfind('}')
        self._cambiar(a, b, blk[:k] + texto + blk[k:])
    def pagina_libre(self, npc, desde=40000, cuantas=5):
        usadas = set(self.paginas(npc)); p = desde
        while any(p + k in usadas for k in range(cuantas)): p += 10
        return p
