# DEC-015: Una sola sincronización con Zenodo/fakenodo para todos los tipos de dataset

- **Fecha:** 4 de diciembre de 2026
- **Estado:** Aceptada
- **Participantes:** Pedro José Payán Aguilera (@ThePayan)
- **Relacionado con:** issue #13 (`WI-1.6` / `WI178-6`), issue padre #1 (`WI-newdataset`), [DEC-013](./DEC-013-jerarquia-polimorfica-sti-y-hubfile-esports.md), [DEC-014](./DEC-014-publicacion-doi-y-versionado-fakenodo.md), [dataset-valorant.md](../../dataset-valorant.md)

## Contexto

Con #11, un dataset de Esports se guarda en local (`EsportsService.create_from_form`) pero no se publica: `DataSetService._upload_esports_dataset` se salta Zenodo a propósito, así que el dataset no recibe DOI y se queda en la lista de datasets locales. La issue #1 exige que el nuevo tipo tenga "Zenodo/fakenodo sync" y la #13 pide que los CSV se sincronicen "igual que los modelos UVL".

El paso de Zenodo de UVL vivía dentro de `upload_dataset` y recorría `dataset.feature_models` con `ZenodoService.upload_file(dataset, deposition_id, feature_model)`, que solo sabe leer `fm_meta_data.uvl_filename`.

## Opciones consideradas

1. **Copiar el bloque de Zenodo en el flujo de Esports**, cambiando los modelos por los `Hubfile` CSV.
   - Ventajas: no se toca el flujo UVL.
   - Inconvenientes: dos copias del mismo protocolo (crear, subir, publicar y guardar el DOI) que pueden divergir. Cada tipo nuevo añadiría otra.
2. **Un único `DataSetService.sync_with_zenodo(dataset, user)` para cualquier tipo**, apoyado en `BaseDataset.files()` de la jerarquía de DEC-013. `ZenodoService` gana `upload_dataset_file(dataset, deposition_id, filename)`, y `upload_file` (UVL) pasa a delegar en él.
   - Ventajas: UVL y Esports se sincronizan con el mismo código, por definición "igual"; un tipo nuevo solo tiene que implementar `files()`.
   - Inconvenientes: se toca el flujo de subida UVL, aunque sin cambiar su comportamiento.

## Decisión

Se adopta la **opción 2**, conservando el contrato que uvlhub ya tenía para UVL:

- **Sin depósito no hay error:** si no se puede ni crear la deposición (Zenodo caído o sin token), el dataset se queda en local y la subida responde `200` como siempre.
- **Fallo después de crearla:** si falla la subida de un fichero o la publicación, el dataset queda en local con su `deposition_id` y sin DOI. La respuesta es `200` con un aviso: `"partial"` en el servicio, como en UVL. En Esports también se devuelve el `dataset_id`.
- **Éxito:** el dataset guarda el DOI de la deposición publicada y pasa a la lista de sincronizados.
- **Ficheros:** se suben `dataset.files()` por su nombre desde `uploads/user_<id>/dataset_<id>/`, la misma carpeta que se empaqueta en el ZIP de `/dataset/download/<id>`. Lo que se descarga y lo publicado coinciden.
- **Carpeta temporal en Esports:** se limpia también en el caso `"partial"`. Los CSV ya están copiados a la carpeta del dataset.

## Consecuencias

- Subir un dataset de Esports con `ZENODO_API_URL` apuntando a fakenodo termina con DOI `10.5072/fakenodo.<id>` sin token, igual que UVL (DEC-014).
- **Flujo UVL:** solo cambia que llama a `sync_with_zenodo`. Los mensajes y los códigos de respuesta son los mismos.
- **Tests que suben datasets por la ruta:** tienen que fijar el comportamiento de Zenodo, como ya hacía la regresión UVL de #11. Si no, en la CI (sin `ZENODO_API_URL`) llaman al sandbox real. Por eso se añade esa línea al test de subida de Esports de #11.
- **Pruebas:** en `app/features/dataset/tests/test_zenodo_sync.py`.
  - Integración contra fakenodo, para Esports y UVL: DOI, lista, vista por DOI, ZIP y casos sin Zenodo.
  - Servicio y unidad: `sync_with_zenodo`, `upload_dataset_file` y `upload_file`.
- **Fuera de alcance:** las versiones nuevas (`edit`/`newversion` de DEC-014) siguen sin usarse desde uvlhub, y la vista de detalle de un dataset Esports es de #12.
