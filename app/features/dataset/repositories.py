import logging
from datetime import datetime, timezone
from typing import Optional

from flask_login import current_user
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import desc, func

from app.features.dataset.models import (
    Author,
    BaseDataset,
    DOIMapping,
    DSDownloadRecord,
    DSMetaData,
    DSViewRecord,
    UVLDataset,
)

logger = logging.getLogger(__name__)


def _normalize_utc_naive(dt: datetime) -> datetime:
    """Normaliza un datetime a UTC sin tzinfo para comparar con DATETIME de MariaDB."""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _get_ranked_datasets_in_range(
    session,
    record_model,
    date_column,
    start_date: datetime,
    end_date: datetime,
    limit: Optional[int] = None,
    only_synchronized: bool = True,
) -> list[dict]:
    """Agrega eventos en BD dentro de [start_date, end_date] evitando N+1 y conteos multiplicados."""
    if limit is not None and limit <= 0:
        return []

    start_utc = _normalize_utc_naive(start_date)
    end_utc = _normalize_utc_naive(end_date)
    if start_utc > end_utc:
        return []

    # Subconsulta escalar correlacionada: obtiene el primer Author (menor id) sin
    # multiplicar filas en la agregación cuando un dataset tiene varios autores.
    main_author_subq = (
        session.query(Author.name)
        .filter(Author.ds_meta_data_id == DSMetaData.id)
        .order_by(Author.id.asc())
        .limit(1)
        .correlate(DSMetaData)
        .scalar_subquery()
    )

    total_col = func.count(record_model.id).label("total")
    query = (
        session.query(
            BaseDataset.id.label("dataset_id"),
            DSMetaData.title.label("title"),
            main_author_subq.label("main_author"),
            total_col,
            DSMetaData.dataset_doi.label("dataset_doi"),
        )
        .select_from(record_model)
        .join(BaseDataset, record_model.dataset_id == BaseDataset.id)
        .join(DSMetaData, BaseDataset.ds_meta_data_id == DSMetaData.id)
        .filter(date_column >= start_utc, date_column <= end_utc)
    )

    if only_synchronized:
        query = query.filter(DSMetaData.dataset_doi.isnot(None))

    query = query.group_by(
        BaseDataset.id,
        DSMetaData.id,
        DSMetaData.title,
        DSMetaData.dataset_doi,
        BaseDataset.created_at,
    ).order_by(desc(total_col), desc(BaseDataset.created_at), BaseDataset.id.asc())

    if limit is not None:
        query = query.limit(limit)

    return [
        {
            "dataset_id": int(row.dataset_id),
            "title": row.title,
            "main_author": row.main_author,
            "total": int(row.total),
            "dataset_doi": row.dataset_doi,
        }
        for row in query.all()
    ]


class AuthorRepository(BaseRepository):
    def __init__(self):
        super().__init__(Author)


class DSDownloadRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSDownloadRecord)

    def total_dataset_downloads(self) -> int:
        return self.model.query.count()

    def find_by_user_dataset_cookie(self, user_id, dataset_id: int, cookie: str):
        return self.model.query.filter_by(user_id=user_id, dataset_id=dataset_id, download_cookie=cookie).first()

    def count_downloads_by_dataset_ids(self, dataset_ids: list[int]) -> dict[int, int]:
        if not dataset_ids:
            return {}
        rows = (
            self.model.query.with_entities(self.model.dataset_id, func.count(self.model.id))
            .filter(self.model.dataset_id.in_(dataset_ids))
            .group_by(self.model.dataset_id)
            .all()
        )
        return {dataset_id: int(count) for dataset_id, count in rows}

    def get_top_datasets_in_range(
        self,
        start_date: datetime,
        end_date: datetime,
        limit: Optional[int] = None,
        only_synchronized: bool = True,
    ) -> list[dict]:
        """Devuelve el ranking de datasets por descargas en [start_date, end_date]."""
        return _get_ranked_datasets_in_range(
            session=self.session,
            record_model=self.model,
            date_column=self.model.download_date,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            only_synchronized=only_synchronized,
        )


class DSMetaDataRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSMetaData)

    def filter_by_doi(self, doi: str) -> Optional[DSMetaData]:
        return self.model.query.filter_by(dataset_doi=doi).first()


class DSViewRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSViewRecord)

    def total_dataset_views(self) -> int:
        return self.model.query.count()

    def the_record_exists(self, dataset: BaseDataset, user_cookie: str):
        return self.model.query.filter_by(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_cookie=user_cookie,
        ).first()

    def create_new_record(self, dataset: BaseDataset, user_cookie: str) -> DSViewRecord:
        return self.create(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_date=datetime.now(timezone.utc),
            view_cookie=user_cookie,
        )

    def get_top_datasets_in_range(
        self,
        start_date: datetime,
        end_date: datetime,
        limit: Optional[int] = None,
        only_synchronized: bool = True,
    ) -> list[dict]:
        """Devuelve el ranking de datasets por visualizaciones en [start_date, end_date]."""
        return _get_ranked_datasets_in_range(
            session=self.session,
            record_model=self.model,
            date_column=self.model.view_date,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            only_synchronized=only_synchronized,
        )


class DataSetRepository(BaseRepository):
    def __init__(self):
        super().__init__(BaseDataset)

    def create(self, commit: bool = True, **kwargs) -> UVLDataset:
        """Mantiene la creación por defecto de UVLDataset para el flujo UVL existente."""
        instance = UVLDataset(**kwargs)
        self.session.add(instance)
        if commit:
            self.session.commit()
        else:
            self.session.flush()
        return instance

    def get_synchronized(self, current_user_id: int) -> list[BaseDataset]:
        return (
            self.model.query.join(DSMetaData)
            .filter(BaseDataset.user_id == current_user_id, DSMetaData.dataset_doi.isnot(None))
            .order_by(self.model.created_at.desc())
            .all()
        )

    def get_unsynchronized(self, current_user_id: int) -> list[BaseDataset]:
        return (
            self.model.query.join(DSMetaData)
            .filter(BaseDataset.user_id == current_user_id, DSMetaData.dataset_doi.is_(None))
            .order_by(self.model.created_at.desc())
            .all()
        )

    def get_unsynchronized_dataset(self, current_user_id: int, dataset_id: int) -> Optional[BaseDataset]:
        return (
            self.model.query.join(DSMetaData)
            .filter(
                BaseDataset.user_id == current_user_id,
                BaseDataset.id == dataset_id,
                DSMetaData.dataset_doi.is_(None),
            )
            .first()
        )

    def count_synchronized_datasets(self):
        return self.model.query.join(DSMetaData).filter(DSMetaData.dataset_doi.isnot(None)).count()

    def count_unsynchronized_datasets(self):
        return self.model.query.join(DSMetaData).filter(DSMetaData.dataset_doi.is_(None)).count()

    def paginate_for_user(self, user_id: int, page: int, per_page: int):
        return (
            self.model.query.filter(BaseDataset.user_id == user_id)
            .order_by(BaseDataset.created_at.desc())
            .paginate(page=page, per_page=per_page, error_out=False)
        )

    def count_for_user(self, user_id: int) -> int:
        return self.model.query.filter(BaseDataset.user_id == user_id).count()

    def latest_synchronized(self):
        return (
            self.model.query.join(DSMetaData)
            .filter(DSMetaData.dataset_doi.isnot(None))
            .order_by(desc(self.model.id))
            .limit(5)
            .all()
        )

    def get_synchronized_excluding(self, exclude_dataset_id: int) -> list[BaseDataset]:
        return (
            self.model.query.join(DSMetaData)
            .filter(BaseDataset.id != exclude_dataset_id, DSMetaData.dataset_doi.isnot(None))
            .order_by(self.model.created_at.desc(), self.model.id.desc())
            .all()
        )


class DOIMappingRepository(BaseRepository):
    def __init__(self):
        super().__init__(DOIMapping)

    def get_new_doi(self, old_doi: str) -> str:
        return self.model.query.filter_by(dataset_doi_old=old_doi).first()
