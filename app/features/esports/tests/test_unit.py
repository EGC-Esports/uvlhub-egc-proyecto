"""Unit tests for the esports feature — models, CSV schema, and validators."""

import csv
import gzip
from datetime import datetime
from pathlib import Path

import pytest

from app.features.dataset.models import BaseDataset
from app.features.esports.models import CSV_COLUMNS, CSV_DELIMITER, Esports, EsportsDataset
from app.features.esports.validators import parse_csv_row, validate_csv_filename, validate_esports_csv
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


@pytest.mark.parametrize(
    "valid_name, expected",
    [
        ("matches.csv", "matches.csv"),
        ("DATA.CSV", "DATA.CSV"),
        ("  valorant_matches.csv  ", "valorant_matches.csv"),
    ],
)
def test_validate_csv_filename_accepts_valid_csv_names(valid_name, expected):
    assert validate_csv_filename(valid_name) == expected


@pytest.mark.parametrize(
    "invalid_name",
    [
        None,
        "",
        "   ",
        ".csv",
        "model.uvl",
        "matches.csv.txt",
        "../evil.csv",
        "dir/file.csv",
        "dir\\file.csv",
        "bad\x00.csv",
    ],
)
def test_validate_csv_filename_rejects_invalid_names(invalid_name):
    with pytest.raises(ValueError):
        validate_csv_filename(invalid_name)


def test_validate_esports_csv_accepts_multiple_rows_boundary_metrics_and_encodings(tmp_path):
    row_min = _sample_row(
        match_date="08/01/2022 15:30:00",
        team1_map_score="0",
        team2_map_score="0",
        team1_total_rounds="0",
        team2_total_rounds="0",
        acs="0",
        kills="0",
        deaths="0",
        assists="0",
        adr="0",
        hs_percent="0.0",
        first_kills="0",
        first_deaths="0",
        plants="0",
        defuses="0",
    )
    row_max_hs_and_optionals = _sample_row(
        match_date="08/01/2022 15:30",
        player_team="",
        agent="",
        adr="",
        hs_percent="1.0",
        plants="",
        defuses="",
    )
    rows = [
        [row_min[c] for c in CSV_COLUMNS],
        [row_max_hs_and_optionals[c] for c in CSV_COLUMNS],
    ]

    # UTF-8 without BOM
    plain_utf8 = tmp_path / "plain_utf8.csv"
    with plain_utf8.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=CSV_DELIMITER)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(rows)
    assert validate_esports_csv(plain_utf8) == 2

    # UTF-8 with BOM
    bom_utf8 = _write_csv(tmp_path / "bom_utf8.csv", CSV_COLUMNS, rows)
    assert validate_esports_csv(bom_utf8) == 2


def test_validate_esports_csv_rejects_syntactic_and_encoding_errors(tmp_path):
    whitespace_only = tmp_path / "spaces.csv"
    whitespace_only.write_text("   \n  \n", encoding="utf-8")
    with pytest.raises(ValueError, match="vacío"):
        validate_esports_csv(whitespace_only)

    latin1_file = tmp_path / "latin1.csv"
    row = [_sample_row(player_name="Peña")[c] for c in CSV_COLUMNS]
    content = CSV_DELIMITER.join(CSV_COLUMNS) + "\n" + CSV_DELIMITER.join(row) + "\n"
    latin1_file.write_bytes(content.encode("latin-1"))
    with pytest.raises(ValueError, match="codificación"):
        validate_esports_csv(latin1_file)

    nul_file = tmp_path / "nul.csv"
    nul_row = CSV_DELIMITER.join(_sample_row(player_name="\x00bad")[c] for c in CSV_COLUMNS)
    nul_file.write_bytes(f"{CSV_DELIMITER.join(CSV_COLUMNS)}\n{nul_row}\n".encode("utf-8"))
    with pytest.raises(ValueError, match="formato CSV inválido"):
        validate_esports_csv(nul_file)

    bad_quotes = tmp_path / "bad_quotes.csv"
    bad_quotes_row = ";".join(_sample_row(event_name='"unclosed quote')[c] for c in CSV_COLUMNS)
    bad_quotes.write_text(f"{CSV_DELIMITER.join(CSV_COLUMNS)}\n{bad_quotes_row}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="formato CSV inválido"):
        validate_esports_csv(bad_quotes)

    comma_delim = tmp_path / "comma.csv"
    comma_delim.write_text(
        ",".join(CSV_COLUMNS) + "\n" + ",".join(_sample_row()[c] for c in CSV_COLUMNS) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="delimitador"):
        validate_esports_csv(comma_delim)


def test_validate_esports_csv_rejects_header_structure_errors(tmp_path):
    row = [_sample_row()[c] for c in CSV_COLUMNS]

    empty_col_header = _write_csv(tmp_path / "empty_col.csv", (*CSV_COLUMNS[:-1], ""), [row])
    with pytest.raises(ValueError, match="columnas vacías"):
        validate_esports_csv(empty_col_header)

    duplicate_header = _write_csv(tmp_path / "dup.csv", (*CSV_COLUMNS[:-1], "match_date"), [row])
    with pytest.raises(ValueError, match="columnas duplicadas: match_date"):
        validate_esports_csv(duplicate_header)

    missing_required = _write_csv(tmp_path / "missing_req.csv", CSV_COLUMNS[:-1], [row[:-1]])
    with pytest.raises(ValueError, match="Faltan columnas obligatorias.*defuses"):
        validate_esports_csv(missing_required)

    extra_header = _write_csv(tmp_path / "extra_header.csv", (*CSV_COLUMNS, "row_id"), [[*row, "1"]])
    with pytest.raises(ValueError, match="columnas no permitidas: row_id"):
        validate_esports_csv(extra_header)

    reordered = _write_csv(tmp_path / "reordered.csv", tuple(reversed(CSV_COLUMNS)), [list(reversed(row))])
    with pytest.raises(ValueError, match="en este orden"):
        validate_esports_csv(reordered)

    spaced_header = _write_csv(tmp_path / "spaced.csv", (" match_date", *CSV_COLUMNS[1:]), [row])
    with pytest.raises(ValueError, match="columnas incorrectas"):
        validate_esports_csv(spaced_header)


def test_validate_esports_csv_rejects_empty_rows_and_invalid_metrics(tmp_path):
    empty_cells_row = _write_csv(tmp_path / "blank_row.csv", CSV_COLUMNS, [["" for _ in CSV_COLUMNS]])
    with pytest.raises(ValueError, match="la fila está vacía"):
        validate_esports_csv(empty_cells_row)

    whitespace_row = tmp_path / "ws_row.csv"
    whitespace_row.write_text(f"{CSV_DELIMITER.join(CSV_COLUMNS)}\n   \n", encoding="utf-8")
    with pytest.raises(ValueError, match="la fila está vacía"):
        validate_esports_csv(whitespace_row)

    for bad_kills, pattern in [("-1", "negativo"), ("1.5", "entero"), ("abc", "entero")]:
        bad_row = _sample_row(kills=bad_kills)
        path = _write_csv(tmp_path / f"bad_kills_{bad_kills}.csv", CSV_COLUMNS, [[bad_row[c] for c in CSV_COLUMNS]])
        with pytest.raises(ValueError, match=pattern):
            validate_esports_csv(path)

    for bad_hs, pattern in [
        ("-0.01", "entre 0 y 1"),
        ("1.01", "entre 0 y 1"),
        ("nan", "entre 0 y 1"),
        ("inf", "entre 0 y 1"),
        ("abc", "número decimal"),
    ]:
        bad_row = _sample_row(hs_percent=bad_hs)
        path = _write_csv(tmp_path / f"bad_hs_{bad_hs}.csv", CSV_COLUMNS, [[bad_row[c] for c in CSV_COLUMNS]])
        with pytest.raises(ValueError, match=pattern):
            validate_esports_csv(path)

    impossible_date = _sample_row(match_date="31/02/2022 15:30:00")
    bad_date_path = _write_csv(
        tmp_path / "impossible_date.csv", CSV_COLUMNS, [[impossible_date[c] for c in CSV_COLUMNS]]
    )
    with pytest.raises(ValueError, match="match_date"):
        validate_esports_csv(bad_date_path)


def test_parse_csv_row_rejects_booleans_for_numeric_columns():
    with pytest.raises(ValueError, match="entero"):
        parse_csv_row(_sample_row(kills=True))
    with pytest.raises(ValueError, match="decimal"):
        parse_csv_row(_sample_row(hs_percent=False))
