Publicidad → Cenefas (primera etapa)
==================================

Acceso: `/publicidad/cenefas/`, sólo con sesión de rol `publicidad`.

El editor ofrece los formatos actuales de sucursales (1, 2, 3 y 5 por hoja) y
farmacia (1, 2, 3 y 4). Usa los motores existentes con productos ficticios;
no consulta ni modifica productos, precios, transmisiones o históricos.

Permite seleccionar y arrastrar campos, cambiar tipografía, color, alineación,
fondo y posición; agregar textos propios, formas e imágenes PNG/JPG; deshacer,
rehacer, guardar borradores/copias y abrir una vista previa A4. Los campos del
producto mantienen su contenido dinámico. Guardar, descartar, eliminar y salir
sin guardar muestran una confirmación. Publicar está deshabilitado y no existe
un endpoint de publicación. Los módulos operativos no leen estos borradores.

Persistencia independiente: `.local/publicidad-cenefas/disenos.sqlite3` bajo la
raíz del proyecto (bind mount `/app`). Puede cambiarse con la variable
`PUBLICIDAD_CENEFAS_DIR`. El directorio se crea al primer acceso autorizado a los
borradores; no se abre ninguna base al importar el módulo. Incluir este directorio
en el respaldo del servidor; excluirlo de Git. El esquema se crea en SQLite,
sin migraciones en PostgreSQL ni cambios en Redis.

Los borradores son compartidos entre usuarios de Publicidad. Cada guardado
registra autor, fecha y versión. Una edición concurrente devuelve HTTP 409 y
mantiene el trabajo en pantalla: usar «Guardar como copia» para conservarlo.
La lista presenta los 200 borradores más recientes.

Seguridad: control de rol en todos los endpoints, token CSRF por sesión,
parámetros SQL y validación de documentos mediante listas permitidas. No se
admiten HTML/CSS/JavaScript arbitrarios ni imágenes externas/SVG. Hasta 30
elementos, 4 imágenes PNG de 1 MB y una solicitud de 8 MB. El navegador convierte
PNG/JPG a PNG de hasta 2048 px antes del guardado. Los iframes no ejecutan scripts.

Integración: importar y registrar `publicidad_cenefas_bp` en app.py y agregar su
enlace dentro del bloque de rol Publicidad de templates/base.html. No editar
`cenefas-print.js` ni `farmacia-impresion.js`.

Pruebas aisladas:
`python -m unittest discover -s tests -p test_publicidad_cenefas.py -v`
El test importa únicamente el nuevo blueprint, utiliza SQLite temporal y no
requiere PostgreSQL, Redis ni credenciales de producción.

Para retirar la primera etapa, quitar el registro/import y el enlace del menú.
Conservar SQLite para no perder borradores. No requiere revertir datos
comerciales. La integración futura con impresión/publicación debe definirse y
probarse por separado, incluida la política de reimpresión de históricos.

Farmacia · 8 por hoja horizontal
--------------------------------

Formato independiente del motor de impresión operativo: static/js/publicidad-farmacia-ocho.js.
A4 horizontal, 4 columnas por 2 filas, 5 mm de margen mínimo y 2 mm entre cenefas.
Medida inicial confirmada: 70,02 × 83,23 mm (referencia 827 × 983 px a 300 dpi).
El ancho puede ajustarse entre 50 y 70,25 mm; el alto conserva la proporción.
El área de datos ocupa 747 × 487 unidades, con origen (40,450) sobre el arte 827 × 983.

El SVG inicial es una recreación vectorial del marco suministrado como captura; no es el arte original.
La interfaz lo informa expresamente. Se puede cargar un PNG/JPG original desde el editor;
el navegador comprueba la proporción y lo convierte a PNG. El servidor valida dimensiones, tipo y tamaño.
El fondo queda bloqueado detrás de los datos y se guarda en el mismo documento del borrador.
Se usan fuentes disponibles (Arial); las fuentes Coolvetica no fueron suministradas ni instaladas.

El ajuste automático reduce sólo el tamaño tipográfico para encajar el texto, con un mínimo de 6 px.
No altera valores ni recalcula ofertas o promociones. Marca campos fuera del área o superpuestos.
Publicar continúa deshabilitado. Los formatos previos y las cenefas ya transmitidas no leen estos cambios.
Los documentos antiguos no necesitan migración de SQLite; los nuevos datos son propiedades opcionales del JSON.
