# gitsos

[English](../README.md) · **Español**

**¿Atascado en git? Ejecuta `gitsos`. Lee tu repositorio, dice qué pasó en lenguaje claro y te da los comandos. Solo lectura: nunca modifica tu repo.**

![gitsos encontrando commits que pensabas que habías perdido](demo-lost-commits.svg)

## Pruébalo en 30 segundos

Desde cualquier repositorio git:

```bash
pipx run gitsos          # no permanent install
# or
uvx gitsos
```

¿No tienes pipx ni uv? Ejecútalo directamente, sin instalar nada:

```bash
curl -sO https://raw.githubusercontent.com/Capacitator/gitsos/main/gitsos/gitsos.py && python3 gitsos.py
```

Es un solo archivo, sin dependencias: solo la biblioteca estándar de Python 3.8+. ¿Quieres verlo en acción sin tocar tus propios repos? `gitsos --sandbox` crea repositorios de juguete en un directorio temporal y muestra el diagnóstico de cada uno.

## Instalarlo

```bash
pipx install gitsos     # recommended
pip install gitsos      # also works
```

## Qué hace

`git status` te dice lo que *es*. gitsos te dice qué *significa* y qué hacer a continuación. Reconoce el estado en el que está tu repositorio y lo explica:

- **Un rebase, merge, cherry-pick o revert a medias**: en qué punto estás y cómo continuarlo o abortarlo de forma segura.
- **HEAD detached**: por qué está pasando y cómo volver a una rama sin perder trabajo.
- **Commits que creías perdidos**: encuentra trabajo que ya no está en ninguna rama y te dice cómo recuperarlo.
- **Trabajo sin commitear**, en staging o sin staging, y archivos sin trackear.
- **Una rama por detrás de su upstream**, por delante o divergida, y qué significa cada caso.
- **Un repositorio recién inicializado** sin commits todavía.
- Y cuando todo está bien, te lo dice: limpio y al día.

Todo lo que sugiere son comandos git normales que ejecutas tú. gitsos nunca los ejecuta por ti.

## Solo lectura, y así se comprueba

La afirmación «nunca modifica tu repositorio» está probada, no solo prometida. Una suite de tests ejecuta gitsos contra repositorios reales en cada estado que reconoce y comprueba que la salida de `git status`, HEAD, el index y el reflog son idénticos antes y después. La suite también audita su propio código fuente en busca de cualquier invocación de git que escriba, y falla si aparece una. Consulta [docs/EVIDENCE.md](EVIDENCE.md) para ver qué se ha verificado y cómo.

## Uso

```
gitsos              # diagnose the current repository
gitsos --sandbox    # build toy repositories and show each diagnosis
gitsos --help
```

## Qué comprueba

Consulta [docs/WHAT-IT-CHECKS.md](WHAT-IT-CHECKS.md) para ver la lista completa de estados que reconoce y el razonamiento detrás de cada diagnóstico.

## Contribuir

Las contribuciones son bienvenidas: consulta [CONTRIBUTING.md](../CONTRIBUTING.md) y la [lista de issues para empezar](GOOD-FIRST-ISSUES.md).

## Licencia

MIT.
