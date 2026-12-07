# DEC-017: No mostrar la IP del dispositivo en la lista de sesiones

- **Fecha:** 5 de diciembre de 2026
- **Estado:** Aceptada
- **Participantes:** Rubén López Expósito (@RuLop816)
- **Relacionado con:** issue #23 (`WI-4.3` / `WI202-3`), issue padre #4 (`Active session management`), [DEC-016](./DEC-016-operaciones-de-cerrar-sesion-no-afectan-a-sesion-actual.md)

## Contexto

La vista de perfil permite consultar las sesiones activas de un usuario. Para decidir qué información incluir en la lista, se debe valorar si mostrar la IP del dispositivo aporta suficiente utilidad como para justificar exponer este dato sensible en pantalla.

## Opciones consideradas

1. **Mostrar la IP como una columna de cada sesión activa.**
   - Ventajas: aporta información adicional y puede ayudar a identificar el dispositivo desde el que se inició la sesión.
   - Inconvenientes: la IP es un dato sensible que podría quedar expuesto si alguien consigue acceder a la cuenta de otro usuario.
2. **No mostrar la IP en la lista de sesiones activas.**
   - Ventajas: protege la privacidad del usuario y reduce la exposición de datos sensibles.
   - Inconvenientes: cuando se usan agentes de usuario iguales o similares, puede ser más difícil distinguir cada sesión.

## Decisión

Se adopta la **opción 2**. Se prioriza la seguridad y la privacidad de los datos sensibles del usuario frente a ofrecer una descripción más detallada de cada sesión.

## Consecuencias

- La IP del dispositivo no se muestra en la vista de sesiones del usuario.
- La lista de sesiones no debe incluir una columna ni otro dato visible que exponga esa IP.
