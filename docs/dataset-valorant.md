# Documentación técnica del dataset de Valorant — Esports-hub

Este documento describe el origen, la estructura original en SQLite, el esquema final en CSV, los criterios de selección y el proceso técnico de generación del dataset de partidas profesionales de **Valorant** utilizado como dominio inicial de **Esports-hub** (véase [DEC-001](diario/decisiones/DEC-001-dominio-valorant.md)).

## 1. Fuente de información

- **Origen:** Kaggle — [Valorant Pro Matches Full Data](https://www.kaggle.com/datasets/visualize25/valorant-pro-matches-full-data)
- **Formato de origen:** Base de datos SQLite (`valorant.sqlite`) compuesta por **4 tablas**:
  - `Matches` (7.818 registros, 12 columnas)
  - `Games` (15.888 registros, 36 columnas)
  - `Game_Rounds` (15.531 registros, 4 columnas) — **excluida**
  - `Game_Scoreboard` (157.939 registros, 28 columnas)

## 2. Tablas originales de SQLite

### 2.1. `Matches` (7.818 registros · 12 columnas)

| Columna | Descripción |
| --- | --- |
| `MatchID` | Identificador único del enfrentamiento |
| `Date` | Fecha del enfrentamiento |
| `Patch` | Versión/parche del juego *(excluida en el CSV)* |
| `EventID` | Identificador del torneo *(excluida en el CSV)* |
| `EventName` | Nombre del torneo o evento |
| `EventStage` | Fase del torneo |
| `Team1ID` | Identificador del equipo 1 *(excluida en el CSV)* |
| `Team2ID` | Identificador del equipo 2 *(excluida en el CSV)* |
| `Team1` | Nombre del equipo 1 |
| `Team2` | Nombre del equipo 2 |
| `Team1_MapScore` | Mapas ganados por el equipo 1 |
| `Team2_MapScore` | Mapas ganados por el equipo 2 |

### 2.2. `Games` (15.888 registros · 36 columnas)

Contiene la información de cada mapa jugado dentro de un enfrentamiento:

`GameID`, `MatchID`, `Map`, `Team1ID`, `Team2ID`, `Team1`, `Team2`, `Winner`, `Team1_TotalRounds`, `Team2_TotalRounds`, `Team1_SideFirstHalf`, `Team2_SideFirstHalf`, `Team1_RoundsFirstHalf`, `Team1_RoundsSecondtHalf`, `Team1_RoundsOT`, `Team2_RoundsFirstHalf`, `Team2_RoundsSecondtHalf`, `Team2_RoundsOT`, `Team1_PistolWon`, `Team1_Eco`, `Team1_EcoWon`, `Team1_SemiEco`, `Team1_SemiEcoWon`, `Team1_SemiBuy`, `Team1_SemiBuyWon`, `Team1_FullBuy`, `Team1_FullBuyWon`, `Team2_PistolWon`, `Team2_Eco`, `Team2_EcoWon`, `Team2_SemiEco`, `Team2_SemiEcoWon`, `Team2_SemiBuy`, `Team2_SemiBuyWon`, `Team2_FullBuy`, `Team2_FullBuyWon`.

### 2.3. `Game_Rounds` (15.531 registros · 4 columnas — excluida)

Columnas: `GameID`, `Team1ID`, `Team2ID`, `RoundHistory`. Se excluye del CSV final porque el nivel de granularidad elegido es por jugador y mapa, no ronda a ronda.

### 2.4. `Game_Scoreboard` (157.939 registros · 28 columnas)

`GameID`, `PlayerID`, `PlayerName`, `TeamAbbreviation`, `Agent`, `ACS`, `Kills`, `Deaths`, `Assists`, `PlusMinus`, `KAST_Percent`, `ADR`, `HS_Percent`, `FirstKills`, `FirstDeaths`, `FKFD_PlusMinus`, `Num_2Ks`, `Num_3Ks`, `Num_4Ks`, `Num_5Ks`, `OnevOne`, `OnevTwo`, `OnevThree`, `OnevFour`, `OnevFive`, `Econ`, `Plants`, `Defuses`.

## 3. Esquema final del CSV de Esports-hub

- **Granularidad:** una fila por **jugador y mapa**.
- **Dimensiones:** **157.939 filas** y **24 columnas** (24 campos procedentes de `Matches`, `Games` y `Game_Scoreboard`).

| # | Columna CSV | Tipo | Procedencia | Descripción |
| --- | --- | --- | --- | --- |
| 1 | `match_date` | `TEXT` | `Matches.Date` | Fecha del enfrentamiento |
| 2 | `event_name` | Texto | `Matches.EventName` | Nombre del torneo o evento |
| 3 | `event_stage` | Texto | `Matches.EventStage` | Fase del evento |
| 4 | `team1` | Texto | `Matches.Team1` | Nombre del equipo 1 |
| 5 | `team2` | Texto | `Matches.Team2` | Nombre del equipo 2 |
| 6 | `team1_map_score` | Entero | `Matches.Team1_MapScore` | Mapas ganados por el equipo 1 |
| 7 | `team2_map_score` | Entero | `Matches.Team2_MapScore` | Mapas ganados por el equipo 2 |
| 8 | `map` | Texto | `Games.Map` | Nombre del mapa jugado |
| 9 | `winner` | Texto | `Games.Winner` | Equipo ganador del mapa |
| 10 | `team1_total_rounds` | Entero | `Games.Team1_TotalRounds` | Rondas totales del equipo 1 en el mapa |
| 11 | `team2_total_rounds` | Entero | `Games.Team2_TotalRounds` | Rondas totales del equipo 2 en el mapa |
| 12 | `player_name` | Texto | `Game_Scoreboard.PlayerName` | Nombre del jugador |
| 13 | `player_team` | Texto | `Game_Scoreboard.TeamAbbreviation` | Abreviatura del equipo del jugador |
| 14 | `agent` | Texto | `Game_Scoreboard.Agent` | Agente utilizado en el mapa |
| 15 | `acs` | `INTEGER` | `Game_Scoreboard.ACS` | *Average Combat Score* |
| 16 | `kills` | Entero | `Game_Scoreboard.Kills` | Eliminaciones realizadas |
| 17 | `deaths` | Entero | `Game_Scoreboard.Deaths` | Muertes sufridas |
| 18 | `assists` | Entero | `Game_Scoreboard.Assists` | Asistencias realizadas |
| 19 | `adr` | `INTEGER` | `Game_Scoreboard.ADR` | Daño medio por ronda |
| 20 | `hs_percent` | `REAL` | `Game_Scoreboard.HS_Percent` | Porcentaje de disparos a la cabeza |
| 21 | `first_kills` | Entero | `Game_Scoreboard.FirstKills` | Primeras bajas conseguidas |
| 22 | `first_deaths` | Entero | `Game_Scoreboard.FirstDeaths` | Primeras muertes sufridas |
| 23 | `plants` | Entero | `Game_Scoreboard.Plants` | Veces que plantó la *Spike* |
| 24 | `defuses` | Entero | `Game_Scoreboard.Defuses` | Veces que desactivó la *Spike* |

## 4. Criterios de selección y exclusión

- **Excluidas:**
  - Tabla `Game_Rounds` completa (detalle ronda a ronda).
  - `Patch` de `Matches`.
  - Columnas de economía y desglose por mitades/rondas de `Games` (`Team1_Eco`, `Team1_FullBuy`, `Team1_RoundsFirstHalf`, etc.) y `Econ` de `Game_Scoreboard`.
  - Estadísticas derivadas o de detalle granular: multi-kills (`Num_2Ks`..`Num_5Ks`), *clutches* (`OnevOne`..`OnevFive`), `KAST_Percent`, `PlusMinus` y `FKFD_PlusMinus`.
  - Identificadores internos originales (`PlayerID`, `EventID`, `Team1ID`, `Team2ID`, `MatchID` y `GameID` no se exportan al CSV; `MatchID` y `GameID` solo se utilizan para los `JOIN`).
- **Tratamiento de nulos y ordenación:**
  - Los valores nulos se conservan como **celdas vacías** (no se sustituyen automáticamente por `0`).
  - El dataset se ordena por **fecha descendente** (`Matches.Date DESC`).

## 5. Proceso técnico de generación del CSV (6 pasos)

1. **Preparación:** situar el fichero `valorant.sqlite` junto al script Python de exportación.
2. **Conexión y lectura:** abrir la base de datos SQLite con `sqlite3` y ejecutar la consulta mediante `pandas`.
3. **Unión de tablas (`INNER JOIN`):** combinar `Game_Scoreboard` con `Games` mediante `GameID`, y con `Matches` mediante `MatchID`.
4. **Selección y normalización:** proyectar las 24 columnas seleccionadas y renombrarlas a `snake_case` homogéneo.
5. **Exportación y depuración:** ordenar de forma descendente por fecha y exportar con `df.to_csv(..., index=False, encoding="utf-8-sig")` omitiendo `row_id` (la identidad en base de datos la aporta la clave primaria heredada de `BaseDataset`).
6. **Validación final:** comprobar que el CSV resultante tiene exactamente **24 columnas** y conserva los **157.939 registros** sin pérdida ni duplicación.

## 6. Consulta SQL utilizada

```sql
SELECT
    m.Date AS match_date,
    m.EventName AS event_name,
    m.EventStage AS event_stage,
    m.Team1 AS team1,
    m.Team2 AS team2,
    m.Team1_MapScore AS team1_map_score,
    m.Team2_MapScore AS team2_map_score,
    g.Map AS map,
    g.Winner AS winner,
    g.Team1_TotalRounds AS team1_total_rounds,
    g.Team2_TotalRounds AS team2_total_rounds,
    s.PlayerName AS player_name,
    s.TeamAbbreviation AS player_team,
    s.Agent AS agent,
    s.ACS AS acs,
    s.Kills AS kills,
    s.Deaths AS deaths,
    s.Assists AS assists,
    s.ADR AS adr,
    s.HS_Percent AS hs_percent,
    s.FirstKills AS first_kills,
    s.FirstDeaths AS first_deaths,
    s.Plants AS plants,
    s.Defuses AS defuses
FROM Game_Scoreboard AS s
INNER JOIN Games AS g ON s.GameID = g.GameID
INNER JOIN Matches AS m ON g.MatchID = m.MatchID
ORDER BY m.Date DESC, m.MatchID, g.GameID, s.TeamAbbreviation, s.PlayerName;
```

## 7. Resultado y observaciones

- **Total de registros:** `157.939` filas.
- **Total de columnas:** `24` columnas (24 campos de dominio).
- **Codificación:** `UTF-8` con BOM (`utf-8-sig`) para compatibilidad directa con herramientas de análisis y hojas de cálculo.
- **Integridad de nulos:** los valores ausentes en origen permanecen vacíos en el CSV y no se rellenan con ceros artificiales.

## 8. Carga inicial de `EsportsDataset`

El seeder `EsportsSeeder` (`app/features/esports/seeders.py`, `priority = 3`, tras `AuthSeeder` y `DataSetSeeder`) crea **un único dataset** `EsportsDataset` en la tabla polimórfica `data_set` (`dataset_type = 'esports'`) perteneciente a `user1@example.com`, junto con su `DSMetaData` (`Valorant Esports Dataset`, DOI `10.1234/esports-valorant`) y su `Author`.

El recurso comprimido `app/features/esports/csv/valorant_esports_dataset.csv.gz` (las **157.939 filas** y 24 columnas con delimitador `;` y codificación UTF-8 con BOM) se valida íntegramente antes de persistir mediante `validate_esports_csv` (`app/features/esports/validators.py`), se descomprime de forma atómica en `uploads/user_<id>/dataset_<id>/valorant_esports_dataset.csv` y se registra como **un único `Hubfile`** (`file.dataset_id` apuntando al dataset, con `feature_model_id = NULL`, `size` y `checksum` MD5 reales). El seeder es idempotente por `dataset_doi` y repara el fichero o el `Hubfile` si faltaran sin duplicar datasets ni dejar huérfanos en caso de error.

La carga inicial se ejecuta junto con el resto de datos de ejemplo:

```bash
rosemary db:seed -y
```

Para ejecutar únicamente este seeder, la base debe tener antes el usuario de ejemplo:

```bash
rosemary db:seed auth
rosemary db:seed esports
```

El seeder necesita el recurso comprimido incluido en el repositorio y no descarga datos de Internet.

## 9. Validación sintáctica y flujo de subida CSV (`WI-1.4`, `#11`)

### 9.1. Reglas del validador (`app/features/esports/validators.py`)

La función `validate_esports_csv(path)` (junto con `validate_csv_filename` y `parse_csv_row`) valida el archivo antes de aceptarlo en almacenamiento temporal o persistirlo en disco y base de datos:

- **Nombre de archivo (`validate_csv_filename`):** exige extensión `.csv` (insensible a mayúsculas), nombre base no vacío y ausencia de separadores de ruta, secuencias `..` o bytes nulos.
- **Sintaxis y codificación:** lectura en `UTF-8` (con o sin BOM mediante `utf-8-sig`), delimitador `;` y análisis estricto de comillas (`csv.DictReader(..., strict=True)`). Rechaza archivos vacíos, codificaciones no UTF-8, bytes nulos, comillas mal cerradas y uso de `,` como delimitador único.
- **Cabeceras (`_validate_headers`):** exige exactamente las **24 columnas** oficiales en el orden definido en `CSV_COLUMNS`, sin normalización silenciosa de nombres, sin columnas vacías, sin duplicados, sin columnas faltantes y sin columnas adicionales.
- **Estructura tabular y datos (`parse_csv_row`):**
  - Cada fila debe contener exactamente 24 campos (rechaza filas incompletas, filas con columnas extra y filas completamente vacías).
  - Las celdas vacías dentro de una fila con datos se conservan como `None`.
  - **Columnas enteras no negativas (`>= 0`):** `team1_map_score`, `team2_map_score`, `team1_total_rounds`, `team2_total_rounds`, `acs`, `kills`, `deaths`, `assists`, `adr`, `first_kills`, `first_deaths`, `plants`, `defuses`.
  - **Porcentaje decimal en `[0.0, 1.0]` finito:** `hs_percent`.
  - **Fecha (`match_date`):** formato `%d/%m/%Y %H:%M:%S` (o `%d/%m/%Y %H:%M`).
- **Mensajes de error:** devuelven descripciones claras en español indicando la línea y columna afectadas cuando corresponde, sin exponer rutas internas ni trazas del servidor.

### 9.2. Flujo de subida y convivencia con UVL

1. **Formulario y Dropzone (`/dataset/upload`):** `DataSetForm` (`app/features/dataset/forms.py`) incorpora `dataset_type` (`uvl` o `esports`, preseleccionable con `?type=esports`) y `csv_files` (`CsvFileForm` en `app/features/esports/forms.py`). `upload_dataset.html` adapta dinámicamente Dropzone (`.csv` y parámetro `dataset_type=esports` para Esports; `.uvl` para UVL).
2. **Subida temporal (`POST /dataset/file/upload`):** `DataSetService.save_temp_file` selecciona `EsportsService.save_temp_csv` para `esports` o `DataSetService.save_temp_uvl` para `uvl`. En Esports, el archivo se valida en staging antes de moverlo a la carpeta temporal del usuario (`uploads/temp/<user_id>`), evitando guardar archivos inválidos.
3. **Creación y persistencia (`POST /dataset/upload`):** `DataSetService.upload_dataset` delega los datasets `esports` en `EsportsService.create_from_form`, que revalida los CSV temporales, crea de forma atómica `DSMetaData`, `Author`, `EsportsDataset` (`dataset_type = 'esports'`) y los `Hubfile` con `dataset_id` (`feature_model_id = NULL`), y mueve los CSV a `uploads/user_<id>/dataset_<id>/`. El flujo UVL (`save_temp_uvl`, `create_from_form`, `move_feature_models` y Zenodo) permanece intacto.

### 9.3. Ejecución de pruebas de validación y subida

```bash
# Pruebas unitarias del validador CSV (sin base de datos)
pytest app/features/esports/tests/test_unit.py -q

# Pruebas de servicio e integración de Esports y regresión UVL (con MariaDB en ejecución)
pytest app/features/esports/tests app/features/dataset/tests -m "not e2e and not load" -q
```

## 10. Sincronización con Zenodo/fakenodo y descarga ZIP (`WI-1.6`, `#13`)

Un dataset de Esports se publica y se descarga igual que uno UVL ([DEC-015](diario/decisiones/DEC-015-sincronizacion-zenodo-comun-a-todos-los-tipos.md)):

1. **Sincronización (`POST /dataset/upload`):** tras guardar el dataset en local, `DataSetService.sync_with_zenodo` crea la deposición, sube cada CSV de `dataset.files()` con `ZenodoService.upload_dataset_file`, la publica y guarda el DOI. Con `ZENODO_API_URL` apuntando a fakenodo no hace falta token y el DOI tiene la forma `10.5072/fakenodo.<id>` ([DEC-014](diario/decisiones/DEC-014-publicacion-doi-y-versionado-fakenodo.md)).
2. **Si Zenodo falla:** sin deposición, el dataset se queda en local y la subida responde `200`. Si falla después de crearla, también responde `200`, pero con el aviso «no se pudo sincronizar con Zenodo» y el `dataset_id`. En ambos casos el dataset aparece en la lista de datasets locales de `/dataset/list` y se puede descargar.
3. **Descarga (`GET /dataset/download/<id>`):** devuelve un ZIP con la carpeta `dataset_<id>/` y los CSV tal como se subieron, los mismos ficheros (mismo checksum) que se publican en Zenodo/fakenodo, y registra la descarga en `DSDownloadRecord`.

Para probarlo a mano, con la aplicación levantada y `ZENODO_API_URL=http://localhost:5000/fakenodo/api/deposit/depositions` en el `.env`:

1. Inicia sesión y abre `/dataset/upload?type=esports`.
2. Sube `app/features/esports/csv/valorant-data-example.csv`, rellena título y descripción, acepta y pulsa **Upload**.
3. En `/dataset/list` el dataset sale entre los sincronizados con su DOI de fakenodo; desde su página se descarga el ZIP.

```bash
# Pruebas de sincronización y descarga (con MariaDB en ejecución)
pytest app/features/dataset/tests/test_zenodo_sync.py -q
```
