/* Formato de impresión exclusivo de Farmacia. No comparte estilos de sucursales. */
(function () {
    "use strict";

    function escapar(valor) {
        return String(valor ?? "").replace(/[&<>"']/g, caracter => ({
            "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
        })[caracter]);
    }

    function precio(valor) {
        if (valor === null || valor === undefined || valor === "") return "";
        let texto = String(valor).trim();
        if (texto.includes(",")) texto = texto.replace(/\./g, "").replace(",", ".");
        const numero = Number(texto);
        return Number.isFinite(numero) ? numero.toLocaleString("es-AR", {
            minimumFractionDigits: 2, maximumFractionDigits: 2
        }) : texto;
    }

    function fecha(valor) {
        const texto = String(valor ?? "").trim();
        const match = /^(\d{4})-(\d{2})-(\d{2})(?:T.*)?$/.exec(texto);
        return match ? `${match[3]}/${match[2]}/${match[1]}` : texto;
    }

    // Flask serializa las fechas de PostgreSQL como HTTP-date (GMT) en tojson.
    // Mantener el día calendario original sin convertirlo a la zona horaria local.
    function fechaOcho(valor) {
        const texto = fecha(valor);
        const match = /^(?:[A-Za-z]{3},\s*)?(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})(?:\s.*)?$/.exec(texto);
        if (!match) return texto;
        const meses = ["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"];
        const mes = meses.indexOf(match[2].toLowerCase()) + 1;
        return mes ? match[1].padStart(2, "0") + "/" + String(mes).padStart(2, "0") + "/" + match[3] : texto;
    }

    // Coordenadas en mm del área blanca de la plantilla A4 preimpresa de Botica.
    // No se genera ningún marco, imagen ni fondo. Se conservan los importes y
    // las etiquetas de precio del formato original.
    function generarOcho(copias, titulo) {
        const paginas = [];
        for (let inicio = 0; inicio < copias.length; inicio += 8) {
            const etiquetas = copias.slice(inicio, inicio + 8).map(row => {
                const esOferta = String(row.promo ?? "").trim().toLowerCase() === "oferta";
                return '<article class="farmacia-ocho-cenefa">' +
                    '<div class="farmacia-ocho-descripcion" data-ajustar><span>' + escapar(row.descripcion) + '</span></div>' +
                    '<div class="farmacia-ocho-promocion" data-ajustar><span>' + escapar(row.promo) + '</span></div>' +
                    '<div class="farmacia-ocho-precio" data-ajustar><span>' +
                        (esOferta ? '' : '<small>Ud paga<br>c/u</small>') +
                        '$ ' + escapar(precio(row.oferta)) + '</span></div>' +
                    '<div class="farmacia-ocho-normal" data-ajustar><span>' +
                        (esOferta ? 'Precio Normal' : 'Precio Unitario') + ': $ ' + escapar(precio(row.normal)) + '</span></div>' +
                    '<div class="farmacia-ocho-datos" data-ajustar><span>Cod/Scan: ' +
                        escapar(row.troquel) + ' - ' + escapar(row.cod_barra) + '</span></div>' +
                    '<div class="farmacia-ocho-vigencia" data-ajustar><span>Desde: ' +
                        escapar(fechaOcho(row.fecha_desde)) + ' Hasta: ' + escapar(fechaOcho(row.fecha_hasta)) + '</span></div>' +
                    '</article>';
            }).join("");
            paginas.push('<section class="farmacia-ocho-pagina"><div class="farmacia-ocho-grilla">' + etiquetas + '</div></section>');
        }
        return '<!doctype html><html lang="es"><head><meta charset="utf-8">' +
            '<title>Farmacia · ' + escapar(titulo || "Cenefas") + ' · 8 por hoja</title>' +
            '<style>' +
            '@page { size: A4 landscape; margin: 0; }' +
            '* { box-sizing: border-box; }' +
            'html, body { margin: 0; padding: 0; color: #000; font-family: Arial, sans-serif; }' +
            '.farmacia-ocho-pagina { position: relative; width: 297mm; height: 210mm; break-after: page; page-break-after: always; break-inside: avoid; page-break-inside: avoid; }' +
            '.farmacia-ocho-pagina:last-child { break-after: auto; page-break-after: auto; }' +
            '.farmacia-ocho-grilla { position: absolute; left: 10.947mm; top: 56.540mm; display: grid; grid-template-columns: repeat(4, 63.272mm); grid-template-rows: repeat(2, 41.235mm); column-gap: 7.321mm; row-gap: 50.840mm; }' +
            '.farmacia-ocho-cenefa { width: 63.272mm; height: 41.235mm; padding: .8mm 1mm; display: grid; grid-template-rows: 4.8mm 18.8mm 6.2mm 3.7mm 3mm 3mm; text-align: center; }' +
            '.farmacia-ocho-cenefa > div { min-width: 0; min-height: 0; display: flex; align-items: center; justify-content: center; line-height: 1.15; }' +
            '.farmacia-ocho-cenefa > div > span { display: inline-block; max-width: 100%; white-space: nowrap; }' +
            '.farmacia-ocho-descripcion, .farmacia-ocho-promocion, .farmacia-ocho-precio, .farmacia-ocho-normal { font-family: "Coolvetica Rg", Coolvetica, Arial, sans-serif; font-weight: 700; }' +
            '.farmacia-ocho-descripcion { font-size: 8pt; }' +
            '.farmacia-ocho-descripcion > span { white-space: normal !important; overflow-wrap: anywhere; }' +
            '.farmacia-ocho-promocion { font-size: 54pt; letter-spacing: -.015em; }' +
            '.farmacia-ocho-precio { font-size: 18pt; }' +
            '.farmacia-ocho-precio > span { display: inline-flex !important; align-items: center; gap: .8mm; }' +
            '.farmacia-ocho-precio small { font-family: "Coolvetica Condensed Rg", "Arial Narrow", Arial, sans-serif; font-size: .35em; font-weight: normal; line-height: 1; text-transform: uppercase; }' +
            '.farmacia-ocho-normal { font-size: 8.5pt; }' +
            '.farmacia-ocho-datos, .farmacia-ocho-vigencia { font-size: 6.5pt; }' +
            '</style></head><body>' + paginas.join("") + '</body></html>';
    }

    function ajustarOcho(doc) {
        // Con las fuentes ya cargadas, reducir tipografía (nunca el contenido).
        // Si aun así no entra, detener la impresión para no tapar el preimpreso.
        for (const caja of doc.querySelectorAll(".farmacia-ocho-cenefa [data-ajustar]")) {
            const texto = caja.firstElementChild;
            if (!texto || !texto.textContent.trim()) continue;
            const limite = caja.getBoundingClientRect();
            const cabe = () => {
                const r = texto.getBoundingClientRect();
                return r.left >= limite.left - .5 && r.right <= limite.right + .5 &&
                    r.top >= limite.top - .5 && r.bottom <= limite.bottom + .5 &&
                    texto.scrollWidth <= texto.clientWidth + 1 &&
                    texto.scrollHeight <= texto.clientHeight + 1;
            };
            let tam = parseFloat(doc.defaultView.getComputedStyle(texto).fontSize);
            const minimo = 8; // 6 pt
            while (!cabe() && tam > minimo) {
                tam = Math.max(minimo, tam - .5);
                texto.style.fontSize = tam + "px";
            }
            if (!cabe()) {
                const campos = { descripcion: "Descripción", promocion: "Promoción", precio: "Precio de oferta", normal: "Precio normal/unitario", datos: "Código/Scan", vigencia: "Vigencia" };
                const campo = campos[caja.className.replace("farmacia-ocho-", "")] || "Texto";
                const producto = caja.closest(".farmacia-ocho-cenefa")?.querySelector(".farmacia-ocho-datos")?.textContent || "";
                throw new Error("No entra el campo " + campo + " en la cenefa de 8 por hoja. " + producto + ". Revise el dato antes de imprimir.");
            }
        }
    }

    function generarDocumento(datos, porHoja, titulo, permiteOcho = false) {
        porHoja = Number(porHoja);
        if (![1, 2, 3, 4].includes(porHoja) && !(permiteOcho === true && porHoja === 8)) porHoja = 4;
        const copias = [];
        datos.filter(row => row.seleccionado === true).forEach(row => {
            const cantidad = Math.max(1, parseInt(row.cantidad_imprimir, 10) || 1);
            for (let i = 0; i < cantidad; i++) copias.push(row);
        });
        if (!copias.length) throw new Error("No hay registros seleccionados para imprimir.");
        if (porHoja === 8) return generarOcho(copias, titulo);
        const paginas = [];
        for (let inicio = 0; inicio < copias.length; inicio += porHoja) {
            const etiquetas = copias.slice(inicio, inicio + porHoja).map(row => `
                <article class="farmacia-cenefa">
                    <div class="farmacia-contenido">
                        <div class="farmacia-descripcion">${escapar(row.descripcion)}</div>
                        <div class="farmacia-promocion">${escapar(row.promo)}</div>
                        <div class="farmacia-texto-paga">${String(row.promo ?? "").trim().toLowerCase() === "oferta" ? "" : "Ud paga c/u"}</div>
                        <div class="farmacia-precio-oferta">$ ${escapar(precio(row.oferta))}</div>
                        <div class="farmacia-precio-normal"><span class="farmacia-etiqueta-normal">${String(row.promo ?? "").trim().toLowerCase() === "oferta" ? "Precio Normal" : "Precio Unitario"}</span> $ ${escapar(precio(row.normal))}</div>
                        <div class="farmacia-datos"><strong>Cod/Scan:</strong> ${escapar(row.troquel)} - ${escapar(row.cod_barra)}</div>
                        <div class="farmacia-vigencia"><strong>Desde:</strong> ${escapar(fecha(row.fecha_desde))} &nbsp; <strong>Hasta:</strong> ${escapar(fecha(row.fecha_hasta))}</div>
                    </div>
                </article>`).join("");
            paginas.push(`<section class="farmacia-pagina farmacia-por-hoja-${porHoja}">${etiquetas}</section>`);
        }
        return `<!doctype html><html lang="es"><head><meta charset="utf-8">
            <title>Farmacia · ${escapar(titulo || "Cenefas")}</title>
            <style>
                @page { size: A4 portrait; margin: 0; }
                * { box-sizing: border-box; }
                html, body { margin: 0; padding: 0; font-family: Arial, sans-serif; color: #000; }
                .farmacia-pagina {
                    width: 210mm; height: 297mm; padding: 0;
                    display: grid; gap: 0;
                    break-after: page; page-break-after: always;
                    break-inside: avoid; page-break-inside: avoid;
                }
                .farmacia-pagina:last-child { break-after: auto; page-break-after: auto; }
                .farmacia-por-hoja-1 { grid-template-columns: 1fr; grid-template-rows: 1fr; --escala: 1.8; }
                .farmacia-por-hoja-2 { grid-template-columns: 1fr; grid-template-rows: repeat(2, minmax(0, 1fr)); --escala: 1.5; }
                .farmacia-por-hoja-3 { grid-template-columns: 1fr; grid-template-rows: repeat(3, minmax(0, 1fr)); --escala: 1.2; }
                .farmacia-por-hoja-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(2, 470px); align-content: center; --escala: 1; }
                .farmacia-cenefa {
                    min-width: 0; min-height: 0; padding: 0;
                    display: flex; align-items: center; justify-content: center;
                    break-inside: avoid; page-break-inside: avoid; text-align: center;
                }
                .farmacia-contenido { width: 100%; overflow-wrap: anywhere; }
                .farmacia-descripcion { font-size: calc(14px * var(--escala)); font-weight: 700; line-height: 1.18; margin: 0 0 4px; }
                .farmacia-promocion { font-size: calc(47px * var(--escala)); font-family: Anton, Arial, sans-serif; font-weight: normal; line-height: 1; letter-spacing: 1px; margin: 0; text-shadow: 0.5px 0 black, -0.5px 0 black; }
                .farmacia-precio-oferta { font-size: calc(26px * var(--escala)); font-family: Anton, Arial, sans-serif; font-weight: normal; line-height: 1; margin: 3px 0; text-shadow: 0.5px 0 black, -0.5px 0 black; }
                .farmacia-precio-normal { font-size: calc(20px * var(--escala)); font-weight: bold; line-height: 1.15; margin: 2px 0 5px; }
                .farmacia-datos, .farmacia-vigencia { font-size: calc(12px * var(--escala)); line-height: 1.25; }
                @font-face { font-family: Anton; src: url('/static/fonts/Anton-Regular.ttf') format('truetype'); font-weight: normal; font-style: normal; }
                .farmacia-texto-paga { font-size: calc(14px * var(--escala)); line-height: 1.15; margin: 4px 0 3px; }
                .farmacia-etiqueta-normal { font-size: calc(12px * var(--escala)); font-weight: normal; margin-left: 6px; }
                @media screen { body { background: #ddd; } .farmacia-pagina { background: #fff; margin: 8mm auto; box-shadow: 0 1px 5px #888; } }
                @media print { .farmacia-pagina { margin: 0; box-shadow: none; } }
            </style></head><body>${paginas.join("")}</body></html>`;
    }

    function imprimir(datos, porHoja, titulo, permiteOcho = false) {
        let contenido;
        try { contenido = generarDocumento(datos, porHoja, titulo, permiteOcho); }
        catch (error) { window.alert(error.message); return; }
        const iframe = document.createElement("iframe");
        iframe.title = "Previsualización de cenefas de Farmacia";
        const esOcho = permiteOcho === true && Number(porHoja) === 8;
        // Medir el documento con un viewport A4 real, no con un iframe de 0 × 0.
        iframe.style.cssText = esOcho
            ? "position:fixed;width:297mm;height:210mm;border:0;top:0;left:-10000px;pointer-events:none"
            : "position:fixed;width:0;height:0;border:0;bottom:0;right:0";
        iframe.setAttribute("aria-hidden", "true");
        iframe.onload = async () => {
            try {
                await iframe.contentDocument.fonts.ready;
                if (permiteOcho === true && Number(porHoja) === 8) ajustarOcho(iframe.contentDocument);
                iframe.contentWindow.onafterprint = () => iframe.remove();
                iframe.contentWindow.focus();
                iframe.contentWindow.print();
            } catch (error) {
                iframe.remove();
                console.error("Error al imprimir Farmacia", error);
                window.alert(permiteOcho === true && Number(porHoja) === 8 && error.message
                    ? error.message : "No se pudo abrir la previsualización de Farmacia.");
            }
        };
        iframe.srcdoc = contenido;
        document.body.appendChild(iframe);
    }

    window.FarmaciaImpresion = { generarDocumento, imprimir };
}());
