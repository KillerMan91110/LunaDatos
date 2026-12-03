# LunaDatos

Fuente en texto de los datos del servidor de Luna: objetos, monstruos, misiones, tiendas, NPC, habilidades, mascotas, la interfaz del cliente y la configuración QoL.

Los `.bin` del juego son texto cifrado. Aquí se guarda ese texto ya descifrado (`.txt`) y **es la única copia que se edita**. Los `.bin` se generan con **Compilar datos**.

## Uso diario

1. Edita el `.txt` que quieras. Usa un editor que respete la codificación (Notepad++, VS Code) o Excel para las tablas separadas por tabuladores.
2. Haz doble clic en **`Compilar datos.bat`**.
   - **Valida** todo antes de copiar nada (ver más abajo).
   - **Cifra** los archivos y **copia solo los que cambiaron** al servidor, a ClientePrueba y a datos-qol a la vez.
   - Si algo falla, **no copia nada** y te dice el archivo y la línea.
3. Reinicia los servidores (y el cliente) para que lean los cambios.
4. Guarda el cambio en git (commit) con un mensaje que diga qué cambiaste y por qué.

| Archivo | Para qué |
|---|---|
| `Compilar datos.bat` | Valida, cifra y copia al juego. `--probar` solo dice qué copiaría; `--forzar` pisa archivos del juego cambiados a mano. |
| `Validar.bat` | Solo comprueba los `.txt`, sin tocar el juego. |
| `Importar del juego.bat` | Trae a los `.txt` lo que se haya cambiado directamente en los archivos del juego. |
| `Abrir editor de tiendas.bat` | Editor web de tiendas, precios e iconos (http://localhost:8765). Escribe en los `.txt` y compila al guardar. |
| `Abrir editor de misiones.bat` | Editor web de misiones (http://localhost:8766): requisitos, objetivos, recompensas con % de EXP, textos de la ventana Quest, diálogos de NPC, en qué NPC o tablón aparece, árbol de cadenas y misiones nuevas desde plantillas (cazar, recoger, llevar mensaje, repetible). Vista previa como en el juego, avisos, historial y deshacer. Compila al guardar. |
| `Abrir editor de monstruos.bat` | Editor web de monstruos (http://localhost:8767), agrupados por el mapa donde aparecen: estadísticas, oro y los 15 drops con su % y "1 de cada N". Por mapa: multiplicar los % de drop, poner o quitar un objeto en todos sus monstruos. "¿Quién suelta…?" busca un objeto en todos los monstruos. Multiplicadores globales (`droprate.txt`). Vista previa como la ventana Monster Details. Compila al guardar y tiene deshacer. |
| `rutas.txt` | Carpetas del servidor, del cliente y de datos-qol. Cámbialas si montas el servidor en otra PC. |

## Carpetas

| Carpeta | Qué contiene | A dónde va |
|---|---|---|
| `comun/` | Archivos iguales en el servidor y en el cliente (ItemList, MonsterList, QuestScript, Dealitem, StaticNpc, SkillList…) | servidor + cliente (+ datos-qol si allí existe) |
| `servidor/` | Archivos que solo tiene el servidor o cuya versión del servidor es distinta (spawns `Monster_XX`, torre `Monster_63_LXX`…) | servidor |
| `cliente/` | Archivos que solo tiene el cliente o cuya versión del cliente es distinta (interfaz, `Npc_Script`, minimapas…) | cliente (+ datos-qol) |
| `config/` | Configuración en texto plano (`qol_extras.txt`, `qol_torre.txt`, `droprate.txt`…); se copia tal cual | donde corresponda |
| `herramientas/` | Compilador, validador, importador, editores de tiendas, misiones y monstruos y `mapa.json` | — |

`herramientas/mapa.json` dice, para cada `.txt`, su tipo de cifrado y a qué archivos del juego va. Lo crea `python herramientas\importar.py --crear`.

No se incluyen `ServerList.bin` ni `GameDesc.bin`, porque llevan la IP del servidor y la configuración de cada PC. Tampoco los mapas, modelos, texturas ni los `.bin` con cifrado AES (AIScript).

## Reglas de formato (las comprueba el validador)

- **Finales de línea CRLF** (Windows) en todas las líneas. El juego solo separa líneas en `\r\n`; un `\n` suelto junta dos líneas y rompe el archivo.
- **Sin BOM**: guarda en ANSI / Latin-1, no en "UTF-8 con BOM".
- `ItemList`: **65 valores** por fila. `MonsterList`: **125**. El juego separa por espacios y tabuladores y los campos vacíos no cuentan.
- **Ids únicos** en ItemList, MonsterList, NpcList y SkillList.
- **Referencias**:
  - Las tiendas (Dealitem) y las recompensas de misión (`*TAKEITEM`) apuntan a objetos que existen.
  - `@HUNT` apunta a monstruos que existen.
  - `@TALKTONPC` apunta a NPC de StaticNpc o QuestNpcList.
  - Los NPC de StaticNpc usan tipos de NpcList.

Los problemas que ya venían del juego original están en `herramientas/problemas_conocidos.txt` y no paran la compilación. Solo para un problema **nuevo**.

## Protección contra cambios hechos fuera

Compilar guarda una huella de cada archivo que escribe (`.estado.json`, que no va a git). Si un archivo del juego se cambió a mano desde la última compilación, Compilar se para para no pisarlo. Tienes dos opciones:
- traerlo con **Importar del juego**;
- o pisarlo con `Compilar datos.bat --forzar`.

## Requisitos

- Python 3. `numpy` es opcional, solo acelera el cifrado.
- Para el editor de tiendas, `Pillow` (iconos).
