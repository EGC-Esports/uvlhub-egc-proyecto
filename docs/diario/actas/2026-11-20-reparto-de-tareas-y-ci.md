# Acta de reunión: reparto de tareas, EGCFlow y CI/CD

- **Fecha:** 20 de noviembre de 2026 (viernes), por la tarde
- **Duración:** 29 minutos aproximadamente
- **Lugar:** Microsoft Teams (canal General), con grabación y transcripción
- **Asistentes:** Pedro José Payán Aguilera, David Lozano Acosta, Raúl Jiménez Pérez, Rubén López Expósito y Rocío Morato Aguilar (esta última participó por el chat de la reunión)
- **Ausentes:** ninguno
- **Redacta:** Pedro José Payán Aguilera

## Orden del día

1. Flujo de ramas (EGCFlow) y paso de `trunk` a `main`
2. Integración automática frente a merges manuales
3. Workflows, hooks y despliegues
4. Estrategia de pruebas
5. Revisión del reparto de tareas de los Work Items
6. Creación de las issues y organización en GitHub
7. Preparación del seguimiento del 23 de noviembre
8. Calendario de reuniones

## Desarrollo

### 1. Flujo de ramas (EGCFlow) y paso de `trunk` a `main`

David plantea si se trabaja con una rama por Work Item o una rama por tarea. Pedro y Raúl lo aclaran: cada tarea (sub-issue) de un Work Item lleva su propia rama de vida corta, que se borra tras integrarla, aunque dos personas trabajen en el mismo Work Item.

Raúl propone pasar de `trunk` a `main` cuando se complete un Work Item entero, para que `main` esté al día sin ser una copia de `trunk`. Pedro recuerda que la asignatura no fija este criterio y lo ve razonable.

### 2. Integración automática frente a merges manuales

David propone un workflow que haga merge automático a `trunk` al hacer push en una rama de tarea o al cerrar su issue. Pedro sugiere asociarlo al cierre de la issue, y Raúl, a una palabra clave en el mensaje del commit.

Rocío señala por el chat que la asignatura pide hacer los merges a mano por consola, precisamente para que el equipo resuelva sus propios conflictos. Se descarta el merge automático: las integraciones en `trunk` se harán en local con `git merge`. Pedro recuerda además que dentro del equipo no se usan pull requests.

### 3. Workflows, hooks y despliegues

El repositorio ya trae workflows heredados de uvlhub (Docker, webhook, comprobación de commits, lint y pruebas). Se acuerda:

- Un hook de pre-commit que compruebe Conventional Commits antes de subir los cambios (lo propone Rocío; ya se había hablado el 2 de noviembre).
- Un workflow de release al crear un tag, seguido de construcción de la imagen y despliegue.
- Despliegue de `trunk` en preproducción y de `main` en producción. Pedro pregunta si hace falta una rama propia para preproducción y se descarta.
- Detección de tokens o contraseñas, pruebas automáticas con cobertura y análisis con SonarCloud.

Pedro comparte por Teams un documento con la propuesta de hooks, workflows y metodología de trabajo, que queda en la carpeta compartida y sirve de base a [DEC-005](../decisiones/DEC-005-hooks-workflows-metodologia.md). David lo implementará durante el fin de semana. Como `trunk` todavía no tiene ningún workflow, propone borrarlo y volver a crearlo con todos los workflows para que todas las ramas partan de la misma base; el equipo está de acuerdo.

### 4. Estrategia de pruebas

Se quieren automatizar todos los tipos de prueba vistos en las prácticas: unitarias, de integración, de interfaz y de carga, con cobertura.

Rubén pregunta quién escribe las pruebas. Pedro propone que cada uno pruebe lo que toca y, opcionalmente, añadir una issue de pruebas al final de cada Work Item. Raúl añade que, si varias personas trabajan en el mismo Work Item, se pueden repartir las pruebas (unitarias, de integración) para que no se escape nada. Se irá ajustando sobre la marcha.

### 5. Revisión del reparto de tareas de los Work Items

Se revisa el reparto preparado por Rocío en el documento de planificación. Rubén observa que no tiene ninguna tarea en el segundo Work Item común (`WI-fakenodo`), mientras que Pedro tiene dos.

Se ajusta así: David conserva la tarea de infraestructura de fakenodo (`WI-2.1`), que le corresponde como DevOps, y cede a Rubén la de migración de base de datos y seeders de partidos de Esports (`WI-1.3`). Rubén actualiza el documento de planificación durante la reunión.

Queda la duda de si todos los miembros deben tener una tarea en cada Work Item común. David cree que sí; Pedro, que no es obligatorio. Se preguntará al tutor el lunes y, si fuera obligatorio, se añadirá a quien no tenga tarea una de pruebas de ese Work Item. Mientras tanto se mantiene el reparto del documento de Rocío.

### 6. Creación de las issues y organización en GitHub

Pedro creará en GitHub las issues de todos los Work Items y sus tareas; Rocío se ofrece también por el chat. Rubén propone mover el repositorio a una organización de GitHub para que figure como repositorio del equipo; Pedro lo mirará.

### 7. Preparación del seguimiento del 23 de noviembre

Raúl recuerda que el lunes el tutor revisará el estado del proyecto. La idea es llevar los workflows implementados (o los que dé tiempo), el reparto de issues hecho y la planificación para empezar con las tareas esa misma semana.

### 8. Calendario de reuniones

El acta fundacional fija una reunión semanal según disponibilidad. Como cada lunes hay revisión con el tutor, conviene reunirse antes. David propone los viernes; Raúl no puede los viernes por la mañana, y los jueves depende de la semana. Se reunirán los jueves o los viernes por la tarde, fijando la hora cada semana.

Pedro avisa de que el lunes 23 llegará algo más tarde a clase.

## Acuerdos

1. Una rama por tarea (sub-issue), de vida corta, creada desde `trunk` y borrada tras integrarla. Se pasa de `trunk` a `main` al completar Work Items enteros.
2. No habrá merge automático: las integraciones en `trunk` se hacen en local por consola y sin pull requests dentro del equipo.
3. Hook de pre-commit para Conventional Commits; release al crear un tag; `trunk` se despliega en preproducción y `main` en producción, sin rama de preproducción aparte ([DEC-005](../decisiones/DEC-005-hooks-workflows-metodologia.md)).
4. `trunk` se vuelve a crear con todos los workflows para que todas las ramas partan de la misma base.
5. Cada miembro escribe las pruebas de lo que implementa; si varias personas comparten un Work Item, se coordinan para repartirse los tipos de prueba.
6. Se mantiene el reparto de Rocío con un cambio: `WI-1.3` pasa a Rubén y David se queda con `WI-2.1`.
7. Las reuniones serán semanales, los jueves o los viernes por la tarde, antes de cada revisión del lunes.

## Tareas

| Tarea | Responsable | Issue |
| --- | --- | --- |
| Implementar los workflows y hooks de EGCFlow y volver a crear `trunk` con ellos | David | #31 |
| Crear las issues de los Work Items y sus tareas en GitHub y en el tablero | Pedro | #1–#30 |
| Actualizar el documento de planificación con el cambio de tareas | Rubén | - |
| Preguntar al tutor si todos deben tener tarea en los Work Items comunes | Rubén y David | - |
| Estudiar el traslado del repositorio a una organización de GitHub | Pedro | - |
| Redactar el acta de la reunión | Pedro | - |

> **Seguimiento:** el repositorio se trasladó a la organización `EGC-Esports` el 21 de noviembre, y las issues #1–#30 se crearon con la nomenclatura `[WI-X]` / `[WI-X.Y]`.

## Próxima reunión

- **Fecha:** la semana siguiente, jueves o viernes por la tarde (hora por concretar).
- **Temas:** resultado del seguimiento del 23 de noviembre y avance de las primeras issues.
