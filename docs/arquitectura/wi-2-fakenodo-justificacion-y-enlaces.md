# WI-2: Justificación técnica de FakeNode y enlaces dinámicos a registros

- **Work Item:** `#2` (`WI-fakenodo` / issue `#177` del repositorio original).
- **Sub-issues:** `#14` (`WI-2.1`, infraestructura base), `#15` (`WI-2.2`, CRUD de deposiciones y archivos), `#16` (`WI-2.3`, publicación, DOI y versionado) y `#17` (`WI-2.4`, enlaces dinámicos y documentación). Las cuatro están integradas en `trunk`.
- **Decisiones asociadas:** [DEC-006](../diario/decisiones/DEC-006-fakenodo-como-feature.md), [DEC-008](../diario/decisiones/DEC-008-fakenodo-almacenamiento-y-extensiones.md), [DEC-009](../diario/decisiones/DEC-009-enlaces-dinamicos-zenodo-fakenodo.md) y [DEC-014](../diario/decisiones/DEC-014-publicacion-doi-y-versionado-fakenodo.md).

---

## 1. Problema técnico que resuelve FakeNode

Al subir y publicar un dataset en el hub, `DataSetService.upload_dataset` (`app/features/dataset/services.py`) delega en `sync_with_zenodo`, que invoca a `ZenodoService` (`app/features/zenodo/services.py`) para crear una deposición, subir ficheros, publicar y recuperar un DOI (`create_new_deposition`, `upload_dataset_file`, `publish_deposition`, `get_doi`).

Sin un servicio simulado local, todo el flujo de subida y prueba de publicación queda acoplado al servicio externo de Zenodo. **FakeNode** resuelve este acoplamiento exponiendo bajo `/fakenodo/api/deposit/depositions` una API HTTP compatible con el subconjunto de endpoints que consume `ZenodoService`, ejecutable localmente dentro del propio entorno de desarrollo y pruebas.

---

## 2. Por qué no depender exclusivamente de Zenodo Sandbox

Aunque Zenodo ofrece un entorno de pruebas (`https://sandbox.zenodo.org`), depender exclusivamente de él en desarrollo y CI introduce problemas técnicos reales:

1. **Dependencia de red externa y disponibilidad:** cualquier corte, mantenimiento o latencia de `sandbox.zenodo.org` bloquea el desarrollo local y provoca falsos negativos en pruebas automatizadas. En un entorno sin red externa (como contenedores aislados o pruebas unitarias/integración), las llamadas reales fallan de forma sistemática.
2. **Tokens personales obligatorios:** Zenodo Sandbox exige `ZENODO_ACCESS_TOKEN`. Sin ese secreto (por ejemplo en colaboradores nuevos o en workflows de CI sin credenciales externas), las peticiones responden `403`, como ya reflejan los comentarios de `app/features/zenodo/tests/test_selenium.py`.
3. **Límites de uso (*rate limits*) y estado compartido:** ejecutar repetidamente suites de pruebas contra un servicio remoto compartido expone a limitaciones de peticiones y acumula deposiciones residuales en cuentas externas.
4. **Reproducibilidad y aislamiento de pruebas:** con FakeNode, las pruebas son deterministas, rápidas, no dejan residuos en internet y no requieren credenciales personales ni limpieza remota.

---

## 3. Comparativa entre FakeNode, Zenodo Sandbox y Zenodo Producción

| Aspecto | FakeNode (`development`) | Zenodo Sandbox | Zenodo Producción |
| --- | --- | --- | --- |
| Propósito | Simulación local de desarrollo y pruebas | Pruebas externas reales en el sandbox de Zenodo | Publicación oficial y permanente de datasets |
| URL API por defecto | Configurada mediante `ZENODO_API_URL` (`http://localhost:5000/fakenodo/api/deposit/depositions`) | `https://sandbox.zenodo.org/api/deposit/depositions` | `https://zenodo.org/api/deposit/depositions` |
| Token requerido (`ZENODO_ACCESS_TOKEN`) | No requerido | Sí requerido | Sí requerido |
| Interfaz web de registros (`/records/<id>`) | **No** (solo API JSON) | Sí (`https://sandbox.zenodo.org/records/<id>`) | Sí (`https://zenodo.org/records/<id>`) |
| Persistencia de deposiciones | En memoria (sin tabla ni migraciones en BD; [DEC-006](../diario/decisiones/DEC-006-fakenodo-como-feature.md) y [DEC-008](../diario/decisiones/DEC-008-fakenodo-almacenamiento-y-extensiones.md)) | Externa en servidores de Zenodo Sandbox | Externa y permanente en Zenodo |
| Carga de blueprint (`pyproject.toml`) | Solo en `features_dev` (excluido de `features_prod`) | Servicio externo | Servicio externo |

---

## 4. Selección de servicio mediante `ZENODO_API_URL` y comportamiento por entorno

Según lo acordado en [DEC-006](../diario/decisiones/DEC-006-fakenodo-como-feature.md) y [DEC-009](../diario/decisiones/DEC-009-enlaces-dinamicos-zenodo-fakenodo.md), **no existe ninguna variable paralela** (`FAKENODO_URL`, `USE_FAKENODO`, etc.) ni conmutadores condicionales repartidos por el código. `ZenodoService.get_zenodo_url()` lee exclusivamente `ZENODO_API_URL` (tratando una cadena vacía o con solo espacios como no configurada) y aplica la tabla siguiente:

| Entorno (`FLASK_ENV`) | Feature `fakenodo` cargada | Valor por defecto si `ZENODO_API_URL` no está definida o está vacía | Comportamiento real en el repositorio |
| --- | --- | --- | --- |
| `development` | Sí (`features_dev`) | `https://sandbox.zenodo.org/api/deposit/depositions` | Los ficheros `.env.docker.example`, `.env.local.example` y `.env.vagrant.example` fijan `ZENODO_API_URL=http://localhost:5000/fakenodo/api/deposit/depositions` para usar FakeNode directamente. |
| `testing` | Sí (`features_dev`) | `https://sandbox.zenodo.org/api/deposit/depositions` | En `tests.yml` (CI) no se define `ZENODO_API_URL`, por lo que usa el valor por defecto sandbox salvo que un test la sobreescriba con `monkeypatch`. |
| `preproduction` (`trunk` en Render) | Depende de `FLASK_ENV` en Render; en `Dockerfile.render` / `.env.docker.production.example` se orienta a `production` | Según `FLASK_ENV` del servicio | Desplegada en Render (`esportshub-preprod`); si no se define `ZENODO_API_URL`, aplica el defecto según `FLASK_ENV`. |
| `production` | **No** (`features_prod` la excluye) | `https://zenodo.org/api/deposit/depositions` | `.env.docker.production.example` no define `ZENODO_API_URL`, garantizando el uso de Zenodo real. Además, gunicorn en producción arranca sin múltiples workers por defecto y no debe llamarse a sí mismo (ver [DEC-006](../diario/decisiones/DEC-006-fakenodo-como-feature.md)). |

---

## 5. Construcción dinámica de enlaces en `view_dataset.html` (`WI-2.4` / `#17`)

Anteriormente, [view_dataset.html](../../app/features/dataset/templates/dataset/view_dataset.html) contenía URLs cableadas a `https://zenodo.org/records/...` y `https://sandbox.zenodo.org/records/...` con lógica `if FLASK_ENV` (e incluso un fallo en la rama `else`, donde el `href` apuntaba a producción mientras el texto mostraba `sandbox.zenodo.org`).

Con `#17` ([DEC-009](../diario/decisiones/DEC-009-enlaces-dinamicos-zenodo-fakenodo.md)):

1. **`ZenodoService.get_record_url(deposition_id)`** (`app/features/zenodo/services.py`):
   - Si `deposition_id is None`, devuelve `None`.
   - Obtiene `api_url = self.get_zenodo_url().rstrip("/")` (normalizando URLs con barra final y haciendo fallback al defecto de `FLASK_ENV` si `ZENODO_API_URL` está vacía).
   - Si el host de `api_url` es `zenodo.org` o `sandbox.zenodo.org`, construye la URL pública web:
     `{scheme}://{netloc}/records/{deposition_id}` (ej. `https://zenodo.org/records/42` o `https://sandbox.zenodo.org/records/42`).
   - Si `ZENODO_API_URL` apunta a FakeNode o a cualquier otra URL personalizada, concatena el identificador directamente sobre la URL API normalizada:
     `{api_url}/{deposition_id}` (ej. `http://localhost:5000/fakenodo/api/deposit/depositions/42`).
2. **Rutas Flask** (`app/features/dataset/routes.py`):
   - `subdomain_index(doi)` calcula `zenodo_record_url` cuando existen `dataset_doi` y `deposition_id`, y lo pasa a la plantilla.
   - `get_unsynchronized_dataset(dataset_id)` pasa explícitamente `zenodo_record_url=None` sin invocar a `ZenodoService`.
3. **Plantilla** (`app/features/dataset/templates/dataset/view_dataset.html`):
   - Renderiza únicamente `zenodo_record_url` cuando `dataset_doi`, `deposition_id` y `zenodo_record_url` están presentes, sin ninguna URL de Zenodo ni lógica de `FLASK_ENV` en el HTML.

> **Nota de alcance:** `BaseDataset.get_zenodo_url()` en `app/features/dataset/models.py` (usado por `to_dict()` en la API JSON) conserva su contrato actual (`https://zenodo.org/record/{deposition_id}`).

---

## 6. Estado real de implementación y limitaciones de FakeNode

Todo lo que sigue está integrado en `trunk`; se separa por sub-issue para mantener la trazabilidad con el código:

- **Infraestructura y CRUD (`#14` y `#15`):**
  - Feature `fakenodo` registrada exclusivamente en `features_dev` (`pyproject.toml`).
  - Blueprint `/fakenodo` y endpoints CRUD en memoria para listar (`GET /fakenodo/api/deposit/depositions`), crear (`POST`), consultar (`GET /<id>`), borrar (`DELETE /<id>`) y subir archivos CSV/UVL (`POST /<id>/files`), conforme a [DEC-008](../diario/decisiones/DEC-008-fakenodo-almacenamiento-y-extensiones.md).
- **Enlaces dinámicos (`#17`):**
  - Selección única por `ZENODO_API_URL` en `ZenodoService.get_zenodo_url()` y generación dinámica de enlaces de registro en `ZenodoService.get_record_url()` + `view_dataset.html` ([DEC-009](../diario/decisiones/DEC-009-enlaces-dinamicos-zenodo-fakenodo.md)).
- **Publicación, DOI y versionado (`#16`, [DEC-014](../diario/decisiones/DEC-014-publicacion-doi-y-versionado-fakenodo.md)):**
  - `POST /<id>/actions/publish` (`202`) asigna `doi` (`10.5072/fakenodo.<id>`) y `conceptdoi` (`10.5072/fakenodo.concept.<conceptrecid>`); exige al menos un fichero.
  - `POST /<id>/actions/edit` (`201`) y `PUT /<id>` (`200`) cambian los metadatos de una deposición publicada; al volver a publicarla conserva el DOI.
  - `POST /<id>/actions/newversion` (`201`) crea un borrador del mismo concepto con copia de los ficheros (`links.latest_draft`), y `DELETE /<id>/files/<file_id>` (`204`) quita ficheros de un borrador. Al publicarlo con ficheros distintos obtiene un DOI nuevo y el mismo concept DOI; con los mismos ficheros responde `400`.
  - Los ficheros de una deposición publicada quedan bloqueados, como en Zenodo.

### Limitaciones actuales frente a Zenodo real
- **Sin interfaz web HTML:** FakeNode expone únicamente endpoints JSON; los enlaces con FakeNode activo apuntan al recurso JSON de la deposición (`.../api/deposit/depositions/{id}`), no a una página web `/records/{id}`.
- **Sin persistencia en base de datos:** conforme a [DEC-006](../diario/decisiones/DEC-006-fakenodo-como-feature.md), no tiene modelo ni tabla propia para no exigir migraciones en producción.
- **No apto para producción ni gunicorn mono-worker:** al compartir proceso con la app en desarrollo, un servidor con un único worker síncrono se bloquearía al llamarse a sí mismo por HTTP; por ello está restringido a `features_dev`.
- **Simulación parcial:** no replica búsqueda OAI-PMH, cuotas reales de almacenamiento ni acuñación real de DOIs en DataCite.

### Uso desde el resto del hub

Con `#13` (`WI-1.6`, [DEC-015](../diario/decisiones/DEC-015-sincronizacion-zenodo-comun-a-todos-los-tipos.md)) los datasets de Esports se sincronizan con Zenodo o FakeNode por el mismo camino que los UVL (`DataSetService.sync_with_zenodo` sobre `BaseDataset.files()`), así que FakeNode recibe tanto ficheros `.uvl` como `.csv`.
