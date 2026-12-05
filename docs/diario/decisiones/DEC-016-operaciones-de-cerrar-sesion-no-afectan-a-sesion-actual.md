# DEC-016: Las operaciones de cierre no afectan a la sesión actual

- **Fecha:** 5 de diciembre de 2026
- **Estado:** Aceptada
- **Participantes:** Rubén López Expósito (@RuLop816)
- **Relacionado con:** issue #23 (`WI-4.3` / `WI202-3`), issue padre #4 (`Active session management`)

## Contexto

La vista de perfil permite consultar las sesiones activas del usuario y ofrece acciones para cerrar sesiones. Es necesario decidir cómo deben comportarse estas acciones respecto a la sesión desde la que el usuario está operando, para evitar interrupciones y confusión con la opción habitual de cerrar sesión.

## Opciones consideradas

1. **Permitir cerrar también la sesión actual desde la vista de perfil**, mostrando el botón «Close session» en su fila y haciendo que «Close all other sessions» también la cierre.
   - Ventajas: se pueden gestionar todas las sesiones, incluida la actual, desde la vista de perfil.
   - Inconvenientes: cerrar la sesión en uso obliga a iniciar sesión de nuevo para continuar. También puede confundir al usuario al ofrecer varias formas de cerrar su sesión.
2. **Cerrar la sesión actual únicamente mediante «Log out»**, sin mostrar «Close session» en su fila y excluyéndola de la acción «Close all other sessions».
   - Ventajas: evita confusiones entre las distintas acciones y permite identificar la sesión actual mediante el indicador «Current session», sin un botón de cierre.
   - Inconvenientes: no se observa ningún inconveniente.

## Decisión

Se adopta la **opción 2**. La sesión actual no se puede cerrar desde su fila ni se verá afectada al cerrar las demás sesiones. Para cerrar la sesión actual, el usuario utilizará «Log out». No se considera necesario ofrecer otra forma de realizar esa acción desde la vista de perfil, y excluir la sesión actual evita errores de experiencia de usuario al cerrar las demás sesiones.

## Consecuencias

- La vista de perfil debe identificar cuál es la sesión actual.
- No se debe mostrar «Close session» en la fila de la sesión actual.
- «Close all other sessions» debe cerrar únicamente las sesiones distintas de la actual.
- El cierre de la sesión actual se realiza mediante «Log out».
