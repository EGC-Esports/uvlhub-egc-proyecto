# WI-6: Carrito de datasets y descarga conjunta

- **Work Item:** `#6` (`Download own dataset` / issue `#184` del repositorio original), dificultad media.
- **Sub-issues:** `#26` (`WI-6.1`, persistencia del carrito), `#27` (`WI-6.2`, interfaz) y `#28` (`WI-6.3`, descarga ZIP y registro de descargas). Las tres están integradas en `trunk`.
- **Feature:** `app/features/cart` (incluida en `[tool.splent].features` de `pyproject.toml`).

## Persistencia (`WI-6.1`, #26)

El feature `cart` ofrece operaciones JSON:

- `POST /cart/<dataset_id>` añade un dataset existente al carrito.
- `DELETE /cart/<dataset_id>` elimina el dataset del carrito.

Para visitantes, los IDs se guardan en la sesión firmada de Flask bajo la clave
`anonymous_cart_dataset_ids`; el carrito dura lo mismo que esa sesión. Al
iniciar sesión (incluidos el registro y la autenticación en dos pasos), sus
datasets existentes se copian al carrito persistente y se quita la lista
anónima de la sesión. Las operaciones son idempotentes: un dataset no aparece
duplicado.

Para leer el carrito, `ShoppingCartService.get_dataset_ids(user)` devuelve los IDs
en el orden en que se añadieron y `count(user)` cuántos hay. Con `user=None`
leen el carrito de la sesión e ignoran los IDs de datasets que ya no existen.

Los carritos autenticados se almacenan en `shopping_cart`. El modelo
`CarroCompra` actúa como entidad intermedia entre `User` y `BaseDataset`; las
claves foráneas eliminan las filas asociadas al borrar el usuario o el dataset.
La migración `006` crea la tabla y la restricción única por usuario y dataset.

## Interfaz (`WI-6.2`, #27)

- **Página del carrito (`GET /cart`):** lista los datasets en el orden en que se
  añadieron, con su tipo, número de ficheros y tamaño, y un botón para quitar
  cada uno. Sin datasets, invita a buscarlos en Explore. También hay una
  entrada «Cart» en el menú lateral.
- **Contador:** la barra superior muestra un icono de carrito con el número de
  datasets y enlaza a `/cart`. Lo rellena el procesador de contexto del
  feature (`cart_count` y `cart_dataset_ids`). La plantilla base solo lo pinta
  si esas variables existen, así que quitar `cart` de `[tool.splent]` quita el
  contador sin romper la página. Si la base de datos falla, el contador
  tampoco sale y la página se muestra igual (incluidas las de error).
- **Botones «Add to cart» / «Remove from cart»:** en la vista del dataset (junto a
  «Download all») y en cada tarjeta de Explore. Cualquier elemento con
  `data-cart-toggle` y `data-dataset-id` funciona como botón; el script del
  feature hace `POST` o `DELETE /cart/<id>`, actualiza todos los botones de ese
  dataset en la página y pone el contador con el `count` de la respuesta.
- **JSON:** `POST` y `DELETE /cart/<id>` devuelven `dataset_id`, `in_cart` y
  `count` además del mensaje. `GET /cart/items` devuelve `dataset_ids` y
  `count`.

## Descarga conjunta (`WI-6.3`, #28)

- **Botón:** la página del carrito muestra «Download models (<tamaño>)» (`#cart-download-button`), con el tamaño total de los ficheros de todos los datasets. Cada dataset de la lista enseña también el suyo.
- **Ruta `GET /cart/download`:** funciona igual para visitantes y usuarios autenticados. Por cada dataset del carrito:
  1. `DataSetService.build_download_archive` comprime su carpeta `uploads/user_<id>/dataset_<id>` en `dataset_<id>.zip`, con los ficheros dentro de una carpeta `dataset_<id>/`. Es el mismo ZIP que da «Download all» en la vista del dataset, así que sirve para UVL y para CSV de Esports.
  2. Su contenido se copia dentro de un único `datasets.zip`, conservando la carpeta de origen de cada dataset para que los ficheros con el mismo nombre no se pisen.
  3. Se borra la carpeta temporal del ZIP individual (`shutil.rmtree`), aunque falle la copia.
  4. Se registra la descarga del dataset (`DSDownloadRecordService.record_download`) y la de cada uno de sus ficheros (`HubfileDownloadRecordService.record_download`), usando la cookie `file_download_cookie` (la misma que emplea la descarga de ficheros individuales `/file/download/<id>`, mientras que la descarga directa de un dataset `/dataset/download/<id>` usa `download_cookie`). Así las descargas del carrito cuentan en las estadísticas y en [trending](wi-7-trending-datasets.md), una vez por usuario o cookie y dataset.
- Si el navegador no traía la cookie `file_download_cookie`, la respuesta la crea con dos años de vida.
- **Pruebas:** `app/features/cart/tests/test_unit.py`, `test_service.py` y `test_integration.py` (combinación de los ZIP, carpetas de origen y registro de cada fichero) y `test_selenium.py` (descarga de todos los datasets del carrito desde la interfaz).
- **Limitación:** la carpeta temporal donde se genera `datasets.zip` se deja al sistema operativo tras enviar el fichero, igual que hace `build_download_archive`.
