# WI-6.1: Carrito de datasets

El feature `cart` ofrece operaciones JSON, sin interfaz visual:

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

La descarga del carrito en un ZIP queda para `WI-6.3` (#28).
