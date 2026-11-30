"""Pruebas unitarias y de integración del flujo de 2FA en el perfil (#19)."""

import base64
import io
import logging
import re
import time

import pyotp
import pytest
from PIL import Image

from app.features.auth.models import RECOVERY_CODE_COUNT, User
from app.features.auth.repositories import RecoveryCodeRepository, UserRepository
from app.features.profile.qr import generate_qr_data_uri

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _signup(test_client, email="tfa-profile@example.com", password="secretpass", name="Ada", surname="Lovelace"):
    response = test_client.post(
        "/signup/",
        data={"email": email, "password": password, "name": name, "surname": surname},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)


def _get_user(test_app, email):
    with test_app.app_context():
        return UserRepository().get_by_email(email)


def _extract_csrf_tokens(html: str) -> list[str]:
    return re.findall(r'name="csrf_token"[^>]*value="([^"]+)"', html)


def _invalid_totp_code(secret: str) -> str:
    """Devuelve un código de 6 dígitos distinto de la ventana ±30 s."""
    totp = pyotp.TOTP(secret)
    now = time.time()
    window_codes = {totp.at(now - 30), totp.at(now), totp.at(now + 30)}
    for candidate in range(100000, 100010):
        code = str(candidate)
        if code not in window_codes:
            return code
    raise AssertionError("Could not pick an invalid TOTP code")


# ---------------------------------------------------------------------------
# Pruebas unitarias de generación de QR
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_generate_qr_data_uri_returns_valid_png_data_uri():
    uri = "otpauth://totp/Esports-hub:alice%40example.com?secret=JBSWY3DPEHPK3PXP&issuer=Esports-hub"
    data_uri = generate_qr_data_uri(uri)

    assert data_uri.startswith("data:image/png;base64,")
    raw_png = base64.b64decode(data_uri.split(",", 1)[1])
    image = Image.open(io.BytesIO(raw_png))
    assert image.format == "PNG"
    assert image.size[0] > 0 and image.size[1] > 0


@pytest.mark.unit
def test_generate_qr_data_uri_accepts_user_provisioning_uri():
    user = User(email="alice@example.com")
    user.generate_totp_secret()
    uri = user.get_totp_uri()

    assert uri.startswith("otpauth://totp/")
    assert "alice%40example.com" in uri
    data_uri = generate_qr_data_uri(uri)
    assert data_uri.startswith("data:image/png;base64,")


@pytest.mark.unit
@pytest.mark.parametrize("bad_uri", ["", "   ", None, 123])
def test_generate_qr_data_uri_rejects_empty_or_invalid_input(bad_uri):
    with pytest.raises(ValueError):
        generate_qr_data_uri(bad_uri)


# ---------------------------------------------------------------------------
# Pruebas de integración del flujo en el perfil
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize(
    "path",
    [
        "/profile/2fa/setup",
        "/profile/2fa/cancel",
        "/profile/2fa/enable",
        "/profile/2fa/disable",
    ],
)
def test_anonymous_visitors_cannot_access_2fa_endpoints(test_client, path):
    response = test_client.post(path, data={}, follow_redirects=False)
    assert response.status_code in (302, 303)
    assert "/login" in response.headers["Location"]


@pytest.mark.integration
def test_profile_summary_shows_disabled_2fa_initially(test_client):
    _signup(test_client, email="tfa-init@example.com")

    response = test_client.get("/profile/summary")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Disabled" in body
    assert 'action="/profile/2fa/setup"' in body
    assert 'id="totp-qr-image"' not in body
    assert 'id="recovery-codes-box"' not in body


@pytest.mark.integration
def test_setup_generates_pending_secret_and_qr_without_enabling_2fa(test_app, test_client):
    _signup(test_client, email="tfa-setup@example.com")

    setup_resp = test_client.post("/profile/2fa/setup", data={}, follow_redirects=False)
    assert setup_resp.status_code in (302, 303)
    assert "/profile/summary" in setup_resp.headers["Location"]

    with test_app.app_context():
        user = UserRepository().get_by_email("tfa-setup@example.com")
        assert user.two_factor_enabled is False
        assert user.totp_secret is not None
        expected_secret = user.totp_secret
        expected_qr = generate_qr_data_uri(user.get_totp_uri())

    summary = test_client.get("/profile/summary")
    body = summary.get_data(as_text=True)

    assert summary.status_code == 200
    assert "Pending verification" in body
    assert "Two-factor authentication is not enabled yet" in body
    assert expected_secret in body
    assert expected_qr in body
    assert 'action="/profile/2fa/enable"' in body
    assert "no-store" in summary.headers.get("Cache-Control", "")


@pytest.mark.integration
@pytest.mark.parametrize("bad_code", ["", "   ", "000000", "abcdef"])
def test_enable_rejects_invalid_or_empty_code_and_keeps_2fa_disabled(test_app, test_client, bad_code):
    _signup(test_client, email="tfa-bad-enable@example.com")
    test_client.post("/profile/2fa/setup", data={}, follow_redirects=False)

    if bad_code == "000000":
        with test_app.app_context():
            secret = UserRepository().get_by_email("tfa-bad-enable@example.com").totp_secret
        submitted_code = _invalid_totp_code(secret)
    else:
        submitted_code = bad_code

    response = test_client.post("/profile/2fa/enable", data={"code": submitted_code}, follow_redirects=False)
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Two-factor authentication is not enabled yet" in body
    assert "no-store" in response.headers.get("Cache-Control", "")

    with test_app.app_context():
        user = UserRepository().get_by_email("tfa-bad-enable@example.com")
        assert user.two_factor_enabled is False
        assert RecoveryCodeRepository().get_by_user(user.id) == []


@pytest.mark.integration
def test_enable_without_pending_setup_redirects_and_keeps_disabled(test_app, test_client):
    _signup(test_client, email="tfa-nosetup@example.com")

    response = test_client.post("/profile/2fa/enable", data={"code": "123456"}, follow_redirects=True)
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Start two-factor authentication setup" in body
    user = _get_user(test_app, "tfa-nosetup@example.com")
    assert user.two_factor_enabled is False


@pytest.mark.integration
def test_enable_with_valid_code_shows_recovery_codes_once_and_does_not_log_secrets(test_app, test_client, caplog):
    caplog.set_level(logging.DEBUG)
    _signup(test_client, email="tfa-enable-ok@example.com")
    test_client.post("/profile/2fa/setup", data={}, follow_redirects=False)

    with test_app.app_context():
        secret = UserRepository().get_by_email("tfa-enable-ok@example.com").totp_secret
    valid_code = pyotp.TOTP(secret).now()

    enable_resp = test_client.post("/profile/2fa/enable", data={"code": valid_code}, follow_redirects=False)
    enable_body = enable_resp.get_data(as_text=True)

    assert enable_resp.status_code == 200
    assert "Two-factor authentication is now enabled" in enable_body
    assert 'id="recovery-codes-box"' in enable_body
    assert "no-store" in enable_resp.headers.get("Cache-Control", "")

    shown_codes = re.findall(r"<code class=\"fs-6 text-dark\">([^<]+)</code>", enable_body)
    assert len(shown_codes) == RECOVERY_CODE_COUNT
    assert len(set(shown_codes)) == RECOVERY_CODE_COUNT

    with test_app.app_context():
        user = UserRepository().get_by_email("tfa-enable-ok@example.com")
        assert user.two_factor_enabled is True
        stored = RecoveryCodeRepository().get_by_user(user.id)
        assert len(stored) == RECOVERY_CODE_COUNT

    # En posteriores visitas al perfil, los códigos y el QR ya no se muestran.
    next_visit = test_client.get("/profile/summary")
    next_body = next_visit.get_data(as_text=True)
    assert next_visit.status_code == 200
    assert "Enabled" in next_body
    assert f'id="remaining-recovery-codes">{RECOVERY_CODE_COUNT}<' in next_body
    assert 'id="recovery-codes-box"' not in next_body
    assert 'id="totp-qr-image"' not in next_body
    assert secret not in next_body
    for code in shown_codes:
        assert code not in next_body
        assert code not in caplog.text

    assert secret not in caplog.text
    assert "otpauth://" not in caplog.text


@pytest.mark.integration
def test_cancel_clears_pending_setup(test_app, test_client):
    _signup(test_client, email="tfa-cancel@example.com")
    test_client.post("/profile/2fa/setup", data={}, follow_redirects=False)

    cancel_resp = test_client.post("/profile/2fa/cancel", data={}, follow_redirects=False)
    assert cancel_resp.status_code in (302, 303)

    user = _get_user(test_app, "tfa-cancel@example.com")
    assert user.two_factor_enabled is False
    assert user.totp_secret is None


@pytest.mark.integration
def test_cancel_cannot_disable_already_enabled_2fa_or_delete_recovery_codes(test_app, test_client):
    _signup(test_client, email="tfa-cancel-guard@example.com")
    test_client.post("/profile/2fa/setup", data={}, follow_redirects=False)
    with test_app.app_context():
        secret = UserRepository().get_by_email("tfa-cancel-guard@example.com").totp_secret
    test_client.post("/profile/2fa/enable", data={"code": pyotp.TOTP(secret).now()}, follow_redirects=False)

    cancel_resp = test_client.post("/profile/2fa/cancel", data={}, follow_redirects=True)
    body = cancel_resp.get_data(as_text=True)

    assert cancel_resp.status_code == 200
    assert "Cannot cancel: two-factor authentication is already enabled" in body

    with test_app.app_context():
        user = UserRepository().get_by_email("tfa-cancel-guard@example.com")
        assert user.two_factor_enabled is True
        assert user.totp_secret == secret
        assert len(RecoveryCodeRepository().get_by_user(user.id)) == RECOVERY_CODE_COUNT


@pytest.mark.integration
def test_disable_rejects_missing_empty_and_wrong_codes(test_app, test_client):
    _signup(test_client, email="tfa-bad-disable@example.com")
    test_client.post("/profile/2fa/setup", data={}, follow_redirects=False)
    with test_app.app_context():
        secret = UserRepository().get_by_email("tfa-bad-disable@example.com").totp_secret
    test_client.post("/profile/2fa/enable", data={"code": pyotp.TOTP(secret).now()}, follow_redirects=False)

    summary = test_client.get("/profile/summary")
    assert 'id="disable-2fa-form"' in summary.get_data(as_text=True)

    for payload in [{}, {"code": ""}, {"code": "   "}, {"code": _invalid_totp_code(secret)}]:
        resp = test_client.post("/profile/2fa/disable", data=payload, follow_redirects=False)
        assert resp.status_code == 200
        assert "Disabled" not in resp.get_data(as_text=True)
        with test_app.app_context():
            user = UserRepository().get_by_email("tfa-bad-disable@example.com")
            assert user.two_factor_enabled is True
            assert user.totp_secret == secret
            assert len(RecoveryCodeRepository().get_by_user(user.id)) == RECOVERY_CODE_COUNT


@pytest.mark.integration
def test_disable_with_valid_totp_code_clears_secret_and_recovery_codes(test_app, test_client):
    _signup(test_client, email="tfa-disable-ok@example.com")
    test_client.post("/profile/2fa/setup", data={}, follow_redirects=False)
    with test_app.app_context():
        secret = UserRepository().get_by_email("tfa-disable-ok@example.com").totp_secret
    test_client.post("/profile/2fa/enable", data={"code": pyotp.TOTP(secret).now()}, follow_redirects=False)

    disable_resp = test_client.post(
        "/profile/2fa/disable",
        data={"code": pyotp.TOTP(secret).now()},
        follow_redirects=True,
    )
    body = disable_resp.get_data(as_text=True)

    assert disable_resp.status_code == 200
    assert "Two-factor authentication disabled" in body
    assert "Disabled" in body

    with test_app.app_context():
        user = UserRepository().get_by_email("tfa-disable-ok@example.com")
        assert user.two_factor_enabled is False
        assert user.totp_secret is None
        assert RecoveryCodeRepository().get_by_user(user.id) == []


@pytest.mark.integration
def test_user_cannot_modify_another_users_2fa(test_app, test_client):
    _signup(test_client, email="victim-2fa@example.com")
    test_client.post("/profile/2fa/setup", data={}, follow_redirects=False)
    with test_app.app_context():
        victim = UserRepository().get_by_email("victim-2fa@example.com")
        victim_id = victim.id
        victim_secret = victim.totp_secret
    test_client.post("/profile/2fa/enable", data={"code": pyotp.TOTP(victim_secret).now()}, follow_redirects=False)

    test_client.get("/logout", follow_redirects=False)
    _signup(test_client, email="attacker-2fa@example.com")

    # Incluso enviando user_id ajeno, las rutas actúan exclusivamente sobre current_user.
    test_client.post(
        "/profile/2fa/disable",
        data={"user_id": victim_id, "code": pyotp.TOTP(victim_secret).now()},
        follow_redirects=False,
    )
    test_client.post("/profile/2fa/setup", data={"user_id": victim_id}, follow_redirects=False)

    with test_app.app_context():
        victim_after = UserRepository().get_by_email("victim-2fa@example.com")
        assert victim_after.two_factor_enabled is True
        assert victim_after.totp_secret == victim_secret
        assert len(RecoveryCodeRepository().get_by_user(victim_id)) == RECOVERY_CODE_COUNT


@pytest.mark.integration
def test_csrf_protection_enforced_when_enabled(test_app, test_client):
    previous_csrf = test_app.config.get("WTF_CSRF_ENABLED")
    test_app.config["WTF_CSRF_ENABLED"] = True
    try:
        with test_app.app_context():
            user = UserRepository().create(email="tfa-csrf@example.com", password="csrfpass")
            from app.features.profile.repositories import UserProfileRepository

            UserProfileRepository().create(user_id=user.id, name="Ada", surname="Lovelace")

        # Login con el CSRF real del formulario /login.
        login_page = test_client.get("/login").get_data(as_text=True)
        login_csrf = _extract_csrf_tokens(login_page)[0]
        login_resp = test_client.post(
            "/login",
            data={"email": "tfa-csrf@example.com", "password": "csrfpass", "csrf_token": login_csrf},
            follow_redirects=False,
        )
        assert login_resp.status_code in (302, 303)

        # POST sin CSRF a cualquier ruta 2FA debe rechazarse con 400 sin tocar estado.
        for path, payload in [
            ("/profile/2fa/setup", {}),
            ("/profile/2fa/cancel", {}),
            ("/profile/2fa/enable", {"code": "123456"}),
            ("/profile/2fa/disable", {"code": "123456"}),
        ]:
            rejected = test_client.post(path, data=payload, follow_redirects=False)
            assert rejected.status_code == 400
            assert _get_user(test_app, "tfa-csrf@example.com").totp_secret is None

        # Con el token CSRF de /profile/summary, el ciclo completo funciona.
        summary_html = test_client.get("/profile/summary").get_data(as_text=True)
        setup_csrf = _extract_csrf_tokens(summary_html)[0]
        setup_ok = test_client.post("/profile/2fa/setup", data={"csrf_token": setup_csrf}, follow_redirects=False)
        assert setup_ok.status_code in (302, 303)

        pending_html = test_client.get("/profile/summary").get_data(as_text=True)
        enable_csrf = _extract_csrf_tokens(pending_html)[0]
        secret = _get_user(test_app, "tfa-csrf@example.com").totp_secret
        enable_ok = test_client.post(
            "/profile/2fa/enable",
            data={"csrf_token": enable_csrf, "code": pyotp.TOTP(secret).now()},
            follow_redirects=False,
        )
        assert enable_ok.status_code == 200
        assert _get_user(test_app, "tfa-csrf@example.com").two_factor_enabled is True

        enabled_html = test_client.get("/profile/summary").get_data(as_text=True)
        disable_csrf = _extract_csrf_tokens(enabled_html)[0]
        disable_ok = test_client.post(
            "/profile/2fa/disable",
            data={"csrf_token": disable_csrf, "code": pyotp.TOTP(secret).now()},
            follow_redirects=False,
        )
        assert disable_ok.status_code in (302, 303)
        assert _get_user(test_app, "tfa-csrf@example.com").two_factor_enabled is False
    finally:
        test_app.config["WTF_CSRF_ENABLED"] = previous_csrf


@pytest.mark.integration
def test_full_2fa_lifecycle_through_profile(test_app, test_client):
    _signup(test_client, email="tfa-lifecycle@example.com")

    # 1. Estado inicial desactivado.
    assert "Disabled" in test_client.get("/profile/summary").get_data(as_text=True)

    # 2. Iniciar configuración -> pendiente con QR y secreto manual.
    test_client.post("/profile/2fa/setup", data={}, follow_redirects=False)
    pending_resp = test_client.get("/profile/summary")
    assert "no-store" in pending_resp.headers.get("Cache-Control", "")
    assert 'id="totp-qr-image"' in pending_resp.get_data(as_text=True)

    secret = _get_user(test_app, "tfa-lifecycle@example.com").totp_secret

    # 3. Código inválido mantiene desactivado.
    bad_enable = test_client.post(
        "/profile/2fa/enable",
        data={"code": _invalid_totp_code(secret)},
        follow_redirects=False,
    )
    assert bad_enable.status_code == 200
    assert _get_user(test_app, "tfa-lifecycle@example.com").two_factor_enabled is False

    # 4. Código válido activa y muestra los códigos una única vez.
    ok_enable = test_client.post("/profile/2fa/enable", data={"code": pyotp.TOTP(secret).now()}, follow_redirects=False)
    assert 'id="recovery-codes-box"' in ok_enable.get_data(as_text=True)
    assert _get_user(test_app, "tfa-lifecycle@example.com").two_factor_enabled is True

    # 5. Al volver al perfil se muestra activado sin volver a enseñar los códigos.
    after_enable = test_client.get("/profile/summary").get_data(as_text=True)
    assert "Enabled" in after_enable
    assert 'id="recovery-codes-box"' not in after_enable

    # 6. Desactivar con código incorrecto falla y mantiene 2FA activo.
    bad_disable = test_client.post(
        "/profile/2fa/disable",
        data={"code": _invalid_totp_code(secret)},
        follow_redirects=False,
    )
    assert bad_disable.status_code == 200
    assert _get_user(test_app, "tfa-lifecycle@example.com").two_factor_enabled is True

    # 7. Desactivar con código válido limpia secreto y códigos.
    ok_disable = test_client.post(
        "/profile/2fa/disable",
        data={"code": pyotp.TOTP(secret).now()},
        follow_redirects=True,
    )
    assert "Disabled" in ok_disable.get_data(as_text=True)
    user = _get_user(test_app, "tfa-lifecycle@example.com")
    assert user.two_factor_enabled is False
    assert user.totp_secret is None
