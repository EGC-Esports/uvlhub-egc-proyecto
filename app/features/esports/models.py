from app import db
from app.features.dataset.models import BaseDataset
from app.features.esports.validators import CSV_COLUMNS, CSV_DELIMITER

__all__ = ["CSV_COLUMNS", "CSV_DELIMITER", "Esports", "EsportsDataset"]


class EsportsDataset(BaseDataset):
    """Dataset de partidos de Esports en formato CSV (dominio Valorant, DEC-001).

    Comparte la tabla ``data_set`` mediante Single Table Inheritance
    (``dataset_type = 'esports'``). Los ficheros CSV completos se almacenan en
    disco y se registran como ``Hubfile`` enlazados mediante ``dataset_id``.
    """

    __mapper_args__ = {
        "polymorphic_identity": "esports",
    }

    csv_files = db.relationship(
        "Hubfile",
        backref="owner_dataset",
        lazy=True,
        cascade="all, delete",
        foreign_keys="Hubfile.dataset_id",
    )

    def files(self):
        """Ficheros CSV (``Hubfile``) asociados al dataset."""
        return list(self.csv_files)

    def __repr__(self):
        return f"EsportsDataset<{self.id}>"


Esports = EsportsDataset
