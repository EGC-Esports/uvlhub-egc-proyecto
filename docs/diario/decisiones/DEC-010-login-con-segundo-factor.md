# DEC-010: Login en dos pasos con el 2FA activo

- **Fecha:** 2 de diciembre de 2026
- **Estado:** aceptada
- **Participantes:** Pedro José Payán Aguilera (@ThePayan)
- **Relacionado con:** issue #20 (`WI-3.3` / `WI200-3`), issue padre #3 (`Two-factor authentication`), issues #18 y #19 (`WI-3.1` y `WI-3.2`), issues #21 y #22 (`WI-4.1` y `WI-4.2`)

## Contexto

Con #18 y #19 un usuario ya puede activar el 2FA desde su perfil, pero el login seguía entrando solo con la contraseña. La issue #20 pide que, con el 2FA activo, todas las rutas de login (incluido "remember me") pidan el segundo factor, que se acepten códigos TOTP y códigos de recuperación, y que estos últimos solo sirvan una vez.

El punto delicado es "remember me". Flask-Login crea la cookie `remember_token` dentro de `login_user`, y esa cookie vuelve a abrir la sesión sin pasar por el formulario. Si se llama a `login_user` tras la contraseña y luego se pide el código, la cookie ya existe y el segundo factor se puede saltar cerrando la pestaña.

Además, el login de uvlhub llamaba siempre a `login_user(user, remember=True)`: ignoraba la casilla "Remember me" y recordaba a todos los usuarios.  

## Opciones consideradas

1. **Iniciar sesión tras la contraseña y bloquear las demás rutas hasta validar el código** (un `before_request` que redirija a `/login/2fa` mientras falte el segundo factor):
   - Ventajas: no cambia el flujo de `login_user`.
   - Inconvenientes: la sesión y la cookie "remember me" existen antes del segundo factor; cualquier ruta que se olvide en el filtro queda abierta, y el middleware de sesiones de WI-4 tendría que convivir con él.
2. **No llamar a `login_user` hasta validar el código, y guardar en la sesión el login a medias:**
   - Ventajas: hasta que el código es válido no hay sesión autenticada ni cookie, así que ninguna ruta, presente o futura, deja entrar sin el segundo factor.
   - Inconvenientes: hay que guardar en la sesión quién está a medias y qué marcó en "remember me", y limitar ese estado para que no sirva para probar códigos sin fin.
3. **Pedir contraseña y código en el mismo formulario:**
   - Ventajas: un único paso.
   - Inconvenientes: todos los usuarios ven un campo que solo usan los que tienen 2FA, y cambia el formulario de login que usan las pruebas y el resto de features.

## Decisión

Se adopta la **opción 2**:

- `AuthenticationService.authenticate` solo comprueba email y contraseña; sustituye a `login`, que iniciaba sesión directamente y permitía saltarse el 2FA si alguien lo reutilizaba.
- Si el usuario tiene el 2FA activo, `TwoFactorLoginService.start` guarda en la sesión (`pending_2fa_login`) su id, si marcó "remember me", la hora y los intentos fallidos, y la ruta redirige a `/login/2fa`.
- `/login/2fa` tiene **un único campo** que acepta el código TOTP o uno de recuperación (`TwoFactorService.verify_login_code`). El código de recuperación queda marcado como usado al aceptarse, y en ese caso se redirige al perfil con un aviso de cuántos quedan.
- `login_user` solo se llama en `TwoFactorLoginService.complete`, con el valor de "remember me" que eligió el usuario. Desde ahora **se respeta la casilla** también para usuarios sin 2FA.
- El login a medias **caduca a los 5 minutos** y se descarta tras **5 códigos erróneos**; en ambos casos hay que volver a escribir la contraseña. También se descarta al hacer logout o si el usuario desactiva el 2FA entretanto.

## Consecuencias

- Ninguna ruta puede abrir una sesión con solo la contraseña de un usuario con 2FA, y la cookie "remember me" solo aparece después del segundo factor.
- Cambia el comportamiento para los usuarios sin 2FA: quien no marque "Remember me" ya no queda recordado al cerrar el navegador. El registro (`/signup/`) sigue recordando al usuario como antes.
- Hay dos puntos donde se inicia sesión: el login sin 2FA en `routes.py` y `TwoFactorLoginService.complete`. **#21 (`WI-4.1`)** debe registrar la sesión en los dos si captura sus metadatos al iniciarla.
- La sesión de Flask es una cookie firmada: quien guarde una cookie antigua puede reenviarla para reiniciar el contador de intentos, pero no alargar el plazo de 5 minutos, que es lo que acota de verdad los intentos.
- Quedan fuera de esta decisión y pendientes:
  - **Reutilización de un código TOTP** dentro de su ventana de ±30 s. Impedirla exige guardar el último paso usado por usuario (columna nueva y migración).
  - **Cookies "remember me" emitidas antes de activar el 2FA**, que siguen siendo válidas. Su revocación corresponde a **#22 (`WI-4.2`)**.
- Pruebas: servicio (`test_service.py`), integración del flujo completo (`test_two_factor_login.py`) e interfaz con Selenium (`test_selenium.py`), todas en `app/features/auth/tests/`.
