# DEC-007: Almacenamiento en memoria y restricción de extensiones (CSV/UVL) en fakenodo

- **Fecha:** 1 de diciembre de 2026
- **Estado:** propuesta (pendiente de aprobación del equipo)
- **Participantes:** pendiente de completar en la reunión en la que se apruebe
- **Relacionado con:** issue #15 (WI-2.2), sub-issue de #2 (WI-fakenodo, issue 177 del repositorio original), y [DEC-006](DEC-006-fakenodo-como-feature.md)

## Contexto

En [DEC-006](DEC-006-fakenodo-como-feature.md) se decidió implementar `fakenodo` como una feature de desarrollo sin modelo ni tabla en base de datos, dejando pendiente decidir dónde almacenar las deposiciones y cómo gestionar la subida de archivos en `POST /api/deposit/depositions/<id>/files`.

Al implementar los endpoints CRUD y de subida de archivos de la issue #15, surgen dos decisiones de diseño:

1. **Persistencia de deposiciones y ficheros:** cómo almacenar las deposiciones sin introducir migraciones de BD.
2. **Extensiones permitidas en la subida de archivos:** la aplicación trabaja exclusivamente con ficheros `.csv` (datasets de Esports) y `.uvl` (modelos de características), mientras que el endpoint de diagnóstico heredado `/zenodo/test` (`ZenodoService.test_full_connection()`) sube un fichero temporal `test_file.txt`.

## Opciones consideradas

### Almacenamiento
1. **En memoria (`dict` protegido con `threading.Lock` en `FakenodoService`):**
   - Ventajas: sencillo, rápido, sin ficheros residuales en disco, sin migraciones de BD y trivial de reiniciar en las pruebas (`reset()`).
   - Inconvenientes: las deposiciones se pierden al reiniciar el proceso de Flask.
2. **Persistencia ligera en disco (JSON + carpeta temporal):**
   - Ventajas: sobrevive a reinicios del servidor de desarrollo.
   - Inconvenientes: requiere gestionar limpieza, concurrencia sobre ficheros y exclusiones en `.gitignore`.

### Extensiones permitidas
1. **Aceptar únicamente `.csv` y `.uvl` (insensible a mayúsculas/minúsculas):**
   - Ventajas: alinea `fakenodo` con los formatos reales del dominio del proyecto y evita aceptar archivos arbitrarios en la simulación.
   - Inconvenientes: el endpoint de diagnóstico heredado `/zenodo/test` (`test_full_connection()`) sube `test_file.txt`, por lo que esa comprobación concreta recibe un `400` en la subida (aunque sigue limpiando la deposición con `DELETE`).
2. **Aceptar cualquier extensión (o incluir `.txt`):**
   - Ventajas: `/zenodo/test` devuelve `success: true` sin cambios en `ZenodoService`.
   - Inconvenientes: permite subir extensiones fuera del dominio que maneja el hub.

## Decisión

Se adopta:

1. **Almacenamiento en memoria** dentro de `FakenodoService`, protegido con `threading.Lock` (necesario porque `flask run` atiende peticiones concurrentes en varios hilos).
2. **Restringir la subida de archivos en `fakenodo` únicamente a `.csv` y `.uvl`**, devolviendo `400` en formato JSON para cualquier otra extensión.

## Consecuencias

- No se añaden tablas, migraciones ni ficheros temporales en disco por parte de `fakenodo`.
- Las deposiciones viven durante la ejecución del servidor de desarrollo y se aíslan entre tests mediante `FakenodoService.reset()`.
- La subida real de datasets `.csv` y `.uvl` a través de `ZenodoService` funciona sin token de Zenodo.
- El endpoint de diagnóstico `/zenodo/test` (`ZenodoService.test_full_connection()`) no completa la subida porque envía `test_file.txt`; este comportamiento queda documentado como consecuencia conocida y no bloquea los flujos principales de publicación de datasets.
