"""Pruebas de las sesiones en servidor (WI-4.1, #21).

Cada login guarda en ``user_session`` la IP, el User-Agent, la hora de inicio
y la de última actividad; la última actividad (y la IP) se actualiza en cada
petición autenticada, y el logout borra la sesión.
"""

from datetime import datetime

import pyotp
import pytest
from flask import Flask
from flask_login.utils import encode_cookie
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
GOOGLEBOT = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
CUBOT_ANDROID_PHONE = (
    "Mozilla/5.0 (Linux; Android 13; CUBOT P80) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Mobile Safari/537.36"
)
REMEMBER_COOKIE = "remember_token"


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


def _remember_cookie_value(client):
    cookie = client.get_cookie(REMEMBER_COOKIE)
    return cookie.value if cookie is not None else None


def _is_login_redirect(response):
    return response.status_code in (302, 303) and "/login" in response.headers.get("Location", "")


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
        (CUBOT_ANDROID_PHONE, "Chrome", "Android", DEVICE_MOBILE),
        (CURL, UNKNOWN, UNKNOWN, DEVICE_BOT),
        (GOOGLEBOT, UNKNOWN, UNKNOWN, DEVICE_BOT),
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


@pytest.mark.unit
def test_login_id_round_trip_and_invalid_values():
    token = UserSession.generate_token()
    raw_id = UserSession.make_login_id(42, token)
    assert UserSession.parse_login_id(raw_id) == (42, token)
    assert UserSession.parse_login_id(None) is None
    assert UserSession.parse_login_id("") is None
    assert UserSession.parse_login_id("42") is None
    assert UserSession.parse_login_id("42:") is None
    assert UserSession.parse_login_id("abc:token") is None


@pytest.mark.unit
def test_revoke_marks_session_revoked_and_is_idempotent():
    user_session = UserSession(user_id=1)
    assert user_session.is_active
    assert not user_session.is_revoked

    first = datetime(2026, 12, 3, 12, 0)
    second = datetime(2026, 12, 3, 13, 0)
    user_session.revoke(now=first)
    user_session.revoke(now=second)

    assert user_session.is_revoked
    assert not user_session.is_active
    assert user_session.revoked_at == first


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

    @app.route("/info")
    def info():
        from flask import request

        return f"{request.remote_addr}|{request.scheme}"

    # Con TRUSTED_PROXY_COUNT=1 toma el último salto (el del proxy de confianza),
    # ignora una IP falsificada delante y tampoco confía en X-Forwarded-Proto.
    response = app.test_client().get(
        "/info",
        headers={"X-Forwarded-For": "1.2.3.4, 198.51.100.23", "X-Forwarded-Proto": "https"},
        environ_base={"REMOTE_ADDR": "10.0.0.2"},
    )
    assert response.get_data(as_text=True) == "198.51.100.23|http"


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


@pytest.mark.repository
def test_repository_excludes_revoked_sessions_from_active_queries(test_app):
    with test_app.app_context():
        user = UserRepository().create(email="sess-repo-rev@example.com", password="pass1234")
        active = UserSession.from_token("active-tok", user_id=user.id)
        revoked = UserSession.from_token("revoked-tok", user_id=user.id)
        revoked.revoke()
        db.session.add_all([active, revoked])
        db.session.commit()

        repo = UserSessionRepository()
        assert repo.get_active_by_token("active-tok").id == active.id
        assert repo.get_active_by_token("revoked-tok") is None
        assert repo.get_by_token("revoked-tok").id == revoked.id
        assert [s.id for s in repo.get_by_user(user.id)] == [active.id]
        assert {s.id for s in repo.get_by_user(user.id, include_revoked=True)} == {active.id, revoked.id}
        assert repo.get_by_id_and_user(active.id, user.id).id == active.id
        assert repo.get_by_id_and_user(active.id, user.id + 999) is None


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
def test_track_request_without_session_returns_none(test_app):
    with _request_context(test_app):
        user = UserRepository().create(email="sess-track-new@example.com", password="pass1234")
        service = UserSessionService()

        assert service.track_request(user) is None
        assert service.get_by_user(user) == []


@pytest.mark.service
def test_track_request_for_revoked_session_returns_none(test_app):
    with _request_context(test_app):
        user = UserRepository().create(email="sess-track-rev@example.com", password="pass1234")
        service = UserSessionService()
        user_session = service.start(user)
        service.revoke(user_session)

        assert service.current(user) is None
        assert service.track_request(user) is None


@pytest.mark.service
def test_session_of_another_user_is_not_reused(test_app):
    with _request_context(test_app):
        owner = UserRepository().create(email="sess-owner@example.com", password="pass1234")
        other = UserRepository().create(email="sess-other@example.com", password="pass1234")
        service = UserSessionService()
        owner_session = service.start(owner)

        assert service.current(other) is None
        assert service.track_request(other) is None
        # La sesión legítima de owner sigue intacta.
        assert [s.id for s in service.get_by_user(owner)] == [owner_session.id]
        assert service.get_by_user(other) == []


@pytest.mark.service
def test_validate_login_id_and_revoke_operations(test_app):
    with _request_context(test_app):
        from flask import session

        owner = UserRepository().create(email="sess-val-owner@example.com", password="pass1234")
        other = UserRepository().create(email="sess-val-other@example.com", password="pass1234")
        service = UserSessionService()

        first = service.start(owner)
        first_token = session[SERVER_SESSION_KEY]
        first_login_id = session["_user_id"]
        assert first_login_id == UserSession.make_login_id(owner.id, first_token)

        validated = service.validate_login_id(first_login_id)
        assert validated is not None
        assert validated[0].id == owner.id
        assert validated[1].id == first.id
        assert validated[2] == first_token

        # Cookie antigua sin token o de otro usuario -> rechazada.
        assert service.validate_login_id(str(owner.id)) is None
        assert service.validate_login_id(UserSession.make_login_id(other.id, first_token)) is None

        # Otro usuario no puede revocar la sesión de owner.
        assert service.revoke_by_id(other, first.id) is False
        assert service.revoke_by_id(owner, first.id) is True
        assert service.revoke_by_id(owner, first.id) is False
        assert service.validate_login_id(first_login_id) is None


@pytest.mark.service
def test_revoke_others_keeps_current_session_only(test_app):
    with _request_context(test_app):
        user = UserRepository().create(email="sess-rev-others@example.com", password="pass1234")
        service = UserSessionService()

        other_session = UserSession.from_token("other-device", user_id=user.id)
        db.session.add(other_session)
        db.session.commit()
        current_session = service.start(user)

        revoked_count = service.revoke_others(user)

        assert revoked_count == 1
        assert [s.id for s in service.get_by_user(user)] == [current_session.id]


@pytest.mark.service
def test_revoke_all_excludes_the_current_token_and_keeps_other_records(test_app):
    with _request_context(test_app):
        from flask import session

        user = UserRepository().create(email="sess-revoke-all@example.com", password="pass1234")
        service = UserSessionService()
        current_session = service.start(user)
        current_token = session[SERVER_SESSION_KEY]
        other_sessions = [
            UserSession.from_token(token, user_id=user.id) for token in ("other-device-one", "other-device-two")
        ]
        db.session.add_all(other_sessions)
        db.session.commit()

        revoked_count = service.revoke_all(user, exclude_token=current_token)

        assert revoked_count == 2
        sessions = service.get_by_user(user, include_revoked=True)
        assert {item.id for item in sessions if item.is_active} == {current_session.id}
        assert {item.id for item in sessions if item.is_revoked} == {item.id for item in other_sessions}


@pytest.mark.service
def test_set_password_revokes_other_sessions_but_keeps_current_session(test_app):
    with _request_context(test_app):
        owner = UserRepository().create(email="sess-password-change@example.com", password="old-password")
        other_user = UserRepository().create(email="sess-password-other@example.com", password="other-password")
        service = UserSessionService()
        current_session = service.start(owner)
        other_session = UserSession.from_token("password-change-other-session", user_id=owner.id)
        unrelated_session = UserSession.from_token("unrelated-user-session", user_id=other_user.id)
        db.session.add_all([other_session, unrelated_session])
        db.session.commit()

        owner.set_password("new-password")

        assert owner.check_password("new-password")
        assert current_session.is_active
        assert other_session.is_revoked
        assert unrelated_session.is_active
        db.session.commit()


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
def test_session_restored_with_remember_me_reuses_the_active_session(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-remember@example.com")
    _login(test_client, "http-remember@example.com", remember=True)
    first_token = _server_token(test_client)

    # El navegador se cierra: se pierde la cookie de sesión y queda la de "remember me".
    test_client.delete_cookie(test_app.config.get("SESSION_COOKIE_NAME", "session"))
    response = _get(test_client, "/profile/summary", ip="198.51.100.99")

    assert response.status_code == 200
    assert _server_token(test_client) == first_token
    [user_session] = _sessions(test_app, user_id)
    assert user_session["ip_address"] == "198.51.100.99"


@pytest.mark.integration
def test_revoked_session_loses_access_to_protected_routes_immediately(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-revoked@example.com")
    _login(test_client, "http-revoked@example.com", remember=True)
    assert _get(test_client, "/profile/summary").status_code == 200

    with test_app.app_context():
        user = UserRepository().get_by_id(user_id)
        [user_session] = UserSessionRepository().get_by_user(user_id)
        assert UserSessionService().revoke_by_id(user, user_session.id) is True

    response = _get(test_client, "/profile/summary")
    assert _is_login_redirect(response)
    assert _server_token(test_client) is None
    assert _remember_cookie_value(test_client) is None


@pytest.mark.integration
def test_deleted_session_loses_access_to_protected_routes_immediately(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-deleted@example.com")
    _login(test_client, "http-deleted@example.com", remember=True)

    with test_app.app_context():
        for user_session in UserSessionRepository().get_by_user(user_id):
            db.session.delete(user_session)
        db.session.commit()

    response = _get(test_client, "/profile/edit")
    assert _is_login_redirect(response)
    assert _sessions(test_app, user_id) == []
    assert _server_token(test_client) is None


@pytest.mark.integration
def test_revoked_remember_me_cookie_cannot_reauthenticate(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-revoked-rem@example.com")
    _login(test_client, "http-revoked-rem@example.com", remember=True)
    saved_remember = _remember_cookie_value(test_client)
    assert saved_remember

    with test_app.app_context():
        user = UserRepository().get_by_id(user_id)
        UserSessionService().revoke_all(user)

    # Cierra la pestaña (sin cookie de sesión) y reenvía la cookie 'remember me' revocada.
    replay = test_app.test_client()
    replay.set_cookie(REMEMBER_COOKIE, saved_remember)

    response = _get(replay, "/profile/summary")
    assert _is_login_redirect(response)
    assert _remember_cookie_value(replay) is None

    # Incluso si alguien vuelve a inyectar la cookie guardada, sigue rechazada en servidor.
    replay.set_cookie(REMEMBER_COOKIE, saved_remember)
    assert _is_login_redirect(_get(replay, "/profile/summary"))
    assert _sessions(test_app, user_id) == []


@pytest.mark.integration
def test_saved_remember_me_cookie_is_invalid_after_logout(test_app, test_client):
    _create_user(test_app, "http-logout-rem@example.com")
    _login(test_client, "http-logout-rem@example.com", remember=True)
    saved_remember = _remember_cookie_value(test_client)
    assert saved_remember

    _get(test_client, "/logout")

    replay = test_app.test_client()
    replay.set_cookie(REMEMBER_COOKIE, saved_remember)
    assert _is_login_redirect(_get(replay, "/profile/summary"))


@pytest.mark.integration
def test_revoking_one_device_does_not_affect_other_devices(test_app):
    user_id, _ = _create_user(test_app, "http-multi-rev@example.com")
    laptop = test_app.test_client()
    phone = test_app.test_client()

    _login(laptop, "http-multi-rev@example.com", user_agent=CHROME_WINDOWS, remember=True)
    _login(phone, "http-multi-rev@example.com", user_agent=SAFARI_IPHONE, remember=True)
    laptop_token = _server_token(laptop)
    laptop_remember = _remember_cookie_value(laptop)

    with test_app.app_context():
        laptop_session = UserSessionRepository().get_by_token(laptop_token)
        UserSessionService().revoke(laptop_session)

    # El portátil pierde el acceso (con sesión o solo con remember me).
    assert _is_login_redirect(_get(laptop, "/profile/summary"))
    laptop.delete_cookie(test_app.config.get("SESSION_COOKIE_NAME", "session"))
    laptop.set_cookie(REMEMBER_COOKIE, laptop_remember)
    assert _is_login_redirect(_get(laptop, "/profile/summary"))

    # El móvil sigue autenticado con normalidad, incluso tras restaurar por remember me.
    assert _get(phone, "/profile/summary").status_code == 200
    phone.delete_cookie(test_app.config.get("SESSION_COOKIE_NAME", "session"))
    assert _get(phone, "/profile/summary").status_code == 200


@pytest.mark.integration
def test_legacy_remember_cookie_without_session_token_is_rejected(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-legacy-rem@example.com")
    with test_app.app_context():
        legacy_cookie = encode_cookie(str(user_id))

    test_client.set_cookie(REMEMBER_COOKIE, legacy_cookie)
    response = _get(test_client, "/profile/summary")

    assert _is_login_redirect(response)
    assert _remember_cookie_value(test_client) is None


@pytest.mark.integration
def test_enabling_2fa_revokes_other_sessions_and_their_remember_cookies(test_app):
    email = "http-enable-2fa-rev@example.com"
    user_id, _ = _create_user(test_app, email)
    current_device = test_app.test_client()
    old_device = test_app.test_client()

    _login(current_device, email, user_agent=CHROME_WINDOWS, remember=True)
    _login(old_device, email, user_agent=SAFARI_IPHONE, remember=True)
    old_remember = _remember_cookie_value(old_device)

    current_device.post("/profile/2fa/setup")
    with test_app.app_context():
        secret = UserRepository().get_by_id(user_id).totp_secret
    enable_resp = current_device.post("/profile/2fa/enable", data={"code": pyotp.TOTP(secret).now()})
    assert enable_resp.status_code == 200

    # La sesión actual (que acaba de validar TOTP) sigue activa.
    assert _get(current_device, "/profile/summary").status_code == 200

    # La otra sesión anterior al 2FA y su cookie 'remember me' quedan revocadas.
    assert _is_login_redirect(_get(old_device, "/profile/summary"))
    old_device.delete_cookie(test_app.config.get("SESSION_COOKIE_NAME", "session"))
    old_device.set_cookie(REMEMBER_COOKIE, old_remember)
    assert _is_login_redirect(_get(old_device, "/profile/summary"))


@pytest.mark.integration
def test_public_page_clears_revoked_session_immediately(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-public-rev@example.com")
    _login(test_client, "http-public-rev@example.com", remember=True)

    with test_app.app_context():
        UserSessionService().revoke_all(UserRepository().get_by_id(user_id))

    assert _get(test_client, "/").status_code == 200
    assert _server_token(test_client) is None
    assert _remember_cookie_value(test_client) is None


@pytest.mark.integration
def test_before_request_logs_out_if_track_request_reports_no_active_session(test_app, test_client, monkeypatch):
    _create_user(test_app, "http-mw-logout@example.com")
    _login(test_client, "http-mw-logout@example.com", remember=True)

    monkeypatch.setattr(UserSessionService, "track_request", lambda self, user: None)

    response = _get(test_client, "/profile/summary")
    assert _is_login_redirect(response)


@pytest.mark.integration
def test_asset_requests_do_not_update_last_activity(test_app, test_client):
    user_id, _ = _create_user(test_app, "http-assets@example.com")
    _login(test_client, "http-assets@example.com")
    _age_sessions(test_app, user_id)

    assert _get(test_client, "/auth/js/scripts.js").status_code == 200
    assert _get(test_client, "/static/css/own.css").status_code in (200, 304, 404)

    [user_session] = _sessions(test_app, user_id)
    assert user_session["last_activity_at"] == LONG_AGO


@pytest.mark.integration
def test_logout_does_not_call_track_request(test_app, test_client, monkeypatch):
    _create_user(test_app, "http-logout-notrack@example.com")
    _login(test_client, "http-logout-notrack@example.com")

    called = []
    monkeypatch.setattr(UserSessionService, "track_request", lambda self, user: called.append(user))

    response = _get(test_client, "/logout")
    assert response.status_code in (302, 303)
    assert called == []


@pytest.mark.integration
def test_a_tracking_failure_does_not_break_the_request(test_app, test_client, monkeypatch):
    _create_user(test_app, "http-broken@example.com")
    _login(test_client, "http-broken@example.com")

    def broken(self, user):
        raise RuntimeError("database down")

    monkeypatch.setattr(UserSessionService, "track_request", broken)

    assert _get(test_client, "/profile/summary").status_code == 200


@pytest.mark.integration
def test_login_and_logout_do_not_return_500_when_session_store_fails(test_app, test_client, monkeypatch):
    _create_user(test_app, "http-broken-hooks@example.com")

    def broken_start(self, user):
        raise RuntimeError("database down")

    def broken_end(self, user=None):
        raise RuntimeError("database down")

    with monkeypatch.context() as mp:
        mp.setattr(UserSessionService, "start", broken_start)
        login_response = _login(test_client, "http-broken-hooks@example.com")
        assert login_response.status_code in (302, 303)

    # Inicia sesión de verdad para ejercitar el fallo de end() con usuario autenticado.
    assert _login(test_client, "http-broken-hooks@example.com").status_code in (302, 303)
    monkeypatch.setattr(UserSessionService, "end", broken_end)
    logout_response = _get(test_client, "/logout")
    assert logout_response.status_code in (302, 303)


@pytest.mark.service
def test_end_and_start_preserve_revoked_and_other_users_sessions(test_app):
    with _request_context(test_app):
        from flask import session

        owner = UserRepository().create(email="sess-own-del@example.com", password="pass1234")
        other = UserRepository().create(email="sess-other-del@example.com", password="pass1234")
        service = UserSessionService()
        repo = UserSessionRepository()

        # Sesión revocada: end() y start() no deben eliminarla físicamente.
        revoked = service.start(owner)
        revoked_token = session[SERVER_SESSION_KEY]
        service.revoke(revoked)

        service.end(user=owner)
        assert repo.get_by_token(revoked_token) is not None
        assert repo.get_by_token(revoked_token).is_revoked

        session[SERVER_SESSION_KEY] = revoked_token
        service.start(owner)
        assert repo.get_by_token(revoked_token) is not None

        # Sesión activa de owner: ni end(other) ni start(other) deben borrarla.
        owner_token = session[SERVER_SESSION_KEY]
        service.end(user=other)
        assert repo.get_active_by_token(owner_token) is not None

        session[SERVER_SESSION_KEY] = owner_token
        service.start(other)
        assert repo.get_active_by_token(owner_token) is not None


@pytest.mark.integration
def test_logout_and_fallback_preserve_revoked_session_records(test_app, test_client, monkeypatch):
    user_id, _ = _create_user(test_app, "http-keep-revoked@example.com")
    _login(test_client, "http-keep-revoked@example.com", remember=True)
    token = _server_token(test_client)

    with test_app.app_context():
        user_session = UserSessionRepository().get_by_token(token)
        UserSessionService().revoke(user_session)

    # /logout sobre una sesión ya revocada limpia cookies sin borrar el registro revocado.
    assert _get(test_client, "/logout").status_code in (302, 303)
    with test_app.app_context():
        kept = UserSessionRepository().get_by_token(token)
        assert kept is not None
        assert kept.is_revoked

    # Fallback logout_user() en before_request tampoco borra una sesión revocada.
    _login(test_client, "http-keep-revoked@example.com", remember=True)
    second_token = _server_token(test_client)

    def revoke_during_track(self, user):
        # Simula revocación concurrente entre load_user y track_request.
        target = UserSessionRepository().get_by_token(second_token)
        self.revoke(target)
        return None

    monkeypatch.setattr(UserSessionService, "track_request", revoke_during_track)
    assert _is_login_redirect(_get(test_client, "/profile/summary"))
    with test_app.app_context():
        kept_second = UserSessionRepository().get_by_token(second_token)
        assert kept_second is not None
        assert kept_second.is_revoked
        assert len(UserSessionRepository().get_by_user(user_id, include_revoked=True)) == 2


@pytest.mark.integration
def test_inactive_user_is_rejected_by_session_loader(test_app, test_client, monkeypatch):
    from app.features.auth.models import User

    _create_user(test_app, "http-inactive@example.com")
    _login(test_client, "http-inactive@example.com", remember=True)
    assert _get(test_client, "/profile/summary").status_code == 200

    monkeypatch.setattr(User, "is_active", property(lambda self: False))

    response = _get(test_client, "/profile/summary")
    assert _is_login_redirect(response)
    assert _server_token(test_client) is None
    assert _remember_cookie_value(test_client) is None


@pytest.mark.integration
def test_authenticated_request_does_not_query_user_session_twice(test_app, test_client, monkeypatch):
    _create_user(test_app, "http-single-query@example.com")
    _login(test_client, "http-single-query@example.com")

    calls = 0
    original = UserSessionRepository.get_active_by_token

    def counting_get_active(self, token, *, load_user=False):
        nonlocal calls
        calls += 1
        return original(self, token, load_user=load_user)

    monkeypatch.setattr(UserSessionRepository, "get_active_by_token", counting_get_active)

    assert _get(test_client, "/profile/summary").status_code == 200
    assert calls == 1
