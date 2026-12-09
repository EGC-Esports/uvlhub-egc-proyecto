# WI-4: gestión de sesiones activas

- **Work Item:** `#4` (`Active session management` / issue `#202` del repositorio original), dificultad alta.
- **Sub-issues:** `#21` (`WI-4.1`, sesiones en servidor con IP, dispositivo y actividad), `#22` (`WI-4.2`, revocación inmediata e invalidación de "remember me") y `#23` (`WI-4.3`, interfaz en el perfil). Las tres están integradas en `trunk`.
- **Decisiones asociadas:** [DEC-011](../diario/decisiones/DEC-011-sesiones-en-servidor.md), [DEC-012](../diario/decisiones/DEC-012-revocacion-sesiones-y-remember-me.md), [DEC-016](../diario/decisiones/DEC-016-operaciones-de-cerrar-sesion-no-afectan-a-sesion-actual.md) y [DEC-017](../diario/decisiones/DEC-017-no-listar-IP-del-dispositivo-en-lista-de-sesiones.md).

## Objetivo

uvlhub solo conocía la cookie de sesión de Flask, firmada pero guardada en el navegador: el servidor no sabía cuántas sesiones tenía abiertas un usuario ni podía cerrar ninguna. Con este Work Item cada inicio de sesión queda registrado en el servidor, el usuario ve en su perfil desde qué dispositivos está conectado y puede cerrarlos, y una sesión cerrada deja de servir en la siguiente petición, incluida su cookie "remember me".

## 1. Componentes

| Capa | Dónde | Qué hace |
| --- | --- | --- |
| Modelo | `app/features/auth/models.py` · `UserSession` | Fila de la tabla `user_session` por cada sesión iniciada |
| Servicio | `app/features/auth/services.py` · `UserSessionService` | Iniciar, validar, registrar actividad, revocar y terminar sesiones |
| Middleware | `app/features/auth/session_tracking.py` | Señales de Flask-Login, `user_loader` y `before_request` |
| Dispositivo | `app/features/auth/user_agent.py` | `parse_user_agent`: navegador, sistema operativo y tipo de dispositivo a partir del User-Agent |
| Proxy | `app/__init__.py` | `ProxyFix` con `TRUSTED_PROXY_COUNT` para leer la IP real detrás de un proxy (`X-Forwarded-For`, con `x_proto=0`) |
| Rutas | `app/features/profile/routes.py` | `POST /profile/sessions/<id>/close` y `POST /profile/sessions/close-others` |
| Plantilla | `app/features/profile/templates/profile/summary.html` | Lista de sesiones con sus botones |
| Migraciones | `migrations/versions/003.py` y `004.py` | Tabla `user_session` y columna `revoked_at` |

## 2. Modelo `UserSession` (`WI-4.1`, #21)

| Columna | Contenido |
| --- | --- |
| `user_id` | Propietario, con `ON DELETE CASCADE` |
| `token_hash` | SHA-256 del token aleatorio (`secrets.token_urlsafe(32)`) que viaja en la cookie. Como con los códigos de recuperación del 2FA, quien lea la base de datos no puede presentarse con él |
| `ip_address` | Última IP desde la que se usó la sesión (hasta 45 caracteres, cabe una IPv6 con IPv4 embebida) |
| `user_agent` | User-Agent al iniciar la sesión, recortado a 512 caracteres |
| `created_at` / `last_activity_at` | Inicio y última petición |
| `revoked_at` | Fecha de cierre; `NULL` mientras la sesión está activa (migración `004`, #22) |

## 3. Ciclo de vida de una sesión

```text
login_user()  ──señal user_logged_in──▶ UserSessionService.start()
                                          · crea la fila con IP y User-Agent
                                          · session["server_session_token"] = token
                                          · session["_user_id"] = "<user_id>:<token>"
cada petición ─▶ user_loader (load_user_from_session)
                   · valida <user_id>:<token> contra una fila activa del mismo usuario
                   · si no vale: limpia la sesión, borra "remember me" y devuelve None
               ─▶ before_request (track_session_activity)
                   · actualiza last_activity_at e IP (se omiten estáticos y /logout)
                   · si la sesión ya no es válida: logout_user()
logout_user() ──señal user_logged_out──▶ UserSessionService.end(): borra la fila activa
```

- **Identificador compuesto `<user_id>:<token>`:** Flask-Login firma en la cookie `remember_token` lo que haya en `session["_user_id"]`. Al guardar ahí también el token de la sesión, cada cookie "remember me" queda atada a una fila concreta: revocar un dispositivo no afecta a los demás, y una cookie antigua con solo el id numérico se rechaza ([DEC-012](../diario/decisiones/DEC-012-revocacion-sesiones-y-remember-me.md)).
- **Una consulta por petición:** el `user_loader` carga la sesión y su usuario con `joinedload` y deja la fila en `flask.g` para que `before_request` la reutilice.
- **Fallos de base de datos:** si falla la actualización de la actividad se registra en el log y la petición sigue; perder una marca de tiempo es preferible a devolver un 500.
- **Sesiones revocadas:** se conservan en la base de datos (`revoked_at`); solo se borran físicamente las activas del propio usuario al hacer logout.

## 4. Revocación (`WI-4.2`, #22)

| Operación | Método | Cuándo se usa |
| --- | --- | --- |
| Cerrar una sesión | `revoke_by_id(user, session_id)` | Botón de cada sesión en el perfil |
| Cerrar todas menos la actual | `revoke_all(user, exclude_token=...)` | Botón «cerrar las demás sesiones» |
| Cerrar las demás sesiones | `revoke_others(user)` | Al activar el 2FA y al cambiar la contraseña (`User.set_password`) |
| Terminar la actual | `end()` | `/logout` |

La revocación tiene efecto en la siguiente petición del dispositivo afectado: el `user_loader` no encuentra una fila activa, borra la cookie "remember me" y la petición sigue como anónima.

## 5. Interfaz en el perfil (`WI-4.3`, #23)

- La página `/profile/summary` lista las sesiones activas en la tabla `#user-sessions-table`, con el User-Agent, el inicio y la última actividad, y marca la sesión actual («Current session») en lugar de darle botón de cierre. `UserSession.device` ya traduce el User-Agent a una etiqueta legible («Firefox on Linux»), aunque la tabla todavía muestra el texto original.
- **No se muestra la IP** de cada sesión para no exponer un dato personal en pantalla ([DEC-017](../diario/decisiones/DEC-017-no-listar-IP-del-dispositivo-en-lista-de-sesiones.md)); sigue guardándose en el servidor.
- **La sesión actual no se cierra desde aquí** ([DEC-016](../diario/decisiones/DEC-016-operaciones-de-cerrar-sesion-no-afectan-a-sesion-actual.md)): cerrar una sesión o «las demás» nunca la incluye, y para salir se usa «Log out». Si no se puede identificar la sesión actual, no se cierra ninguna.
- Los dos formularios llevan token CSRF; sin él la ruta responde `400`.

## 6. Pruebas

- `app/features/auth/tests/test_user_sessions.py`: registro de la sesión, actividad, revocación lógica y borrado, reenvío de `remember_token` tras revocar o hacer logout, aislamiento entre dispositivos, cookies antiguas sin token, revocación al activar el 2FA y al cambiar la contraseña, y `ProxyFix`.
- `app/features/profile/tests/test_integration.py`: rutas de cierre de una sesión y de las demás, sin tocar la actual.
- `app/features/profile/tests/test_selenium.py`: cerrar otra sesión y todas las demás desde el perfil sin perder la actual.

## 7. Limitaciones conocidas

- La IP es la del último uso, no la de cada petición; no hay historial de accesos.
- Detrás de un proxy hay que fijar `TRUSTED_PROXY_COUNT`; si no, todas las sesiones mostrarían la IP del proxy.
- Las sesiones abandonadas sin logout no caducan solas en la tabla; dejan de servir cuando caduca la cookie del navegador.
