# Diario del equipo — Esports-hub

Este directorio recoge la memoria de trabajo del equipo **Esports-hub** durante el desarrollo del proyecto en la asignatura *Evolución y Gestión de la Configuración* (Curso 2026/2027). Sirve como evidencia trazable de las reuniones celebradas, los acuerdos alcanzados, las decisiones técnicas y organizativas, el seguimiento semanal y las incidencias de régimen interno.

## Índice de actas

| Fecha | Documento | Descripción |
| --- | --- | --- |
| 2 de noviembre de 2026 | [2026-11-02-reunion-fundacional.md](actas/2026-11-02-reunion-fundacional.md) | Acta de la reunión fundacional (elección de dominio, roles iniciales, comunicación y CI/CD) |
| 9 de noviembre de 2026 | [acta-fundacional.md](actas/acta-fundacional.md) | Acta Fundacional del equipo Esports-hub (normativa completa y compromisos firmados) |
| 20 de noviembre de 2026 | [2026-11-20-reparto-de-tareas-y-ci.md](actas/2026-11-20-reparto-de-tareas-y-ci.md) | Rama por tarea y merges manuales, workflows y hooks, estrategia de pruebas, ajuste del reparto de tareas y calendario de reuniones |
| 8 de diciembre de 2026 | [2026-12-08-cierre-y-preparacion-de-la-defensa.md](actas/2026-12-08-cierre-y-preparacion-de-la-defensa.md) | Repaso de la hoja de evaluación, estructura de la defensa, release `v1.0.0` y reparto de los Work Items en el vídeo |

## Índice de decisiones

| ID | Documento | Estado | Resumen |
| --- | --- | --- | --- |
| DEC-001 | [DEC-001-dominio-valorant.md](decisiones/DEC-001-dominio-valorant.md) | Aceptada | Elección de partidos de Valorant en CSV como dominio inicial del hub |
| DEC-002 | [DEC-002-roles.md](decisiones/DEC-002-roles.md) | Aceptada | Asignación inicial de Project Manager (Pedro) y DevOps (David) |
| DEC-003 | [DEC-003-comunicacion-y-reuniones.md](decisiones/DEC-003-comunicacion-y-reuniones.md) | Aceptada | Canales de comunicación, cadencia de reuniones y resumen semanal |
| DEC-004 | [DEC-004-tareas-y-ci.md](decisiones/DEC-004-tareas-y-ci.md) | Aceptada | Gestión de tareas en GitHub Projects, EGCFlow, pruebas y CI/CD |
| DEC-005 | [DEC-005-hooks-workflows-metodologia.md](decisiones/DEC-005-hooks-workflows-metodologia.md) | Aceptada | Definición operativa de hooks locales, workflows de GitHub Actions y metodología de trabajo |
| DEC-006 | [DEC-006-fakenodo-como-feature.md](decisiones/DEC-006-fakenodo-como-feature.md) | Aceptada | fakenodo como feature de desarrollo, conectada con `ZENODO_API_URL` |
| DEC-007 | [DEC-007-bloque-related-datasets-y-documentacion.md](decisiones/DEC-007-bloque-related-datasets-y-documentacion.md) | Aceptada | Decisiones de diseño del bloque visual *Related datasets*, límites, borradores y ubicación de la documentación (#25) |
| DEC-008 | [DEC-008-fakenodo-almacenamiento-y-extensiones.md](decisiones/DEC-008-fakenodo-almacenamiento-y-extensiones.md) | Aceptada | Almacenamiento en memoria y restricción a archivos CSV/UVL en fakenodo |
| DEC-009 | [DEC-009-enlaces-dinamicos-zenodo-fakenodo.md](decisiones/DEC-009-enlaces-dinamicos-zenodo-fakenodo.md) | Aceptada | Derivación dinámica de enlaces de registro Zenodo/FakeNode desde `ZENODO_API_URL` en `view_dataset.html` (#17) |
| DEC-010 | [DEC-010-login-con-segundo-factor.md](decisiones/DEC-010-login-con-segundo-factor.md) | Aceptada | Login en dos pasos con el 2FA activo: sin sesión ni cookie "remember me" hasta validar el código TOTP o de recuperación (#20) |
| DEC-011 | [DEC-011-sesiones-en-servidor.md](decisiones/DEC-011-sesiones-en-servidor.md) | Aceptada | Sesiones guardadas en una tabla propia (`user_session`) con IP, dispositivo, inicio y última actividad, enganchadas a las señales de Flask-Login (#21) |
| DEC-012 | [DEC-012-revocacion-sesiones-y-remember-me.md](decisiones/DEC-012-revocacion-sesiones-y-remember-me.md) | Aceptada | Revocación inmediata de sesiones (`revoked_at`) e invalidación de cookies `remember_token` mediante `<user_id>:<token>` en Flask-Login (#22) |
| DEC-013 | [DEC-013-jerarquia-polimorfica-sti-y-hubfile-esports.md](decisiones/DEC-013-jerarquia-polimorfica-sti-y-hubfile-esports.md) | Aceptada | Jerarquía polimórfica STI en `data_set`, `Hubfile.dataset_id` con propietario único y dataset único con CSV completo en `EsportsSeeder` (#10) |
| DEC-014 | [DEC-014-publicacion-doi-y-versionado-fakenodo.md](decisiones/DEC-014-publicacion-doi-y-versionado-fakenodo.md) | Aceptada | Publicación, DOI y versionado en fakenodo con el flujo de Zenodo (`edit`, `newversion`, ficheros bloqueados) y DOI con el prefijo de pruebas `10.5072` (#16) |
| DEC-015 | [DEC-015-sincronizacion-zenodo-comun-a-todos-los-tipos.md](decisiones/DEC-015-sincronizacion-zenodo-comun-a-todos-los-tipos.md) | Aceptada | Una sola sincronización con Zenodo/fakenodo (`DataSetService.sync_with_zenodo` sobre `BaseDataset.files()`) para UVL y Esports, con el mismo contrato de errores que UVL (#13) |
| DEC-016 | [DEC-016-operaciones-de-cerrar-sesion-no-afectan-a-sesion-actual.md](decisiones/DEC-016-operaciones-de-cerrar-sesion-no-afectan-a-sesion-actual.md) | Aceptada | Las acciones de cierre desde la vista de perfil excluyen la sesión actual; para cerrarla se utiliza «Log out» (#23) |
| DEC-017 | [DEC-017-no-listar-IP-del-dispositivo-en-lista-de-sesiones.md](decisiones/DEC-017-no-listar-IP-del-dispositivo-en-lista-de-sesiones.md) | Aceptada | La lista de sesiones del perfil no muestra la IP del dispositivo para evitar exponer este dato sensible (#23) |
| DEC-018 | [DEC-018-pruebas-de-carga-contra-preproduccion.md](decisiones/DEC-018-pruebas-de-carga-contra-preproduccion.md) | Aceptada | Locust se lanza desde el runner contra preproducción (Render), no contra la app arrancada en el runner, con umbrales de fallos (1 %) y de percentil 95, y preproducción se resetea y se siembra en cada arranque (#38) |

## Cómo añadir una nueva entrada

### Nueva acta de reunión

1. Copia la plantilla [docs/plantillas/acta.md](../plantillas/acta.md) dentro de `docs/diario/actas/` con el formato `AAAA-MM-DD-tema-breve.md` (por ejemplo, `2026-11-16-seguimiento-semanal.md`).
2. Rellena los metadatos, el orden del día, el desarrollo, los acuerdos (enlazando las decisiones `DEC-XXX` si procede), la tabla de tareas y la próxima reunión.
3. Añade la fila correspondiente en la tabla **Índice de actas** de este archivo.

### Nueva decisión (`DEC-XXX`)

1. Copia la plantilla [docs/plantillas/decision.md](../plantillas/decision.md) dentro de `docs/diario/decisiones/` con el formato `DEC-XXX-titulo-breve.md`, usando el siguiente número correlativo.
2. Documenta el contexto, las opciones consideradas, la decisión adoptada y sus consecuencias.
3. Añade la fila correspondiente en la tabla **Índice de decisiones** de este archivo y enlázala desde el acta de la reunión en la que se aprobó.

## Seguimiento semanal

Según lo acordado en [DEC-003](decisiones/DEC-003-comunicacion-y-reuniones.md), cada miembro comparte un resumen semanal breve de su avance (qué ha hecho, qué hará y si tiene bloqueos) en el grupo de Microsoft Teams y se consolida en las actas semanales del diario.

| Semana | Resumen / Enlace al acta | Observaciones |
| --- | --- | --- |
| Semana 1 (02/11/2026 – 08/11/2026) | [2026-11-02-reunion-fundacional.md](actas/2026-11-02-reunion-fundacional.md) | Arranque del equipo, definición de dominio y roles iniciales |
| Semana 2 (09/11/2026 – 15/11/2026) | [acta-fundacional.md](actas/acta-fundacional.md) | Firma del Acta Fundacional y 1.er seguimiento (9 de noviembre) |
| Semana 3 (16/11/2026 – 22/11/2026) | [2026-11-20-reparto-de-tareas-y-ci.md](actas/2026-11-20-reparto-de-tareas-y-ci.md) | Reparto de tareas, creación de las issues #1–#30 y workflows de CI (#31) |
| Semana 4 (23/11/2026 – 29/11/2026) | Seguimiento asíncrono en Teams y GitHub *(sin acta formal)* | 2.º seguimiento (23 de noviembre), arranque de Work Items (`WI-1.1`, `WI-3.1`, `WI-5.1`, estructura de `docs/`) y release `v0.2.0` |
| Semana 5 (30/11/2026 – 06/12/2026) | Seguimiento asíncrono en Teams y GitHub *(sin acta formal)* | 3.er seguimiento (30 de noviembre), desarrollo e integración principal de `WI-1`–`WI-7` y decisiones `DEC-006`–`DEC-017` |
| Semana 6 (07/12/2026 – 13/12/2026) | [2026-12-08-cierre-y-preparacion-de-la-defensa.md](actas/2026-12-08-cierre-y-preparacion-de-la-defensa.md) | Integración de las últimas ramas, preparación de la defensa y de la release `v1.0.0` |

## Registro de incumplimientos y sanciones

Registro conforme al apartado 9 del [Acta Fundacional](actas/acta-fundacional.md) y a [DEC-005](decisiones/DEC-005-hooks-workflows-metodologia.md).

| Fecha | Miembro | Incumplimiento | Medida aplicada | Referencia |
| --- | --- | --- | --- | --- |
| — | — | Sin incidencias registradas | — | — |
