"""Registro y revocación de las sesiones en servidor a lo largo de la petición (WI-4.1 / WI-4.2, #21, #22).

- ``user_logged_in`` (Flask-Login la emite dentro de ``login_user``): crea la
  sesión en servidor y vincula ``_user_id`` al token (``<user_id>:<token>``)
  para que tanto la cookie de sesión como la de "remember me" queden atadas a
  esa sesión concreta.
- ``load_user_from_session`` (``@login_manager.user_loader``): solo carga el
  usuario si la sesión en servidor existe y sigue activa. Si fue revocada o
  eliminada (o si llega una cookie antigua sin token), limpia la sesión y la
  cookie "remember me" y devuelve ``None`` para rechazar el acceso al instante.
- ``before_request``: con un usuario autenticado, actualiza la última actividad
  y la IP de su sesión; si la sesión ya no es válida, cierra la sesión con
  ``logout_user()``. Omite estáticos y la propia ruta de logout.
- ``user_logged_out``: borra la sesión en servidor.

Un fallo puntual de la base de datos al actualizar la actividad se registra en
el log y no corta la petición: perder una marca de tiempo es preferible a
devolver un 500 en cualquier página.
"""

import logging

from flask import Flask, g, request, session
from flask_login import current_user, logout_user, user_logged_in, user_logged_out

from app.features.auth.services import REQUEST_ACTIVE_SESSION_KEY, SERVER_SESSION_KEY, UserSessionService

logger = logging.getLogger(__name__)

# Endpoints que solo sirven ficheros estáticos: no cuentan como actividad y
# así una página no genera una escritura por cada script o imagen que carga.
_ASSET_ENDPOINT_SUFFIXES = (".assets", ".static")
_LOGOUT_ENDPOINT = "auth.logout"
_SESSION_KEYS_TO_CLEAR = ("_user_id", "_fresh", "_id", "_remember_seconds", SERVER_SESSION_KEY)


def _is_asset_request() -> bool:
    endpoint = request.endpoint or ""
    return endpoint == "static" or endpoint.endswith(_ASSET_ENDPOINT_SUFFIXES)


def _is_logout_request() -> bool:
    return request.endpoint == _LOGOUT_ENDPOINT


def _clear_invalid_login_session() -> None:
    """Limpia la cookie de sesión y ordena borrar la cookie 'remember me'."""
    for key in _SESSION_KEYS_TO_CLEAR:
        session.pop(key, None)
    session["_remember"] = "clear"


def load_user_from_session(raw_id: str):
    """Cargador de Flask-Login: rechaza sesiones revocadas, borradas o sin token."""
    g.pop(REQUEST_ACTIVE_SESSION_KEY, None)
    result = UserSessionService().validate_login_id(raw_id)
    if result is None:
        _clear_invalid_login_session()
        return None
    user, user_session, token = result
    # Si Flask-Login restauró la sesión desde "remember me", repone el token en
    # la sesión de Flask para seguir usando exactamente la misma fila.
    if session.get(SERVER_SESSION_KEY) != token:
        session[SERVER_SESSION_KEY] = token
    # Guarda la fila ya cargada para reutilizarla en track_request sin otra SELECT.
    setattr(g, REQUEST_ACTIVE_SESSION_KEY, user_session)
    return user


def on_user_logged_in(sender, user, **extra) -> None:
    try:
        UserSessionService().start(user)
    except Exception:
        logger.exception("Could not register the server-side session of user %s", getattr(user, "id", None))


def on_user_logged_out(sender, user, **extra) -> None:
    g.pop(REQUEST_ACTIVE_SESSION_KEY, None)
    if not getattr(user, "is_authenticated", False):
        session.pop(SERVER_SESSION_KEY, None)
        return
    try:
        UserSessionService().end(user=user)
    except Exception:
        logger.exception("Could not end the server-side session of user %s", getattr(user, "id", None))


def track_session_activity() -> None:
    if _is_asset_request() or _is_logout_request() or not current_user.is_authenticated:
        return
    try:
        active = UserSessionService().track_request(current_user._get_current_object())
    except Exception:
        logger.exception("Could not update the server-side session of user %s", current_user.get_id())
        return
    if active is None:
        logout_user()


def init_session_tracking(app: Flask) -> None:
    # blinker guarda una sola conexión por receptor, así que crear la app varias
    # veces (como hacen las pruebas) no duplica los registros.
    user_logged_in.connect(on_user_logged_in)
    user_logged_out.connect(on_user_logged_out)
    app.before_request(track_session_activity)
