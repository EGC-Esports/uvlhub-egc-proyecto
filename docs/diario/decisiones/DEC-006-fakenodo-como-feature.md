# DEC-006: fakenodo como feature de desarrollo

- **Fecha:** 1 de diciembre de 2026
- **Estado:** propuesta (pendiente de aprobación del equipo)
- **Participantes:** pendiente de completar en la reunión en la que se apruebe
- **Relacionado con:** issue #14 (WI-2.1), sub-issue de #2 (WI-fakenodo, issue 177 del repositorio original)

## Contexto

Al subir un dataset, la aplicación lo publica en Zenodo a través de `ZenodoService`. Fuera de producción usa `sandbox.zenodo.org`, que necesita un token, conexión a internet y que el servicio externo esté disponible. WI-fakenodo pide un servicio ficticio que responda como Zenodo, y en esta primera tarea hay que decidir cómo se despliega y cómo se conecta con la aplicación.

`ZenodoService` ya lee la dirección de la API de la variable `ZENODO_API_URL`, así que no hace falta ninguna variable nueva para cambiar de servicio.

## Opciones consideradas

1. **Feature en `features_dev` de `pyproject.toml`:**
   - Ventajas: sigue la estructura del proyecto (`rosemary feature:create`); arranca con la aplicación sin imagen ni servicio nuevos; sirve igual en Docker, en instalación local, en Vagrant y en la CI; sus pruebas entran en la suite de pytest.
   - Inconvenientes: la aplicación se hace peticiones HTTP a sí misma, por lo que necesita atender más de una petición a la vez; comparte proceso con la aplicación, así que está menos aislado que un servicio aparte.
2. **Contenedor en `docker-compose.dev.yml`:**
   - Ventajas: aislado de la aplicación y más parecido al Zenodo real, que es un servicio externo.
   - Inconvenientes: otra imagen y otro servicio que mantener; quien trabaja en local o en Vagrant tendría que arrancarlo aparte; habría que añadirlo a los workflows de la CI que arrancan la aplicación y darle su propia suite de pruebas.

## Decisión

Se propone la **opción 1**: fakenodo es una feature declarada solo en `features_dev`.

- **Motivo principal:** funciona en todos los entornos de desarrollo que usa el equipo sin infraestructura añadida.
- **Peticiones de la aplicación a sí misma:** en desarrollo no son un problema, porque `flask run` atiende cada petición en un hilo distinto. En producción, los entrypoints lanzan gunicorn sin indicar workers, es decir, con uno solo por defecto, que se quedaría esperándose a sí mismo. Por eso no se incluye en `features` ni en `features_prod`, y una prueba unitaria lo comprueba.
- **Conexión:** basta con `ZENODO_API_URL=http://localhost:5000/fakenodo/api/deposit/depositions`. No hay variables paralelas (`FAKENODO_URL`, `USE_FAKENODO`…) ni condiciones en el código: sin la variable se usa Zenodo.
- **Sin modelo ni tabla:** se han quitado del andamiaje de rosemary el modelo, el repositorio, el formulario, el seeder, la plantilla y el JavaScript. Una tabla obligaría a una migración que también se ejecutaría en producción, y fakenodo es una API JSON sin pantallas.

## Consecuencias

- Los `.env` de ejemplo de desarrollo (Docker, local y Vagrant) apuntan a fakenodo. Quien ya tenga un `.env` debe añadir la variable y volver a crear el contenedor `web` o reiniciar la aplicación.
- Para usar el sandbox real basta con quitar `ZENODO_API_URL` y definir `ZENODO_ACCESS_TOKEN`.
- Esta tarea solo deja la infraestructura: fakenodo responde a la consulta de depósitos con una lista vacía. Crear, publicar y borrar depósitos, y subir ficheros, queda para las siguientes sub-issues de WI-2; hasta entonces, subir un dataset con fakenodo lo guarda en local sin DOI, como cuando Zenodo no está disponible.
- En las siguientes sub-issues hay que decidir dónde se guardan los depósitos. Si en producción o preproducción se quisiera usar fakenodo, habría que revisar esta decisión.
