# DEC-006: Diseño del bloque 'Related datasets' y documentación de recomendaciones

- **Fecha:** 30 de noviembre de 2026
- **Estado:** aceptada
- **Participantes:** Rocío Morato Aguilar (@Rma816)
- **Relacionado con:** issue #25 (`WI-5.2` / `WI209-2`), issue padre #5 (`WI-5`), issue previa #24 (`WI-5.1`), [wi-5.1-algoritmo-recomendaciones.md](../../arquitectura/wi-5.1-algoritmo-recomendaciones.md)

## Contexto

Tras integrarse en `trunk` el servicio y algoritmo de recomendaciones de la issue #24 (`DataSetService.get_recommendations` en `app/features/dataset/services.py`), la issue #25 requiere incorporar el bloque visual *Related datasets* en la vista de detalle del dataset (`app/features/dataset/templates/dataset/view_dataset.html`) y completar la documentación matemática de la fórmula de puntuación, manteniendo intactos el algoritmo existente, el contrato del servicio y los selectores de las pruebas Selenium de `app/features/dataset/tests/test_selenium.py`.

## Opciones consideradas

1. **Límite máximo de recomendaciones mostradas en la vista (`limit`):**
   - **Opción A:** Reutilizar el límite por defecto definido en `DataSetService.DEFAULT_RECOMMENDATIONS_LIMIT` (`limit=5`) sin añadir un parámetro propio en la ruta.
   - **Opción B:** Fijar un límite menor (`3` o `4`) explícitamente en el controlador.
2. **Ubicación del bloque `Related datasets` en `view_dataset.html`:**
   - **Opción A:** Insertar una tarjeta independiente (`#related-datasets-card`) en la columna principal (`col-xl-8`) inmediatamente debajo de la tarjeta de descripción/metadatos y encima de `Related publication`.
   - **Opción B:** Insertar el listado dentro de la tarjeta principal inmediatamente tras la fila `Description` y antes de `Uploaded by`.
3. **Comportamiento cuando no hay recomendaciones (`related_datasets == []`):**
   - **Opción A:** Ocultar por completo la tarjeta cuando no existan otros datasets publicados que recomendar.
   - **Opción B:** Mostrar la tarjeta con un mensaje de estado vacío.
4. **Contenido mostrado por cada dataset recomendado:**
   - **Opción A:** Mostrar título enlazado a `/doi/<doi>/`, badge con el tipo de publicación (`get_cleaned_publication_type()`), hasta 3 autores principales (`et al.` si hay más) y hasta 4 etiquetas si existen, sin mostrar score numérico.
   - **Opción B:** Renderizar una tarjeta minimalista únicamente con el título enlazado y el primer autor.
5. **Vista de borradores locales (`GET /dataset/unsynchronized/<int:dataset_id>/`):**
   - **Opción A:** Pasar explícitamente `related_datasets=[]` y no ejecutar `get_recommendations()` para datasets aún no sincronizados.
   - **Opción B:** Calcular recomendaciones también al previsualizar un borrador privado.
6. **Ubicación de la documentación matemática y ejemplo reproducible:**
   - **Opción A:** Ampliar y completar el documento oficial existente [`docs/arquitectura/wi-5.1-algoritmo-recomendaciones.md`](../../arquitectura/wi-5.1-algoritmo-recomendaciones.md) añadiendo la integración de la #25 y enlazándolo desde [`docs/README.md`](../../README.md).
   - **Opción B:** Mantener `wi-5.1-algoritmo-recomendaciones.md` sin cambios y crear un segundo archivo separado `wi-5.2-...md`.

## Decisión

Se aprueban las seis opciones **A**:

1. **Límite por defecto (`limit=5`):** se respeta directamente `DEFAULT_RECOMMENDATIONS_LIMIT = 5` fijado en la #24 para evitar divergencias de configuración.
2. **Tarjeta independiente debajo de la tarjeta principal y encima de `Related publication`:** preserva intacta la estructura de filas de metadatos del dataset, mantiene coherencia visual con `Related publication` (`<h3>`) y facilita el aislamiento HTML respecto a los selectores Selenium existentes (`h1 b`, `.list-group-item div.col-8` y `a.btn[href^="/dataset/download/"]`).
3. **Ocultamiento si está vacío (`{% if related_datasets %}`):** evita mostrar tarjetas vacías sin valor visual en catálogos recién inicializados o al visualizar borradores.
4. **Contenido sin score numérico:** `DataSetService.get_recommendations` devuelve `list[DataSet]` y no expone el score; mostrar título con enlace `/doi/<doi>/`, tipo de publicación, autores y hasta 4 tags ofrece contexto suficiente sin modificar el contrato del servicio ni exponer heurísticas internas.
5. **`related_datasets=[]` en borradores locales:** evita cálculos innecesarios en vistas privadas no publicadas y protege la plantilla compartida `view_dataset.html`.
6. **Documento único ampliado en `docs/arquitectura/wi-5.1-algoritmo-recomendaciones.md`:** evita duplicar especificaciones sobre la misma fórmula en dos ficheros paralelos, mantiene trazabilidad completa entre `WI-5.1` (#24) y `WI-5.2` (#25) y queda accesible desde el índice principal `docs/README.md`.

## Consecuencias

- Se consumen sin modificaciones `DataSetService.get_recommendations` (`app/features/dataset/services.py`) y sus repositorios asociados de la #24.
- En `app/features/dataset/routes.py`, `subdomain_index` obtiene `related_datasets` y `get_unsynchronized_dataset` pasa `related_datasets=[]`.
- La plantilla `view_dataset.html` evita el uso de `<h1>`, `.list-group-item div.col-8` y enlaces `href^="/dataset/download/"` dentro de `#related-datasets-card`, garantizando compatibilidad con `test_selenium.py`.
- Toda la especificación matemática, tratamiento de casos límite, ejemplo numérico reproducible (`12.8979 > 8.6151 > 0.2500`) e integración visual de #25 queda centralizada en `docs/arquitectura/wi-5.1-algoritmo-recomendaciones.md` y referenciada tanto en `docs/README.md` como en `docs/diario/README.md`.
