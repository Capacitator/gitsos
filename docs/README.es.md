# gitsos

[English](../README.md) · **Español**

**¿Atascado con git? Ejecuta `gitsos`. Lee tu repositorio, te dice en lenguaje claro qué pasó y te da los comandos exactos para salir de ahí. Solo lectura: nunca modifica tu repositorio.**

![gitsos encontrando commits que pensabas que habías perdido](../docs/demo-lost-commits.svg)

Git rara vez pierde tu trabajo. Simplemente no te dice dónde está. `gitsos` lo encuentra y te dice cómo recuperarlo.

## Pruébalo de forma segura (sin tocar tu repositorio)

Necesitas [git](https://git-scm.com/) y Python 3.9 o superior. Comprueba tu versión con `python3 --version`.

```bash
git clone https://github.com/Capacitator/gitsos.git
cd gitsos
python3 -m gitsos --sandbox lost-commits
```

Esto crea un repositorio de juguete temporal con commits «perdidos» y ejecuta gitsos sobre él. Tu repositorio real no se toca.

Otras situaciones para probar: `--sandbox rebase-conflict`, `merge-conflict`, `detached-head`, `unpushed`, `big-file`, `dirty-tree`, `wrong-branch`, `stash-mess`, `diverged`, `clean`.

## Instálalo

```bash
pipx install git+https://github.com/Capacitator/gitsos
```

O ejecútalo directamente desde un clon, sin instalar nada:

```bash
git clone https://github.com/Capacitator/gitsos && cd gitsos
python3 -m gitsos
```

## Úsalo en tu repositorio

```bash
cd path/to/your/repo
gitsos
```

(Ejecuta `gitsos` *dentro* del repositorio con el que tienes problemas, o pásale una ruta: `gitsos path/to/repo`.)

## Qué hace

- Lee el estado de tu repositorio usando comandos de git de solo lectura.
- Reconoce en qué lío estás, si es que estás en alguno.
- Explica qué pasó en lenguaje claro, sin jerga.
- Te da los comandos exactos que lo arreglan, en orden, y te avisa antes de cualquier comando que descarte trabajo.
- **Nunca ejecuta ningún comando que modifique tu repositorio.** Tú decides qué ejecutar.

## ¿En qué situaciones ayuda?

- «Mis commits han desaparecido» (HEAD detached, reset, rebase, rama borrada): encuentra los commits que no están en ninguna rama y te dice cómo recuperarlos.
- «Estoy en mitad de un rebase/merge/cherry-pick y no sé qué hacer».
- «He hecho commit en la rama equivocada».
- «Git ha rechazado mi push» (tu rama y el remoto han divergido).
- «Tengo commits que no he subido y no estoy seguro de si es seguro hacer push».
- «No puedo hacer push porque un archivo es demasiado grande».
- «Tengo cambios sin guardar y miedo de perderlos».
- «Tengo un montón de stashes y ya no sé qué hay dentro».
- «git está enfadado conmigo y no sé por qué»: ejecútalo y te lo dirá.

La lista completa de situaciones, incluidos los casos en los que gitsos se queda callado a propósito, está en [docs/WHAT-IT-CHECKS.md](../docs/WHAT-IT-CHECKS.md).

![gitsos guiándote para salir de un rebase con conflictos](../docs/demo-rebase.svg)

## ¿Por qué no preguntarle a un chatbot?

Puedes hacerlo, y a menudo ayuda. Pero un chatbot no puede ver tu repositorio: le pegas un mensaje de error, adivina tu situación y te devuelve comandos que *quizá* encajen. Si adivina mal, el arreglo puede descartar el trabajo que estabas intentando salvar.

`gitsos` lee tu repositorio real: la operación en curso, los commits que no están en ninguna rama, las marcas de tiempo de los reflogs, los stashes y la divergencia con el remoto. El consejo se basa en lo que realmente hay ahí, y es determinista: el mismo estado del repositorio produce siempre el mismo consejo. Sin red, sin cuenta, sin telemetría. Y cuando no reconoce tu situación, lo dice en lugar de inventarse un arreglo.

## Medido en repositorios reales

Lo ejecutamos en 1.000 repositorios públicos con actividad reciente. En 971 no encontró nada que requiriera acción; los 29 casos restantes se examinan en [docs/EVIDENCE.md](../docs/EVIDENCE.md). El objetivo es que, si gitsos dice algo, merezca la pena leerlo.

## ¿Esto ya existe?

Hay herramientas que explican mensajes de error de git y herramientas que hacen git más amable. No encontramos ninguna que lea el estado real de tu repositorio y te diga en qué lío concreto estás y cómo salir de él, sin tocar nada. Si conoces una, abre una issue: nos gustaría enlazarla.

## Desarrollo

```bash
python3 -m pytest
```

Las contribuciones son bienvenidas; consulta [CONTRIBUTING.md](../CONTRIBUTING.md) y las [tareas ideales para empezar](../docs/GOOD-FIRST-ISSUES.md).

Licencia MIT.
