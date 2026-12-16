# Medimaz Shopify sections

Archivos para agregar un diseno medico en Shopify sin modificar carrito, checkout ni formularios de compra del tema.

## Donde copiar

- `assets/medimaz.css` -> `assets/medimaz.css`
- `snippets/medimaz-product-card.liquid` -> `snippets/medimaz-product-card.liquid`
- `sections/header.liquid` -> `sections/header.liquid` reemplaza el header actual del tema
- `sections/medimaz-hero.liquid` -> `sections/medimaz-hero.liquid`
- `sections/medimaz-featured-products.liquid` -> `sections/medimaz-featured-products.liquid`
- `sections/medimaz-categories.liquid` -> `sections/medimaz-categories.liquid`
- `sections/medimaz-trust.liquid` -> `sections/medimaz-trust.liquid`
- `sections/medimaz-contact.liquid` -> `sections/medimaz-contact.liquid`

## Como usar

1. En Shopify, entra a `Online Store > Themes > Edit code`.
2. Crea o sube cada archivo en su carpeta correspondiente.
3. Si reemplazas `sections/header.liquid`, guarda una copia del header original antes de pegar el nuevo.
4. Regresa a `Customize`.
5. En el header, abre el grupo `Medimaz` y ajusta nombre, telefono, WhatsApp, colores, boton de catalogo y boton de contacto.
6. En la pagina principal, agrega estas secciones:
   - `Medimaz hero`
   - `Medimaz categorias`
   - `Medimaz destacados`
   - `Medimaz confianza`
   - `Medimaz contacto`
7. En `Medimaz destacados`, selecciona la coleccion de productos que quieres mostrar.
8. Ajusta telefono, WhatsApp, correo, imagenes y enlaces desde el editor visual.

## Nota

La seccion de destacados solo enlaza a las paginas de producto. El header conserva busqueda, cuenta, apps, carrito y notificacion de carrito de Dawn. No reemplaza el formulario de producto y no cambia el checkout de Shopify.
