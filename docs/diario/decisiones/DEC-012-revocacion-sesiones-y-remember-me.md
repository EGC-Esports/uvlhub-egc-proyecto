# DEC-012: Revocación inmediata de sesiones e invalidación de la cookie "remember me"

- **Fecha:** 3 de diciembre de 2026
- **Estado:** Aceptada
- **Participantes:** Raúl Jiménez (@RaulJimPer)
- **Relacionado con:** issue #22 (`WI-4.2` / `WI202-2`), issue padre #4 (`Active session management`), [DEC-010](DEC-010-login-con-segundo-factor.md), [DEC-011](DEC-011-sesiones-en-servidor.md)

## Contexto

Con [DEC-011](DEC-011-sesiones-en-servidor.md) (#21), cada inicio de sesión queda registrado en la tabla `user_session`. Sin embargo, quedaban dos huecos pendientes para que cerrar una sesión en el servidor tenga efecto real:

1. **Sesiones revocadas o eliminadas:** `track_request` creaba una sesión nueva cuando no encontraba la fila en la base de datos. Así, borrar una sesión no expulsaba al cliente.
2. **Cookie `remember_token` de Flask-Login:** Flask-Login firma en `remember_token` únicamente `session["_user_id"]` (el `id` numérico del usuario). Si un usuario tiene dos dispositivos recordados y se revoca uno de ellos, no había forma de distinguir qué cookie `remember_token` pertenecía a la sesión revocada y cuál a la sesión legítima; además, reenviar una cookie `remember_token` guardada tras hacer logout o antes de activar el 2FA (pendiente desde DEC-010) volvía a abrir sesión.

## Opciones consideradas

1. **Mantener `user.id` en `remember_token` y añadir un `session_version` por usuario:**
   - Ventajas: sencillo para invalidar todas las cookies de un usuario a la vez.
   - Inconvenientes: revocar un único dispositivo invalidaría también las cookies "remember me" de los demás dispositivos activos del mismo usuario.
2. **Vincular `session["_user_id"]` (y por tanto `remember_token`) al token de cada sesión (`<user_id>:<token>`):**
   - Ventajas:
     - Patrón estándar de *alternative tokens* de Flask-Login, sin sustituir ni reescribir el manejo de cookies de Flask-Login.
     - Cada cookie `remember_token` identifica exactamente la fila de `user_session` que la originó: revocar o borrar esa sesión invalida inmediatamente tanto la cookie de sesión como su `remember_token`, sin tocar los demás dispositivos del usuario.
     - Restaurar una sesión activa desde `remember_token` reutiliza la misma fila de `user_session` en lugar de crear filas duplicadas huérfanas.
     - Cualquier cookie antigua que solo contenga el `user_id` numérico sin token queda rechazada de inmediato.
   - Inconvenientes: exige comprobar la tabla `user_session` dentro del `user_loader` de Flask-Login y añadir una columna `revoked_at` (migración `004`) para soportar sesiones marcadas como cerradas además de borradas.

## Decisión

Se adopta la **opción 2**:

- **Estado de revocación en BD (migración `004`).** Se añade la columna nullable `revoked_at` a `user_session`, junto con `is_revoked`, `is_active` y `revoke()` en `UserSession`, y consultas de sesiones activas en `UserSessionRepository` (`get_active_by_token`, `get_by_id_and_user` y filtrado por `revoked_at IS NULL` en `get_by_user`).
- **Identificador compuesto `<user_id>:<token>`.** Al iniciar sesión (`UserSessionService.start`), además de guardar el token en `session["server_session_token"]`, se escribe `<user_id>:<token>` en `session["_user_id"]`. Como Flask-Login construye la cookie `remember_token` a partir de `session["_user_id"]`, ambas cookies quedan ligadas a esa sesión concreta.
- **Validación en `user_loader` (`load_user_from_session`).** En cada petición (venga de la cookie de sesión o de `remember_token`), se carga en una única consulta (`joinedload`) la fila activa (`revoked_at IS NULL`) junto con su usuario y se comprueba que pertenezca al usuario y que `user.is_active` sea verdadero. Si falta el token, la fila fue eliminada, está revocada o el usuario está inactivo, se limpia la sesión de Flask, se marca `session["_remember"] = "clear"` (para impedir el re-login automático y borrar la cookie en el navegador) y se devuelve `None`. La fila cargada se guarda en `flask.g` para que `track_request` la reutilice sin repetir la consulta `SELECT`.
- **Middleware `before_request` (`track_session_activity`) y conservación de registros revocados.** `UserSessionService.track_request` ya no recrea sesiones inexistentes: devuelve `None`, y el middleware llama de inmediato a `logout_user()`. Al cerrar sesión (`end` / `on_user_logged_out`) o al reemplazar una sesión anterior en `start`, solo se borran físicamente sesiones activas que pertenezcan al usuario autenticado: las sesiones ya revocadas se conservan en base de datos y nunca se borran sesiones ajenas. También se omite la ruta `auth.logout` en `before_request` (evitando una escritura redundante justo antes del borrado).
- **Revocación al activar 2FA.** `TwoFactorService.enable` revoca en la misma transacción todas las demás sesiones activas del usuario (`UserSessionService.revoke_others`), invalidando sus cookies "remember me" emitidas antes del 2FA (pendiente desde DEC-010) y conservando la sesión actual.
- **Revocación al cambiar la contraseña.** `User.set_password` revoca las demás sesiones activas del usuario mediante `UserSessionService.revoke_others`, conservando la sesión actual de acuerdo con [DEC-016](DEC-016-operaciones-de-cerrar-sesion-no-afectan-a-sesion-actual.md).
- **Ajustes menores heredados de la revisión de #21.** Se fija `x_proto=0` en `ProxyFix` ([app/\_\_init\_\_.py](../../../app/__init__.py)) para respetar únicamente `X-Forwarded-For` tal como documenta DEC-011, y se ajusta la detección de bots en [user_agent.py](../../../app/features/auth/user_agent.py) para evitar falsos positivos en modelos de dispositivo que contengan `bot` en su nombre.

## Consecuencias

- Revocar (con `revoke`, `revoke_by_id`, `revoke_all` o `revoke_others`) o eliminar una fila de `user_session` bloquea el acceso a rutas protegidas desde la siguiente petición e invalida en servidor su cookie `remember_token`, incluso si se reenvía manualmente.
- Cerrar sesión (`/logout`) invalida también en servidor cualquier copia guardada de la cookie `remember_token` de ese dispositivo.
- La interfaz para que el usuario liste y cierre sus sesiones activas queda lista para apoyarse directamente en `UserSessionService` (`get_by_user`, `revoke_by_id`, `revoke_others`, `current`) en la siguiente sub-issue de #4.
- Pruebas en `app/features/auth/tests/test_user_sessions.py`: cubren revocación lógica y borrado en BD, invalidación y reenvío de `remember_token` tras revocación o logout, aislamiento entre dispositivos, rechazo de cookies heredadas sin token, revocación de sesiones previas al activar 2FA, exclusión de estáticos y `/logout`, y `ProxyFix` con `x_proto=0`.
