# DEC-011: Sesiones de usuario guardadas en el servidor

- **Fecha:** 3 de diciembre de 2026
- **Estado:** propuesta (pendiente de aprobación del equipo)
- **Participantes:** David Lozano Acosta
- **Relacionado con:** issue #21 (`WI-4.1` / `WI202-1`), issue padre #4 (`Active session management`), issue #22 (`WI-4.2`), [DEC-010](DEC-010-login-con-segundo-factor.md)

## Contexto

La issue #21 pide guardar cada sesión en el servidor con su IP, su dispositivo o navegador, la fecha de inicio y la de última actividad, y actualizar la última actividad en cada petición. Es la base de #4: las siguientes sub-issues tienen que poder listar las sesiones de un usuario y cerrarlas.

Hasta ahora la sesión de uvlhub era solo la cookie firmada de Flask. El servidor no sabía qué sesiones había abiertas, así que no podía enseñarlas ni cerrarlas. La issue deja dos caminos: una tabla propia en la base de datos o Flask-Session.

Hay además tres condicionantes:

- **Varias formas de iniciar sesión.** Según DEC-010, se inicia sesión en el login sin 2FA, en `TwoFactorLoginService.complete` y en el registro. Las tres tienen que quedar registradas.
- **La cookie "remember me".** Vuelve a abrir la sesión sin pasar por ningún formulario, así que también hay que registrar esa sesión.
- **Los proxies.** En docker la aplicación está detrás de nginx, y en Render detrás de su balanceador. Así, `request.remote_addr` es la IP del proxy y no la del usuario.

## Opciones consideradas

1. **Flask-Session con backend SQLAlchemy:**
   - Ventajas: la sesión entera pasa al servidor y la cookie solo lleva un identificador. Además, ya está en `requirements.txt`.
   - Inconvenientes:
     - Guarda el contenido serializado de la sesión, no columnas. Para tener IP, dispositivo y última actividad haría falta otra tabla de todos modos.
     - Su tabla tiene una fila por visitante, aunque no haya iniciado sesión.
     - Cambia cómo funciona la sesión en toda la aplicación, incluido el login a medias de DEC-010, que está pensado para una cookie firmada.
     - Requiere configuración (`SESSION_TYPE`) que splent_framework deja expresamente a otra feature.
2. **Tabla propia `user_session` junto a la cookie firmada de Flask:**
   - Ventajas:
     - Solo hay filas para sesiones iniciadas, con las columnas que piden #21 y las siguientes sub-issues.
     - La cookie de Flask sigue funcionando igual, y solo lleva un token más.
     - Es fácil de consultar y de borrar por usuario.
   - Inconvenientes: hay que enlazar la fila con la cookie, y engancharse al login, al logout y a cada petición.
3. **Guardar los metadatos en la propia cookie:**
   - Ventajas: no hace falta base de datos.
   - Inconvenientes: el servidor sigue sin ver las sesiones de un usuario, que es justo lo que necesita #4.

## Decisión

Se adopta la **opción 2**:

- **Modelo.** `UserSession`, en la tabla `user_session` de la feature `auth` (migración `003`), tiene estas columnas:
  - `user_id`, con borrado en cascada.
  - `token_hash`.
  - `ip_address`.
  - `user_agent`, recortado a 512 caracteres.
  - `created_at` y `last_activity_at`.
- **Enlace con la cookie.** La cookie de Flask lleva un token aleatorio (`server_session_token`). En la tabla solo se guarda su **SHA-256**, como con los códigos de recuperación de DEC-010: quien lea la base de datos no puede presentarse con él.
- **Enganche con Flask-Login** (en `session_tracking.py`, no en las rutas):
  - La señal `user_logged_in` crea la sesión. Cubre las tres formas de iniciar sesión sin tocarlas, y en el login con 2FA solo se registra tras el código válido.
  - En cada petición autenticada, un `before_request` actualiza `last_activity_at` y la IP. Si la cookie no trae una sesión registrada del usuario, crea una. Es el caso de una sesión restaurada con "remember me" o abierta antes de esta tabla.
  - La señal `user_logged_out` borra la sesión de ese dispositivo y no toca las demás.
- **Peticiones de estáticos.** Las del endpoint `static` y las rutas `<feature>.assets` **no cuentan como actividad**. Así, una página no provoca una escritura por cada script o imagen que carga.
- **Fallos de la base de datos.** Un fallo al registrar la sesión se anota en el log y **no corta la petición**.
- **IP guardada.** `ip_address` es la **última** IP desde la que se ha usado la sesión. El dispositivo se deduce del User-Agent con unas reglas propias (`user_agent.py`): navegador, sistema operativo y tipo de dispositivo. Werkzeug ya no lo interpreta desde la versión 2.1, y no se añade una dependencia solo para esto.
- **Proxies.** Para tener la IP real, se añade la variable **`TRUSTED_PROXY_COUNT`**, que aplica `ProxyFix` de Werkzeug solo a `X-Forwarded-For`. Por defecto está desactivada: confiar en esa cabecera sin un proxy que la sobrescriba dejaría a cualquier cliente elegir la IP que se guarda.

## Consecuencias

- El servidor ya conoce las sesiones abiertas de cada usuario (`UserSessionService.get_by_user`), con su dispositivo, IP y última actividad. Es lo que necesitan las siguientes sub-issues de #4 para listarlas.
- Cada petición autenticada hace una escritura en la base de datos, que es lo que pide el criterio de aceptación. Si llega a pesar, se puede espaciar la actualización (por ejemplo, una vez por minuto) sin cambiar el modelo.
- Hasta que se configure `TRUSTED_PROXY_COUNT=1` en docker y en Render, las sesiones guardarán la IP del proxy. Configurarlo es tarea de despliegue, pendiente.
- Quedan fuera de esta decisión y pendientes:
  - **Revocar sesiones (#22, `WI-4.2`).** Ahora, si se borra la fila de una sesión cuya cookie sigue siendo válida, en la siguiente petición se registra otra. Para que cerrar una sesión remota funcione, #22 tiene que cambiar ese caso para que cierre la sesión (`logout_user`). También tiene que invalidar las cookies "remember me" pendientes desde DEC-010.
  - **Caducidad y limpieza de sesiones abandonadas.** Una sesión cuyo navegador se cierra sin hacer logout se queda en la tabla con su última actividad.
- Pruebas: `app/features/auth/tests/test_user_sessions.py` cubre:
  - la lectura del User-Agent y el modelo;
  - `TRUSTED_PROXY_COUNT`;
  - el repositorio y el servicio;
  - el flujo HTTP: login con y sin 2FA, registro, actualización en cada petición, varios dispositivos, logout, "remember me" y fallos de la base de datos.
