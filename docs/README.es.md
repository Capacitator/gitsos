# gitsos

[English](../README.md) · **Español**

**¿Atascado en git? Ejecuta `gitsos`. Lee tu repositorio y te dice, en lenguaje claro, qué pasó y qué escribir a continuación. Solo lectura: nunca modifica tu repo.**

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

O el binario de Windows / macOS / Linux, sin Python, desde [Releases](https://github.com/Capacitator/gitsos/releases). No está firmado, así que Windows SmartScreen y macOS Gatekeeper te avisarán la primera vez; si eso te preocupa, usa pip o el archivo `gitsos.py` de arriba, que puedes leer antes de ejecutarlo.

## Demostración

![gitsos diagnosticando un rebase a medias](demo-rebase.svg)

![gitsos encontrando commits que pensabas que habías perdido](demo-lost-commits.svg)

## Qué comprueba

| Estado | Qué te dice |
|---|---|
| Rebase, merge, cherry-pick o revert a medias | en qué punto estás y cómo continuarlo o abortarlo de forma segura |
| Conflictos de merge | qué archivos están en conflicto y qué hacer con ellos |
| HEAD detached | por qué está pasando y cómo volver a una rama sin perder trabajo |
| Commits que creías perdidos | encuentra trabajo que ya no está en ninguna rama y te dice cómo recuperarlo |
| Trabajo sin commitear | qué está en staging, qué no, y qué está sin trackear |
| Rama por detrás / por delante / divergida | qué significa cada caso y qué comando lo resuelve |
| Repositorio recién inicializado | todavía no hay commits y qué hacer a continuación |
| Todo bien | limpio y al día, sin nada que hacer |

Consulta [Qué comprueba](WHAT-IT-CHECKS.md) para ver la lista completa y el razonamiento detrás de cada diagnóstico.

## Solo lectura, por diseño

gitsos lee el estado de tu repositorio y nunca lo modifica. No ejecuta ningún comando que escriba en el repo, no envía nada a ningún sitio y no tiene dependencias: solo la biblioteca estándar de Python. Consulta [docs/EVIDENCE.md](EVIDENCE.md) para ver qué se ha verificado y cómo.

## Uso

```
gitsos              # diagnose the current repository
gitsos --sandbox    # build toy repositories and show each diagnosis
gitsos --help
```

## Contribuir

Consulta [CONTRIBUTING.md](../CONTRIBUTING.md). Las correcciones de redacción y las traducciones del README son muy bienvenidas. La [lista de issues para empezar](GOOD-FIRST-ISSUES.md) es un buen punto de partida.

## Pruebas

```bash
python -m unittest discover -s tests
```

## Evidencia

[docs/EVIDENCE.md](EVIDENCE.md) documenta las verificaciones que se han hecho y las que quedan pendientes.

## Licencia

MIT.
