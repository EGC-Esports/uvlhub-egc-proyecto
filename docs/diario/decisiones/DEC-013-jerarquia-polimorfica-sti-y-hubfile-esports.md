# DEC-013: Jerarquía polimórfica STI en `data_set`, `Hubfile.dataset_id` y dataset único en `EsportsSeeder`

- **Fecha:** 3 de diciembre de 2026
- **Estado:** Aceptada
- **Participantes:** Equipo Esports-hub (revisión y corrección de issue #10)
- **Relacionado con:** issue #10 (`WI-1.3` / `WI178-3`), issue padre #1 (`WI-newdataset`), [WI-1.1](../../arquitectura/wi-1.1-acoplamiento-uvl-basedataset.md), [DEC-001](./DEC-001-dominio-valorant.md)

## Contexto

La primera implementación de la rama de `#10` creaba tablas separadas (`uvl_dataset` y `esports_dataset`) con columnas de partida en `EsportsDataset` e insertaba 157.939 registros de dataset (uno por fila del CSV), sin crear ningún `Hubfile` ni permitir consultar ambos tipos desde una identidad común ni registrar descargas o visitas de Esports. Además, `migrations/versions/003.py` colisionaba con la revisión `003` de la issue `#21` (`user_session`) y posteriormente `migrations/versions/004.py` colisionó con la revisión `004` de `#22`, ambas ya integradas en `trunk`.

## Opciones consideradas

1. **Mantener tablas separadas (`uvl_dataset` y `esports_dataset`):** impide que `DSDownloadRecord` y `DSViewRecord` compartan una clave ajena común hacia `data_set.id` y obliga a duplicar consultas en repositorios y API.
2. **Single Table Inheritance (STI) en `data_set` + `Hubfile.dataset_id` + 1 `EsportsDataset` con 1 `Hubfile` CSV:** sigue exactamente la opción recomendada en [WI-1.1](../../arquitectura/wi-1.1-acoplamiento-uvl-basedataset.md).

## Decisión

Se adopta la **opción 2**:

- **`BaseDataset` sobre la tabla `data_set`** con columna discriminadora `dataset_type` (`'uvl'` por defecto / `server_default='uvl'`), `UVLDataset` (`polymorphic_identity='uvl'`) y `EsportsDataset` (`polymorphic_identity='esports'`), manteniendo `DataSet = UVLDataset` y `DataSetRepository` consultando `BaseDataset` (con `create()` creando `UVLDataset` para compatibilidad UVL).
- **`EsportsDataset` representa el conjunto de datos, no una fila de partida:** elimina las columnas por partida de SQL y asocia los ficheros CSV completos mediante `Hubfile` (`file.dataset_id`), manteniendo el esquema de columnas y la validación en `app/features/esports/validators.py`.
- **`Hubfile` admite propietario único (`ck_file_single_owner`):** `feature_model_id` (UVL) o `dataset_id` (Esports), nunca ambos ni ninguno.
- **`EsportsSeeder` idempotente y atómico:** valida el `.csv.gz` íntegro, crea 1 `EsportsDataset`, descomprime el CSV en `uploads/user_<id>/dataset_<id>/valorant_esports_dataset.csv` y registra 1 `Hubfile` con su tamaño y MD5 reales.
- **Migración `005.py` (`down_revision = '004'` sobre `#22`):** añade `data_set.dataset_type`, hace `file.feature_model_id` nullable y añade `file.dataset_id` + `ck_file_single_owner`. El `downgrade()` aborta con `RuntimeError` si existen datos no-UVL o ficheros sin `feature_model_id` para evitar borrados silenciosos.

## Consecuencias

- UVL y Esports comparten identidad, propietario (`User.data_sets -> BaseDataset`), metadatos (`DSMetaData`), descargas (`DSDownloadRecord`), visitas (`DSViewRecord`), descargas ZIP/archivo y API (`/api/v1/datasets/`), sin romper el código UVL ni las migraciones de `#21` y `#22`.
- Las constantes de datos sembrados en los tests Selenium de `dataset`, `profile` y `public` contemplan el nuevo dataset de Esports sembrado para `user1@example.com`.
