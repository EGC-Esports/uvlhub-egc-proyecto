# WI-3: autenticación en dos pasos (2FA con TOTP)

- **Work Item:** `#3` (`Two-factor authentication` / issue `#200` del repositorio original), dificultad alta.
- **Sub-issues:** `#18` (`WI-3.1`, modelo de datos), `#19` (`WI-3.2`, activación y desactivación en el perfil con QR) y `#20` (`WI-3.3`, login con verificación TOTP y códigos de recuperación). Las tres están integradas en `trunk`.
- **Decisiones asociadas:** [DEC-010](../diario/decisiones/DEC-010-login-con-segundo-factor.md) (login en dos pasos) y [DEC-012](../diario/decisiones/DEC-012-revocacion-sesiones-y-remember-me.md) (revocación de sesiones al activar el 2FA).

## Objetivo

Un usuario puede proteger su cuenta con un segundo factor: además de la contraseña, un código de 6 dígitos que genera una app de autenticación (Google Authenticator, Authy…) según el estándar TOTP (RFC 6238). Si pierde el dispositivo, entra con uno de los diez códigos de recuperación de un solo uso que se le enseñan al activar el 2FA.

## 1. Componentes

| Capa | Dónde | Qué hace |
| --- | --- | --- |
| Modelo | `app/features/auth/models.py` · `User` | Columnas `totp_secret` (cifrada) y `two_factor_enabled`. Métodos `generate_totp_secret`, `get_totp_uri` (URI `otpauth://` con emisor `Esports-hub`) y `verify_totp` |
| Modelo | `app/features/auth/models.py` · `RecoveryCode` | Código de recuperación: `user_id`, `code_hash` (SHA-256), `used_at`, `created_at` |
| Cifrado | `app/features/auth/encryption.py` | Tipo `EncryptedString` que cifra el secreto TOTP con Fernet al escribir y lo descifra al leer |
| Servicio | `app/features/auth/services.py` · `TwoFactorService` | Activar, desactivar, regenerar códigos y validar el segundo factor del login |
| Servicio | `app/features/auth/services.py` · `TwoFactorLoginService` | Estado del login a medias guardado en la sesión de Flask |
| Rutas | `app/features/profile/routes.py` | `/profile/2fa/setup`, `/profile/2fa/cancel`, `/profile/2fa/enable` y `/profile/2fa/disable` |
| Rutas | `app/features/auth/routes.py` | `/login` y `/login/2fa` |
| QR | `app/features/profile/qr.py` | `generate_qr_data_uri`: dibuja el QR en memoria con `qrcode` y lo devuelve como `data:` URI, sin escribir ficheros |
| Migración | `migrations/versions/002.py` | Añade `totp_secret` y `two_factor_enabled` a `user` y crea la tabla `recovery_code` |

## 2. Modelo de datos (`WI-3.1`, #18)

- **`user.totp_secret`:** secreto en base32 generado con `pyotp.random_base32()`. Solo cuenta cuando `two_factor_enabled` es `True`, es decir, después de confirmar un primer código válido.
- **Cifrado en reposo:** con el secreto en claro, una copia de la base de datos bastaría para generar los códigos de cualquier usuario. La columna guarda un token Fernet (AES-128-CBC + HMAC-SHA256). La clave sale de `TOTP_ENCRYPTION_KEY` (admite varias, separadas por comas, para rotarlas) o, si no está definida, se deriva de `SECRET_KEY` con HKDF. Si un secreto no se puede descifrar, `decrypt_secret` devuelve `None` y lo registra en el log: el usuario no puede validar TOTP, pero sí entrar con un código de recuperación mientras se corrige la clave.
- **`recovery_code`:** solo se guarda el SHA-256 del código normalizado (minúsculas, sin espacios ni guiones). Cada código tiene 16 caracteres de un alfabeto de 31 sin caracteres confusos (`0/o`, `1/l/i`), unos 79 bits de entropía, así que basta un hash rápido y el código se puede buscar por su hash. La comparación usa `hmac.compare_digest`.
- **Ventana de validez:** `TOTP_VALID_WINDOW = 1` acepta el código del paso anterior y del siguiente (±30 s) por desfase de reloj.

## 3. Activación y desactivación en el perfil (`WI-3.2`, #19)

```text
[2FA desactivado] --POST /profile/2fa/setup--> [pendiente: hay secreto, 2FA off]
[pendiente] --POST /profile/2fa/enable + código válido--> [2FA activo] + 10 códigos de recuperación
[pendiente] --POST /profile/2fa/cancel--> [2FA desactivado] (se borra el secreto)
[2FA activo] --POST /profile/2fa/disable + código TOTP válido--> [2FA desactivado]
```

1. **Setup:** `TwoFactorService.start_setup` genera el secreto sin activar nada. La página de perfil muestra el QR y el secreto para escribirlo a mano.
2. **Enable:** `TwoFactorService.enable` comprueba el código. Si es válido, activa el 2FA, crea diez códigos de recuperación (sustituyendo los anteriores gracias a `delete-orphan`) y **revoca las demás sesiones del usuario**, incluidas sus cookies "remember me", con `UserSessionService.revoke_others` ([DEC-012](../diario/decisiones/DEC-012-revocacion-sesiones-y-remember-me.md)). Los códigos en claro se enseñan una sola vez.
3. **Disable:** pide un código TOTP actual y borra el secreto y los códigos.
4. **Caché:** la respuesta del perfil lleva `Cache-Control: no-store` para que ni el navegador ni un proxy guarden el secreto o los códigos.
5. **CSRF:** todos los formularios del 2FA llevan token CSRF; si falta, la ruta responde `400`.

## 4. Login en dos pasos (`WI-3.3`, #20)

El punto delicado es la cookie "remember me": Flask-Login la crea dentro de `login_user`, y con ella se vuelve a entrar sin pasar por el formulario. Por eso `login_user` **no se llama hasta validar el segundo factor** ([DEC-010](../diario/decisiones/DEC-010-login-con-segundo-factor.md)).

```text
POST /login (email + contraseña)
  ├─ credenciales incorrectas → error en el formulario
  ├─ usuario sin 2FA → login_user(remember = casilla) → /
  └─ usuario con 2FA → TwoFactorLoginService.start() → /login/2fa
                         session["pending_2fa_login"] = {user_id, remember, started_at, attempts}
POST /login/2fa (código TOTP o de recuperación)
  ├─ válido → TwoFactorLoginService.complete() → login_user(remember)
  │            (con código de recuperación: se marca como usado y se redirige al perfil con los que quedan)
  └─ no válido → +1 intento; al 5.º, o pasados 5 minutos, vuelta a /login
```

- `AuthenticationService.authenticate` solo comprueba email y contraseña; no inicia sesión.
- `/login/2fa` tiene un único campo que acepta los dos tipos de código (`TwoFactorService.verify_login_code`).
- El login a medias caduca a los **300 segundos** (`PENDING_LOGIN_MAX_AGE`) y se descarta tras **5 códigos erróneos** (`PENDING_LOGIN_MAX_ATTEMPTS`), al hacer logout o si el usuario desactiva el 2FA entretanto.
- Desde esta tarea se respeta la casilla "Remember me" también para los usuarios sin 2FA (uvlhub recordaba siempre a todos).

## 5. Relación con la gestión de sesiones (`WI-4`)

Los dos puntos donde se llama a `login_user` (login sin 2FA y `TwoFactorLoginService.complete`) emiten la señal `user_logged_in`, que registra la sesión en el servidor. Así, una sesión iniciada con 2FA aparece en la lista de sesiones del perfil como cualquier otra. Ver [WI-4](wi-4-gestion-sesiones.md).

## 6. Pruebas

- `app/features/auth/tests/test_encryption.py`: cifrado, rotación de claves y secretos ilegibles.
- `app/features/auth/tests/test_service.py` y `test_repository.py`: `TwoFactorService` y los códigos de recuperación.
- `app/features/auth/tests/test_two_factor_login.py`: flujo completo del login en dos pasos, caducidad e intentos.
- `app/features/profile/tests/test_two_factor.py`: activación, cancelación y desactivación desde el perfil.
- `app/features/auth/tests/test_selenium.py` y `app/features/profile/tests/test_selenium.py`: interfaz.

## 7. Limitaciones conocidas

- Un código TOTP se puede reutilizar dentro de su ventana de ±30 s. Impedirlo exigiría guardar el último paso usado por usuario (columna y migración nuevas).
- La sesión de Flask es una cookie firmada: reenviar una cookie antigua reinicia el contador de intentos, pero no amplía el plazo de 5 minutos, que es el que acota de verdad los intentos.
- Cambiar `SECRET_KEY` sin haber definido `TOTP_ENCRYPTION_KEY` deja ilegibles los secretos existentes. En producción se define `TOTP_ENCRYPTION_KEY` (`.env.docker.production.example`).
