# DEC-014: Publicación, DOI y versionado en fakenodo con el flujo de Zenodo

- **Fecha:** 4 de diciembre de 2026
- **Estado:** Aceptada
- **Participantes:** Pedro José Payán Aguilera (@ThePayan)
- **Relacionado con:** issue #16 (`WI-2.3` / `WI177-3`), issue padre #2 (`WI-fakenodo`), [DEC-006](./DEC-006-fakenodo-como-feature.md), [DEC-008](./DEC-008-fakenodo-almacenamiento-y-extensiones.md), [wi-2-fakenodo-justificacion-y-enlaces.md](../../arquitectura/wi-2-fakenodo-justificacion-y-enlaces.md)

## Contexto

Con #14 y #15, fakenodo crea deposiciones y recibe ficheros, pero no las publica. Al subir un dataset en desarrollo, `DataSetService.upload_dataset` llama a `ZenodoService.publish_deposition`, recibe un `404` y el dataset queda en local sin DOI.

La issue #2 pide respetar la lógica básica de Zenodo: si solo cambian los metadatos, no hay DOI nuevo; si cambian o se añaden ficheros y se publica, hay una versión nueva con DOI nuevo, y todas las versiones comparten un *concept DOI*. Hay que decidir cómo se modela eso en fakenodo y qué formato tienen sus DOI.

## Opciones consideradas

1. **Calcular la regla en el propio `publish`:** comparar los ficheros con los de la última publicación y, si cambian, dar un DOI nuevo a la misma deposición.
   - Ventajas: un único endpoint y menos código.
   - Inconvenientes: no se parece a Zenodo, donde una deposición publicada tiene los ficheros bloqueados y una versión nueva es otra deposición con otro `id`. Lo que uvlhub aprendiera contra fakenodo fallaría contra Zenodo real.
2. **Reproducir el flujo de Zenodo:** `edit` para tocar metadatos de una deposición publicada, `newversion` para crear un borrador nuevo del mismo concepto, y los ficheros de lo publicado bloqueados.
   - Ventajas: el mismo código de uvlhub sirve contra fakenodo y contra Zenodo, que es para lo que existe fakenodo (DEC-006).
   - Inconvenientes: más endpoints (`PUT /<id>`, `actions/edit`, `actions/newversion` y `DELETE /<id>/files/<file_id>`).

## Decisión

Se adopta la **opción 2**, con los códigos de estado de Zenodo:

- `POST /<id>/actions/publish` (`202`): un borrador necesita al menos un fichero. Recibe `doi`, `doi_url`, `record_id` y `conceptdoi`, y pasa a `state: "done"`. Publicar otra vez sin `edit` devuelve `400`.
- `POST /<id>/actions/edit` (`201`) reabre una deposición publicada (`inprogress`) y `PUT /<id>` (`200`) sustituye sus metadatos. Al publicarla de nuevo **conserva el DOI**.
- Los ficheros de una deposición publicada, también en `inprogress`, están **bloqueados**: subirlos o borrarlos devuelve `400`.
- `POST /<id>/actions/newversion` (`201`) crea un borrador con otro `id`, el mismo `conceptrecid` y una copia de los metadatos y los ficheros. Como en Zenodo, responde con la deposición publicada y `links.latest_draft` apunta al borrador. Solo puede haber un borrador pendiente por concepto.
- Publicar una versión nueva con **los mismos ficheros** que la anterior devuelve `400`. Con ficheros distintos obtiene **un DOI nuevo y el mismo concept DOI**.
- **Formato de los DOI:** `10.5072/fakenodo.<record_id>` y `10.5072/fakenodo.concept.<conceptrecid>`. `10.5072` es el prefijo de pruebas de DataCite, así que un DOI de fakenodo nunca se confunde con uno de Zenodo (`10.5281`). El concepto lleva `concept` en el sufijo porque #15 numera el `conceptrecid` con el `id` de la primera versión; sin él, el concept DOI y el DOI de la versión 1 coincidirían.
- No se añade estado aparte: versiones, borradores pendientes y ficheros publicados se deducen de las deposiciones guardadas. Así `delete_deposition` y `reset` (de #15) no cambian.

## Consecuencias

- Subir un dataset en desarrollo con `ZENODO_API_URL` apuntando a fakenodo termina con DOI y sin token: el dataset aparece como sincronizado en `/dataset/list` y su página `/doi/<doi>/` enlaza a la deposición de fakenodo.
- Del código de #15 solo cambia `upload_file`, que ahora rechaza ficheros en deposiciones publicadas, y la ruta de subida, que traduce ese error a `400`.
- `ZenodoService` no cambia: hoy solo llama a `publish`. Usar `edit`, `PUT` y `newversion` desde uvlhub (por ejemplo, para sincronizar los datasets de Esports en #13) queda para quien lo necesite, y fakenodo ya lo soporta.
- No se implementa `actions/discard` (descartar una edición). Para salir de `inprogress` basta con volver a publicar.
- Pruebas: `test_versioning_service.py` (servicio y formato de DOI) y `test_versioning_integration.py` (HTTP y `ZenodoService` contra fakenodo) en `app/features/fakenodo/tests/`.
