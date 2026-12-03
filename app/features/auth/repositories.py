from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy.orm import joinedload

from app.features.auth.models import RecoveryCode, User, UserSession


class UserRepository(BaseRepository):
    def __init__(self):
        super().__init__(User)

    def create(self, commit: bool = True, **kwargs):
        password = kwargs.pop("password")
        instance = self.model(**kwargs)
        instance.set_password(password)
        self.session.add(instance)
        if commit:
            self.session.commit()
        else:
            self.session.flush()
        return instance

    def get_by_email(self, email: str):
        return self.model.query.filter_by(email=email).first()


class RecoveryCodeRepository(BaseRepository):
    def __init__(self):
        super().__init__(RecoveryCode)

    def get_by_user(self, user_id: int) -> list[RecoveryCode]:
        return self.model.query.filter_by(user_id=user_id).order_by(self.model.id).all()

    def get_unused_by_user(self, user_id: int) -> list[RecoveryCode]:
        return self.model.query.filter_by(user_id=user_id, used_at=None).order_by(self.model.id).all()

    def get_unused_by_user_and_hash(self, user_id: int, code_hash: str) -> RecoveryCode | None:
        return self.model.query.filter_by(user_id=user_id, code_hash=code_hash, used_at=None).first()


class UserSessionRepository(BaseRepository):
    def __init__(self):
        super().__init__(UserSession)

    def get_by_token(self, token: str) -> UserSession | None:
        if not token:
            return None
        return self.model.query.filter_by(token_hash=UserSession.hash_token(token)).first()

    def get_active_by_token(self, token: str, *, load_user: bool = False) -> UserSession | None:
        if not token:
            return None
        query = self.model.query.filter_by(token_hash=UserSession.hash_token(token), revoked_at=None)
        if load_user:
            query = query.options(joinedload(self.model.user))
        return query.first()

    def get_by_id_and_user(self, session_id: int, user_id: int) -> UserSession | None:
        return self.model.query.filter_by(id=session_id, user_id=user_id).first()

    def get_by_user(self, user_id: int, *, include_revoked: bool = False) -> list[UserSession]:
        """Sesiones del usuario, la de actividad más reciente primero."""
        query = self.model.query.filter_by(user_id=user_id)
        if not include_revoked:
            query = query.filter_by(revoked_at=None)
        return query.order_by(self.model.last_activity_at.desc(), self.model.id.desc()).all()
