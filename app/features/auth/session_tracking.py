"""Registro de las sesiones en servidor a lo largo de la petición (WI-4.1, #21).

- ``user_logged_in`` (Flask-Login la emite dentro de ``login_user``): crea la
  sesión en servidor. Cubre el login sin 2FA, el login con 2FA y el registro.
- ``before_request``: con un usuario autenticado, actualiza la última actividad
  y la IP de su sesión, o la crea si la cookie no tenía una (sesión restaurada
  con "remember me" o abierta antes de que existiera la tabla).
- ``user_logged_out``: borra la sesión en servidor.

Un fallo de la base de datos aquí se registra en el log y no corta la
petición: perder una actualización de la última actividad es preferible a
devolver un 500 en cualquier página.
"""

import logging

from flask import Flask, request
from flask_login import current_user, user_logged_in, user_logged_out

from app.features.auth.services import UserSessionService

logger = logging.getLogger(__name__)

# Endpoints que solo sirven ficheros estáticos: no cuentan como actividad y
# así una página no genera una escritura por cada script o imagen que carga.
_ASSET_ENDPOINT_SUFFIXES = (".assets", ".static")


def _is_asset_request() -> bool:
    endpoint = request.endpoint or ""
    return endpoint == "static" or endpoint.endswith(_ASSET_ENDPOINT_SUFFIXES)


def on_user_logged_in(sender, user, **extra) -> None:
    try:
        UserSessionService().start(user)
    except Exception:
        logger.exception("Could not register the server-side session of user %s", getattr(user, "id", None))


def on_user_logged_out(sender, user, **extra) -> None:
    try:
        UserSessionService().end()
    except Exception:
        logger.exception("Could not end the server-side session of user %s", getattr(user, "id", None))


def track_session_activity() -> None:
    if _is_asset_request() or not current_user.is_authenticated:
        return
    try:
        UserSessionService().track_request(current_user._get_current_object())
    except Exception:
        logger.exception("Could not update the server-side session of user %s", current_user.get_id())


def init_session_tracking(app: Flask) -> None:
    # blinker guarda una sola conexión por receptor, así que crear la app varias
    # veces (como hacen las pruebas) no duplica los registros.
    user_logged_in.connect(on_user_logged_in)
    user_logged_out.connect(on_user_logged_out)
    app.before_request(track_session_activity)
