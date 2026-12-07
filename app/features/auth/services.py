import os
import time

from flask import g, has_request_context, request, session
from flask_login import current_user, login_user
from splent_framework.configuration.configuration import uploads_folder_name
from splent_framework.services.BaseService import BaseService

from app.features.auth.models import RECOVERY_CODE_COUNT, RecoveryCode, User, UserSession
from app.features.auth.repositories import RecoveryCodeRepository, UserRepository, UserSessionRepository
from app.features.profile.models import UserProfile
from app.features.profile.repositories import UserProfileRepository

LOGIN_METHOD_TOTP = "totp"
LOGIN_METHOD_RECOVERY = "recovery"

# Login a medias: contraseña correcta y código 2FA aún sin introducir.
PENDING_LOGIN_SESSION_KEY = "pending_2fa_login"
# Tiempo para escribir el código tras la contraseña (s).
PENDING_LOGIN_MAX_AGE = 300
# Códigos erróneos permitidos antes de volver a pedir la contraseña.
PENDING_LOGIN_MAX_ATTEMPTS = 5

# Clave de la cookie de sesión de Flask con el token de la sesión en servidor.
SERVER_SESSION_KEY = "server_session_token"
# Atributo en flask.g para reutilizar en before_request la sesión cargada por user_loader.
REQUEST_ACTIVE_SESSION_KEY = "_active_user_session"


class AuthenticationService(BaseService):
    def __init__(self):
        super().__init__(UserRepository())
        self.user_profile_repository = UserProfileRepository()

    def authenticate(self, email, password) -> User | None:
        """Comprueba email y contraseña sin iniciar sesión.

        Solo es el primer factor: quien llame decide si puede iniciar sesión ya
        o si antes tiene que pedir el código 2FA (ver TwoFactorLoginService).
        """
        user = self.repository.get_by_email(email)
        if user is not None and user.check_password(password):
            return user
        return None

    def is_email_available(self, email: str) -> bool:
        return self.repository.get_by_email(email) is None

    def create_with_profile(self, **kwargs):
        try:
            email = kwargs.pop("email", None)
            password = kwargs.pop("password", None)
            name = kwargs.pop("name", None)
            surname = kwargs.pop("surname", None)

            if not email:
                raise ValueError("Email is required.")
            if not password:
                raise ValueError("Password is required.")
            if not name:
                raise ValueError("Name is required.")
            if not surname:
                raise ValueError("Surname is required.")

            user_data = {"email": email, "password": password}

            profile_data = {
                "name": name,
                "surname": surname,
            }

            user = self.create(commit=False, **user_data)
            profile_data["user_id"] = user.id
            self.user_profile_repository.create(**profile_data)
            self.repository.session.commit()
        except Exception as exc:
            self.repository.session.rollback()
            raise exc
        return user

    def get_authenticated_user(self) -> User | None:
        if current_user.is_authenticated:
            return current_user
        return None

    def get_authenticated_user_profile(self) -> UserProfile | None:
        if current_user.is_authenticated:
            return current_user.profile
        return None

    def temp_folder_by_user(self, user: User) -> str:
        return os.path.join(uploads_folder_name(), "temp", str(user.id))


class TwoFactorService(BaseService):
    """Operaciones sobre el secreto TOTP y los códigos de recuperación.

    Flujo previsto: start_setup() genera el secreto (2FA aún desactivado) para
    pintar el QR; enable() lo activa al confirmar un primer código y devuelve
    los códigos de recuperación en claro, que solo se enseñan esa vez.
    """

    def __init__(self):
        super().__init__(RecoveryCodeRepository())

    def _commit(self):
        try:
            self.repository.session.commit()
        except Exception:
            self.repository.session.rollback()
            raise

    def start_setup(self, user: User) -> str:
        """Genera un secreto nuevo sin activar el 2FA. Devuelve el secreto."""
        if user.two_factor_enabled:
            raise ValueError("Two-factor authentication is already enabled.")
        secret = user.generate_totp_secret()
        self._commit()
        return secret

    def enable(self, user: User, code: str) -> list[str] | None:
        """Activa el 2FA si el código es válido.

        Devuelve los códigos de recuperación en claro, o None si el código no
        es válido (y entonces no cambia nada).
        """
        if user.two_factor_enabled:
            raise ValueError("Two-factor authentication is already enabled.")
        if not user.totp_secret:
            raise ValueError("Call start_setup before enabling two-factor authentication.")
        if not user.verify_totp(code):
            return None
        user.two_factor_enabled = True
        plain_codes = self._replace_recovery_codes(user)
        # Invalida las demás sesiones (y sus cookies "remember me") emitidas
        # antes de activar el 2FA, manteniendo la sesión actual que acaba de
        # confirmar un código TOTP válido (DEC-010, WI-4.2).
        UserSessionService().revoke_others(user, commit=False)
        self._commit()
        return plain_codes

    def disable(self, user: User) -> None:
        """Desactiva el 2FA y borra el secreto y los códigos de recuperación."""
        user.two_factor_enabled = False
        user.totp_secret = None
        user.recovery_codes = []
        self._commit()

    def regenerate_recovery_codes(self, user: User) -> list[str]:
        """Invalida los códigos anteriores y devuelve los nuevos en claro."""
        if not user.two_factor_enabled:
            raise ValueError("Two-factor authentication is not enabled.")
        plain_codes = self._replace_recovery_codes(user)
        self._commit()
        return plain_codes

    def verify_totp(self, user: User, code: str) -> bool:
        return bool(user.two_factor_enabled) and user.verify_totp(code)

    def use_recovery_code(self, user: User, code: str) -> bool:
        """Consume un código de recuperación. True si era válido y no estaba usado."""
        if not user.two_factor_enabled or code is None or not RecoveryCode.normalize(code):
            return False
        recovery_code = self.repository.get_unused_by_user_and_hash(user.id, RecoveryCode.hash_code(code))
        if recovery_code is None:
            return False
        recovery_code.mark_used()
        self._commit()
        return True

    def verify_login_code(self, user: User, code: str) -> str | None:
        """Segundo factor del login: acepta un código TOTP o uno de recuperación.

        Devuelve "totp" o "recovery" según el que haya servido, o None si no es
        válido. El código de recuperación queda gastado al aceptarse.
        """
        if not user.two_factor_enabled:
            return None
        if user.verify_totp(code):
            return LOGIN_METHOD_TOTP
        if self.use_recovery_code(user, code):
            return LOGIN_METHOD_RECOVERY
        return None

    def remaining_recovery_codes(self, user: User) -> int:
        return len(self.repository.get_unused_by_user(user.id))

    def _replace_recovery_codes(self, user: User, count: int = RECOVERY_CODE_COUNT) -> list[str]:
        # delete-orphan en User.recovery_codes borra los anteriores al hacer commit.
        plain_codes = [RecoveryCode.generate_plain_code() for _ in range(count)]
        user.recovery_codes = [RecoveryCode.from_plain(code) for code in plain_codes]
        return plain_codes


class TwoFactorLoginService:
    """Login en dos pasos cuando el usuario tiene el 2FA activo.

    Tras la contraseña no se llama a login_user: se guarda en la sesión qué
    usuario está a medias y si marcó "remember me". login_user (y con él la
    cookie de "remember me") solo llega cuando el código es válido, así que
    ninguna ruta de login deja entrar sin el segundo factor.

    El login a medias caduca a los PENDING_LOGIN_MAX_AGE segundos y se descarta
    tras PENDING_LOGIN_MAX_ATTEMPTS códigos erróneos, con lo que hay que volver
    a escribir la contraseña. Con la sesión en una cookie firmada, quien guarde
    una cookie antigua puede reenviarla para reiniciar el contador, pero no
    alargar el plazo: el límite de tiempo es el que acota los intentos.
    """

    def __init__(self):
        self.user_repository = UserRepository()

    def start(self, user: User, remember: bool) -> None:
        session[PENDING_LOGIN_SESSION_KEY] = {
            "user_id": user.id,
            "remember": bool(remember),
            "started_at": time.time(),
            "attempts": 0,
        }

    def _pending(self) -> dict | None:
        pending = session.get(PENDING_LOGIN_SESSION_KEY)
        if not isinstance(pending, dict):
            return None
        started_at = pending.get("started_at")
        if not isinstance(started_at, (int, float)) or time.time() - started_at > PENDING_LOGIN_MAX_AGE:
            self.clear()
            return None
        return pending

    def pending_user(self) -> User | None:
        """Usuario que espera el segundo factor, o None si no hay o ha caducado."""
        pending = self._pending()
        if pending is None:
            return None
        user_id = pending.get("user_id")
        user = self.user_repository.get_by_id(user_id) if isinstance(user_id, int) else None
        if user is None or not user.two_factor_enabled:
            self.clear()
            return None
        return user

    def register_failed_attempt(self) -> bool:
        """Cuenta un código erróneo. False si se han agotado los intentos."""
        pending = self._pending()
        if pending is None:
            return False
        pending["attempts"] = int(pending.get("attempts", 0)) + 1
        if pending["attempts"] >= PENDING_LOGIN_MAX_ATTEMPTS:
            self.clear()
            return False
        session[PENDING_LOGIN_SESSION_KEY] = pending
        return True

    def complete(self, user: User) -> None:
        """Inicia la sesión del usuario respetando su elección de "remember me"."""
        pending = session.pop(PENDING_LOGIN_SESSION_KEY, None) or {}
        login_user(user, remember=bool(pending.get("remember", False)))

    def clear(self) -> None:
        session.pop(PENDING_LOGIN_SESSION_KEY, None)


class UserSessionService(BaseService):
    """Sesiones de usuario guardadas en el servidor (WI-4.1 / WI-4.2, #21, #22).

    Cada login crea una fila en ``user_session`` con la IP, el User-Agent, la
    hora de inicio y la de última actividad, y enlaza tanto la sesión de Flask
    como la cookie "remember me" a ese token (``<user_id>:<token>`` en
    ``session["_user_id"]``). Si la sesión se revoca o se borra, el cargador de
    Flask-Login y el middleware ``before_request`` rechazan el acceso de
    inmediato e invalidan también cualquier cookie "remember me" asociada.
    """

    def __init__(self):
        super().__init__(UserSessionRepository())

    def _commit(self):
        try:
            self.repository.session.commit()
        except Exception:
            self.repository.session.rollback()
            raise

    @staticmethod
    def _client_ip() -> str | None:
        # Detrás de un proxy, remote_addr es la IP del proxy salvo que la app
        # aplique ProxyFix (TRUSTED_PROXY_COUNT, ver app/__init__.py).
        return request.remote_addr

    @staticmethod
    def _client_user_agent() -> str | None:
        return request.headers.get("User-Agent")

    def start(self, user: User) -> UserSession:
        """Registra una sesión nueva para el usuario y guarda su token en la cookie.

        Si la cookie ya llevaba una sesión activa de ese usuario (otro login sin
        logout entremedias), esa se da por terminada sin tocar sesiones
        revocadas ni ajenas. También guarda ``<user_id>:<token>`` en
        ``_user_id`` para que la cookie "remember me" que emite Flask-Login
        quede vinculada a esta sesión concreta.
        """
        self._delete_active_by_token(session.pop(SERVER_SESSION_KEY, None), user=user)
        token = UserSession.generate_token()
        user_session = UserSession.from_token(
            token,
            user_id=user.id,
            ip_address=UserSession.clean_ip(self._client_ip()),
            user_agent=UserSession.clean_user_agent(self._client_user_agent()),
        )
        self.repository.session.add(user_session)
        self._commit()
        session[SERVER_SESSION_KEY] = token
        session["_user_id"] = UserSession.make_login_id(user.id, token)
        return user_session

    def current(self, user: User) -> UserSession | None:
        """Sesión activa en servidor de la petición actual, si pertenece a ``user``."""
        token = session.get(SERVER_SESSION_KEY)
        if not token:
            return None
        cached = g.pop(REQUEST_ACTIVE_SESSION_KEY, None) if has_request_context() else None
        if (
            cached is not None
            and cached in self.repository.session
            and cached.user_id == user.id
            and cached.is_active
            and cached.token_hash == UserSession.hash_token(token)
        ):
            return cached
        user_session = self.repository.get_active_by_token(token)
        if user_session is None or user_session.user_id != user.id:
            return None
        return user_session

    def validate_login_id(self, raw_id: str | None) -> tuple[User, UserSession, str] | None:
        """Valida ``<user_id>:<token>`` contra una sesión activa en servidor.

        Devuelve ``(user, user_session, token)`` si la sesión existe, pertenece
        al usuario, no está revocada y el usuario está activo; en caso
        contrario devuelve ``None``.
        """
        parsed = UserSession.parse_login_id(raw_id)
        if parsed is None:
            return None
        user_id, token = parsed
        user_session = self.repository.get_active_by_token(token, load_user=True)
        if user_session is None or user_session.user_id != user_id:
            return None
        user = user_session.user
        if user is None or not user.is_active:
            return None
        return user, user_session, token

    def track_request(self, user: User) -> UserSession | None:
        """Actualiza la última actividad de la sesión activa de la petición.

        Si la sesión ya no existe o ha sido revocada, no registra una nueva y
        devuelve ``None`` para que el middleware cierre el acceso de inmediato.
        """
        user_session = self.current(user)
        if user_session is None:
            return None
        user_session.touch(ip_address=self._client_ip())
        self._commit()
        if has_request_context():
            setattr(g, REQUEST_ACTIVE_SESSION_KEY, user_session)
        return user_session

    def revoke(self, user_session: UserSession, *, commit: bool = True) -> None:
        """Marca como revocada una sesión concreta."""
        user_session.revoke()
        if commit:
            self._commit()

    def revoke_by_id(self, user: User, session_id: int) -> bool:
        """Revoca una sesión de ``user`` por id. False si no existe o ya estaba revocada."""
        user_session = self.repository.get_by_id_and_user(session_id, user.id)
        if user_session is None or user_session.is_revoked:
            return False
        user_session.revoke()
        self._commit()
        return True

    def revoke_all(self, user: User, *, exclude_token: str | None = None, commit: bool = True) -> int:
        """Revoca todas las sesiones activas de ``user``, salvo ``exclude_token`` si se indica."""
        exclude_hash = UserSession.hash_token(exclude_token) if exclude_token else None
        revoked = 0
        for user_session in self.repository.get_by_user(user.id):
            if exclude_hash and user_session.token_hash == exclude_hash:
                continue
            user_session.revoke()
            revoked += 1
        if revoked and commit:
            self._commit()
        return revoked

    def revoke_others(self, user: User, *, commit: bool = True) -> int:
        """Revoca todas las sesiones activas de ``user`` excepto la de la petición actual."""
        current_token = session.get(SERVER_SESSION_KEY) if has_request_context() else None
        return self.revoke_all(user, exclude_token=current_token, commit=commit)

    def end(self, user: User | None = None) -> None:
        """Termina la sesión activa de la petición actual (logout).

        Nunca borra físicamente una sesión ya revocada ni una que pertenezca a
        otro usuario cuando se indica ``user``.
        """
        self._delete_active_by_token(session.pop(SERVER_SESSION_KEY, None), user=user)

    def get_by_user(self, user: User, *, include_revoked: bool = False) -> list[UserSession]:
        return self.repository.get_by_user(user.id, include_revoked=include_revoked)

    def _delete_active_by_token(self, token: str | None, *, user: User | None = None) -> None:
        user_session = self.repository.get_active_by_token(token)
        if user_session is None:
            return
        if user is not None and user_session.user_id != user.id:
            return
        self.repository.session.delete(user_session)
        self._commit()
