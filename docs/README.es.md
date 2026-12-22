# gitsos

[English](../README.md) · **Español**

**¿Atascado con git? Ejecuta `gitsos`. Lee tu repositorio, te dice en lenguaje claro qué pasó y te da los comandos exactos para salir de ahí. Solo lectura: nunca modifica tu repositorio.**

![gitsos encontrando commits que pensabas que habías perdido](demo-lost-commits.svg)

Git rara vez pierde tu trabajo. Simplemente no te dice dónde está. `gitsos` lo encuentra y te dice cómo recuperarlo.

## Pruébalo de forma segura (sin tocar tu repositorio)

Necesitas [git](https://git-scm.com/) y Python 3.9 o superior. Comprueba tu versión con `python3 --version`.

```bash
git clone https://github.com/Capacitator/gitsos.git
cd gitsos
python3 -m gitsos --sandbox lost-commits
```

Esto crea un repositorio de juguete temporal con commits «perdidos» y ejecuta gitsos sobre él. Tu repositorio real no se toca.

## Úsalo en tu repositorio

```bash
cd /path/to/your/repo
python3 -m gitsos
```

Si lo has clonado en otro sitio, ejecuta `PYTHONPATH=/path/to/gitsos python3 -m gitsos`.

O instálalo con pipx:

```bash
pipx install git+https://github.com/Capacitator/gitsos.git
gitsos
```

## Demostración

![gitsos diagnosticando un rebase a medias](demo-rebase.svg)

## ¿Qué escribiste? ¿Qué pasó? ¿Cuál es la solución?

| Lo que escribiste | Lo que pasó | La solución |
|---|---|---|
| `git reset --hard HEAD~3` | Los 3 commits no están en ninguna rama, pero siguen en el reflog | gitsos te da el comando `git branch` exacto para recuperarlos |
| `git checkout <commit>` | Estás en estado de HEAD desacoplado (detached HEAD); los commits nuevos aquí pueden perderse | gitsos te dice cómo volver a una rama sin perder trabajo |
| `git rebase main` (con conflictos) | Rebase a medias, esperando a que resuelvas los conflictos | gitsos te dice qué archivos están en conflicto y cómo continuar o abortar |
| `git pull` (rama divergida) | Tu rama y el remoto han divergido | gitsos te dice si debes hacer merge o rebase y el comando exacto |
| `git stash` (olvidado) | El trabajo está guardado en un stash y puede que lo hayas olvidado | gitsos enumera tus stashes y cómo recuperarlos |

Lista completa: [WHAT-IT-CHECKS.md](WHAT-IT-CHECKS.md). ¿Quieres el ejemplo completo con todos los detalles? Lee [EVIDENCE.md](EVIDENCE.md).

## ¿Por qué no preguntarle a una IA?

Las respuestas genéricas sobre git no pueden ver tu repositorio. gitsos lee tu HEAD, tus ramas, tu reflog y el estado de tu árbol de trabajo reales, y luego te da comandos que coinciden con tu situación. No adivina.

## Límites

- Solo lectura. Nunca ejecuta comandos que modifiquen tu repositorio.
- No es una herramienta de reparación. Te dice qué ejecutar; tú decides.
- Salida en inglés. Hay traducciones del README en curso (consulta el issue n.º 5).
- Requiere Python 3.9 o superior y git en el PATH.
- No detecta todos los estados posibles de git. Consulta [WHAT-IT-CHECKS.md](WHAT-IT-CHECKS.md) para ver la lista completa.

## Contribuir

- Empieza por la [lista de issues para empezar](GOOD-FIRST-ISSUES.md).
- Añade una [traducción del README](https://github.com/Capacitator/gitsos/issues/5) (hindi, chino tradicional, español, portugués). Mantén los bloques de código en inglés y los comandos sin cambios.
- Añade un nuevo escenario de sandbox para un estado de git que gitsos aún no cubra.
- Corrige los comandos de recuperación que sean incorrectos o confusos.

Consulta [CONTRIBUTING.md](../CONTRIBUTING.md). Las pull requests pequeñas son bienvenidas. Si un comando de recuperación es incorrecto, abre un issue con la salida de `gitsos` y lo que esperabas.

Las traducciones del README pueden quedarse desfasadas respecto a este archivo. Si una traducción y este README no coinciden, este README es el que vale.

## Licencia

MIT.
