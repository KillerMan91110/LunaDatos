# Editor de misiones de Luna (LunaDatos). Servidor local: python editor.py  ->  http://localhost:8766
# Trabaja sobre los .txt de LunaDatos: al guardar valida y compila solo los archivos tocados al servidor y a los clientes.
# Si algo falla no cambia nada. Deshacer devuelve los .txt y el juego a como estaban.
import os, sys, re, json, time, shutil, threading, traceback
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

AQUI = os.path.dirname(os.path.abspath(__file__))
HERR = os.path.dirname(AQUI)
sys.path.insert(0, os.path.join(HERR, 'editor-tiendas')); sys.path.insert(0, HERR); sys.path.insert(0, AQUI)
import luna
os.environ.setdefault('TIENDAS_HISTORIAL', os.path.join(AQUI, 'historial', 'tiendas'))
import servidor as T            # editor de tiendas: objetos, NPC, mapas, iconos y compilar
import misiones as M

PUERTO = int(os.environ.get('PUERTO_MISIONES', '8766'))
HIST = os.path.join(AQUI, 'historial'); os.makedirs(HIST, exist_ok=True)
BLOQUEO = threading.RLock()

def num(x, d=0):
    try: return int(float(x))
    except (TypeError, ValueError): return d

# ---------------------------------------------------------------- datos
class Datos:
    def cargar(self):
        with BLOQUEO:
            self.t = {f: M.leer(f) for f in M.ARCHIVOS}
            T.DATOS.cargar()
            self.items = T.DATOS.items
            self.mapas = dict(T.DATOS.mapas)
            self.npcs = {}
            for n in T.DATOS.npcs: self.npcs.setdefault(n['uid'], dict(uid=n['uid'], nombre=n['nombre'], mapa=n['mapa'], tipo=n['tipo'], x=n['x'], z=n['z'], mision=False))
            for l in M.leer('comun/System/Resource/QuestNpcList.txt').split(M.NL):
                c = l.split('\t')
                if len(c) >= 6 and c[3].strip().isdigit():
                    self.npcs.setdefault(int(c[3]), dict(uid=int(c[3]), nombre=M.limpio(c[2]), mapa=num(c[0]), tipo=num(c[1]), x=num(c[4]), z=num(c[5]), mision=True))
            self.monstruos = {}
            for l in M.leer('comun/System/Resource/MonsterList.txt').split(M.NL):
                c = l.split('\t')
                if len(c) > 15 and c[0].isdigit():
                    self.monstruos.setdefault(int(c[0]), dict(id=int(c[0]), nombre=M.limpio(c[1]), nivel=num(c[13]), exp=num(c[14]), mapas=[]))
            for e in luna.leer_mapa():     # dónde aparece cada monstruo (Monster_<mapa>*.txt del servidor)
                m = re.search(r'/Monster_(\d+)[^/]*\.txt$', e['fuente'])
                if not m or e['fuente'].startswith('cliente/'): continue
                mapa = int(m.group(1))
                for k in set(re.findall(r'#ADD\s+\d+\s+\d+\s+(\d+)', M.leer(e['fuente']))):
                    mo = self.monstruos.get(int(k))
                    if mo and mapa not in mo['mapas']: mo['mapas'].append(mapa)
            f = M.fuente_de(r'/characterExpPoint\.txt$')
            self.exp = {}
            for l in M.leer(f).split(M.NL):
                c = l.split()
                if len(c) >= 2 and c[0].isdigit(): self.exp[int(c[0])] = num(c[1])
            self.indexar()

    def indexar(self):
        qs = self.t[M.F_QS]
        pos = [m for m in re.finditer(r'(?m)^\$QUEST\b', qs)]
        self.bloques = {}; self.misiones = {}; self.orden = []
        for k, m in enumerate(pos):
            fin = pos[k + 1].start() if k + 1 < len(pos) else len(qs)
            try: mi = M.Mision(qs[m.start():fin])
            except ValueError: continue
            self.bloques[mi.id] = (m.start(), fin); self.misiones[mi.id] = mi; self.orden.append(mi.id)
        self.qstr = M.bloques_qstr(self.t[M.F_QSTR])
        self.msg = M.bloques_msg(self.t[M.F_MSG])
        self.guion = M.Guion(self.t[M.F_NS])
        self.ht = {}
        for l in self.t[M.F_HT].split(M.NL):
            c = l.split('\t', 1)
            if len(c) == 2 and c[0].isdigit(): self.ht[int(c[0])] = c[1]
        self.qitems = {}
        for l in self.t[M.F_QIL].split(M.NL):
            c = l.split('\t')
            if len(c) >= 5 and c[0].isdigit(): self.qitems[int(c[0])] = dict(id=int(c[0]), nombre=M.limpio(c[1]), mision=num(c[2]), icono=num(c[4]), desc=M.limpio(c[6]) if len(c) > 6 else '')
        self.siguientes = {}
        for q, mi in self.misiones.items():
            for p in mi.limites()['previas']: self.siguientes.setdefault(p, []).append(q)
        self.dialogo_usos = {}
        for m in re.finditer(r'#DIALOGUE\s+(\d+)', self.t[M.F_NS]): self.dialogo_usos[int(m.group(1))] = self.dialogo_usos.get(int(m.group(1)), 0) + 1

    # ---- textos
    def texto_paso(self, q, s):
        b = self.qstr.get((q, s))
        return M.leer_qstr(self.t[M.F_QSTR][b[0]:b[1]]) if b else None
    def titulo(self, q):
        x = self.texto_paso(q, 0); return x[0] if x else ''
    def mensaje(self, n):
        b = self.msg.get(n); return self.t[M.F_MSG][b[0]:b[1]] if b else None
    def nombre_npc(self, uid): n = self.npcs.get(uid); return n['nombre'] if n else '?'
    def nombre_mapa(self, m): return M.limpio(self.mapas.get(m, '')) or ('Mapa %d' % m)

    def tipo(self, mi):
        if mi.repetir.startswith('daily'): return 'diaria'
        if mi.repetir: return 'repetible'
        if any(n for n, _ in self.guion.listas_de(mi.id) if self.npcs.get(n, {}).get('tipo') == 37): return 'tablon'
        return 'cadena' if mi.limites()['previas'] else 'normal'

    def lista(self):
        out = []
        for q in self.orden:
            mi = self.misiones[q]; lim = mi.limites()
            out.append(dict(id=q, mapa=mi.mapa, mapa_nombre=self.nombre_mapa(mi.mapa), titulo=self.titulo(q), nivel=lim['nivel'], tipo=self.tipo(mi),
                            npc=mi.npc, npc_nombre=self.nombre_npc(mi.npc)))
        return out

    # ---- detalle
    def paginas_de(self, npc, pagina, prof=0):
        """la página y las que enlaza con tipo 5 (seguir hablando)"""
        ps = self.guion.paginas(npc); p = ps.get(pagina)
        if not p: return []
        out = [dict(npc=npc, pagina=pagina, info=p['info'], enlaces=[[a, b, c, self.ht.get(a, '')] for a, b, c in p['enlaces']],
                    dialogos=[dict(id=d, texto=self.mensaje(d), usos=self.dialogo_usos.get(d, 0)) for d in p['dialogos']])]
        if prof < 2:
            for a, b, c in p['enlaces']:
                if b == 5 and c != pagina: out += self.paginas_de(npc, c, prof + 1)
        return out

    def cadena(self, q):
        arriba = []; vistos = {q}; act = [q]
        while act and len(arriba) < 40:
            sig = []
            for x in act:
                for p in self.misiones[x].limites()['previas'] if x in self.misiones else []:
                    if p not in vistos: vistos.add(p); arriba.append(dict(id=p, titulo=self.titulo(p), de=x)); sig.append(p)
            act = sig
        abajo = []; act = [q]; vistos = {q}
        while act and len(abajo) < 60:
            sig = []
            for x in act:
                for s in self.siguientes.get(x, []):
                    if s not in vistos: vistos.add(s); abajo.append(dict(id=s, titulo=self.titulo(s), de=x)); sig.append(s)
            act = sig
        return dict(arriba=arriba, abajo=abajo)

    def avisos(self, mi):
        av = []; lim = mi.limites(); lo = lim['nivel'][0] if lim['nivel'] else 1
        for d in mi.disparadores():
            if d.get('evento') == '@HUNT' and d.get('args'):
                k = num(d['args'][0][1]); mo = self.monstruos.get(k)
                if not mo: av.append('El monstruo %d no existe en MonsterList.' % k); continue
                if mo['nivel'] > lo + 8: av.append('%s es nivel %d: muy por encima del nivel mínimo de la misión (%d).' % (mo['nombre'], mo['nivel'], lo))
                if not mo['mapas']: av.append('%s no aparece en ningún mapa: no se puede cazar.' % mo['nombre'])
            if d.get('evento') == '@TALKTONPC' and d.get('args'):
                n = num(d['args'][0][1])
                if n not in self.npcs: av.append('El NPC %d no existe (ni en StaticNpc ni en QuestNpcList).' % n)
        for i in mi.lineas_final():
            r = mi.recompensa(i)
            for o in r['objetos'] + [[a, b] for a, b in r['elegir']]:
                if o[0] not in self.items: av.append('La recompensa %d no existe en ItemList.' % o[0])
            if r['exp'] and self.exp.get(lo):
                p = 100.0 * r['exp'] / self.exp[lo]
                if p > 100: av.append('La EXP (%d) es el %.0f %% del nivel %d: más de un nivel entero.' % (r['exp'], p, lo))
        if len(self.titulo(mi.id)) > 38: av.append('El título es largo (%d letras): puede no caber en la ventana del juego.' % len(self.titulo(mi.id)))
        sub0 = [d for d in mi.disparadores() if d['sub'] == 0 and d.get('evento') == '@TALKTONPC']
        if sub0 and not self.guion.listas_de(mi.id):
            av.append('Ningún NPC la ofrece (no está en la lista de misiones de ningún NPC): nadie puede aceptarla.')
        for g in mi.guiones_npc():
            if g['evento'] == '@NPC' and g['pagina'] not in self.guion.paginas(g['npc']):
                av.append('El diálogo %d del NPC %s (%d) no existe en Npc_Script.' % (g['pagina'], self.nombre_npc(g['npc']), g['npc']))
        return av

    def detalle(self, q):
        mi = self.misiones.get(q)
        if not mi: raise KeyError('no existe la misión %d' % q)
        lim = mi.limites(); subs = sorted(mi.subs)
        textos = {}
        for s in sorted(set(subs) | {s for (qq, s) in self.qstr if qq == q}):
            x = self.texto_paso(q, s)
            textos[s] = dict(titulo=x[0], desc=x[1]) if x else None
        guiones = []
        for g in mi.guiones_npc():
            guiones.append(dict(g, npc_nombre=self.nombre_npc(g['npc']), paginas=self.paginas_de(g['npc'], g['pagina'])))
        return dict(id=q, mapa=mi.mapa, mapa_nombre=self.nombre_mapa(mi.mapa), npc=mi.npc, npc_nombre=self.nombre_npc(mi.npc), repetir=mi.repetir,
                    tipo=self.tipo(mi), limites=lim, subs=subs, disparadores=mi.disparadores(),
                    recompensas=[mi.recompensa(i) for i in mi.lineas_final()], textos=textos, guiones=guiones,
                    listas=[dict(npc=n, npc_nombre=self.nombre_npc(n), mapa=self.npcs.get(n, {}).get('mapa'), ht=h, texto=self.ht.get(h, '')) for n, h in self.guion.listas_de(q)],
                    cadena=self.cadena(q), crudo=mi.texto, avisos=self.avisos(mi),
                    exp_nivel=self.exp.get(lim['nivel'][0]) if lim['nivel'] else None)

    def refs(self):
        return dict(monstruos=sorted(self.monstruos.values(), key=lambda m: (m['nivel'], m['id'])),
                    npcs=sorted(self.npcs.values(), key=lambda n: (n['mapa'], n['nombre'])),
                    mapas={str(k): self.nombre_mapa(k) for k in sorted(self.mapas)},
                    qitems=sorted(self.qitems.values(), key=lambda x: x['id']),
                    exp={str(k): v for k, v in self.exp.items()}, siguiente_id=max(self.misiones) + 1)

DATOS = Datos()

# ---------------------------------------------------------------- guardar (todo o nada)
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

# ---------------------------------------------------------------- aplicar cambios a una misión
def cambiar_qstr(t, q, s, titulo, desc):
    b = M.bloques_qstr(t); nuevo = M.hacer_qstr(q, s, titulo, desc)
    if (q, s) in b: a, z = b[(q, s)]; return t[:a] + nuevo + t[z:]
    # nuevo paso: detrás del último de la misma misión, o al final
    mismos = [v for (qq, ss), v in b.items() if qq == q and ss < s] or [v for (qq, ss), v in b.items() if qq < q]
    pos = max(v[1] for v in mismos) if mismos else len(t)
    if pos == len(t) and not t.endswith('\r\n'): t += '\r\n'; pos = len(t)
    return t[:pos] + nuevo + t[pos:]

def cambiar_msg(t, n, texto):
    b = M.bloques_msg(t); texto = texto.replace('\r\n', '\n').replace('\n', '\r\n')
    if n in b: a, z = b[n]; return t[:a] + texto + t[z:]
    if not t.endswith('\r\n'): t += '\r\n'
    return t + '#Msg %d\r\n{\r\n%s\r\n}\r\n' % (n, texto)

def agregar_ht(t, texto):
    ids = [int(l.split('\t')[0]) for l in t.split('\r\n') if l.split('\t')[0].isdigit()]
    n = max(ids) + 1
    if not t.endswith('\r\n'): t += '\r\n'
    return t + '%d\t%s\r\n' % (n, texto.strip()), n

def guardar_mision(d):
    with BLOQUEO:
        q = int(d['id']); mi = DATOS.misiones.get(q)
        if not mi: raise ValueError('no existe la misión %d' % q)
        t = dict(DATOS.t)
        if d.get('crudo') is not None:
            mi = M.Mision(d['crudo'].replace('\r\n', '\n').replace('\n', '\r\n'))
            if mi.id != q: raise ValueError('el texto avanzado debe seguir siendo la misión %d' % q)
            if not mi.texto.endswith('\r\n'): mi.texto += '\r\n'; mi.analizar()
        else:
            mi = M.Mision(mi.texto)
            if d.get('campos'): mi.poner_campos(d['campos'])
            for r in d.get('recompensas') or []: mi.poner_recompensa(r)
            if d.get('nivel') is not None or d.get('previas') is not None:
                mi.poner_limites([int(x) for x in d['nivel']] if d.get('nivel') is not None else None,
                                 [int(x) for x in d['previas']] if d.get('previas') is not None else None)
            if d.get('repetir') is not None: mi.poner_repetir(d['repetir'])
        a, z = DATOS.bloques[q]; t[M.F_QS] = t[M.F_QS][:a] + mi.texto + t[M.F_QS][z:]
        for s, x in (d.get('textos') or {}).items():
            t[M.F_QSTR] = cambiar_qstr(t[M.F_QSTR], q, int(s), x.get('titulo', ''), x.get('desc') or [])
        for n, x in (d.get('dialogos') or {}).items(): t[M.F_MSG] = cambiar_msg(t[M.F_MSG], int(n), x)
        g = M.Guion(t[M.F_NS])
        for npc in (d.get('listas') or {}).get('quitar', []): g.quitar_de_lista(int(npc), q)
        for npc, texto in (d.get('listas') or {}).get('agregar', []):
            t[M.F_HT], ht = agregar_ht(t[M.F_HT], texto or ('[Quest] ' + DATOS.titulo(q)))
            g.agregar_a_lista(int(npc), q, ht)
        t[M.F_NS] = g.t
        return guardar_textos(t, 'Misión %d: %s' % (q, d.get('desc') or 'cambios'))

# ---------------------------------------------------------------- misiones nuevas (plantillas)
def pagina(pid, info, dialogo, enlace=None):
    t = '\t$PAGE\t\t\r\n\t{\t\t\r\n\t\t#PAGEINFO %d %s\t\r\n\t\t#DIALOGUE %d\t\r\n' % (pid, info, dialogo)
    if enlace: t += '\t\t#HYPERLINK %d %d %d\t\r\n' % enlace
    return t + '\t}\t\t\r\n'

def crear_mision(d):
    with BLOQUEO:
        t = dict(DATOS.t); pl = d['plantilla']
        q = int(d.get('id') or max(DATOS.misiones) + 1)
        if q in DATOS.misiones: raise ValueError('ya existe la misión %d' % q)
        npc = int(d['npc']); n = DATOS.npcs.get(npc)
        if not n: raise ValueError('no existe el NPC %d' % npc)
        g = M.Guion(t[M.F_NS])
        if npc not in g.npcs: raise ValueError('%s no tiene diálogos en Npc_Script: elige otro NPC' % n['nombre'])
        mapa = n['mapa']; lo, hi = [int(x) for x in d['nivel']]
        titulo = (d.get('titulo') or '').strip()
        if not titulo: raise ValueError('falta el título')
        objs = [o for o in d.get('objetivos') or [] if int(o.get('monstruo') or 0)]
        for o in objs:
            if int(o['monstruo']) not in DATOS.monstruos: raise ValueError('no existe el monstruo %s' % o['monstruo'])
        r = d.get('recompensa') or {}; rec = ''
        if int(r.get('dinero') or 0): rec += '\t*TAKEMONEY %d' % int(r['dinero'])
        if int(r.get('exp') or 0): rec += '\t*TAKEEXP %d' % int(r['exp'])
        for o in r.get('objetos') or []:
            if int(o[0]) and int(o[1]):
                if int(o[0]) not in DATOS.items: raise ValueError('no existe el objeto %s' % o[0])
                rec += '\t*TAKEITEM %d %d 10000' % (int(o[0]), int(o[1]))
        tx = d.get('dialogos') or {}
        # mensajes nuevos (Npc_Msg) y páginas del NPC
        ids = [int(x) for x in re.findall(r'(?m)^#Msg (\d+)', t[M.F_MSG])]; sig = [max(ids) + 1]
        def msg(texto):
            k = sig[0]; sig[0] += 1; t[M.F_MSG] = cambiar_msg(t[M.F_MSG], k, texto or '...'); return k
        P = g.pagina_libre(npc)
        destino = int(d.get('npc_destino') or 0) if pl == 'hablar' else npc
        if pl == 'hablar':
            if destino not in DATOS.npcs or destino not in g.npcs: raise ValueError('el NPC de destino no existe o no tiene diálogos')
        g.agregar_pagina(npc, pagina(P, '1 1 4', msg(tx.get('aceptar')), (6, 5, P + 1)) + pagina(P + 1, '1 0 0', msg(tx.get('gracias'))) +
                         pagina(P + 2, '1 0 1', msg(tx.get('progreso'))))
        PD = g.pagina_libre(destino) if destino != npc else P + 3
        g.agregar_pagina(destino, pagina(PD, '1 1 0', msg(tx.get('completar')), (9, 5, PD + 1)) + pagina(PD + 1, '1 0 0', msg(tx.get('despedida'))))
        # guion de la misión
        L = ['$QUEST\t%d %d %d' % (q, mapa, npc), '{']
        if pl == 'repetible' or d.get('repetir') == 'repeat': L.append('\t$REPEAT')
        if d.get('repetir') == 'daily': L.append('\t$DATELIMIT Daily 06:00')
        L += ['\t$SUBQUEST\t0', '\t{', '\t\t#LIMIT\t&LEVEL %d %d' % (lo, hi)]
        for p in d.get('previas') or []: L.append('\t\t#LIMIT\t&QUEST %d' % int(p))
        pasos = []          # (sub, título, descripción)
        prog = '\t\t#NPCSCRIPT\t@NPC %d %d 2 1' % (npc, P + 2)
        if pl in ('cazar', 'repetible'):
            if not objs: raise ValueError('añade al menos un monstruo')
            k = len(objs); C = k + 1 if k > 1 else None; F = (k + 2) if k > 1 else 2
            L += ['', '\t\t#TRIGGER\t@TALKTONPC %d %d\t*ENDSUB ' % (npc, q) + ' '.join('*STARTSUB %d %d' % (q, i) for i in range(1, k + 1)), '',
                  '\t\t#NPCSCRIPT\t@NPC %d %d 1 0' % (npc, P), '\t}']
            for i, o in enumerate(objs, 1):
                mo = DATOS.monstruos[int(o['monstruo'])]; c = int(o.get('cantidad') or 10)
                fin = '*ENDSUB *ADDCOUNT %d %d' % (C, k) if C else '*ENDSUB *STARTSUB %d %d' % (q, F)
                L += ['\t$SUBQUEST\t%d' % i, '\t{', '\t\t#TRIGGER\t@HUNT %d 0\t\t*ADDCOUNT %d %d' % (mo['id'], i, c),
                      '\t\t#TRIGGER\t@COUNT %d %d\t\t%s' % (i, c, fin), '', prog, '\t}']
                pasos.append((i, o.get('titulo') or '%s Hunt' % mo['nombre'], ['Defeat %d %s in %s.' % (c, mo['nombre'] + ('s' if c > 1 and not mo['nombre'].endswith('s') else ''), DATOS.nombre_mapa(mo['mapas'][0] if mo['mapas'] else mapa))]))
            if C: L += ['\t$SUBQUEST\t%d' % C, '\t{', '\t\t#TRIGGER\t@COUNT %d %d\t\t*ENDSUB *STARTSUB %d %d' % (C, k, q, F), '', prog, '\t}']
            fin_extra = ''
        elif pl == 'recoger':
            if not objs: raise ValueError('añade al menos un monstruo que suelte el objeto')
            qi = int(d.get('objeto_mision') or 0); total = int(d.get('cantidad_total') or 10)
            if not qi:
                nombre = (d.get('objeto_nuevo') or '').strip()
                if not nombre: raise ValueError('elige un objeto de misión o escribe el nombre de uno nuevo')
                qi = max(DATOS.qitems) + 1
                fila = '%d\t%s\t%d\t1\t%d\t0\t%s' % (qi, M.con_s(nombre), q, int(d.get('icono_objeto') or 1374), M.con_s('%s - Recipient: %s' % (nombre, n['nombre'])))
                if not t[M.F_QIL].endswith('\r\n'): t[M.F_QIL] += '\r\n'
                t[M.F_QIL] += fila + '\r\n'
                nombre_qi = nombre
            else: nombre_qi = DATOS.qitems.get(qi, {}).get('nombre', 'item')
            L += ['', '\t\t#TRIGGER\t@TALKTONPC %d %d\t*ENDSUB *STARTSUB %d 1' % (npc, q, q), '', '\t\t#NPCSCRIPT\t@NPC %d %d 1 0' % (npc, P), '\t}',
                  '\t$SUBQUEST\t1', '\t{']
            for o in objs: L.append('\t\t#TRIGGER\t@HUNT %d 0\t\t*TAKEQUESTITEM %d 1 %d' % (int(o['monstruo']), qi, int(o.get('prob') or 5000)))
            L += ['\t\t#TRIGGER\t@COUNT 1 %d\t\t*ENDSUB *STARTSUB %d 2' % (total, q), '', prog, '\t}']
            F = 2; fin_extra = '\t*GIVEQUESTITEM %d %d' % (qi, total)
            pasos.append((1, 'Collect %s' % nombre_qi, ['Collect %d %s from %s.' % (total, nombre_qi, ', '.join(DATOS.monstruos[int(o['monstruo'])]['nombre'] for o in objs))]))
        elif pl == 'hablar':
            L += ['', '\t\t#TRIGGER\t@TALKTONPC %d %d\t*ENDSUB *STARTSUB %d 1' % (npc, q, q), '', '\t\t#NPCSCRIPT\t@NPC %d %d 1 0' % (npc, P), '\t}']
            F = 1; fin_extra = ''
        else: raise ValueError('plantilla desconocida')
        L += ['\t$SUBQUEST\t%d' % F, '\t{', '\t\t#TRIGGER\t@TALKTONPC %d %d\t*ENDSUB *ENDQUEST 0%s%s' % (destino, q, fin_extra, rec), '',
              '\t\t#NPCSCRIPT\t@NPC %d %d 1 0' % (destino, PD), '\t}', '}']
        if not t[M.F_QS].endswith('\r\n'): t[M.F_QS] += '\r\n'
        t[M.F_QS] += '\r\n'.join(L) + '\r\n'
        M.Mision('\r\n'.join(L) + '\r\n')      # comprueba que se lee bien
        # textos
        t[M.F_QSTR] = cambiar_qstr(t[M.F_QSTR], q, 0, titulo, [])
        for s, ti, de in pasos: t[M.F_QSTR] = cambiar_qstr(t[M.F_QSTR], q, s, ti, de)
        t[M.F_QSTR] = cambiar_qstr(t[M.F_QSTR], q, F, d.get('titulo_final') or 'Report to %s' % DATOS.nombre_npc(destino),
                                   ['Return to %s in %s and report.' % (DATOS.nombre_npc(destino), DATOS.nombre_mapa(DATOS.npcs[destino]['mapa']))])
        # en la lista de misiones del NPC (o del tablón)
        lista = int(d.get('lista_npc') or npc)
        t[M.F_HT], ht = agregar_ht(t[M.F_HT], ('[Repeatable][Quest] ' if (pl == 'repetible' or d.get('repetir')) else '[Quest] ') + titulo)
        if lista != npc and lista not in g.npcs: raise ValueError('el NPC de la lista no tiene diálogos')
        g.agregar_a_lista(lista, q, ht)
        t[M.F_NS] = g.t
        e = guardar_textos(t, 'Nueva misión %d: %s' % (q, titulo)); e['mision'] = q
        return e

# ---------------------------------------------------------------- HTTP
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
            if u.path == '/api/lista': return self._json(DATOS.lista())
            if u.path == '/api/refs': return self._json(DATOS.refs())
            if u.path.startswith('/api/mision/'): return self._json(DATOS.detalle(int(u.path.rsplit('/', 1)[1])))
            if u.path == '/api/buscar_objeto':
                t = (q.get('q', [''])[0]).strip().lower(); out = []
                if t:
                    for o in DATOS.items.values():
                        if str(o['id']).startswith(t) or t in o['nombre'].lower():
                            out.append(o)
                            if len(out) >= 40: break
                return self._json(out)
            if u.path == '/api/objetos':
                ids = [int(x) for x in (q.get('ids', [''])[0]).split(',') if x.strip().isdigit()]
                return self._json({str(i): DATOS.items.get(i) for i in ids})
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
            if u.path == '/api/guardar': return self._json(guardar_mision(d))
            if u.path == '/api/nueva': return self._json(crear_mision(d))
            if u.path == '/api/deshacer': return self._json(deshacer())
            if u.path == '/api/recargar': DATOS.cargar(); return self._json({'ok': True})
            self.send_response(404); self.end_headers()
        except (ValueError, KeyError) as ex: self._err(ex)
        except Exception as ex: traceback.print_exc(); self._err(ex, 500)

if __name__ == '__main__':
    print('Cargando misiones...'); DATOS.cargar(); T.ICONOS.cargar()
    print('%d misiones, %d NPC, %d monstruos' % (len(DATOS.misiones), len(DATOS.npcs), len(DATOS.monstruos)))
    print('Editor de misiones en http://localhost:%d' % PUERTO)
    ThreadingHTTPServer(('127.0.0.1', PUERTO), H).serve_forever()
