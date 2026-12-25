# gitsos

[English](../README.md) · **Español**

**¿Atascado con git? Ejecuta `gitsos`. Lee tu repositorio, dice qué pasó en lenguaje claro y te da los comandos.**

![gitsos después de un mal git reset --hard](demo-lost-commits.svg)

Ejecutaste `git reset --hard`, borraste una rama o acabaste en mitad de un rebase, y ahora estás
buscando en Stack Overflow el conjuro adecuado. Las respuestas habituales dicen «si A haz X, pero si B haz Y» y
te dejan averiguar en cuál de los dos casos estás. `gitsos` mira el repositorio y lo averigua por ti.

```bash
pipx install git+https://github.com/Capacitator/gitsos
cd my-broken-repo
gitsos
```

`gitsos` no está en PyPI. Si ves allí un paquete con este nombre, no es de este proyecto.

También funciona como `git sos`, y desde un clon sin instalar: `python3 /path/to/gitsos/gitsos`.

- **En Windows**, pega los comandos sugeridos en PowerShell, no en cmd.exe ni en Git Bash. En macOS y Linux, usa un shell POSIX.
- **Solo lectura.** Nunca cambia tu repositorio, ni siquiera el índice. Imprime comandos; tú decides qué ejecutar.
  Las pruebas comprueban que ningún archivo de `.git` cambia y que no se inicia ningún programa ni hook que traiga el repositorio.
- **Python 3.9+ puro, sin dependencias, sin red, sin IA, sin cuenta.** Funciona sin conexión.
- **Cada sugerencia lleva una etiqueta**: `[safe]`, `[rewrites history]` o `[can lose uncommitted work]`.
- **Los comandos sugeridos están probados.** La suite de pruebas construye 19 repositorios rotos y muchas variantes, pega los comandos
  exactamente como se imprimen y comprueba con git puro que el problema desapareció y no se perdió nada.

## Pruébalo sin arriesgar nada

```bash
gitsos --sandbox list
gitsos --sandbox rebase-conflict
```

Eso crea un repositorio desechable en una carpeta temporal en el estado que pediste y ejecuta gitsos sobre él.
Para probar los comandos sugeridos, ve primero a esa carpeta: la salida empieza con el `cd` que necesitas.

![gitsos en mitad de un rebase](demo-rebase.svg)

Ambas imágenes son salida real (hechas con `tools/make_demo.py`), no maquetas.

## Qué reconoce

| Estás... | gitsos te dice |
|---|---|
| en mitad de un **rebase, merge, cherry-pick, revert, am o bisect** | en qué paso, qué archivos están en conflicto, cómo terminar, saltar o abortar. En un rebase avisa de que *ours* y *theirs* están intercambiados. |
| atascado después de un **`git stash pop` con conflictos** | que el stash sigue ahí, cómo resolverlo o deshacerlo, y cuándo eliminar el stash |
| con **commits a los que ninguna rama apunta** (tras `reset --hard`, una rama borrada, salir de un HEAD detached) | el commit, cuándo lo tuviste y un comando de una línea que lo pone en una rama |
| en un **HEAD detached** | si tienes commits sin guardar ahí y cómo conservarlos o dejarlos |
| **divergido** del servidor (push rechazado) | por qué no hacer force-push y las dos salidas seguras |
| **por detrás** del servidor | el único comando que no puede crear un conflicto |
| hiciste **commits en `main`** que pertenecen a una rama de funcionalidad | cómo moverlos y restaurar `main`, conservando los cambios sin commit |
| bloqueado por un **`.git/index.lock`** obsoleto | qué es y cuándo es seguro borrarlo |
| **acabas de ejecutar** commit, amend, merge, pull, rebase o switch | cómo deshacer exactamente eso |
| archivos en staging por error / rama nunca subida | consejos de una línea |
| (`--deep`) eliminaste un **stash** | el commit que aplicar para recuperarlo |

Detalles y las reglas detrás de cada uno: [WHAT-IT-CHECKS.md](WHAT-IT-CHECKS.md).

## ¿Esto ya existe?

En parte, y primero en el propio git: `git status` nombra una operación a medias y dice cómo seguir.
[whygit](https://pypi.org/project/whygit/) es lo más parecido: también lee el estado del repositorio.
[ugit](https://github.com/Bhupesh-V/ugit) y [git-undo](https://github.com/CedricPoint/git-undo) deshacen cosas, y
[Oh Shit, Git!?!](https://ohshitgit.com) es la mejor hoja de trucos. De 30 repositorios rotos, gitsos arregló 20 (16 de los 16
estados que conoce y 4 de otros 14), git-undo 12, whygit 11, ugit 11 y las pistas de `git status` 8. Cómo se midió:
[EVIDENCE.md](EVIDENCE.md).

## Medido en repositorios reales

Ejecutado en 182 repositorios de git del portátil de un desarrollador (clones, trabajo en curso, carpetas de pruebas), 21 Dec 2026:

| Resultado | Repos |
|---|---:|
| `STUCK` (operación a medias, archivo de bloqueo) | 0 |
| `CAREFUL` (commits sin referencia) | 1 |
| `TIP` | 62 (32 «acabas de hacer un commit, deshazlo con...», 30 «esta rama aún no se ha subido») |
| tiempo por repo | mediana 0.45 s, el más lento 2.4 s |

El único resultado `CAREFUL` fue un commit real en una rama borrada (probablemente tras un squash merge). Esa es la
principal clase conocida de falsa alarma: gitsos ahora oculta las ramas cuyo cambio completo ya está en `main`, pero un squash que
se editó por el camino puede seguir pareciendo trabajo perdido. Consejos como «acabas de hacer un commit, así lo deshaces»
se muestran intencionadamente para cualquier commit de las últimas 24 horas que no se haya subido.

## Límites (léelos)

- No puede recuperar lo que git ya no tiene: cambios sin commit destruidos por `git checkout .` o
  `git reset --hard`, o commits más antiguos que la caducidad del reflog de git (30 días para commits inalcanzables por defecto).
- Las heurísticas pueden equivocarse. Oculta los commits inalcanzables que parecen la copia antigua de un commit
  enmendado o con rebase (por ejemplo, mismo asunto y fecha de autor, o mismo asunto y padre). Usa `--include-copies` para verlos.
- Mira una carpeta y su reflog de HEAD, y muestra los tres commits perdidos más recientes. No encuentra los commits hechos en un
  worktree que ya eliminaste (`git fsck --unreachable` los lista) ni menciona los cambios dentro de un submódulo.
- Aún no dice nada de un archivo demasiado grande para subir, un secreto subido o archivos borrados por `git clean`.
- Solo en inglés por ahora. Necesita git 2.23+ (`git switch`). Con git anterior a 2.26 (2020) no nota la mayoría de los
  daños en `.git` y no ofrece deshacer un rebase.

## Uso

```text
gitsos [path]            diagnostica el repositorio que contiene path (por defecto: aquí)
  --deep                 también busca stashes eliminados (ejecuta git fsck; más lento en repos grandes)
  --days N               hasta dónde mirar commits perdidos (por defecto 30)
  --include-copies       también muestra copias antiguas dejadas por amend/rebase
  --json                 resultados legibles por máquina (campos: docs/JSON.md)
  --color auto|always|never
  --sandbox NAME|list    construye un repositorio roto desechable para practicar
```

Código de salida: `0` bien, `1` algo está `STUCK`, `2` no es un repo / falta git.

## Contribuir

¿Atascado en una situación que gitsos no conoce? Ese es el mejor informe de error que hay, consulta
[CONTRIBUTING.md](../CONTRIBUTING.md) y los [good first issues](GOOD-FIRST-ISSUES.md). Licencia MIT.
