from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import select

from app.features.cart.models import CarroCompra


class ShoppingCartRepository(BaseRepository):
    def __init__(self):
        super().__init__(CarroCompra)

    def add_dataset(self, user_id: int, dataset_id: int) -> CarroCompra:
        entry = self.model.query.filter_by(user_id=user_id, dataset_id=dataset_id).first()
        if entry is not None:
            return entry
        return self.create(user_id=user_id, dataset_id=dataset_id)

    def add_datasets(self, user_id: int, dataset_ids: set[int]) -> list[CarroCompra]:
        if not dataset_ids:
            return []

        existing_ids = set(
            self.session.scalars(
                select(self.model.dataset_id).where(
                    self.model.user_id == user_id,
                    self.model.dataset_id.in_(dataset_ids),
                )
            ).all()
        )
        entries = [CarroCompra(user_id=user_id, dataset_id=dataset_id) for dataset_id in dataset_ids - existing_ids]
        if entries:
            self.session.add_all(entries)
            self.session.commit()
        return entries

    def get_dataset_ids(self, user_id: int) -> list[int]:
        """IDs of the datasets in a user's cart, in the order they were added."""
        return list(
            self.session.scalars(
                select(self.model.dataset_id).where(self.model.user_id == user_id).order_by(self.model.id)
            ).all()
        )

    def remove_dataset(self, user_id: int, dataset_id: int) -> int:
        deleted = self.model.query.filter_by(user_id=user_id, dataset_id=dataset_id).delete(synchronize_session=False)
        self.session.commit()
        return deleted
