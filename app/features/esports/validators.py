import csv
import gzip
import math
import os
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


def validate_csv_filename(filename: str | None) -> str:
    """Valida que el nombre de fichero corresponda a un archivo ``.csv`` seguro."""
    if not isinstance(filename, str):
        raise ValueError("No se ha proporcionado un archivo CSV válido.")

    cleaned = filename.strip()
    if not cleaned:
        raise ValueError("El nombre del archivo CSV no puede estar vacío.")

    if "/" in cleaned or "\\" in cleaned or ".." in cleaned or "\x00" in cleaned:
        raise ValueError("El nombre del archivo CSV no es válido.")

    base, ext = os.path.splitext(cleaned)
    if ext.lower() != ".csv" or not base.strip():
        raise ValueError("Solo se admiten archivos con extensión .csv.")

    return cleaned


def _validate_headers(fieldnames: list[str] | None) -> None:
    """Valida las cabeceras del CSV frente al esquema oficial de 24 columnas."""
    if not fieldnames or (len(fieldnames) == 1 and (fieldnames[0] is None or fieldnames[0].strip() == "")):
        raise ValueError("El archivo CSV está vacío o no contiene cabecera.")

    if any(col is None or col.strip() == "" for col in fieldnames):
        raise ValueError("La cabecera del CSV contiene columnas vacías.")

    if any("\x00" in col for col in fieldnames):
        raise ValueError("La cabecera del CSV contiene caracteres nulos no válidos (formato CSV inválido).")

    seen: set[str] = set()
    duplicates: list[str] = []
    for col in fieldnames:
        if col in seen and col not in duplicates:
            duplicates.append(col)
        seen.add(col)
    if duplicates:
        raise ValueError(f"La cabecera del CSV contiene columnas duplicadas: {', '.join(duplicates)}.")

    if len(fieldnames) == 1 and "," in fieldnames[0]:
        raise ValueError("La cabecera del CSV no tiene las columnas esperadas. Asegúrate de usar ';' como delimitador.")

    field_set = set(fieldnames)
    missing = [col for col in CSV_COLUMNS if col not in field_set]
    extra = [col for col in fieldnames if col not in CSV_COLUMNS]

    if missing and extra:
        raise ValueError(
            f"La cabecera del CSV tiene columnas incorrectas. "
            f"Faltan: {', '.join(missing)}. No permitidas: {', '.join(extra)}."
        )
    if missing:
        raise ValueError(f"Faltan columnas obligatorias en el CSV: {', '.join(missing)}.")
    if extra:
        raise ValueError(f"El CSV contiene columnas no permitidas: {', '.join(extra)}.")

    if tuple(fieldnames) != CSV_COLUMNS:
        raise ValueError(f"El CSV debe tener estas columnas, en este orden: {', '.join(CSV_COLUMNS)}")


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
    raise ValueError(
        f"No se puede interpretar la fecha de la columna 'match_date' ('{value}'); "
        f"formato esperado {MATCH_DATE_FORMAT} o {_LEGACY_MATCH_DATE_FORMAT}"
    )


def _parse_non_negative_int(column: str, raw_value) -> int:
    if isinstance(raw_value, bool):
        raise ValueError(f"No se puede interpretar el valor de la columna '{column}' como entero")
    if isinstance(raw_value, int):
        parsed_int = raw_value
    else:
        raw_str = str(raw_value).strip()
        try:
            parsed_int = int(raw_str)
        except (ValueError, TypeError) as exc:
            raise ValueError(
                f"No se puede interpretar el valor '{raw_value}' de la columna '{column}' como entero"
            ) from exc
    if parsed_int < 0:
        raise ValueError(f"El valor de la columna '{column}' no puede ser negativo ({parsed_int})")
    return parsed_int


def _parse_unit_float(column: str, raw_value) -> float:
    if isinstance(raw_value, bool):
        raise ValueError(f"No se puede interpretar el valor de la columna '{column}' como número decimal")
    raw_str = str(raw_value).strip()
    try:
        parsed_float = float(raw_str)
    except (ValueError, TypeError) as exc:
        raise ValueError(
            f"No se puede interpretar el valor '{raw_value}' de la columna '{column}' como número decimal"
        ) from exc
    if not math.isfinite(parsed_float) or parsed_float < 0.0 or parsed_float > 1.0:
        raise ValueError(f"El valor de la columna '{column}' debe estar entre 0 y 1 ({raw_value})")
    return parsed_float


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
            parsed[column] = _parse_non_negative_int(column, raw_value)
        elif column in _FLOAT_COLUMNS:
            parsed[column] = _parse_unit_float(column, raw_value)
        elif column == "match_date":
            parsed[column] = _parse_match_date(str(raw_value).strip())
        else:
            parsed[column] = str(raw_value).strip()
    return parsed


def validate_esports_csv(path: Path) -> int:
    """Valida un fichero CSV (o ``.csv.gz``) de Esports y devuelve el número de filas válidas."""
    if not path.is_file():
        raise FileNotFoundError(f"No se encuentra el CSV de Esports: {path.name}")

    opener = gzip.open if path.suffix.lower() == ".gz" else open
    try:
        with opener(path, "rt", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file, delimiter=CSV_DELIMITER, restval=_MISSING, strict=True)
            _validate_headers(reader.fieldnames)

            row_count = 0
            for line_number, row in enumerate(reader, start=2):
                if None in row:
                    raise ValueError(f"El CSV contiene columnas adicionales en la línea {line_number}.")
                if any(isinstance(v, str) and "\x00" in v for v in row.values()):
                    raise ValueError(
                        f"Fila inválida en la línea {line_number}: contiene caracteres nulos (formato CSV inválido)."
                    )
                if all(v is _MISSING or v is None or (isinstance(v, str) and v.strip() == "") for v in row.values()):
                    raise ValueError(f"Fila inválida en la línea {line_number}: la fila está vacía.")
                try:
                    parse_csv_row(row)
                except (TypeError, ValueError) as error:
                    raise ValueError(f"Fila inválida en la línea {line_number}: {error}") from error
                row_count += 1
    except UnicodeDecodeError as error:
        raise ValueError(
            f"No se pudo leer el CSV de Esports '{path.name}': codificación no soportada (se requiere UTF-8)."
        ) from error
    except csv.Error as error:
        raise ValueError(f"No se pudo leer el CSV de Esports '{path.name}': formato CSV inválido ({error}).") from error
    except (OSError, EOFError, zlib.error) as error:
        raise ValueError(f"No se pudo leer el CSV de Esports '{path.name}': {error}") from error

    if row_count == 0:
        raise ValueError("El CSV de Esports no contiene ninguna fila de datos.")

    return row_count
