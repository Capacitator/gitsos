# gitsos — atascado en git? Te dice qué pasó y qué escribir.

[English](../README.md) · **Español**

[![CI](https://github.com/Capacitator/gitsos/actions/workflows/ci.yml/badge.svg)](https://github.com/Capacitator/gitsos/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](../LICENSE)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](../pyproject.toml)

¿No sabes en qué estado está tu repositorio? Ejecuta `gitsos`. Lee el estado de tu repo (solo lectura, sin IA y sin enviar nada a ningún sitio) y te dice, en lenguaje claro, qué pasó y el comando exacto que debes escribir a continuación.

```console
$ gitsos
You are in the middle of a rebase (3 of 7 commits applied).
Nothing is lost — your commits are safe.

To continue, resolve the conflict, then:
  git add <file>
  GIT_EDITOR=true git rebase --continue

Or abandon the rebase and go back to where you were:
  git rebase --abort
```

## Pruébalo sin instalar nada

Abre una terminal en cualquier repositorio git. Esto descarga el archivo desde GitHub y lo ejecuta; no instala nada y no necesita permisos de administrador:

```bash
curl -fsSL https://raw.githubusercontent.com/Capacitator/gitsos/main/gitsos/gitsos.py -o gitsos.py && python3 gitsos.py
```

En Windows, en PowerShell:

```powershell
irm https://raw.githubusercontent.com/Capacitator/gitsos/main/gitsos/gitsos.py -OutFile gitsos.py; python gitsos.py
```

`gitsos.py` queda en la carpeta actual; bórralo cuando quieras. Lee tu repo, pero nunca lo modifica.

## Instalarlo

Con pip, desde PyPI:

```bash
pip install gitsos
```

O el binario de Windows / macOS / Linux, sin Python, desde [Releases](https://github.com/Capacitator/gitsos/releases). No está firmado, así que Windows SmartScreen y macOS Gatekeeper te avisarán la primera vez; si eso te preocupa, usa pip o el archivo `gitsos.py` de arriba, que puedes leer antes de ejecutarlo.

## Demostración

![gitsos diagnosticando un rebase a medias](demo-rebase.svg)

![gitsos encontrando commits que pensabas que habías perdido](demo-lost-commits.svg)

## Qué comprueba

Un rebase, un merge, un cherry-pick o un revert a medias · un `HEAD` detached · commits sin pushear, o una rama por detrás de su remoto · archivos staged, sin stagear o sin trackear · conflictos de merge · un repositorio recién inicializado sin commits · commits que ya no están en ninguna rama ("pensaba que lo había perdido") · y, si todo está en orden, te lo dice.

Cuando algo es recuperable, te dice que no has perdido nada, porque normalmente es así. Consulta [Qué comprueba](WHAT-IT-CHECKS.md) para ver la lista completa y el razonamiento detrás de cada diagnóstico.

## Solo lectura, por diseño

gitsos lee el estado de tu repositorio y nunca lo modifica. No ejecuta ningún comando que escriba en el repo, no envía nada a ningún sitio y no tiene dependencias: solo la biblioteca estándar de Python.

## Contribuir

Consulta [CONTRIBUTING.md](../CONTRIBUTING.md). Las correcciones de redacción y las traducciones del README son muy bienvenidas. La [lista de issues para empezar](GOOD-FIRST-ISSUES.md) es un buen punto de partida.

## Pruebas

```bash
python -m unittest discover -s tests
```

## Evidencia

[docs/EVIDENCE.md](EVIDENCE.md) documenta las verificaciones que se han hecho y las que quedan pendientes.
