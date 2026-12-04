"""Unit tests for the esports feature — models, CSV schema, and validators."""

import csv
import gzip
from datetime import datetime
from pathlib import Path

import pytest

from app.features.dataset.models import BaseDataset
from app.features.esports.models import CSV_COLUMNS, CSV_DELIMITER, Esports, EsportsDataset
from app.features.esports.validators import parse_csv_row, validate_esports_csv
from app.features.hubfile.models import Hubfile, _validate_hubfile_single_owner
from app.features.hubfile.services import HubfileService

pytestmark = pytest.mark.unit

EXAMPLE_CSV_PATH = Path(__file__).resolve().parents[1] / "csv" / "valorant-data-example.csv"


def _write_csv(path: Path, header: tuple[str, ...], rows: list[list[str]], *, compress: bool = False) -> Path:
    opener = gzip.open if compress else open
    with opener(path, "wt", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=CSV_DELIMITER)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)
    return path


def _sample_row(**overrides: str) -> dict[str, str]:
    base = dict.fromkeys(CSV_COLUMNS, "")
    base.update(
        {
            "match_date": "08/01/2022 15:30:00",
            "event_name": "Nerd Street Gamers",
            "event_stage": "Group Stage",
            "team1": "Booster Seat Gaming",
            "team2": "Pho Real",
            "team1_map_score": "2",
            "team2_map_score": "1",
            "map": "Breeze",
            "winner": "Booster Seat Gaming",
            "team1_total_rounds": "13",
            "team2_total_rounds": "7",
            "player_name": "Boltzy",
            "player_team": "Boos",
            "agent": "viper",
            "acs": "218",
            "kills": "17",
            "deaths": "12",
            "assists": "2",
            "adr": "141",
            "hs_percent": "0.19",
            "first_kills": "3",
            "first_deaths": "0",
            "plants": "0",
            "defuses": "0",
        }
    )
    base.update(overrides)
    return base


def test_esports_feature_is_registered_in_splent_configuration():
    import tomllib

    pyproject_path = Path(__file__).resolve().parents[4] / "pyproject.toml"
    splent = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))["tool"]["splent"]
    assert "esports" in splent["features"]


def test_esports_dataset_inherits_base_dataset_via_sti():
    assert issubclass(EsportsDataset, BaseDataset)
    assert Esports is EsportsDataset
    assert EsportsDataset.__table__.name == "data_set"
    assert EsportsDataset.__mapper_args__["polymorphic_identity"] == "esports"


def test_esports_dataset_does_not_define_match_row_columns():
    table_columns = {column.name for column in EsportsDataset.__table__.columns}
    assert table_columns == {"id", "user_id", "ds_meta_data_id", "created_at", "dataset_type"}
    for match_column in ("match_date", "team1", "kills", "deaths", "agent", "hs_percent"):
        assert match_column not in table_columns


def test_esports_dataset_files_returns_associated_hubfiles():
    empty_dataset = EsportsDataset()
    assert empty_dataset.files() == []
    assert empty_dataset.get_files_count() == 0
    assert empty_dataset.get_file_total_size() == 0

    csv_hubfile = Hubfile(name="valorant_esports_dataset.csv", checksum="abc", size=2048, dataset_id=9)
    dataset = EsportsDataset(id=9, csv_files=[csv_hubfile])
    assert dataset.files() == [csv_hubfile]
    assert dataset.get_files_count() == 1
    assert dataset.get_file_total_size() == 2048
    assert repr(dataset) == "EsportsDataset<9>"


def test_parse_csv_row_converts_types_and_preserves_empty_cells():
    parsed = parse_csv_row(_sample_row(player_team="", match_date="08/01/2022 15:30"))
    assert parsed["match_date"] == datetime(2022, 1, 8, 15, 30)
    assert parsed["kills"] == 17
    assert parsed["hs_percent"] == pytest.approx(0.19)
    assert parsed["player_team"] is None


def test_validate_esports_csv_accepts_example_csv_and_gzip(tmp_path):
    assert validate_esports_csv(EXAMPLE_CSV_PATH) == 100

    row = [_sample_row()[col] for col in CSV_COLUMNS]
    gz_path = _write_csv(tmp_path / "valid.csv.gz", CSV_COLUMNS, [row], compress=True)
    assert validate_esports_csv(gz_path) == 1


def test_validate_esports_csv_rejects_invalid_files(tmp_path):
    with pytest.raises(FileNotFoundError):
        validate_esports_csv(tmp_path / "missing.csv.gz")

    empty_file = tmp_path / "empty.csv"
    empty_file.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="vacío"):
        validate_esports_csv(empty_file)

    corrupt_gz = tmp_path / "corrupt.csv.gz"
    corrupt_gz.write_bytes(b"not-a-gzip-stream")
    with pytest.raises(ValueError, match="No se pudo leer"):
        validate_esports_csv(corrupt_gz)

    bad_header = _write_csv(tmp_path / "bad_header.csv", ("wrong", "cols"), [["a", "b"]])
    with pytest.raises(ValueError, match="columnas"):
        validate_esports_csv(bad_header)

    header_only = _write_csv(tmp_path / "header_only.csv", CSV_COLUMNS, [])
    with pytest.raises(ValueError, match="ninguna fila"):
        validate_esports_csv(header_only)

    row = [_sample_row()[col] for col in CSV_COLUMNS]
    extra_col = _write_csv(tmp_path / "extra.csv", CSV_COLUMNS, [row + ["extra"]])
    with pytest.raises(ValueError, match="columnas adicionales"):
        validate_esports_csv(extra_col)

    missing_col = _write_csv(tmp_path / "missing_col.csv", CSV_COLUMNS, [row[:-1]])
    with pytest.raises(ValueError, match="Falta la columna"):
        validate_esports_csv(missing_col)

    bad_row = dict(_sample_row(kills="not_an_int"))
    bad_int = _write_csv(tmp_path / "bad_int.csv", CSV_COLUMNS, [[bad_row[c] for c in CSV_COLUMNS]])
    with pytest.raises(ValueError, match="Fila inválida"):
        validate_esports_csv(bad_int)

    bad_date_row = dict(_sample_row(match_date="2022-99-99"))
    bad_date = _write_csv(tmp_path / "bad_date.csv", CSV_COLUMNS, [[bad_date_row[c] for c in CSV_COLUMNS]])
    with pytest.raises(ValueError, match="Fila inválida"):
        validate_esports_csv(bad_date)


def test_validate_hubfile_single_owner_enforces_exact_owner():
    _validate_hubfile_single_owner(None, None, Hubfile(name="u.uvl", checksum="a", size=1, feature_model_id=10))
    _validate_hubfile_single_owner(None, None, Hubfile(name="e.csv", checksum="b", size=2, dataset_id=20))

    with pytest.raises(ValueError, match="either a feature_model or a dataset"):
        _validate_hubfile_single_owner(None, None, Hubfile(name="orphan.csv", checksum="c", size=3))

    with pytest.raises(ValueError, match="either a feature_model or a dataset"):
        _validate_hubfile_single_owner(
            None, None, Hubfile(name="dual.csv", checksum="d", size=4, feature_model_id=10, dataset_id=20)
        )


def test_hubfile_service_read_text_reads_utf8_csv(tmp_path, monkeypatch):
    csv_file = tmp_path / "matches.csv"
    csv_file.write_text("player_name;agent\nPeña;Jett\n", encoding="utf-8")

    hubfile = Hubfile(name="matches.csv", checksum="abc", size=csv_file.stat().st_size, dataset_id=1)
    monkeypatch.setattr(HubfileService, "get_path_by_hubfile", lambda self, hf: str(csv_file))

    assert HubfileService().read_text(hubfile) == "player_name;agent\nPeña;Jett\n"
