"""Pruebas de integración del login con segundo factor (WI200-3, #20).

Con el 2FA activo, la contraseña correcta solo lleva a /login/2fa: no hay
sesión ni cookie de "remember me" hasta que se introduce un código TOTP o de
recuperación válido.
"""

import time

import pyotp
import pytest

from app.features.auth.models import RECOVERY_CODE_COUNT
from app.features.auth.repositories import UserRepository
from app.features.auth.services import (
    PENDING_LOGIN_MAX_AGE,
    PENDING_LOGIN_MAX_ATTEMPTS,
    PENDING_LOGIN_SESSION_KEY,
    AuthenticationService,
    TwoFactorService,
)

pytestmark = pytest.mark.integration

PASSWORD = "secretpass"
REMEMBER_COOKIE = "remember_token"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _create_user(test_app, email, *, two_factor=True):
    """Crea un usuario y, si se pide, le activa el 2FA. Devuelve (secreto, códigos)."""
    with test_app.app_context():
        user = AuthenticationService().create_with_profile(
            email=email, password=PASSWORD, name="Ada", surname="Lovelace"
        )
        if not two_factor:
            return None, []
        service = TwoFactorService()
        secret = service.start_setup(user)
        codes = service.enable(user, pyotp.TOTP(secret).now())
        return secret, codes


def _invalid_totp_code(secret):
    """Código de 6 dígitos que no vale en la ventana de ±30 s."""
    totp = pyotp.TOTP(secret)
    now = time.time()
    window_codes = {totp.at(now - 30), totp.at(now), totp.at(now + 30)}
    for candidate in range(100000, 100010):
        if str(candidate) not in window_codes:
            return str(candidate)
    raise AssertionError("Could not pick an invalid TOTP code")


def _post_password(test_client, email, remember=False):
    data = {"email": email, "password": PASSWORD}
    if remember:
        data["remember_me"] = "y"
    return test_client.post("/login", data=data, follow_redirects=False)


def _post_code(test_client, code):
    return test_client.post("/login/2fa", data={"code": code}, follow_redirects=False)


def _is_logged_in(test_client):
    return test_client.get("/profile/summary", follow_redirects=False).status_code == 200


def _set_cookies(response):
    return " ".join(response.headers.getlist("Set-Cookie"))


# ---------------------------------------------------------------------------
# Primer paso: contraseña
# ---------------------------------------------------------------------------


def test_user_without_2fa_logs_in_with_password_only(test_app, test_client):
    _create_user(test_app, "no2fa@example.com", two_factor=False)

    response = _post_password(test_client, "no2fa@example.com")

    assert response.status_code in (302, 303)
    assert "/login/2fa" not in response.headers["Location"]
    assert _is_logged_in(test_client)


def test_password_alone_does_not_log_in_a_user_with_2fa(test_app, test_client):
    _create_user(test_app, "pending@example.com")

    response = _post_password(test_client, "pending@example.com", remember=True)

    assert response.status_code in (302, 303)
    assert response.headers["Location"].endswith("/login/2fa")
    assert REMEMBER_COOKIE not in _set_cookies(response)
    assert not _is_logged_in(test_client)


def test_wrong_password_never_reaches_the_second_factor(test_app, test_client):
    _create_user(test_app, "wrongpass@example.com")

    response = test_client.post(
        "/login", data={"email": "wrongpass@example.com", "password": "nope"}, follow_redirects=False
    )

    assert response.status_code == 200
    assert "Invalid credentials" in response.get_data(as_text=True)
    assert _post_code(test_client, "123456").headers["Location"].endswith("/login")


def test_second_factor_page_shows_the_code_form(test_app, test_client):
    _create_user(test_app, "form@example.com")
    _post_password(test_client, "form@example.com")

    response = test_client.get("/login/2fa")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'id="two-factor-login-form"' in body
    assert 'name="code"' in body


def test_second_factor_page_without_password_step_redirects_to_login(test_client):
    response = test_client.get("/login/2fa", follow_redirects=False)

    assert response.status_code in (302, 303)
    assert response.headers["Location"].endswith("/login")
    follow = test_client.get("/login")
    assert "Log in with your email and password first." in follow.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Segundo paso: códigos TOTP
# ---------------------------------------------------------------------------


def test_valid_totp_code_completes_the_login(test_app, test_client):
    secret, _ = _create_user(test_app, "valid@example.com")
    _post_password(test_client, "valid@example.com")

    response = _post_code(test_client, pyotp.TOTP(secret).now())

    assert response.status_code in (302, 303)
    assert "/login" not in response.headers["Location"]
    assert _is_logged_in(test_client)
    with test_client.session_transaction() as sess:
        assert PENDING_LOGIN_SESSION_KEY not in sess


def test_totp_code_with_spaces_is_accepted(test_app, test_client):
    secret, _ = _create_user(test_app, "spaces@example.com")
    _post_password(test_client, "spaces@example.com")
    code = pyotp.TOTP(secret).now()

    _post_code(test_client, f"{code[:3]} {code[3:]}")

    assert _is_logged_in(test_client)


def test_invalid_totp_code_is_rejected(test_app, test_client):
    secret, _ = _create_user(test_app, "invalid@example.com")
    _post_password(test_client, "invalid@example.com")

    response = _post_code(test_client, _invalid_totp_code(secret))

    assert response.status_code == 200
    assert "Invalid authentication or recovery code." in response.get_data(as_text=True)
    assert not _is_logged_in(test_client)
    # El login a medias sigue vivo: un código correcto aún sirve.
    _post_code(test_client, pyotp.TOTP(secret).now())
    assert _is_logged_in(test_client)


def test_empty_code_is_rejected(test_app, test_client):
    _create_user(test_app, "empty@example.com")
    _post_password(test_client, "empty@example.com")

    response = _post_code(test_client, "")

    assert response.status_code == 200
    assert not _is_logged_in(test_client)


def test_too_many_invalid_codes_restart_the_login(test_app, test_client):
    secret, _ = _create_user(test_app, "bruteforce@example.com")
    _post_password(test_client, "bruteforce@example.com")
    wrong = _invalid_totp_code(secret)

    for _ in range(PENDING_LOGIN_MAX_ATTEMPTS - 1):
        assert _post_code(test_client, wrong).status_code == 200
    last = _post_code(test_client, wrong)

    assert last.status_code in (302, 303)
    assert last.headers["Location"].endswith("/login")
    assert "Too many invalid codes" in test_client.get("/login").get_data(as_text=True)
    # Ni siquiera un código correcto vale ya sin volver a dar la contraseña.
    _post_code(test_client, pyotp.TOTP(secret).now())
    assert not _is_logged_in(test_client)


def test_expired_pending_login_asks_for_the_password_again(test_app, test_client):
    secret, _ = _create_user(test_app, "expired@example.com")
    _post_password(test_client, "expired@example.com")
    with test_client.session_transaction() as sess:
        pending = sess[PENDING_LOGIN_SESSION_KEY]
        pending["started_at"] -= PENDING_LOGIN_MAX_AGE + 1
        sess[PENDING_LOGIN_SESSION_KEY] = pending

    response = _post_code(test_client, pyotp.TOTP(secret).now())

    assert response.status_code in (302, 303)
    assert response.headers["Location"].endswith("/login")
    assert not _is_logged_in(test_client)


def test_pending_login_is_dropped_if_2fa_was_disabled_meanwhile(test_app, test_client):
    secret, _ = _create_user(test_app, "disabled@example.com")
    _post_password(test_client, "disabled@example.com")
    with test_app.app_context():
        TwoFactorService().disable(UserRepository().get_by_email("disabled@example.com"))

    response = _post_code(test_client, pyotp.TOTP(secret).now())

    assert response.headers["Location"].endswith("/login")
    assert not _is_logged_in(test_client)


def test_logout_discards_a_pending_login(test_app, test_client):
    secret, _ = _create_user(test_app, "logout@example.com")
    _post_password(test_client, "logout@example.com")

    test_client.get("/logout")
    response = _post_code(test_client, pyotp.TOTP(secret).now())

    assert response.headers["Location"].endswith("/login")
    assert not _is_logged_in(test_client)


# ---------------------------------------------------------------------------
# Segundo paso: códigos de recuperación
# ---------------------------------------------------------------------------


def test_recovery_code_logs_in_and_reports_the_remaining_ones(test_app, test_client):
    _, codes = _create_user(test_app, "recovery@example.com")
    _post_password(test_client, "recovery@example.com")

    response = _post_code(test_client, codes[0].upper())

    assert response.status_code in (302, 303)
    assert response.headers["Location"].endswith("/profile/summary")
    body = test_client.get("/profile/summary").get_data(as_text=True)
    assert "You logged in with a recovery code" in body
    assert f"Remaining recovery codes: {RECOVERY_CODE_COUNT - 1}." in body


def test_recovery_code_only_works_once(test_app, test_client):
    _, codes = _create_user(test_app, "recovery-once@example.com")
    _post_password(test_client, "recovery-once@example.com")
    _post_code(test_client, codes[0])
    assert _is_logged_in(test_client)
    test_client.get("/logout")

    _post_password(test_client, "recovery-once@example.com")
    response = _post_code(test_client, codes[0])

    assert response.status_code == 200
    assert "Invalid authentication or recovery code." in response.get_data(as_text=True)
    assert not _is_logged_in(test_client)
    # Otro código sin usar sí entra.
    _post_code(test_client, codes[1])
    assert _is_logged_in(test_client)


# ---------------------------------------------------------------------------
# "Remember me"
# ---------------------------------------------------------------------------


def test_remember_me_cookie_is_set_only_after_the_second_factor(test_app, test_client):
    secret, _ = _create_user(test_app, "remember@example.com")

    password_step = _post_password(test_client, "remember@example.com", remember=True)
    assert REMEMBER_COOKIE not in _set_cookies(password_step)

    code_step = _post_code(test_client, pyotp.TOTP(secret).now())
    assert f"{REMEMBER_COOKIE}=" in _set_cookies(code_step)


def test_no_remember_me_cookie_when_the_box_is_not_checked(test_app, test_client):
    secret, _ = _create_user(test_app, "noremember@example.com")
    _post_password(test_client, "noremember@example.com", remember=False)

    code_step = _post_code(test_client, pyotp.TOTP(secret).now())

    assert _is_logged_in(test_client)
    assert REMEMBER_COOKIE not in _set_cookies(code_step)


def test_remember_me_cookie_does_not_skip_the_password_and_code_after_logout(test_app, test_client):
    secret, _ = _create_user(test_app, "remember-logout@example.com")
    _post_password(test_client, "remember-logout@example.com", remember=True)
    _post_code(test_client, pyotp.TOTP(secret).now())

    test_client.get("/logout")

    assert not _is_logged_in(test_client)
    assert _post_password(test_client, "remember-logout@example.com").headers["Location"].endswith("/login/2fa")
