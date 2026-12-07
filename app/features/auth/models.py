import hashlib
import hmac
import secrets
from datetime import datetime, timezone

import pyotp
from flask_login import UserMixin
from sqlalchemy import false
from sqlalchemy import inspect as sa_inspect
from werkzeug.security import check_password_hash, generate_password_hash

from app import db
from app.features.auth.encryption import EncryptedString
from app.features.auth.user_agent import DeviceInfo, parse_user_agent

# Nombre que muestran las apps de autenticación (Google Authenticator, Authy...).
TOTP_ISSUER = "Esports-hub"
# Códigos válidos un paso antes y uno después del actual (±30 s) por desfase de reloj.
TOTP_VALID_WINDOW = 1

RECOVERY_CODE_COUNT = 10
# 16 caracteres de un alfabeto de 31 son ~79 bits aleatorios: con esa entropía
# basta un SHA-256 (no hace falta un hash lento como el de las contraseñas, que
# tarda ~0,7 s por comprobación) y el código se puede buscar por su hash.
RECOVERY_CODE_LENGTH = 16
RECOVERY_CODE_GROUP = 4
# Sin caracteres que se confunden al copiarlos a mano (0/o, 1/l/i).
RECOVERY_CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"

# Sesiones en servidor (WI-4.1 / WI-4.2). 45 caracteres caben en una IPv6 con
# IPv4 embebida; el User-Agent se recorta a la longitud de la columna.
SESSION_IP_MAX_LENGTH = 45
SESSION_USER_AGENT_MAX_LENGTH = 512
SESSION_LOGIN_ID_SEPARATOR = ":"


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)

    email = db.Column(db.String(256), unique=True, nullable=False)
    password = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    # Secreto TOTP en base32. Se genera al empezar a configurar el 2FA y solo
    # cuenta cuando two_factor_enabled es True (tras confirmar un primer código).
    # En la base de datos se guarda cifrado (ver encryption.py); el atributo
    # siempre tiene el valor en claro.
    totp_secret = db.Column(EncryptedString(255), nullable=True)
    two_factor_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=false())

    data_sets = db.relationship("BaseDataset", backref="user", lazy=True)
    cart_datasets = db.relationship(
        "BaseDataset",
        secondary="shopping_cart",
        back_populates="cart_users",
        viewonly=True,
    )
    shopping_cart_items = db.relationship(
        "CarroCompra",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    profile = db.relationship("UserProfile", backref="user", uselist=False)
    recovery_codes = db.relationship(
        "RecoveryCode",
        backref="user",
        lazy=True,
        cascade="all, delete-orphan",
    )
    server_sessions = db.relationship(
        "UserSession",
        back_populates="user",
        lazy=True,
        cascade="all, delete-orphan",
    )

    def __init__(self, **kwargs):
        super(User, self).__init__(**kwargs)
        if "password" in kwargs:
            self.set_password(kwargs["password"])

    def __repr__(self):
        return f"<User {self.email}>"

    def set_password(self, password):
        self.password = generate_password_hash(password)
        state = sa_inspect(self)
        if state.persistent or state.detached:
            from app.features.auth.services import UserSessionService  # Se evita importación circular con service

            UserSessionService().revoke_others(self, commit=False)

    def check_password(self, password):
        return check_password_hash(self.password, password)

    def temp_folder(self) -> str:
        from app.features.auth.services import AuthenticationService

        return AuthenticationService().temp_folder_by_user(self)

    # --- 2FA (TOTP) ---------------------------------------------------------

    def generate_totp_secret(self) -> str:
        """Genera un secreto nuevo y lo guarda en el usuario (sin hacer commit)."""
        self.totp_secret = pyotp.random_base32()
        return self.totp_secret

    def get_totp_uri(self, issuer: str = TOTP_ISSUER) -> str:
        """URI otpauth:// que se codifica en el QR para dar de alta la cuenta."""
        if not self.totp_secret:
            raise ValueError("The user has no TOTP secret.")
        return pyotp.TOTP(self.totp_secret).provisioning_uri(name=self.email, issuer_name=issuer)

    def verify_totp(self, code) -> bool:
        """Comprueba un código de 6 dígitos contra el secreto del usuario."""
        if not self.totp_secret or code is None:
            return False
        code = str(code).replace(" ", "").strip()
        if not code.isdigit():
            return False
        return pyotp.TOTP(self.totp_secret).verify(code, valid_window=TOTP_VALID_WINDOW)

    def unused_recovery_codes(self) -> list["RecoveryCode"]:
        return [rc for rc in self.recovery_codes if not rc.is_used]


class RecoveryCode(db.Model):
    """Código de un solo uso para entrar si se pierde el dispositivo TOTP.

    Solo se guarda el hash: el código en claro se enseña una única vez al
    generarlo.
    """

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    # SHA-256 en hexadecimal del código normalizado.
    code_hash = db.Column(db.String(64), nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f"<RecoveryCode {self.id} user={self.user_id} used={self.is_used}>"

    @staticmethod
    def normalize(code) -> str:
        """Ignora mayúsculas, espacios y guiones al comparar."""
        return "".join(ch for ch in str(code).lower() if ch.isalnum())

    @staticmethod
    def hash_code(code) -> str:
        return hashlib.sha256(RecoveryCode.normalize(code).encode()).hexdigest()

    @staticmethod
    def generate_plain_code() -> str:
        """Código aleatorio con formato xxxx-xxxx-xxxx-xxxx."""
        raw = "".join(secrets.choice(RECOVERY_CODE_ALPHABET) for _ in range(RECOVERY_CODE_LENGTH))
        groups = [raw[i : i + RECOVERY_CODE_GROUP] for i in range(0, RECOVERY_CODE_LENGTH, RECOVERY_CODE_GROUP)]
        return "-".join(groups)

    @classmethod
    def from_plain(cls, plain_code: str, **kwargs) -> "RecoveryCode":
        return cls(code_hash=cls.hash_code(plain_code), **kwargs)

    @property
    def is_used(self) -> bool:
        return self.used_at is not None

    def matches(self, code) -> bool:
        if code is None:
            return False
        if not self.normalize(code):
            return False
        return hmac.compare_digest(self.code_hash, self.hash_code(code))

    def mark_used(self) -> None:
        self.used_at = datetime.now(timezone.utc)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserSession(db.Model):
    """Sesión iniciada por un usuario, guardada en el servidor (WI-4.1, #21).

    La cookie de Flask solo lleva un token aleatorio que identifica la fila; en
    la tabla se guarda su SHA-256, como con los códigos de recuperación, para
    que quien lea la base de datos no pueda presentarse con él.

    ``ip_address`` es la última IP desde la que se ha usado la sesión (se
    actualiza en cada petición junto con ``last_activity_at``); el User-Agent
    se guarda al iniciarla.
    """

    __tablename__ = "user_session"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    # SHA-256 en hexadecimal del token que viaja en la cookie de sesión.
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    ip_address = db.Column(db.String(SESSION_IP_MAX_LENGTH), nullable=True)
    user_agent = db.Column(db.String(SESSION_USER_AGENT_MAX_LENGTH), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    last_activity_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    revoked_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", back_populates="server_sessions")

    def __repr__(self):
        return f"<UserSession {self.id} user={self.user_id} revoked={self.is_revoked}>"

    @staticmethod
    def generate_token() -> str:
        return secrets.token_urlsafe(32)

    @staticmethod
    def hash_token(token: str) -> str:
        return hashlib.sha256(str(token).encode()).hexdigest()

    @staticmethod
    def make_login_id(user_id: int, token: str) -> str:
        """Identificador compuesto ``<user_id>:<token>`` para Flask-Login y 'remember me'."""
        return f"{user_id}{SESSION_LOGIN_ID_SEPARATOR}{token}"

    @staticmethod
    def parse_login_id(raw_id: str | None) -> tuple[int, str] | None:
        """Separa ``<user_id>:<token>``; devuelve None si falta el token o no es válido."""
        if not raw_id or SESSION_LOGIN_ID_SEPARATOR not in str(raw_id):
            return None
        user_part, token = str(raw_id).split(SESSION_LOGIN_ID_SEPARATOR, 1)
        if not user_part.isdigit() or not token:
            return None
        return int(user_part), token

    @classmethod
    def from_token(cls, token: str, **kwargs) -> "UserSession":
        return cls(token_hash=cls.hash_token(token), **kwargs)

    @staticmethod
    def clean_ip(ip_address: str | None) -> str | None:
        if not ip_address:
            return None
        return str(ip_address)[:SESSION_IP_MAX_LENGTH]

    @staticmethod
    def clean_user_agent(user_agent: str | None) -> str | None:
        if not user_agent:
            return None
        return str(user_agent)[:SESSION_USER_AGENT_MAX_LENGTH]

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None

    @property
    def device(self) -> DeviceInfo:
        """Navegador, sistema operativo y tipo de dispositivo según el User-Agent."""
        return parse_user_agent(self.user_agent)

    def revoke(self, now: datetime | None = None) -> None:
        """Marca la sesión como revocada sin alterar la fecha si ya lo estaba."""
        if self.revoked_at is None:
            self.revoked_at = now or _utcnow()

    def touch(self, ip_address: str | None = None, now: datetime | None = None) -> None:
        """Marca actividad en la sesión: hora actual y, si se conoce, la IP."""
        self.last_activity_at = now or _utcnow()
        cleaned_ip = self.clean_ip(ip_address)
        if cleaned_ip:
            self.ip_address = cleaned_ip
