Reportes de competencia · Publicidad
==================================

Acceso: Publicidad → Reportes → Precios, `/publicidad/reportes/precios/`.
Sólo el rol `publicidad` puede consultar, revisar, actualizar y exportar.
La Rotonda no está incluida, por indicación del usuario.

Se consultan folletos públicos de Yaguar Salta, Maxiconsumo (enlace Moreno) y
Vital Salta. Vital se filtra por la relación oficial de sucursales de cada
folleto (Salta, id 26); no se usa la sucursal predeterminada Abasto. Maxiconsumo
conserva explícitamente el alcance Moreno / zona del folleto. Nunca se presentan
estos importes como precios de una sucursal distinta.

Alcance: hasta tres folletos por comercio, priorizando las ofertas semanales y
de fin de semana; Maxiconsumo toma el semanal más reciente publicado y el folleto
de fin de semana. No es una descarga exhaustiva del catálogo de los comercios.
Las URLs se descubren en cada consulta; no se fijan IDs de folletos particulares.
Cambios de estructura, bloqueos o errores se informan sin borrar consultas previas.

Los importes son candidatos: pueden ser finales, sin IVA, con medio de pago,
descuentos o reintegros. Todos empiezan pendientes. El usuario debe revisar la
descripción, importe, vigencia y condiciones contra la imagen y el PDF guardados.
Se conserva el texto original, método de lectura, fecha, página, archivo y SHA-256.
Si faltan centavos, el formulario exige ingresarlos y Excel deja el importe
numérico vacío hasta que exista una revisión explícita. No se recalculan ofertas.
La revisión usa versiones para evitar sobrescribir cambios concurrentes.

La actualización es manual (botón Actualizar), con cola, una tarea activa por
comercio y límite de una consulta por hora; si falla se puede reintentar tras
cinco minutos. La interfaz muestra el progreso. No se configuró actualización
programada. Se conserva la última recopilación completa; si no hay ninguna,
pueden consultarse resultados parciales, identificados como tales.

Arquitectura aislada
-------------------
`publicidad_reportes.py`: vistas y API, sólo Flask/stdlib; openpyxl para Excel.
`reportes_competencia`: SQLite, descubrimiento, extracción y colector.
No utiliza PostgreSQL, Redis, productos internos, cenefas ni transmisiones.
No hay tareas pesadas ni conexiones externas desde los procesos web.

Datos: `.local/reportes-competencia`, configurable con `COMPETENCIA_DATA_DIR`.
Contiene SQLite, PDFs por hash e imágenes de evidencia. Excluir de Git e incluir
en el respaldo del servidor. No se borran observaciones ni consultas históricas.
El rol Publicidad comparte las revisiones. Los archivos sólo se sirven después
de comprobar sesión y rol; se validan las rutas y no se permiten rutas arbitrarias.

Colector: contenedor separado definido en `compose.reportes.yml`. No publica
puertos ni monta archivos maestros o bases comerciales. Ejecuta como UID/GID
1001 del servidor, configurable por COMPETENCIA_UID/COMPETENCIA_GID. El directorio
compartido usa grupo 1001 y modo 2770; SQLite modo 0660. El proceso web de MegaSIP
mantiene sus permisos actuales. Configurar COMPETENCIA_GID si se cambia de grupo.

Límites: CPU 0,75, RAM 768 MB, tmpfs 256 MB, sin capacidades Linux, sin privilegios
adicionales y sistema raíz de sólo lectura. Poppler y Tesseract español se instalan
en esta imagen, sin agregar dependencias a la imagen existente de MegaSIP.
Se intenta texto del PDF; si no hay importes detectables se usa reconocimiento de
imagen. Límites por tarea: tres PDFs, 32 MB por PDF, 60 páginas por PDF y 90 por
consulta, 5.000 observaciones y 30 minutos. Al alcanzar 2 GB de almacenamiento se
detienen nuevas recopilaciones para que Sistemas defina una política de archivo.

Sólo se descargan URLs HTTPS de los dominios oficiales permitidos. Se verifican
los destinos de red y redirecciones; no se inicia sesión ni se eluden bloqueos.
Las descargas tienen tiempo y tamaño máximos. Los comandos reciben argumentos
estructurados, sin shell. No se ejecuta contenido del PDF como código.

Operación
---------
Desde la raíz del proyecto:
`docker compose -p megasip-reportes -f compose.reportes.yml up -d --build`
`docker compose -p megasip-reportes -f compose.reportes.yml logs --tail 50`
Detener únicamente el colector:
`docker compose -p megasip-reportes -f compose.reportes.yml stop`
Las consultas y exportaciones previas continúan disponibles con el colector detenido.
La cola pendiente vuelve a procesarse al arrancar. Una tarea que se interrumpe
queda identificada como fallida para permitir una nueva consulta explícita.

Excel respeta los filtros, distingue pendientes/confirmados/descartados y contiene
una hoja de notas. Se neutralizan textos que podrían interpretarse como fórmulas.
Si el resultado supera 20.000 filas se pide ajustar filtros; no se trunca el archivo.

Validación aislada:
`python -m unittest discover -s tests -p test_reportes_competencia.py -v`
Las pruebas usan SQLite temporal; no requieren ni conectan bases comerciales.
