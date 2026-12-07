"""HTTP integration tests for profile via the Flask test client."""

from datetime import datetime, timedelta

import pytest

from app import db
from app.features.auth.repositories import UserRepository, UserSessionRepository
from app.features.auth.services import SERVER_SESSION_KEY
from app.features.dataset.models import DataSet, DSMetaData, PublicationType
from app.features.profile.repositories import UserProfileRepository

pytestmark = pytest.mark.integration

BASE_TIME = datetime(2024, 1, 1, 12, 0, 0)


def signup(test_client, email="profile-user@example.com", name="Ada", surname="Lovelace"):
    """Register and log in a user, returning the response of the signup POST."""
    return test_client.post(
        "/signup/",
        data={"email": email, "password": "profilepass", "name": name, "surname": surname},
        follow_redirects=False,
    )


def log_in_another_client(test_app, email, *, user_agent):
    client = test_app.test_client()
    response = client.post(
        "/login",
        data={"email": email, "password": "profilepass"},
        headers={"User-Agent": user_agent},
        environ_base={"REMOTE_ADDR": "198.51.100.77"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    return client


def session_id_for_client(test_app, client):
    with client.session_transaction() as browser_session:
        token = browser_session[SERVER_SESSION_KEY]
    with test_app.app_context():
        return UserSessionRepository().get_by_token(token).id


def make_dataset(user_id, title, created_at):
    meta = DSMetaData(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.NONE,
    )
    db.session.add(meta)
    db.session.flush()
    db.session.add(DataSet(user_id=user_id, ds_meta_data_id=meta.id, created_at=created_at))
    db.session.commit()


def test_summary_requires_login(test_client):
    response = test_client.get("/profile/summary", follow_redirects=False)
    assert response.status_code in (302, 303)
    assert "/login" in response.headers["Location"]


def test_edit_requires_login(test_client):
    response = test_client.get("/profile/edit", follow_redirects=False)
    assert response.status_code in (302, 303)
    assert "/login" in response.headers["Location"]


def test_summary_renders_profile_details(test_app, test_client):
    signup(test_client, email="summary@example.com", name="Ada", surname="Lovelace")

    response = test_client.get("/profile/summary")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Ada" in body
    assert "Lovelace" in body
    assert "summary@example.com" in body
    assert "0 datasets" in body


def test_summary_shows_active_sessions_and_marks_current_without_showing_ip(test_app, test_client):
    email = "summary-sessions@example.com"
    signup(test_client, email=email)
    other_client = log_in_another_client(test_app, email, user_agent="Second browser")
    current_session_id = session_id_for_client(test_app, test_client)
    other_session_id = session_id_for_client(test_app, other_client)

    response = test_client.get("/profile/summary")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "User sessions" in body
    assert "User agent" in body
    assert "Created at" in body
    assert "Last activity at" in body
    assert "Actions" in body
    assert "Second browser" in body
    assert "Current session" in body
    assert "Close session" in body
    assert body.count("Current session") == 1
    assert f'data-session-id="{current_session_id}"' in body
    assert f'data-session-id="{other_session_id}"' in body
    assert "198.51.100.77" not in body


def test_close_session_revokes_only_another_session_and_rejects_current(test_app, test_client):
    email = "close-session@example.com"
    signup(test_client, email=email)
    other_client = log_in_another_client(test_app, email, user_agent="Other browser")
    current_session_id = session_id_for_client(test_app, test_client)
    other_session_id = session_id_for_client(test_app, other_client)

    response = test_client.post(f"/profile/sessions/{other_session_id}/close")

    assert response.status_code in (302, 303)
    with test_app.app_context():
        repo = UserSessionRepository()
        assert repo.get_by_id_and_user(current_session_id, UserRepository().get_by_email(email).id).is_active
        assert repo.get_by_id_and_user(other_session_id, UserRepository().get_by_email(email).id).is_revoked

    response = test_client.post(f"/profile/sessions/{current_session_id}/close", follow_redirects=True)

    assert response.status_code == 200
    assert "The current session cannot be closed here" in response.get_data(as_text=True)
    with test_app.app_context():
        current = UserSessionRepository().get_by_id_and_user(
            current_session_id, UserRepository().get_by_email(email).id
        )
        assert current.is_active


def test_close_all_other_sessions_preserves_the_current_session(test_app, test_client):
    email = "close-all-sessions@example.com"
    signup(test_client, email=email)
    other_clients = [log_in_another_client(test_app, email, user_agent=f"Other browser {index}") for index in range(2)]
    current_session_id = session_id_for_client(test_app, test_client)
    other_session_ids = [session_id_for_client(test_app, client) for client in other_clients]

    response = test_client.post("/profile/sessions/close-others")

    assert response.status_code in (302, 303)
    with test_app.app_context():
        user = UserRepository().get_by_email(email)
        repo = UserSessionRepository()
        current = repo.get_by_id_and_user(current_session_id, user.id)
        others = [repo.get_by_id_and_user(session_id, user.id) for session_id in other_session_ids]
        assert current.is_active
        assert all(item.is_revoked for item in others)


def test_close_all_other_sessions_shows_blue_info_when_there_are_none(test_app, test_client):
    email = "close-no-other-sessions@example.com"
    signup(test_client, email=email)
    current_session_id = session_id_for_client(test_app, test_client)

    response = test_client.post("/profile/sessions/close-others", follow_redirects=True)
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "There are no other sessions to close" in body
    assert "alert alert-info" in body
    assert "alert alert-success" not in body
    with test_app.app_context():
        user = UserRepository().get_by_email(email)
        current = UserSessionRepository().get_by_id_and_user(current_session_id, user.id)
        assert current.is_active


def test_summary_lists_owned_datasets_and_paginates(test_app, test_client):
    signup(test_client, email="datasets@example.com")
    with test_app.app_context():
        profile = UserProfileRepository().get_by_column("user_id", 1)[0]
        for index in range(7):
            make_dataset(profile.user_id, f"dataset-{index}", BASE_TIME + timedelta(minutes=index))

    first = test_client.get("/profile/summary")
    second = test_client.get("/profile/summary?page=2")

    first_body = first.get_data(as_text=True)
    second_body = second.get_data(as_text=True)
    assert "7 datasets" in first_body
    # Default page size is 5, newest first.
    assert "dataset-6" in first_body
    assert "dataset-0" not in first_body
    assert "dataset-0" in second_body
    assert "dataset-1" in second_body
    assert "dataset-6" not in second_body


def test_edit_page_renders_form_fields(test_client):
    signup(test_client, email="editpage@example.com")

    response = test_client.get("/profile/edit")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert 'name="name"' in body
    assert 'name="surname"' in body
    assert 'name="orcid"' in body


def test_edit_form_is_prefilled_with_stored_profile(test_app, test_client):
    signup(test_client, email="prefilled@example.com", name="Ada", surname="Lovelace")
    with test_app.app_context():
        repo = UserProfileRepository()
        profile = repo.get_by_column("user_id", 1)[0]
        repo.update(profile.id, orcid="0000-0001-2345-6789", affiliation="Analytical Engine Lab")

    response = test_client.get("/profile/edit")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert 'value="Ada"' in body
    assert 'value="Lovelace"' in body
    assert 'value="0000-0001-2345-6789"' in body
    assert 'value="Analytical Engine Lab"' in body


def test_edit_partial_post_preserves_fields_left_out_of_the_form(test_app, test_client):
    signup(test_client, email="partialedit@example.com", name="Ada", surname="Lovelace")
    with test_app.app_context():
        repo = UserProfileRepository()
        profile = repo.get_by_column("user_id", 1)[0]
        repo.update(profile.id, orcid="0000-0001-2345-6789", affiliation="Analytical Engine Lab")

    response = test_client.post(
        "/profile/edit",
        data={"name": "Augusta", "surname": "King"},
        follow_redirects=False,
    )

    assert response.status_code in (302, 303)
    with test_app.app_context():
        profile = UserProfileRepository().get_by_column("user_id", 1)[0]
        assert profile.name == "Augusta"
        assert profile.surname == "King"
        # Fields absent from the submitted data keep their stored values.
        assert profile.orcid == "0000-0001-2345-6789"
        assert profile.affiliation == "Analytical Engine Lab"


def test_edit_post_updates_profile_and_redirects(test_app, test_client):
    signup(test_client, email="editpost@example.com", name="Ada", surname="Lovelace")

    response = test_client.post(
        "/profile/edit",
        data={
            "name": "Augusta",
            "surname": "King",
            "orcid": "0000-0001-2345-6789",
            "affiliation": "Analytical Engine Lab",
        },
        follow_redirects=False,
    )

    assert response.status_code in (302, 303)
    assert "/profile/edit" in response.headers["Location"]
    with test_app.app_context():
        profile = UserProfileRepository().get_by_column("user_id", 1)[0]
        assert profile.name == "Augusta"
        assert profile.surname == "King"
        assert profile.orcid == "0000-0001-2345-6789"


def test_edit_post_with_invalid_orcid_rerenders_with_error(test_app, test_client):
    signup(test_client, email="editbad@example.com", name="Ada", surname="Lovelace")

    response = test_client.post(
        "/profile/edit",
        data={"name": "Augusta", "surname": "King", "orcid": "123"},
        follow_redirects=False,
    )

    assert response.status_code == 200
    assert "orcid" in response.get_data(as_text=True).lower()
    with test_app.app_context():
        profile = UserProfileRepository().get_by_column("user_id", 1)[0]
        assert profile.name == "Ada"
        assert profile.orcid is None
