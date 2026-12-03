"""Pruebas de las sesiones en servidor (WI-4.1, #21).

Cada login guarda en ``user_session`` la IP, el User-Agent, la hora de inicio
y la de última actividad; la última actividad (y la IP) se actualiza en cada
petición autenticada, y el logout borra la sesión.
"""

from datetime import datetime

import pyotp
import pytest
from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from app import _apply_proxy_fix, db
from app.features.auth.models import SESSION_IP_MAX_LENGTH, SESSION_USER_AGENT_MAX_LENGTH, UserSession
from app.features.auth.repositories import UserRepository, UserSessionRepository
from app.features.auth.services import SERVER_SESSION_KEY, AuthenticationService, TwoFactorService, UserSessionService
from app.features.auth.user_agent import (
    DEVICE_BOT,
    DEVICE_DESKTOP,
    DEVICE_MOBILE,
    DEVICE_TABLET,
    DEVICE_UNKNOWN,
    UNKNOWN,
    parse_user_agent,
)

PASSWORD = "secretpass"
LONG_AGO = datetime(2020, 1, 1)

CHROME_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) " "Chrome/131.0.0.0 Safari/537.36"
)
EDGE_WINDOWS = CHROME_WINDOWS + " Edg/131.0.0.0"
FIREFOX_LINUX = "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/18.1 Mobile/15E148 Safari/604.1"
)
SAFARI_MAC = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/18.1 Safari/605.1.15"
)
CHROME_ANDROID_PHONE = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Mobile Safari/537.36"
)
CHROME_ANDROID_TABLET = (
    "Mozilla/5.0 (Linux; Android 14; SM-X710) AppleWebKit/537.36 (KHTML, like Gecko) " "Chrome/131.0.0.0 Safari/537.36"
)
SAFARI_IPAD = (
    "Mozilla/5.0 (iPad; CPU OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/18.1 Mobile/15E148 Safari/604.1"
)
OPERA_WINDOWS = CHROME_WINDOWS + " OPR/115.0.0.0"
CURL = "curl/8.5.0"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _create_user(test_app, email, *, two_factor=False):
    """Crea un usuario con perfil. Devuelve (id, secreto TOTP o None)."""
    with test_app.app_context():
        user = AuthenticationService().create_with_profile(
            email=email, password=PASSWORD, name="Ada", surname="Lovelace"
        )
        secret = None
        if two_factor:
            service = TwoFactorService()
            secret = service.start_setup(user)
            service.enable(user, pyotp.TOTP(secret).now())
        return user.id, secret


def _login(client, email, *, ip="203.0.113.10", user_agent=CHROME_WINDOWS, remember=False):
    data = {"email": email, "password": PASSWORD}
    if remember:
        data["remember_me"] = "y"
    return client.post(
        "/login",
        data=data,
        environ_base={"REMOTE_ADDR": ip},
        headers={"User-Agent": user_agent},
        follow_redirects=False,
    )


def _get(client, path, *, ip="203.0.113.10", user_agent=CHROME_WINDOWS):
    return client.get(
        path, environ_base={"REMOTE_ADDR": ip}, headers={"User-Agent": user_agent}, follow_redirects=False
    )


def _sessions(test_app, user_id):
    with test_app.app_context():
        sessions = UserSessionRepository().get_by_user(user_id)
        # Se sacan los valores para usarlos fuera del contexto de la app.
        return [
            {
                "id": s.id,
                "ip_address": s.ip_address,
                "user_agent": s.user_agent,
                "created_at": s.created_at,
                "last_activity_at": s.last_activity_at,
                "device_label": s.device.label,
            }
            for s in sessions
        ]


def _age_sessions(test_app, user_id):
    """Lleva la última actividad de las sesiones del usuario a una fecha antigua."""
    with test_app.app_context():
        for user_session in UserSessionRepository().get_by_user(user_id):
            user_session.last_activity_at = LONG_AGO
        db.session.commit()


def _server_token(client):
    with client.session_transaction() as flask_session:
        return flask_session.get(SERVER_SESSION_KEY)


# ---------------------------------------------------------------------------
# Unit: User-Agent y modelo
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "user_agent, browser, operating_system, device_type",
    [
        (CHROME_WINDOWS, "Chrome", "Windows", DEVICE_DESKTOP),
        (EDGE_WINDOWS, "Edge", "Windows", DEVICE_DESKTOP),
        (OPERA_WINDOWS, "Opera", "Windows", DEVICE_DESKTOP),
        (FIREFOX_LINUX, "Firefox", "Linux", DEVICE_DESKTOP),
        (SAFARI_MAC, "Safari", "macOS", DEVICE_DESKTOP),
        (SAFARI_IPHONE, "Safari", "iOS", DEVICE_MOBILE),
        (SAFARI_IPAD, "Safari", "iOS", DEVICE_TABLET),
        (CHROME_ANDROID_PHONE, "Chrome", "Android", DEVICE_MOBILE),
        (CHROME_ANDROID_TABLET, "Chrome", "Android", DEVICE_TABLET),
        (CURL, UNKNOWN, UNKNOWN, DEVICE_BOT),
    ],
)
def test_parse_user_agent(user_agent, browser, operating_system, device_type):
    device = parse_user_agent(user_agent)
    assert device.browser == browser
    assert device.operating_system == operating_system
    assert device.device_type == device_type


@pytest.mark.unit
@pytest.mark.parametrize("user_agent", [None, "", "   "])
def test_parse_empty_user_agent(user_agent):
    device = parse_user_agent(user_agent)
    assert (device.browser, device.operating_system, device.device_type) == (UNKNOWN, UNKNOWN, DEVICE_UNKNOWN)
    assert device.label == "Unknown device"


@pytest.mark.unit
@pytest.mark.parametrize(
    "user_agent, label",
    [
        (CHROME_WINDOWS, "Chrome on Windows"),
        (SAFARI_IPHONE, "Safari on iOS"),
        ("Mozilla/5.0 (Windows NT 10.0) SomethingElse/1.0", "Windows"),
        ("Firefox/133.0", "Firefox"),
    ],
)
def test_device_label(user_agent, label):
    assert parse_user_agent(user_agent).label == label


@pytest.mark.unit
def test_session_stores_only_the_token_hash():
    token = UserSession.generate_token()
    user_session = UserSession.from_token(token, user_id=1)
    assert user_session.token_hash == UserSession.hash_token(token)
    assert token not in user_session.token_hash
    assert len(user_session.token_hash) == 64


@pytest.mark.unit
def test_session_tokens_are_random():
    assert UserSession.generate_token() != UserSession.generate_token()


@pytest.mark.unit
def test_long_values_are_truncated_to_the_columns():
    assert len(UserSession.clean_user_agent("x" * 2000)) == SESSION_USER_AGENT_MAX_LENGTH
    assert len(UserSession.clean_ip("1" * 100)) == SESSION_IP_MAX_LENGTH
    assert UserSession.clean_user_agent("") is None
    assert UserSession.clean_ip(None) is None


@pytest.mark.unit
def test_touch_updates_activity_and_ip():
    user_session = UserSession(ip_address="203.0.113.1", last_activity_at=LONG_AGO)
    now = datetime(2026, 12, 3, 10, 0)
    user_session.touch(ip_address="198.51.100.2", now=now)
    assert user_session.last_activity_at == now
    assert user_session.ip_address == "198.51.100.2"


@pytest.mark.unit
def test_touch_without_ip_keeps_the_previous_one():
    user_session = UserSession(ip_address="203.0.113.1", last_activity_at=LONG_AGO)
    user_session.touch(ip_address=None)
    assert user_session.last_activity_at > LONG_AGO.replace(tzinfo=user_session.last_activity_at.tzinfo)
    assert user_session.ip_address == "203.0.113.1"


@pytest.mark.unit
def test_device_property_reads_the_user_agent():
    assert UserSession(user_agent=FIREFOX_LINUX).device.label == "Firefox on Linux"


# ---------------------------------------------------------------------------
# Unit: TRUSTED_PROXY_COUNT
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("value", [None, "", "0"])
def test_proxy_fix_is_off_by_default(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("TRUSTED_PROXY_COUNT", raising=False)
    else:
        monkeypatch.setenv("TRUSTED_PROXY_COUNT", value)
    app = Flask(__name__)
    _apply_proxy_fix(app)
    assert not isinstance(app.wsgi_app, ProxyFix)


@pytest.mark.unit
def test_proxy_fix_takes_the_client_ip_from_the_forwarded_header(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", "1")
    app = Flask(__name__)
    _apply_proxy_fix(app)
    assert isinstance(app.wsgi_app, ProxyFix)

    @app.route("/ip")
    def ip():
        from flask import request

        return request.remote_addr

    response = app.test_client().get(
        "/ip", headers={"X-Forwarded-For": "198.51.100.23"}, environ_base={"REMOTE_ADDR": "10.0.0.2"}
    )
    assert response.get_data(as_text=True) == "198.51.100.23"


@pytest.mark.unit
@pytest.mark.parametrize("value", ["one", "-1"])
def test_proxy_fix_rejects_invalid_values(monkeypatch, value):
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", value)
    with pytest.raises(RuntimeError):
        _apply_proxy_fix(Flask(__name__))


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------


@pytest.mark.repository
def test_session_columns_are_persisted(test_app):
    with test_app.app_context():
        user = UserRepository().create(email="sess-repo@example.com", password="pass1234")
        token = UserSession.generate_token()
        db.session.add(UserSession.from_token(token, user_id=user.id, ip_address="203.0.113.5", user_agent=CURL))
        db.session.commit()

        found = UserSessionRepository().get_by_token(token)
        assert found is not None
        assert found.user_id == user.id
        assert found.ip_address == "203.0.113.5"
        assert found.user_agent == CURL
        assert found.created_at is not None
        assert found.last_activity_at is not None


@pytest.mark.repository
@pytest.mark.parametrize("token", [None, "", "not-a-real-token"])
def test_get_by_token_returns_none_for_unknown_tokens(test_app, token):
    with test_app.app_context():
        assert UserSessionRepository().get_by_token(token) is None


@pytest.mark.repository
def test_get_by_user_orders_by_last_activity(test_app):
    with test_app.app_context():
        user = UserRepository().create(email="sess-order@example.com", password="pass1234")
        old = UserSession.from_token("old", user_id=user.id, last_activity_at=datetime(2025, 1, 1))
        recent = UserSession.from_token("recent", user_id=user.id, last_activity_at=datetime(2026, 1, 1))
        db.session.add_all([old, recent])
        db.session.commit()

        assert [s.id for s in UserSessionRepository().get_by_user(user.id)] == [recent.id, old.id]


@pytest.mark.repository
def test_sessions_are_deleted_with_the_user(test_app):
    with test_app.app_context():
        user = UserRepository().create(email="sess-cascade@example.com", password="pass1234")
        db.session.add(UserSession.from_token("cascade", user_id=user.id))
        db.session.commit()
        user_id = user.id

        db.session.delete(user)
        db.session.commit()
        assert UserSessionRepository().get_by_user(user_id) == []


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


def _request_context(test_app, ip="203.0.113.20", user_agent=SAFARI_IPHONE):
    return test_app.test_request_context(environ_base={"REMOTE_ADDR": ip}, headers={"User-Agent": user_agent})


@pytest.mark.service
def test_start_records_ip_user_agent_and_dates(test_app):
    with _request_context(test_app):
        user = UserRepository().create(email="sess-start@example.com", password="pass1234")
        from flask import session

        user_session = UserSessionService().start(user)

        assert session[SERVER_SESSION_KEY]
        assert user_session.token_hash == UserSession.hash_token(session[SERVER_SESSION_KEY])
        assert user_session.ip_address == "203.0.113.20"
        assert user_session.user_agent == SAFARI_IPHONE
        assert user_session.device.label == "Safari on iOS"
        assert user_session.created_at is not None
        assert user_session.last_activity_at is not None


@pytest.mark.service
def test_start_replaces_the_session_already_in_the_cookie(test_app):
    with _request_context(test_app):
        user = UserRepository().create(email="sess-replace@example.com", password="pass1234")
        service = UserSessionService()
        first_hash = service.start(user).token_hash
        second = service.start(user)

        # Se compara el hash y no el id: SQLite reutiliza el id de la fila borrada.
        assert second.token_hash != first_hash
        assert [s.token_hash for s in service.get_by_user(user)] == [second.token_hash]


@pytest.mark.service
def test_track_request_updates_last_activity_and_ip(test_app):
    with _request_context(test_app, ip="203.0.113.30"):
        user = UserRepository().create(email="sess-track@example.com", password="pass1234")
        service = UserSessionService()
        user_session = service.start(user)
        user_session.last_activity_at = LONG_AGO
        user_session.ip_address = "198.51.100.1"
        db.session.commit()

        tracked = service.track_request(user)
        db.session.refresh(tracked)

        assert tracked.id == user_session.id
        assert tracked.last_activity_at > LONG_AGO
        assert tracked.ip_address == "203.0.113.30"


@pytest.mark.service
def test_track_request_without_session_registers_one(test_app):
    with _request_context(test_app):
        user = UserRepository().create(email="sess-track-new@example.com", password="pass1234")
        service = UserSessionService()

        tracked = service.track_request(user)

        assert [s.id for s in service.get_by_user(user)] == [tracked.id]


@pytest.mark.service
def test_session_of_another_user_is_not_reused(test_app):
    with _request_context(test_app):
        owner = UserRepository().create(email="sess-owner@example.com", password="pass1234")
        other = UserRepository().create(email="sess-other@example.com", password="pass1234")
        service = UserSessionService()
        service.start(owner)

        assert service.current(other) is None
        tracked = service.track_request(other)
        assert tracked.user_id == other.id


@pytest.mark.service
def test_end_deletes_the_current_session(test_app):
    with _request_context(test_app):
        user = UserRepository().create(email="sess-end@example.com", password="pass1234")
        from flask import session

        service = UserSessionService()
        service.start(user)
        service.end()

        assert SERVER_SESSION_KEY not in session
        assert service.get_by_user(user) == []


@pytest.mark.service
def test_end_without_session_does_nothing(test_app):
    with _request_context(test_app):
        UserSessionService().end()


# ---------------------------------------------------------------------------
# Integration: flujo HTTP completo
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_login_stores_a_session_with_its_metadata(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-login@example.com")

    response = _login(test_client, "http-login@example.com", ip="203.0.113.40", user_agent=FIREFOX_LINUX)

    assert response.status_code in (302, 303)
    sessions = _sessions(test_app, user_id)
    assert len(sessions) == 1
    assert sessions[0]["ip_address"] == "203.0.113.40"
    assert sessions[0]["user_agent"] == FIREFOX_LINUX
    assert sessions[0]["device_label"] == "Firefox on Linux"
    assert sessions[0]["created_at"] is not None
    assert sessions[0]["last_activity_at"] is not None
    assert _server_token(test_client)


@pytest.mark.integration
def test_failed_login_stores_no_session(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-failed@example.com")

    test_client.post("/login", data={"email": "http-failed@example.com", "password": "wrong"})

    assert _sessions(test_app, user_id) == []


@pytest.mark.integration
def test_every_request_updates_the_last_activity(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-activity@example.com")
    _login(test_client, "http-activity@example.com")

    for path in ("/", "/profile/summary", "/explore"):
        _age_sessions(test_app, user_id)
        _get(test_client, path)
        [user_session] = _sessions(test_app, user_id)
        assert user_session["last_activity_at"] > LONG_AGO, path


@pytest.mark.integration
def test_requests_from_a_new_ip_update_the_session_ip(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-ip@example.com")
    _login(test_client, "http-ip@example.com", ip="203.0.113.50")

    _get(test_client, "/", ip="198.51.100.60")

    [user_session] = _sessions(test_app, user_id)
    assert user_session["ip_address"] == "198.51.100.60"


@pytest.mark.integration
def test_anonymous_requests_store_no_session(test_app, test_client):
    _get(test_client, "/")
    assert _server_token(test_client) is None


@pytest.mark.integration
def test_each_login_is_its_own_session(test_app):
    user_id, _ = _create_user(test_app, "http-devices@example.com")
    laptop = test_app.test_client()
    phone = test_app.test_client()

    _login(laptop, "http-devices@example.com", ip="203.0.113.70", user_agent=CHROME_WINDOWS)
    _login(phone, "http-devices@example.com", ip="198.51.100.71", user_agent=SAFARI_IPHONE)

    sessions = _sessions(test_app, user_id)
    assert sorted(s["device_label"] for s in sessions) == ["Chrome on Windows", "Safari on iOS"]
    assert sorted(s["ip_address"] for s in sessions) == ["198.51.100.71", "203.0.113.70"]
    assert _server_token(laptop) != _server_token(phone)


@pytest.mark.integration
def test_logout_deletes_only_its_own_session(test_app):
    user_id, _ = _create_user(test_app, "http-logout@example.com")
    laptop = test_app.test_client()
    phone = test_app.test_client()
    _login(laptop, "http-logout@example.com", user_agent=CHROME_WINDOWS)
    _login(phone, "http-logout@example.com", user_agent=SAFARI_IPHONE)

    _get(laptop, "/logout")

    sessions = _sessions(test_app, user_id)
    assert [s["device_label"] for s in sessions] == ["Safari on iOS"]
    assert _server_token(laptop) is None


@pytest.mark.integration
def test_signup_stores_a_session(test_app, test_client):
    test_client.post(
        "/signup/",
        data={"email": "http-signup@example.com", "password": PASSWORD, "name": "Ada", "surname": "Lovelace"},
        environ_base={"REMOTE_ADDR": "203.0.113.80"},
        headers={"User-Agent": EDGE_WINDOWS},
    )

    with test_app.app_context():
        user_id = UserRepository().get_by_email("http-signup@example.com").id
    [user_session] = _sessions(test_app, user_id)
    assert user_session["ip_address"] == "203.0.113.80"
    assert user_session["device_label"] == "Edge on Windows"


@pytest.mark.integration
def test_two_factor_login_stores_the_session_only_after_the_code(test_app, test_client):
    user_id, secret = _create_user(test_app, "http-2fa@example.com", two_factor=True)

    _login(test_client, "http-2fa@example.com", ip="203.0.113.90")
    assert _sessions(test_app, user_id) == []

    test_client.post(
        "/login/2fa",
        data={"code": pyotp.TOTP(secret).now()},
        environ_base={"REMOTE_ADDR": "203.0.113.90"},
        headers={"User-Agent": CHROME_WINDOWS},
    )
    [user_session] = _sessions(test_app, user_id)
    assert user_session["ip_address"] == "203.0.113.90"


@pytest.mark.integration
def test_session_restored_with_remember_me_is_registered_again(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-remember@example.com")
    _login(test_client, "http-remember@example.com", remember=True)
    first_token = _server_token(test_client)

    # El navegador se cierra: se pierde la cookie de sesión y queda la de "remember me".
    test_client.delete_cookie(test_app.config.get("SESSION_COOKIE_NAME", "session"))
    response = _get(test_client, "/profile/summary", ip="198.51.100.99")

    assert response.status_code == 200
    second_token = _server_token(test_client)
    assert second_token and second_token != first_token
    ips = sorted(s["ip_address"] for s in _sessions(test_app, user_id))
    assert "198.51.100.99" in ips


@pytest.mark.integration
def test_a_tracking_failure_does_not_break_the_request(test_app, test_client, monkeypatch):
    _create_user(test_app, "http-broken@example.com")
    _login(test_client, "http-broken@example.com")

    def broken(self, user):
        raise RuntimeError("database down")

    monkeypatch.setattr(UserSessionService, "track_request", broken)

    assert _get(test_client, "/profile/summary").status_code == 200
