# WI-7: trending datasets

- **Work Item:** `#7` (`Trending datasets` / issue `#211` del repositorio original), dificultad baja.
- **Sub-issues:** `#29` (`WI-7.1`, consultas de agregación temporal en `DSDownloadRecord` y `DSViewRecord`) y `#30` (`WI-7.2`, sección visual en la portada con selector de métrica y periodo). Las dos están integradas en `trunk`.
- **Responsable:** Rocío Morato Aguilar (@Rma816).

## Objetivo

La portada muestra los datasets más populares de los últimos 7 o 30 días, medidos por descargas o por visitas, para que un visitante vea qué se está usando ahora y no solo lo último que se ha subido.

## 1. Componentes

| Capa | Dónde | Qué hace |
| --- | --- | --- |
| Repositorio | `app/features/dataset/repositories.py` · `_get_ranked_datasets_in_range` | Consulta agregada común a descargas y visitas |
| Repositorio | `DSDownloadRecordRepository.get_top_datasets_in_range` y `DSViewRecordRepository.get_top_datasets_in_range` | Llaman a la consulta común con su tabla y su columna de fecha (`download_date` / `view_date`) |
| Servicio | `app/features/dataset/services.py` · `DataSetService.get_trending_datasets` | Valida la métrica y el periodo, calcula la ventana y elige el repositorio |
| Ruta | `app/features/public/routes.py` · `index` | Lee `trending_metric` y `trending_period` de la URL y pasa el ranking a la plantilla |
| Plantilla | `app/features/public/templates/public/index.html` | Tarjeta `#trending-datasets-card` con los dos selectores y la lista |

No hay migración: se reutilizan las tablas `ds_download_record` y `ds_view_record` que ya tenía uvlhub.

## 2. Origen de los datos

Cada fila de `ds_download_record` o `ds_view_record` es un evento con su fecha. uvlhub ya evitaba duplicados:

- **Visitas:** `DSViewRecordService.create_cookie` crea la cookie `view_cookie` y solo registra una visita por cookie y dataset.
- **Descargas:** `DSDownloadRecordService.record_download` registra una descarga por usuario (o anónimo), dataset y cookie (`download_cookie` en la descarga directa `/dataset/download/<id>` y `file_download_cookie` en la descarga del carrito `/cart/download` de `WI-6.3`, que reutiliza el mismo servicio).

Por tanto, el ranking cuenta **personas distintas** (o navegadores distintos), no clics: abrir o descargar diez veces el mismo dataset cuenta una vez. Se confirmó como comportamiento esperado en la [reunión del 8 de diciembre](../diario/actas/2026-12-08-cierre-y-preparacion-de-la-defensa.md).

## 3. Ventana temporal (`WI-7.1`, #29)

| Periodo (`trending_period`) | Días (`TRENDING_PERIOD_DAYS`) | Ventana |
| --- | --- | --- |
| `week` | 7 | `[ahora − 7 días, ahora]` |
| `month` | 30 | `[ahora − 30 días, ahora]` |

Es una **ventana móvil** en UTC, no una semana o un mes naturales: el lunes por la mañana no se vacía el ranking. `_resolve_trending_window` convierte `now` a UTC sin zona horaria, que es como se guardan las fechas en MariaDB; los dos extremos se incluyen.

## 4. Consulta de ranking

```sql
SELECT d.id, m.title, (primer autor), COUNT(r.id) AS total, m.dataset_doi
FROM <ds_download_record | ds_view_record> r
JOIN data_set d ON r.dataset_id = d.id
JOIN ds_meta_data m ON d.ds_meta_data_id = m.id
WHERE r.<fecha> BETWEEN :inicio AND :fin
  AND m.dataset_doi IS NOT NULL          -- solo datasets publicados
GROUP BY d.id, m.id, m.title, m.dataset_doi, d.created_at
ORDER BY total DESC, d.created_at DESC, d.id ASC
LIMIT :limite
```

- **Una sola consulta**, sin N+1: el autor principal (el de menor `id`) sale de una subconsulta escalar correlacionada. Un `JOIN` con `author` multiplicaría las filas y el `COUNT` contaría de más cuando un dataset tiene varios autores.
- **Solo datasets sincronizados** (`only_synchronized=True`): los que no tienen DOI no tienen página pública a la que enlazar.
- **Desempate:** a igualdad de eventos gana el más reciente y, después, el de menor `id`, para que el orden sea estable entre peticiones.
- **Resultado:** lista de diccionarios con `dataset_id`, `title`, `main_author`, `total` y `dataset_doi`; la plantilla no tiene que cargar objetos `BaseDataset`.
- Como `data_set` es polimórfica ([DEC-013](../diario/decisiones/DEC-013-jerarquia-polimorfica-sti-y-hubfile-esports.md)), el ranking incluye por igual datasets UVL y de Esports.

## 5. Contrato del servicio

```python
DataSetService().get_trending_datasets(metric="downloads", period="week", limit=5, now=None)
```

- `metric` en `TRENDING_METRICS` (`downloads`, `views`) y `period` en `TRENDING_PERIOD_DAYS`; cualquier otro valor lanza `ValueError`.
- `limit` por defecto 5 (`DEFAULT_TRENDING_LIMIT`); `None` devuelve todo el ranking y un valor `<= 0`, una lista vacía.
- `now` permite fijar la hora en las pruebas.

## 6. Sección en la portada (`WI-7.2`, #30)

- La ruta `/` acepta `?trending_metric=downloads|views&trending_period=week|month`. Un valor que no reconoce vuelve al valor por defecto (`downloads` y `week`) en lugar de dar error (`_resolve_trending_params`).
- La portada enseña los **3** primeros (`HOMEPAGE_TRENDING_LIMIT`).
- Los selectores son enlaces, no JavaScript: cada botón conserva el otro parámetro (cambiar a `views` mantiene `month` si ya estaba elegido) y el botón activo lleva `aria-current="true"`.
- Cada fila muestra la posición, el título enlazado a la página del DOI, el autor principal y el total con singular o plural («1 download», «3 views»). Sin datos en el periodo aparece «No trending datasets in this period yet.».

## 7. Pruebas

- `app/features/dataset/tests/test_unit.py`: cálculo de la ventana y validación de métrica, periodo y límite.
- `app/features/dataset/tests/test_service.py`: ranking con todas las combinaciones de métrica y periodo, límite por defecto, empates, periodos vacíos y `now` en otra zona horaria.
- `app/features/public/tests/test_unit.py`: `_resolve_trending_params`.
- `app/features/public/tests/test_integration.py`: sección vacía, selector por defecto, límite de 3, enlaces que conservan el otro parámetro, parámetros no válidos, etiquetas en singular y que la tarjeta no rompe los selectores de las pruebas de Selenium existentes.
