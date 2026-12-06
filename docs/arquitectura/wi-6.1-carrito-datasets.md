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
