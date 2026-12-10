# WI-5.1 y WI-5.2: algoritmo de recomendaciones y bloque visual *Related datasets*

- **Issues:** `#24` (`WI-5.1` / `WI209-1`) y `#25` (`WI-5.2` / `WI209-2`), sub-issues de `#5` (*Automatic dataset recommendations*, issue `#209` original).
- **Ramas:** `feat/24-algoritmo-recomendaciones` y `feat/25-bloque-ui-docs-recomendaciones` (ambas integradas en `trunk`).
- **Autores:** Raúl Jiménez Pérez (`@RaulJimPer`), Rocío Morato Aguilar (`@Rma816`).
- **Decisiones registradas:** [DEC-007](../diario/decisiones/DEC-007-bloque-related-datasets-y-documentacion.md).

---

## Objetivo

Permitir que, al consultar un dataset publicado en el hub, el sistema sugiera hasta $N$ datasets publicados relacionados (*Related datasets*) combinando similitud de contenido (**tags** y **autores** compartidos), popularidad (**descargas** registradas en `DSDownloadRecord`) y **recencia** (`created_at`), excluyendo siempre el propio dataset y los borradores no publicados.

---

## 1. Definición formal de variables

Sea $d$ el dataset objetivo (`target_dataset`), $c$ un dataset candidato publicado (`candidate_dataset`, con $c.\text{id} \neq d.\text{id}$ y $c.\text{dataset\_doi} \neq \texttt{None}$) y $t_{\text{now}}$ el instante de referencia en UTC:

| Símbolo | Significado | Origen en el código (`app/features/dataset/services.py`) |
| --- | --- | --- |
| $d$ | Dataset objetivo cuya página se visualiza | Parámetro `target_dataset` de `calculate_recommendation_score` |
| $c$ | Dataset candidato publicado | Elemento de `DataSetRepository.get_synchronized_excluding(d.id)` |
| $t_{\text{now}}$ | Marca temporal de referencia normalizada a UTC | Parámetro `now` (por defecto `datetime.now(timezone.utc)`) |
| $S_{\text{tags}}(d, c)$ | Número de etiquetas normalizadas compartidas ($\in \mathbb{Z}_{\ge 0}$) | `len(_extract_normalized_tags(d) & _extract_normalized_tags(c))` |
| $S_{\text{authors}}(d, c)$ | Número de autores coincidentes por nombre o ORCID ($\in \mathbb{Z}_{\ge 0}$) | `_count_shared_authors(d, c)` |
| $D(c)$ | Total acumulado de descargas de $c$ ($\in \mathbb{Z}_{\ge 0}$) | `DSDownloadRecordRepository.count_downloads_by_dataset_ids`, acotado con `max(0, int(downloads_count or 0))` |
| $\text{age\_days}(c)$ | Antigüedad de $c$ en días desde `c.created_at` hasta $t_{\text{now}}$ ($\ge 0$) | `max(0.0, (reference_now - created_utc).total_seconds() / 86400.0)` |
| $R(c, t_{\text{now}})$ | Factor hiperbólico de recencia ($\in [0, 1]$) | `_calculate_recency_factor(c.created_at, now=t_now)` |

---

## 2. Fórmula matemática completa

La puntuación de similitud y relevancia de un candidato $c$ respecto a $d$ se define en `DataSetService.calculate_recommendation_score` como una combinación lineal ponderada de cuatro términos aditivos:

$$\text{score}(d, c, t_{\text{now}}) = W_{\text{tag}} \cdot S_{\text{tags}}(d, c) + W_{\text{author}} \cdot S_{\text{authors}}(d, c) + W_{\text{download}} \cdot \ln\!\big(1 + D(c)\big) + W_{\text{recency}} \cdot R(c, t_{\text{now}})$$

Sustituyendo las constantes vigentes en `DataSetService`:

$$\text{score}(d, c, t_{\text{now}}) = 3.0 \cdot S_{\text{tags}}(d, c) + 2.0 \cdot S_{\text{authors}}(d, c) + 1.0 \cdot \ln\!\big(1 + D(c)\big) + 1.0 \cdot \frac{1.0}{1.0 + \text{age\_days}(c) / 30.0}$$

*(Cuando `c.created_at` es `None`, el cuarto término toma exactamente el valor $0.0$.)*

---

## 3. Pesos y parámetros configurados en `DataSetService`

| Constante en `DataSetService` | Símbolo | Valor | Papel en el cálculo |
| --- | --- | --- | --- |
| `RECOMMENDATION_TAG_WEIGHT` | $W_{\text{tag}}$ | `3.0` | Peso por cada etiqueta (`tag`) normalizada compartida |
| `RECOMMENDATION_AUTHOR_WEIGHT` | $W_{\text{author}}$ | `2.0` | Peso por cada autor compartido (por nombre normalizado u ORCID) |
| `RECOMMENDATION_DOWNLOAD_WEIGHT` | $W_{\text{download}}$ | `1.0` | Peso aplicado al logaritmo natural $\ln(1 + D(c))$ |
| `RECOMMENDATION_RECENCY_WEIGHT` | $W_{\text{recency}}$ | `1.0` | Peso aplicado al factor de recencia en $(0, 1]$ |
| `RECOMMENDATION_RECENCY_HALF_LIFE_DAYS` | $H$ | `30.0` | Semivida en días del decaimiento hiperbólico (a los 30 días vale `0.5`) |
| `DEFAULT_RECOMMENDATIONS_LIMIT` | $N$ | `5` | Límite máximo de recomendaciones devueltas por defecto |

---

## 4. Explicación detallada de cada término

### 4.1. Coincidencia de etiquetas (`tags`)
Implementado en `_extract_normalized_tags(dataset)`:
1. Lee `dataset.ds_meta_data.tags` (cadena separada por comas).
2. Divide por `,`, elimina espacios iniciales/finales (`strip()`) y pasa a minúsculas (`lower()`), descartando tokens vacíos.
3. Forma un conjunto sin duplicados $\text{tags}(x)$ por dataset y calcula la cardinalidad de la intersección:

$$S_{\text{tags}}(d, c) = |\text{tags}(d) \cap \text{tags}(c)|$$

Cada etiqueta en común suma `3.0` puntos.

### 4.2. Coincidencia de autores (`authors`)
Implementado en `_count_shared_authors(target_dataset, candidate_dataset)`:
1. Del dataset objetivo $d$ se construyen dos conjuntos normalizados (`.strip().lower()`, ignorando valores `None` o vacíos):
   - $N_d$: conjunto de nombres de autor de $d$.
   - $O_d$: conjunto de identificadores `orcid` de $d$.
2. Para cada fila `author` de `candidate_dataset.ds_meta_data.authors` (nombre $n$, ORCID $o$ normalizados), se evalúa en este orden estricto (`if ... elif ...`):
   - Si $n \neq \text{""}$ y $n \in N_d$, se añade `"name:" + n` al conjunto `matched_keys`.
   - En caso contrario (`elif`), si $o \neq \text{""}$ y $o \in O_d$, se añade `"orcid:" + o` a `matched_keys`.
3. Devuelve $S_{\text{authors}}(d, c) = |\text{matched\_keys}|$, multiplicado por `2.0`.

> **Matiz del código:** al usar `elif`, si un mismo autor coincide simultáneamente por nombre y por ORCID en una misma fila de candidato, solo se contabiliza una vez (`"name:..."`).

### 4.3. Factor de popularidad (`downloads`)
1. `DSDownloadRecordRepository.count_downloads_by_dataset_ids(dataset_ids)` consulta en una única sentencia SQL (`COUNT(DSDownloadRecord.id)` agrupado por `dataset_id`) el total histórico de descargas de todos los candidatos.
2. En `calculate_recommendation_score`, las descargas se sanean con `safe_downloads = max(0, int(downloads_count or 0))` y se transforman con `math.log1p(safe_downloads)`:

$$\text{aporte\_descargas}(c) = 1.0 \cdot \ln(1 + D(c))$$

La función logarítmica amortigua los conteos muy altos para evitar que un dataset muy descargado sin relación temática supere con facilidad a otro que sí comparte etiquetas o autores ($1$ tag = $+3.0 \approx \ln(20.09)$, equivalente a $\sim 19$ descargas sin ninguna coincidencia).

### 4.4. Factor de recencia (`created_at`)
Implementado en `_calculate_recency_factor(created_at, now=None)`:
1. Convierte tanto `now` como `created_at` a UTC (`_ensure_utc`: si un `datetime` no tiene zona horaria, se interpreta como UTC).
2. Calcula la antigüedad en días reales (`total_seconds() / 86400.0`) acotada inferiormente a `0.0`:

$$\text{age\_days}(c) = \max\!\left(0.0,\; \frac{t_{\text{now}}^{\text{UTC}} - \text{created\_at}^{\text{UTC}}(c)}{86400.0}\right)$$

3. Aplica un decaimiento hiperbólico con semivida $H = 30.0$ días:

$$R(c, t_{\text{now}}) = \begin{cases} 0.0 & \text{si } c.\text{created\_at} \text{ es } \texttt{None} \\ \dfrac{1.0}{1.0 + \text{age\_days}(c) / 30.0} & \text{en otro caso} \end{cases}$$

- Publicado hoy ($\text{age\_days} = 0$): $R = 1.0$.
- Publicado hace 30 días ($\text{age\_days} = 30$): $R = 0.5$.
- Publicado hace 90 días ($\text{age\_days} = 90$): $R = 0.25$.

---

## 5. Tratamiento de valores ausentes, extremos y elegibilidad

- **Solo datasets publicados:** `DataSetRepository.get_synchronized_excluding(dataset.id)` filtra `DSMetaData.dataset_doi.isnot(None)`. Los borradores locales nunca aparecen.
- **Exclusión del dataset actual:** `DataSet.id != dataset.id` impide la autorrecomendación.
- **Dataset nulo o límite no positivo:** si `dataset is None` o `limit <= 0`, `get_recommendations` devuelve `[]`.
- **Sin tags o sin autores:** si `tags` es `None`/vacío o `authors` está vacío, el término correspondiente aporta `0`.
- **Fallback sin coincidencias temáticas:** cualquier otro dataset publicado con $0$ tags y $0$ autores en común sigue siendo candidato válido con puntuación base procedente de descargas y recencia ($\text{score} \ge 0$), evitando que el bloque quede vacío mientras existan otros datasets publicados en el hub. Solo se obtiene `[]` cuando no existe ningún otro dataset publicado.
- **Sin descargas o fecha futura:** `downloads_count=None` o negativo pasa a `0` ($\ln(1)=0.0$); una fecha `created_at` posterior a `now` se acota a `age_days = 0.0` ($R = 1.0$).
- **Consultas SQL y carga de relaciones:** los candidatos publicados se obtienen en 1 consulta (`get_synchronized_excluding`) y todas las descargas se agregan en 1 consulta (`GROUP BY dataset_id` mediante `count_downloads_by_dataset_ids`), aunque el acceso posterior a las relaciones `ds_meta_data` y `authors` en Python usa la carga perezosa por defecto de SQLAlchemy (`lazy='select'`).

---

## 6. Interpretación del resultado, ordenación y desempate

`get_recommendations` ordena todos los candidatos en Python de mayor a menor mediante la clave compuesta descendente:

$$\big(\text{score}(d, c, t_{\text{now}}),\;\; \text{timestamp}_{\text{UTC}}(c.\text{created\_at}),\;\; c.\text{id} \text{ or } 0\big)$$

En caso de empate exacto en la puntuación, prevalece el candidato más reciente (`created_at` mayor; si es `None`, timestamp `0.0`), y si persiste el empate, el de mayor `id`. Finalmente devuelve los primeros `[:limit]` objetos `DataSet`.

---

## 7. Ejemplo numérico completo y reproducible

Supongamos el instante de referencia $t_{\text{now}} = \text{2026-11-30 12:00 UTC}$ y un dataset objetivo $d$:
- `tags`: `"Valorant, Esports, VCT"` $\implies \text{tags}(d) = \{\text{"valorant"}, \text{"esports"}, \text{"vct"}\}$.
- `authors`: `[{"name": "Payán, Pedro", "orcid": "0000-0001-0000-0001"}, {"name": "Jiménez, Raúl", "orcid": None}]`.

Evaluamos tres candidatos publicados:

1. **Candidato $c_1$:** `tags = "valorant, vct, fps"`, autores `[{"name": "P. Payán", "orcid": "0000-0001-0000-0001"}, {"name": "jiménez, raúl", "orcid": None}]`, $D(c_1) = 10$, antigüedad $30.0$ días:
   - Tags compartidos: $\text{tags}(c_1) \cap \text{tags}(d) = \{\text{"valorant"}, \text{"vct"}\} \implies S_{\text{tags}} = 2 \implies 3.0 \times 2 = 6.0000$.
   - Autores compartidos: `"P. Payán"` coincide por ORCID (`orcid:0000-0001-0000-0001`) y `"jiménez, raúl"` coincide por nombre normalizado (`name:jiménez, raúl`) $\implies S_{\text{authors}} = 2 \implies 2.0 \times 2 = 4.0000$.
   - Descargas: $1.0 \times \ln(1 + 10) = \ln(11) \approx 2.3979$.
   - Recencia: $1.0 \times \frac{1}{1 + 30.0 / 30.0} = 0.5000$.
   - **Total $c_1$:** $6.0000 + 4.0000 + 2.3979 + 0.5000 = \mathbf{12.8979}$.

2. **Candidato $c_2$:** `tags = "valorant"`, sin autores en común, muy popular ($D(c_2) = 100$) y recién publicado ($\text{age\_days} = 0.0$):
   - Tags compartidos: $\{\text{"valorant"}\} \implies S_{\text{tags}} = 1 \implies 3.0 \times 1 = 3.0000$.
   - Autores compartidos: $0 \implies 0.0000$.
   - Descargas: $1.0 \times \ln(1 + 100) = \ln(101) \approx 4.6151$.
   - Recencia: $1.0 \times \frac{1}{1 + 0.0 / 30.0} = 1.0000$.
   - **Total $c_2$:** $3.0000 + 0.0000 + 4.6151 + 1.0000 = \mathbf{8.6151}$.

3. **Candidato $c_3$ (*fallback* sin coincidencia temática):** `tags = "cs2"`, sin autores en común, $D(c_3) = 0$, antigüedad $90.0$ días:
   - Tags compartidos: $0 \implies 0.0000$.
   - Autores compartidos: $0 \implies 0.0000$.
   - Descargas: $1.0 \times \ln(1 + 0) = 0.0000$.
   - Recencia: $1.0 \times \frac{1}{1 + 90.0 / 30.0} = \frac{1}{4} = 0.2500$.
   - **Total $c_3$:** $0.0000 + 0.0000 + 0.0000 + 0.2500 = \mathbf{0.2500}$.

**Orden final devuelto:** $c_1\;(12.8979) > c_2\;(8.6151) > c_3\;(0.2500)$.

---

## 8. Contrato del servicio e integración visual (WI-5.2 / #25)

### Contrato en `DataSetService`
- `calculate_recommendation_score(target_dataset, candidate_dataset, downloads_count=0, now=None) -> float`: función pura desacoplada de la base de datos.
- `get_recommendations(dataset, limit=5, now=None) -> list[DataSet]`: devuelve los objetos `DataSet` ordenados (no devuelve la puntuación numérica).

### Integración en rutas y plantilla (`#25`)
- **Vista pública por DOI** (`app/features/dataset/routes.py`, función `subdomain_index`): llama a `dataset_service.get_recommendations(dataset)` con su límite por defecto (`limit=5`) y pasa `related_datasets` a `dataset/view_dataset.html`.
- **Vista de borradores locales** (`get_unsynchronized_dataset`): pasa explícitamente `related_datasets=[]` sin invocar al servicio de recomendaciones.
- **Bloque visual** (`app/features/dataset/templates/dataset/view_dataset.html`, `#related-datasets-card`):
  - Se ubica como una tarjeta independiente en la columna principal (`col-xl-8`), inmediatamente debajo de la tarjeta principal de descripción/metadatos y encima de `Related publication`.
  - Si `related_datasets` está vacío, el bloque se oculta por completo (`{% if related_datasets %}`).
  - Cada recomendación muestra título enlazado a `/doi/<doi>/` (`url_for('dataset.subdomain_index', ...)`), tipo de publicación, hasta 3 autores principales (con `et al.` si hay más) y hasta 4 etiquetas si existen, sin mostrar la puntuación numérica y evitando selectores `.list-group-item div.col-8` o `<h1>` reservados a los tests Selenium existentes.
