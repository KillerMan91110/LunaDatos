# Compilar datos: valida los .txt de LunaDatos, los cifra y los copia al servidor, a ClientePrueba y a datos-qol.
#   python compilar.py            valida y copia solo lo que cambió
#   python compilar.py --probar   valida y dice qué copiaría, sin tocar nada
#   python compilar.py --forzar   copia aunque algún archivo del juego se haya cambiado fuera de LunaDatos
# Si algo falla no se copia nada. Si un archivo del juego se cambió a mano desde la última compilación, para y avisa
# (para no pisarlo): tráelo antes con "Importar del juego" o usa --forzar.
import os, sys, json, hashlib, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import luna, validar

def huella(b): return hashlib.sha1(b).hexdigest()

def compilar(probar=False, forzar=False, solo=None, mostrar=True):
    """solo: lista de fuentes a compilar (None = todas). Devuelve (ok, lista de destinos escritos)."""
    def log(*a):
        if mostrar: print(*a)
    mapa = luna.leer_mapa(); R = luna.rutas()
    textos = validar.leer_todo()
    if not validar.comprobar(textos, mostrar):
        log('\nNO se ha copiado nada. Corrige los errores de arriba y vuelve a compilar.'); return False, []
    estado = json.load(open(luna.ESTADO, encoding='utf-8')) if os.path.exists(luna.ESTADO) else {}
    plan = []; fuera = []
    for e in mapa:
        if solo is not None and e['fuente'] not in solo: continue
        b = textos[e['fuente']]
        salida = b if e['tipo'] is None else luna.cifrar(b, e['tipo'])
        for d in e['destinos']:
            p = luna.destino_abs(d, R)
            if not os.path.isdir(os.path.dirname(p)): log('AVISO: no existe la carpeta de', d, '(se salta)'); continue
            actual = open(p, 'rb').read() if os.path.exists(p) else None
            if actual == salida: estado[d] = huella(salida); continue
            if actual is not None and d in estado and estado[d] != huella(actual): fuera.append(d)
            plan.append((d, p, salida))
    if fuera and not forzar:
        log('\nEstos archivos del juego se cambiaron fuera de LunaDatos desde la última compilación:')
        for d in fuera: log('  ', d)
        log('NO se ha copiado nada. Usa "Importar del juego" para traer esos cambios, o compila con --forzar para pisarlos.')
        return False, []
    if probar:
        for d, p, s in plan: log('copiaría', d)
        log('%d archivos cambiarían.' % len(plan)); return True, [d for d, _, _ in plan]
    # primero se escriben todos a un temporal y luego se cambian de golpe
    try:
        for d, p, s in plan: open(p + '.lunadatos_nuevo', 'wb').write(s)
        for d, p, s in plan: os.replace(p + '.lunadatos_nuevo', p); estado[d] = huella(s)
    finally:
        for d, p, s in plan:
            if os.path.exists(p + '.lunadatos_nuevo'): os.remove(p + '.lunadatos_nuevo')
    json.dump(estado, open(luna.ESTADO, 'w', encoding='utf-8'), indent=0, sort_keys=True)
    for d, p, s in plan: log('copiado', d)
    log('\nListo: %d archivos copiados al juego.' % len(plan))
    if plan and mostrar:
        try:
            vivos = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout.lower()
            if 'mapserver' in vivos or 'lunaclient' in vivos: print('Hay servidores o el cliente abiertos: reinícialos para que lean los cambios.')
        except Exception: pass
    return True, [d for d, _, _ in plan]

if __name__ == '__main__':
    ok, _ = compilar('--probar' in sys.argv, '--forzar' in sys.argv)
    sys.exit(0 if ok else 1)
