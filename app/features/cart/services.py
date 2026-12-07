from flask import session
from sqlalchemy import select

from app import db
from app.features.cart.repositories import ShoppingCartRepository
from app.features.dataset.models import BaseDataset

ANONYMOUS_CART_SESSION_KEY = "anonymous_cart_dataset_ids"


class ShoppingCartService:
    def __init__(self):
        self.repository = ShoppingCartRepository()

    def add_dataset(self, dataset_id: int, user=None) -> bool:
        """Add a dataset to the current session or a user's persistent cart."""
        if db.session.get(BaseDataset, dataset_id) is None:
            return False

        if user is None:
            dataset_ids = self._anonymous_dataset_ids()
            if dataset_id not in dataset_ids:
                dataset_ids.append(dataset_id)
                session[ANONYMOUS_CART_SESSION_KEY] = dataset_ids
            return True

        self.repository.add_dataset(user.id, dataset_id)
        return True

    def remove_dataset(self, dataset_id: int, user=None) -> None:
        """Remove a dataset from the current session or a user's persistent cart."""
        if user is None:
            dataset_ids = self._anonymous_dataset_ids()
            session[ANONYMOUS_CART_SESSION_KEY] = [item_id for item_id in dataset_ids if item_id != dataset_id]
            return

        self.repository.remove_dataset(user.id, dataset_id)

    def get_dataset_ids(self, user=None) -> list[int]:
        """IDs of the datasets in the current session's or a user's cart, in the order they were added.

        The anonymous cart lives in the session, so it can still hold the ID of a
        dataset deleted since then: only the ones that still exist are returned.
        """
        if user is not None:
            return self.repository.get_dataset_ids(user.id)

        dataset_ids = self._anonymous_dataset_ids()
        if not dataset_ids:
            return []
        existing_ids = set(db.session.scalars(select(BaseDataset.id).where(BaseDataset.id.in_(dataset_ids))).all())
        return [dataset_id for dataset_id in dataset_ids if dataset_id in existing_ids]

    def get_datasets(self, user=None) -> list[BaseDataset]:
        """Datasets in the current session's or a user's cart, in the order they were added."""
        dataset_ids = self.get_dataset_ids(user)
        if not dataset_ids:
            return []
        by_id = {dataset.id: dataset for dataset in BaseDataset.query.filter(BaseDataset.id.in_(dataset_ids)).all()}
        return [by_id[dataset_id] for dataset_id in dataset_ids if dataset_id in by_id]

    def count(self, user=None) -> int:
        """Number of datasets in the current session's or a user's cart."""
        return len(self.get_dataset_ids(user))

    def merge_anonymous_cart(self, user) -> None:
        """Persist the anonymous cart after login and clear it from the session."""
        dataset_ids = self._anonymous_dataset_ids()
        if not dataset_ids:
            session.pop(ANONYMOUS_CART_SESSION_KEY, None)
            return

        valid_ids = set(db.session.scalars(select(BaseDataset.id).where(BaseDataset.id.in_(dataset_ids))).all())
        self.repository.add_datasets(user.id, valid_ids)
        session.pop(ANONYMOUS_CART_SESSION_KEY, None)

    @staticmethod
    def _anonymous_dataset_ids() -> list[int]:
        dataset_ids = session.get(ANONYMOUS_CART_SESSION_KEY, [])
        if not isinstance(dataset_ids, list):
            return []
        return list(dict.fromkeys(item for item in dataset_ids if isinstance(item, int) and not isinstance(item, bool)))
