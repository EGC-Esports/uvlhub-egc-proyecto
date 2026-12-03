import csv
import gzip
import zlib
from datetime import datetime
from pathlib import Path

CSV_DELIMITER = ";"
MATCH_DATE_FORMAT = "%d/%m/%Y %H:%M:%S"
_LEGACY_MATCH_DATE_FORMAT = "%d/%m/%Y %H:%M"
_MISSING = object()

CSV_COLUMNS = (
    "match_date",
    "event_name",
    "event_stage",
    "team1",
    "team2",
    "team1_map_score",
    "team2_map_score",
    "map",
    "winner",
    "team1_total_rounds",
    "team2_total_rounds",
    "player_name",
    "player_team",
    "agent",
    "acs",
    "kills",
    "deaths",
    "assists",
    "adr",
    "hs_percent",
    "first_kills",
    "first_deaths",
    "plants",
    "defuses",
)

_INTEGER_COLUMNS = frozenset(
    {
        "team1_map_score",
        "team2_map_score",
        "team1_total_rounds",
        "team2_total_rounds",
        "acs",
        "kills",
        "deaths",
        "assists",
        "adr",
        "first_kills",
        "first_deaths",
        "plants",
        "defuses",
    }
)

_FLOAT_COLUMNS = frozenset({"hs_percent"})


def _parse_match_date(value):
    if value is None or isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise TypeError("match_date debe ser una cadena o un datetime")

    value = value.strip()
    if not value:
        return None
    for date_format in (MATCH_DATE_FORMAT, _LEGACY_MATCH_DATE_FORMAT):
        try:
            return datetime.strptime(value, date_format)
        except ValueError:
            continue
    raise ValueError(f"match_date debe tener el formato {MATCH_DATE_FORMAT}")


def parse_csv_row(row: dict) -> dict:
    """Convierte una fila leída de un CSV de Esports a sus tipos correspondientes.

    Las celdas vacías se conservan como ``None`` (sin sustituirlas por ``0``),
    tal como especifica ``docs/dataset-valorant.md``.
    """
    parsed = {}
    for column in CSV_COLUMNS:
        raw_value = row.get(column)
        if raw_value is _MISSING:
            raise ValueError(f"Falta la columna requerida: {column}")
        if raw_value is None or (isinstance(raw_value, str) and raw_value.strip() == ""):
            parsed[column] = None
        elif column in _INTEGER_COLUMNS:
            parsed[column] = int(raw_value)
        elif column in _FLOAT_COLUMNS:
            parsed[column] = float(raw_value)
        elif column == "match_date":
            parsed[column] = _parse_match_date(str(raw_value).strip())
        else:
            parsed[column] = str(raw_value).strip()
    return parsed


def validate_esports_csv(path: Path) -> int:
    """Valida un fichero CSV (o ``.csv.gz``) de Esports y devuelve el número de filas válidas."""
    if not path.is_file():
        raise FileNotFoundError(f"No se encuentra el CSV de Esports: {path}")

    opener = gzip.open if path.suffix.lower() == ".gz" else open
    try:
        with opener(path, "rt", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file, delimiter=CSV_DELIMITER, restval=_MISSING)
            if not reader.fieldnames:
                raise ValueError("El CSV de Esports está vacío o no contiene cabecera.")
            if tuple(reader.fieldnames) != CSV_COLUMNS:
                raise ValueError(f"El CSV debe tener estas columnas, en este orden: {', '.join(CSV_COLUMNS)}")

            row_count = 0
            for line_number, row in enumerate(reader, start=2):
                if None in row:
                    raise ValueError(f"El CSV contiene columnas adicionales en la línea {line_number}.")
                try:
                    parse_csv_row(row)
                except (TypeError, ValueError) as error:
                    raise ValueError(f"Fila inválida en la línea {line_number}: {error}") from error
                row_count += 1
    except (OSError, EOFError, zlib.error, UnicodeDecodeError, csv.Error) as error:
        raise ValueError(f"No se pudo leer el CSV de Esports '{path.name}': {error}") from error

    if row_count == 0:
        raise ValueError("El CSV de Esports no contiene ninguna fila de datos.")

    return row_count
