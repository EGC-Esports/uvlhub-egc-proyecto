# Acta de reunión: cierre del desarrollo y preparación de la defensa

- **Fecha:** 8 de diciembre de 2026 (martes), hacia las 12:10
- **Duración:** 26 minutos aproximadamente
- **Lugar:** Microsoft Teams (canal General), con grabación y transcripción
- **Asistentes:** Pedro José Payán Aguilera, David Lozano Acosta, Raúl Jiménez Pérez, Rubén López Expósito y Rocío Morato Aguilar
- **Ausentes:** ninguno
- **Redacta:** Pedro José Payán Aguilera

## Orden del día

1. Qué se evalúa en el proyecto y documentación pendiente
2. Repaso de la hoja de evaluación
3. Estructura de la defensa
4. Estado de las ramas y release `v1.0.0` en `main`
5. Preproducción sin datos
6. Dudas sobre funcionalidades
7. Reparto de los Work Items en el vídeo
8. Próximos pasos

## Desarrollo

### 1. Qué se evalúa en el proyecto y documentación pendiente

Pedro recuerda que lo principal es la metodología enseñada en la asignatura, pero que también se valora que cada uno entienda el código que ha escrito: hay que repasar el código y los commits propios por si preguntan.

Del documento de organización de los equipos solo falta el diario del equipo con las reuniones y las decisiones importantes. Raúl recuerda que ya existe en `docs/diario/`, con `actas/` y `decisiones/`, y que las decisiones están documentadas; faltan las actas de las reuniones posteriores a la fundacional. Pedro las subirá y actualizará los documentos de arquitectura.

### 2. Repaso de la hoja de evaluación

La hoja se entrega con el nombre y la firma de cada miembro; el resto lo rellena el evaluador. Se repasa cada apartado:

- **Work Items implementados:** todos los asignados están hechos.
- **Gestión del cambio e incidencias:** no ha habido incidencias como tales, solo correcciones (`fix`) que se han resuelto. Rubén recuerda que las tareas transversales que no encajaban en ningún Work Item se han creado como `WI-8.x`.
- **Gestión del código:** EGCFlow, número de commits y plantillas. Raúl indica que las plantillas de acta, decisión e issue están en `docs/plantillas/`; Rocío recuerda que el formato de los commits lo comprueba un workflow. No se han usado pull requests dentro del equipo.
- **Pruebas automatizadas:** unitarias, de integración, de interfaz y de carga, ejecutadas por los workflows. Rocío comenta que su cobertura salía en torno al 90 %, y David recuerda que la CI falla si no se alcanza el mínimo (60 % en `tests.yml` y 80 % del código nuevo en el Quality Gate de SonarCloud, #36). Rubén añadió pruebas en cada una de sus tareas. Pedro quiere comprobar la cobertura total cuando esté todo integrado.
- **Automatización de la entrega y el despliegue:** funciona desde hace dos semanas. Preproducción despliega `trunk` y producción despliega `main`; los enlaces están en la descripción del grupo y en el apartado de despliegues del repositorio.
- **Entornos de ejecución:** local, Docker, Vagrant (máquinas virtuales) y Render.

### 3. Estructura de la defensa

La defensa dura 35 minutos:

1. **5 minutos:** comprobar que el proyecto está actualizado y levantado en los contenedores.
2. **5 minutos:** presentar los resultados principales y los Work Items hechos.
3. **10 minutos:** el evaluador pide un cambio pequeño (un color, un botón, un texto) y hay que aplicarlo con la metodología del equipo: alguien rellena la issue con la plantilla, se crea la rama `WI-8.x` correspondiente, se hace el cambio, se sube, se comprueba que la CI pasa, se revisa, se integra en `trunk` y se despliega. Después todos bajan el cambio, vuelven a levantar el contenedor y lo enseñan.
4. **15 minutos:** preguntas individuales y en grupo.

Rubén teme que pregunten a alguien por una parte que no ha hecho. Pedro opina que la mayoría de preguntas se pueden responder sabiendo la teoría de la asignatura; las más específicas (por ejemplo, el workflow de Locust o las pruebas de la CI) las conoce sobre todo David.

Pedro dejará una guía de cómo actualizar el contenedor con los últimos cambios para la defensa (`docker compose ... up --build`).

### 4. Estado de las ramas y release `v1.0.0` en `main`

En `main` está la versión `v0.2.0`. Durante la reunión David integra su rama de Locust (#38). Faltan las dos ramas de Rubén, ya terminadas: `feat/12-vista-explorador-esports`, de hace tres días, que David ya revisó, y `feat/28-descarga-zip-registro-carrito`, terminada el día anterior. Pedro pide que alguien las revise para poder integrarlas.

Cuando todo esté en `trunk` se pasará a `main` como `v1.0.0`. Lo hará David, que es quien tiene permiso para subir a `main` según las reglas del repositorio. Antes, Pedro limpiará el historial de commits antiguos y subirá la documentación, así que David no hará la release hasta que el equipo le avise.

### 5. Preproducción sin datos

Al revisar preproducción durante la reunión se ve que no tiene datos. David lo arregla mientras tanto. Se acuerda poblar preproducción con algún dataset de Valorant de prueba, sin necesidad de cargarlos todos. Este arreglo queda recogido en [DEC-018](../decisiones/DEC-018-pruebas-de-carga-contra-preproduccion.md) (preproducción se resetea y se siembra en cada arranque).

### 6. Dudas sobre funcionalidades

- **Trending datasets:** Rubén pregunta si una descarga o visita cuenta una sola vez por usuario aunque se repita. Es así a propósito: se registra una vez por usuario (o cookie) y dataset, igual que en uvlhub.
- **Página del carrito:** Rubén comenta que el enunciado no pedía una página propia del carrito, pero se ha hecho. Pedro lo considera una decisión de diseño más, sin mayor relevancia.
- **"Remember me":** Rubén dice que no le funcionaba hace unos días; a David y a Pedro sí les funciona, así que no se abre ninguna incidencia.

### 7. Reparto de los Work Items en el vídeo

Pedro grabará el vídeo y explicará la metodología de trabajo (flujo, cronograma y actas). Cada Work Item lo presenta alguien que haya trabajado en él:

| Work Item | Presenta |
| --- | --- |
| `WI-1` Esports CSV (newdataset) | Pedro |
| `WI-2` fakenodo | Rocío |
| `WI-3` Autenticación en dos pasos (2FA) | David |
| `WI-4` Gestión de sesiones activas | David |
| `WI-5` Recomendaciones de datasets | Raúl |
| `WI-6` Carrito y descarga de datasets | Rubén |
| `WI-7` Trending datasets | Rocío |

Pedro preparará primero su parte para que el resto ajuste la duración de la suya y le envíe el audio.

### 8. Próximos pasos

Pedro creará una issue nueva para subir las actas, actualizar la documentación de arquitectura y dejar la guía del contenedor. Rubén recuerda que tiene que subir sus evidencias de horas.

## Acuerdos

1. Pedro sube las actas que faltan al diario, actualiza la documentación de arquitectura y añade una guía para actualizar el contenedor en la defensa (#39).
2. Las ramas terminadas de Rubén (#12 y #28) se revisan y se integran en `trunk`.
3. Cuando todo esté integrado y documentado, David crea la release `v1.0.0` en `main`. Antes se limpia el historial de commits antiguos.
4. Preproducción se puebla con algún dataset de Valorant de prueba ([DEC-018](../decisiones/DEC-018-pruebas-de-carga-contra-preproduccion.md)).
5. Que una descarga o visita cuente una vez por usuario o cookie es el comportamiento esperado, no un error.
6. Reparto del vídeo según la tabla del punto 7; Pedro explica la metodología.

## Tareas

| Tarea | Responsable | Issue |
| --- | --- | --- |
| Subir las actas, actualizar la arquitectura y escribir la guía del contenedor | Pedro | #39 |
| Revisar e integrar en `trunk` las ramas de explorador y descarga ZIP | David | #12, #28 |
| Arreglar los datos de preproducción | David | #38 |
| Limpiar el historial de commits antiguos antes de la release | Pedro | - |
| Crear la release `v1.0.0` en `main` cuando el equipo avise | David | - |
| Grabar el vídeo y repartir los tiempos | Pedro | - |
| Enviar a Pedro el audio de su Work Item | David, Raúl, Rocío y Rubén | - |
| Subir las evidencias de horas pendientes | Rubén | - |

> **Seguimiento:** David integró en `trunk` #38 durante la reunión, #28 y #12 esa misma tarde, junto con tres correcciones de las pruebas de Selenium del explorador.

## Próxima reunión

- **Fecha:** sin fijar; el equipo se coordinará por el grupo hasta la defensa (14 o 16 de diciembre de 2026).
- **Temas:** ensayo de la defensa y revisión del vídeo.
