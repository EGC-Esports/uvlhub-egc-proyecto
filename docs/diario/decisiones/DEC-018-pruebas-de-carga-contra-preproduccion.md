# DEC-018: Pruebas de carga con Locust contra preproducción

- **Fecha:** 7 de diciembre de 2026
- **Estado:** Aceptada
- **Participantes:** David Lozano
- **Relacionado con:** issue #38, [DEC-004](./DEC-004-tareas-y-ci.md), [DEC-005](./DEC-005-hooks-workflows-metodologia.md)

## Contexto

`locust.yml` levantaba la aplicación dentro del runner de GitHub Actions (servidor de desarrollo de Flask y MariaDB como servicio) y lanzaba Locust contra `localhost:5000` en la misma máquina. `deploy-prod.yml` lo usa como requisito antes de cada despliegue en producción.

El profesor señaló que ejecutar las pruebas de carga así no tiene mucho sentido, porque el runner no tiene capacidad suficiente. Con ese montaje:

- La aplicación, la base de datos y el generador de carga compiten por la misma CPU, así que los tiempos miden el runner y no la aplicación, y cambian de una ejecución a otra.
- Se prueba el servidor de desarrollo (`flask run`), que no es lo que se despliega: Render arranca la aplicación con gunicorn.
- El único criterio era que no fallara ninguna petición, así que la prueba no decía nada del rendimiento.

## Opciones consideradas

1. **Mantenerlo igual y llamarlo prueba de humo.**
   - Ventajas: no depende de ningún servicio externo.
   - Inconvenientes: sigue sin medir la aplicación desplegada y no responde a la objeción.
2. **Lanzar Locust desde el runner contra preproducción (Render).**
   - Ventajas: el runner solo genera la carga, que para unas decenas de usuarios es poco trabajo, y responde la aplicación real con su infraestructura. Preproducción sigue a `trunk` y `main` sale de `trunk`, así que en cada release el código que se va a desplegar ya está en preproducción.
   - Inconvenientes: depende de que preproducción esté disponible y sembrada, y las cifras reflejan el plan contratado en Render.
3. **Ejecutar las pruebas de carga solo a mano, en local, y guardar el informe.**
   - Ventajas: sin límites del runner ni de Render.
   - Inconvenientes: deja de haber un control automático antes de producción y depende de que alguien se acuerde.

## Decisión

Se adopta la **opción 2**:

- `locust.yml` ya no arranca la aplicación ni MariaDB. Lanza Locust con `--host` apuntando a la variable de repositorio `PREPROD_URL`. Antes de empezar espera a que preproducción responda, para que el arranque del servicio dormido no cuente como fallos.
- `deploy-prod.yml` lo sigue llamando antes de desplegar en producción.
- La prueba pasa o falla según dos umbrales, definidos en `tests/locust_thresholds.py`:
  - **Fallos:** como máximo un 1 % de peticiones fallidas (`max_fail_ratio`). Contra un servicio al que se llega por internet, un único error de red no debe bloquear una release, que es lo que pasaba con el criterio de Locust por defecto.
  - **Percentil 95:** límite en milisegundos (`max_p95_ms` o variable `LOCUST_MAX_P95_MS`). Empieza desactivado (0) y se fija a partir de una primera ejecución de referencia contra preproducción.
  - Si no se llega a hacer ninguna petición, la prueba falla.
- Preproducción se resetea y se siembra en cada arranque. `render_entrypoint.sh` ejecuta `python -m rosemary db:seed --reset -y` después de las migraciones si la variable de entorno `PREPROD_RESET_AND_SEED` vale `true`, y la imagen de Render incluye ahora `rosemary` para poder hacerlo. Se siembra en cada arranque, y no una sola vez desde fuera, por tres motivos:
  - Los seeders escriben ficheros UVL y CSV en `uploads/` además de las filas, y Render borra el disco en cada despliegue y, en el plan gratuito, cada vez que duerme el servicio. Sembrando desde fuera o una sola vez, las filas acabarían apuntando a ficheros que ya no existen.
  - Los seeders no se pueden repetir sobre datos ya sembrados (`user1@example.com` está duplicado), así que hace falta el reset.
  - Así las pruebas de carga empiezan siempre desde los mismos datos.
- La opción 3 queda como complemento para pruebas más largas o con más usuarios (`rosemary locust` o la imagen `Dockerfile.locust`), sin bloquear el despliegue.

## Consecuencias

- Hay que definir `PREPROD_URL` como variable de **repositorio**. Si solo está en el environment `preproduction`, este job no la ve, y sin ella el workflow falla con un error explícito.
- Hay que definir `PREPROD_RESET_AND_SEED=true` en el servicio de preproducción de Render (Environment). **Nunca en el de producción**: usa la misma imagen y el mismo entrypoint, y con esa variable borraría todas las filas y los ficheros subidos en cada despliegue.
- Todo lo que se cree a mano en preproducción (usuarios, datasets, ficheros) desaparece en el siguiente despliegue o arranque. Preproducción es un entorno de pruebas, no un sitio donde guardar datos.
- Las cuentas que registra `auth` en cada prueba de carga desaparecen con el siguiente reset.
- La imagen de producción también lleva `rosemary`, aunque no lo usa.
- Las cifras corresponden a la máquina de Render que tenga preproducción. Si es un plan gratuito, hay que mantener pocos usuarios (10–20) y leer los resultados como el comportamiento de ese entorno, no de producción.
- Si hay un despliegue de preproducción a la vez que la prueba, los fallos o los tiempos de esa ejecución no son representativos y conviene repetirla.
