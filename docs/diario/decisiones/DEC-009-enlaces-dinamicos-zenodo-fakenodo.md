# DEC-009: Enlaces dinámicos a registros de Zenodo y FakeNode desde `ZENODO_API_URL`

- **Fecha:** 1 de diciembre de 2026
- **Estado:** aceptada
- **Participantes:** Rocío Morato Aguilar (@Rma816)
- **Relacionado con:** issue #17 (`WI-2.4` / `WI177-4`), issue padre #2 (`WI-fakenodo`), [DEC-006](./DEC-006-fakenodo-como-feature.md), [DEC-008](./DEC-008-fakenodo-almacenamiento-y-extensiones.md), [wi-2-fakenodo-justificacion-y-enlaces.md](../../arquitectura/wi-2-fakenodo-justificacion-y-enlaces.md)

## Contexto

La decisión [DEC-006](./DEC-006-fakenodo-como-feature.md) estableció que `fakenodo` funciona como una feature de desarrollo (`features_dev`) y que `ZenodoService` conmuta entre Zenodo real, Zenodo Sandbox y FakeNode leyendo únicamente `ZENODO_API_URL`, sin añadir variables paralelas.

Sin embargo, la plantilla `app/features/dataset/templates/dataset/view_dataset.html` mantenía cableadas URLs hacia `https://zenodo.org/records/<id>` y `https://sandbox.zenodo.org/records/<id>` en función de `FLASK_ENV` (incluyendo un defecto en la rama `else` donde `href` apuntaba a producción y el texto visible a `sandbox.zenodo.org`). Como resultado, cuando FakeNode estaba activo en `ZENODO_API_URL`, la vista de detalle seguía mostrando enlaces externos a Zenodo.

## Opciones consideradas

1. **Introducir una variable de entorno separada (p. ej. `ZENODO_RECORD_BASE_URL` o `USE_FAKENODO`) para la vista:**
   - Ventajas: separación directa entre URL de API y URL de enlace público.
   - Inconvenientes: contradice la regla de la issue padre `#2` y de `DEC-006` de usar `ZENODO_API_URL` como fuente única de configuración, obligando a mantener dos variables sincronizadas en cada entorno.
2. **Sustituir `/api/deposit/depositions` por `/records` para todas las URLs (incluido FakeNode: `/fakenodo/records/<id>`):**
   - Ventajas: formato homogéneo de ruta.
   - Inconvenientes: FakeNode es una API JSON sin plantilla HTML ni ruta `/fakenodo/records/<id>`, por lo que generaría enlaces rotos (`404`) frente a los endpoints reales definidos en `#14` y `#15` (`/fakenodo/api/deposit/depositions/<id>`).
3. **Derivar dinámicamente el enlace en `ZenodoService.get_record_url(deposition_id)` a partir de `get_zenodo_url()` (`ZENODO_API_URL`):**
   - Ventajas: mantiene `ZENODO_API_URL` como única fuente de configuración; usa `/records/<id>` sobre esquema y host para `zenodo.org` y `sandbox.zenodo.org`, y `{api_url.rstrip('/')}/<id>` para FakeNode y servicios personalizados; elimina toda lógica de entorno de `view_dataset.html`; trata `ZENODO_API_URL` vacía como no configurada y corrige el fallo de la rama `else`.
   - Inconvenientes: en modo FakeNode el enlace apunta a un endpoint JSON de la deposición en lugar de a una página HTML.

## Decisión

Se adopta la **opción 3**:

- `ZenodoService.get_zenodo_url()` trata valores vacíos de `ZENODO_API_URL` como no configurados, aplicando el valor por defecto del entorno (`zenodo.org` en `production`, `sandbox.zenodo.org` en el resto).
- `ZenodoService.get_record_url(deposition_id)` construye la URL del registro exclusivamente a partir de `get_zenodo_url()`:
  - Para `zenodo.org` y `sandbox.zenodo.org` devuelve `{scheme}://{netloc}/records/{deposition_id}`.
  - Para FakeNode (`http://localhost:5000/fakenodo/api/deposit/depositions`) y URLs personalizadas devuelve `{api_url}/{deposition_id}` tras eliminar barras finales sobrantes.
  - Si `deposition_id` es `None`, devuelve `None`.
- Las rutas de `app/features/dataset/routes.py` pasan `zenodo_record_url` a `view_dataset.html` en `subdomain_index` (y `zenodo_record_url=None` en `get_unsynchronized_dataset` sin invocar al servicio).
- La plantilla `view_dataset.html` elimina todas las URLs cableadas y los condicionales de `FLASK_ENV`, manteniendo la estructura `.row`, el texto `Zenodo record` y `target="_blank"` exigidos por las pruebas Selenium existentes.
- Se mantiene intacto `BaseDataset.get_zenodo_url()` en `app/features/dataset/models.py` (usado por `to_dict()`) para no alterar su contrato ni sus pruebas unitarias.

## Consecuencias

- Cambiar `ZENODO_API_URL` permite alternar de forma coherente tanto las peticiones backend como el enlace mostrado en `view_dataset.html`, sin reiniciar ni tocar código ni plantillas.
- Las pruebas Selenium existentes (`app/features/zenodo/tests/test_selenium.py`) permanecen intactas y en verde cuando `ZENODO_API_URL` no está definida en CI (`https://sandbox.zenodo.org/records/<id>`).
- La justificación técnica completa de FakeNode y el esquema de enlaces por entorno quedan documentados en [`docs/arquitectura/wi-2-fakenodo-justificacion-y-enlaces.md`](../../arquitectura/wi-2-fakenodo-justificacion-y-enlaces.md).
