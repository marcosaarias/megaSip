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

    function generarDocumento(datos, porHoja, titulo) {
        porHoja = Number(porHoja);
        if (![1, 2, 3, 4].includes(porHoja)) porHoja = 4;
        const copias = [];
        datos.filter(row => row.seleccionado === true).forEach(row => {
            const cantidad = Math.max(1, parseInt(row.cantidad_imprimir, 10) || 1);
            for (let i = 0; i < cantidad; i++) copias.push(row);
        });
        if (!copias.length) throw new Error("No hay registros seleccionados para imprimir.");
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

    function imprimir(datos, porHoja, titulo) {
        let contenido;
        try { contenido = generarDocumento(datos, porHoja, titulo); }
        catch (error) { window.alert(error.message); return; }
        const iframe = document.createElement("iframe");
        iframe.title = "Previsualización de cenefas de Farmacia";
        iframe.style.cssText = "position:fixed;width:0;height:0;border:0;bottom:0;right:0";
        iframe.setAttribute("aria-hidden", "true");
        iframe.onload = async () => {
            try {
                await iframe.contentDocument.fonts.ready;
                iframe.contentWindow.onafterprint = () => iframe.remove();
                iframe.contentWindow.focus();
                iframe.contentWindow.print();
            } catch (error) {
                iframe.remove();
                console.error("Error al imprimir Farmacia", error);
                window.alert("No se pudo abrir la previsualización de Farmacia.");
            }
        };
        iframe.srcdoc = contenido;
        document.body.appendChild(iframe);
    }

    window.FarmaciaImpresion = { generarDocumento, imprimir };
}());
