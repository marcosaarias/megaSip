/* Formato ?nico de impresi?n para Folders Varios e Hist?rico de Cenefas. */
(() => {
  'use strict';
  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  }
function formatearPrecio(valor) {
    if (valor === null || valor === undefined || valor === "") {
        return "";
    }

    valor = String(valor).trim();

    // Si viene formato argentino: 3.055,00 -> 3055.00
    if (valor.includes(",") && valor.includes(".")) {
        valor = valor.replace(/\./g, "").replace(",", ".");
    }
    // Si viene con coma decimal: 3055,00 -> 3055.00
    else if (valor.includes(",")) {
        valor = valor.replace(",", ".");
    }

    const numero = Number(valor);

    if (isNaN(numero)) return valor;

    return numero.toLocaleString("es-AR", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}
  function buildDocument(rows, perPage) {
    const cantidad = Number(perPage);
    if (![1, 2, 3, 5].includes(cantidad)) throw new Error('Cantidad por hoja inv?lida.');
    if (!Array.isArray(rows) || !rows.length) throw new Error('No hay cenefas seleccionadas.');
    const visibles = rows;
    const totalVisibles = visibles.length;
    let partes = [];
    let paginaActual = [];

    visibles.forEach((row, index) => {
        const codigo = escapeHtml(row.Codigo ?? row.codigo);
        const ean = escapeHtml(row.ean);
        const descripcion = escapeHtml(row.descripcion);
        const normal = escapeHtml(formatearPrecio(row.Normal));
        const oferta = escapeHtml(formatearPrecio(row.Oferta));
        const cenefa = escapeHtml(row.cenefa);
        const desde = escapeHtml(row.desde);
        const hasta = escapeHtml(row.hasta);
        const esOferta = String(cenefa).trim().toLowerCase() === "oferta";
        const textoPaga = esOferta ? "" : "Ud paga c/u";
        const etiquetaPrecioNormal = esOferta ? "Precio Normal" : "Precio Unitario";

        if (cantidad === 1) {
            paginaActual.push(`
                <div class="cenefa-hoja-completa">
                    <div class="zona-encabezado"></div>

                    <div class="zona-central">
                        <div class="cenefa-titulo-grande">${cenefa}</div>
                        <div class="descripcion-grande">${descripcion}</div>
                        <div class="texto-paga">${textoPaga}</div>
                        <div class="precio-oferta-grande">$ ${oferta}</div>
                        <div class="precio-normal-mediano"><span class="etiqueta-unitario">${etiquetaPrecioNormal}</span> $ ${normal}</div>

                        <div class="datos-finales">
                            <strong>Cod/Scan:</strong> ${codigo} - ${ean} &nbsp;&nbsp;
                            <strong>Desde:</strong> ${desde} &nbsp;&nbsp;
                            <strong>Hasta:</strong> ${hasta}
                        </div>
                    </div>

                    <div class="zona-footer"></div>
                </div>
            `);
        } else if (cantidad === 2) {
            paginaActual.push(`
                <div class="cenefa-media-hoja">
                    <div class="contenido-media-hoja">
                        <div class="cenefa-titulo-media">${cenefa}</div>
                        <div class="descripcion-media">${descripcion}</div>
                        <div class="texto-paga-media">${textoPaga}</div>
                        <div class="precio-oferta-media">$ ${oferta}</div>
                        <div class="precio-normal-media"><span class="etiqueta-unitario">${etiquetaPrecioNormal}</span> $ ${normal}</div>

                        <div class="datos-finales-media">
                            <strong>Cod/Scan:</strong> ${codigo} - ${ean} &nbsp;&nbsp;
                            <strong>Desde:</strong> ${desde} &nbsp;&nbsp;
                            <strong>Hasta:</strong> ${hasta}
                        </div>
                    </div>
                </div>
            `);
        } else if (cantidad === 3) {
            paginaActual.push(`
                <div class="cenefa-tercio-hoja">
                    <div class="contenido-tercio-hoja">
                        <div class="cenefa-titulo-tercio">${cenefa}</div>
                        <div class="descripcion-tercio">${descripcion}</div>
                        <div class="texto-paga-tercio">${textoPaga}</div>
                        <div class="precio-oferta-tercio">$ ${oferta}</div>

                        <div class="precio-normal-tercio">
                            <span class="etiqueta-unitario">${etiquetaPrecioNormal}</span> $${normal} 
                        </div>

                        <div class="datos-finales-tercio">
                            <strong>Cod/Scan:</strong> ${codigo} - ${ean} &nbsp;&nbsp;
                            <strong>Desde:</strong> ${desde} &nbsp;&nbsp;
                            <strong>Hasta:</strong> ${hasta}
                        </div>
                    </div>
                </div>
            `);
        } else if (cantidad === 5) {
            paginaActual.push(`
                <div class="cenefa-quinto-hoja">
                    <div class="contenido-quinto-hoja">
                        <div class="cenefa-titulo-quinto">${cenefa}</div>
                        <div class="descripcion-quinto">${descripcion}</div>
                        <div class="texto-paga-quinto">${textoPaga}</div>
                        <div class="precio-oferta-quinto">$ ${oferta}</div>
                        <div class="precio-normal-quinto">
                            <span class="etiqueta-unitario">${etiquetaPrecioNormal}</span> $${normal}
                        </div>

                        <div class="datos-finales-quinto">
                            <strong>Cod/Scan:</strong> ${codigo} - ${ean} &nbsp;&nbsp;
                            <strong>Desde:</strong> ${desde} &nbsp;&nbsp;
                            <strong>Hasta:</strong> ${hasta}
                        </div>
                    </div>
                </div>
            `);
        }

        // Cerramos una hoja cuando llega a la cantidad elegida
        // (1, 2, 3 o 5 cenefas) o cuando llegamos al ultimo registro.
        const hojaCompleta = paginaActual.length === cantidad;
        const ultimoRegistro = index === totalVisibles - 1;

        if (hojaCompleta || ultimoRegistro) {
            partes.push(`<div class="pagina-impresion">${paginaActual.join("")}</div>`);
            paginaActual = [];
        }
    });

    const contenido = `
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <title>Impresión Cenefas</title>
            <style>

                .etiqueta-unitario {
                    font-size: 12px;
                    font-weight: normal;
                    margin-left: 6px;
                }

                .precio-normal-tercio .etiqueta-unitario {
                    font-size: 14px;
                }

                .precio-normal-quinto .etiqueta-unitario {
                    font-size: 12px;
                }

                @font-face {
                    font-family: 'Anton';
                    src: url('/static/fonts/Anton-Regular.ttf') format('truetype');
                    font-weight: normal;
                    font-style: normal;
                }

               @page {
                    size: A4 portrait;
                    margin: 0;
                }

                html, body {
                    margin: 0;
                    padding: 0;
                    font-family: Arial, sans-serif;
                    overflow: hidden;
                }

                body {
                    display: block;
                }

                /*
                   Cada bloque representa UNA hoja.
                   La alineacion visual se conserva a la derecha,
                   pero el salto de pagina ahora se aplica al bloque completo
                   y no a un elemento dentro de un contenedor flex.
                */
                .pagina-impresion {
                    width: 100%;
                    height: 277mm;
                    box-sizing: border-box;
                    display: flex;
                    flex-direction: column;
                    align-items: flex-end;
                    overflow: hidden;
                    page-break-after: always;
                    break-after: page;
                }

                .pagina-impresion:last-child {
                    page-break-after: auto;
                    break-after: auto;
                }

                .cenefa {
                    width: 320px;
                    border: 2px solid black;
                    padding: 10px;
                    margin: 0;
                    box-sizing: border-box;
                    page-break-inside: avoid;
                }

                .cenefa-titulo {
                    font-size: 16px;
                    font-weight: bold;
                    text-align: center;
                }

                .cenefa-desc {
                    font-size: 14px;
                    text-align: center;
                    margin-top: 5px;
                    min-height: 35px;
                }

                .precio-oferta {
                    font-size: 32px;
                    font-weight: bold;
                    text-align: center;
                    margin-top: 8px;
                }

                .precio-normal {
                    font-size: 16px;
                    text-align: center;
                }

                .codigo {
                    font-size: 12px;
                    margin-top: 6px;
                }

                .ean {
                    font-size: 12px;
                }

                .cenefa-hoja-completa {
                    width: 100%;
                    height: 277mm;
                    box-sizing: border-box;
                    display: flex;
                    flex-direction: column;
                    page-break-inside: avoid;
                }

                .zona-encabezado {
                    height: 25%;
                }

                .zona-central {
                    height: 50%;
                    display: flex;
                    flex-direction: column;
                    justify-content: center;
                    align-items: center;
                    text-align: center;
                    padding: 20px 30px;
                    box-sizing: border-box;
                }

                .zona-footer {
                    height: 25%;
                }

                .cenefa-titulo-grande {
                    transform: translateY(90px);
                    font-size: 80px;
                    font-family: 'Anton', Arial, sans-serif;
                    font-weight: normal;
                    margin-bottom: 20px;
                    line-height: 1.1;
                    letter-spacing: 1px;

                    text-shadow:
                        1px 0 black,
                        -1px 0 black,
                        0 0.5px black;
                }

                .descripcion-grande {
                    transform: translateY(90px);
                    font-size: 38px;
                    font-weight: bold;
                    margin-bottom: 18px;
                    line-height: 1.2;
                }

                .texto-paga {
                    transform: translateY(90px);
                    font-size: 32px;
                    margin-bottom: 18px;
                }

                .precio-oferta-grande {
                    transform: translateY(90px);
                    font-size: 72px;
                    font-family: 'Anton', Arial, sans-serif;
                    font-weight: normal;
                    margin-bottom: 16px;
                    line-height: 1.1;
                    letter-spacing: 1px;

                    text-shadow:
                        1px 0 black,
                        -1px 0 black,
                        0 0.5px black;
                }

                .precio-normal-mediano {
                    transform: translateY(90px);
                    font-size: 36px;
                    font-weight: bold;
                    margin-bottom: 12px;
                    line-height: 1.1;
                }

                .datos-finales {
                    transform: translateY(90px);
                    font-size: 16px;
                    line-height: 1.4;
                    text-align: center;
                    white-space: nowrap;
                }

                .cenefa-media-hoja {
                    width: 100%;
                    height: calc(277mm / 2);
                    box-sizing: border-box;
                    display: flex;
                    page-break-inside: avoid;
                }

                .contenido-media-hoja {
                    width: 100%;
                    height: 100%;
                    display: flex;
                    flex-direction: column;
                    justify-content: center;
                    align-items: center;
                    text-align: center;
                    padding: 18px 28px;
                    box-sizing: border-box;
                }

                .cenefa-titulo-media {
                    font-size: 36px;
                    font-weight: bold;
                    margin-bottom: 8px;
                    line-height: 1.1;
                }

                .descripcion-media {
                    font-size: 20px;
                    font-weight: bold;
                    margin-bottom: 8px;
                    line-height: 1.2;
                }

                .texto-paga-media {
                    font-size: 14px;
                    margin-bottom: 6px;
                }

                .precio-oferta-media {
                    font-size: 34px;
                    font-weight: bold;
                    margin-bottom: 6px;
                    line-height: 1;
                }

                .precio-normal-media {
                    font-size: 22px;
                    font-weight: bold;
                    margin-bottom: 8px;
                    line-height: 1.1;
                }

                .datos-finales-media {
                    font-size: 12px;
                    line-height: 1.3;
                    text-align: center;
                    white-space: nowrap;
                }

                .cenefa-tercio-hoja {
                    width: calc(100% - 25px);
                    max-width: 420px;
                    height: calc(277mm / 3);
                    box-sizing: border-box;
                    display: flex;
                    page-break-inside: avoid;
                    margin-left: auto;
                    margin-right: 20px;
                }

                .contenido-tercio-hoja {
                    width: 100%;
                    height: 100%;
                    display: flex;
                    flex-direction: column;
                    justify-content: center;
                    align-items: center;
                    text-align: center;
                    padding: 12px 16px;
                    box-sizing: border-box;
                    overflow: visible;
                }

                .cenefa-titulo-tercio {
                    font-size: 40px;
                    font-family: 'Anton', Arial, sans-serif;
                    font-weight: normal;
                    margin-bottom: 8px;
                    line-height: 1.3;
                    white-space: nowrap;
                    padding-top: 2px;
                    letter-spacing: 1px;

                    text-shadow: 
                        1px 0 black,
                        -1px 0 black,
                        0 0.5px black;
                }

                .descripcion-tercio {
                    font-size: 22px;
                    font-weight: bold;
                    margin-bottom: 6px;
                    line-height: 1.2;
                }

                .texto-paga-tercio {
                    font-size: 19px;
                    margin-bottom: 4px;
                }

                .precio-oferta-tercio {
                    font-size: 65px;
                    font-family: 'Anton', Arial, sans-serif;
                    font-weight: normal;
                    margin-bottom: 6px;
                    line-height: 1.3;
                    letter-spacing: 1px;

                    text-shadow: 
                        1px 0 black,
                        -1px 0 black,
                        0 0.5px black;
                }

                .precio-normal-tercio {
                    font-size: 20px;
                    font-weight: bold;
                    margin-bottom: 5px;
                    line-height: 1.3;
                }

                .datos-finales-tercio {
                    font-size: 11px;
                    line-height: 1.3;
                    text-align: center;
                    white-space: nowrap;
                }

                .cenefa-quinto-hoja {
                    width: calc(100% - 25px);
                    max-width: 420px;
                    height: calc(277mm / 5);
                    box-sizing: border-box;
                    display: flex;
                    page-break-inside: avoid;
                    margin-left: auto;
                    margin-right: 20px;
                }

                .contenido-quinto-hoja {
                    width: 100%;
                    height: 100%;
                    display: flex;
                    flex-direction: column;
                    justify-content: center;
                    align-items: center;
                    text-align: center;
                    padding: 6px 10px;
                    box-sizing: border-box;
                    overflow: visible;
                }

                .cenefa-titulo-quinto {
                    font-size: 29px;
                    font-family: 'Anton', Arial, sans-serif;
                    font-weight: normal;
                    margin-bottom: 4px;
                    line-height: 1.05;
                    white-space: nowrap;
                    padding-top: 1px;
                    letter-spacing: 1px;
                    text-shadow: 
                        0.4px 0 black,
                        -0.4px 0 black;

                }
                .descripcion-quinto {
                    font-size: 16px;
                    font-weight: bold;
                    margin-bottom: 2px;
                    line-height: 1.05;
                }

                .texto-paga-quinto {
                    font-size: 10px;
                    margin-bottom: 2px;
                }

                .precio-oferta-quinto {
                    font-size: 36px;
                    font-family: 'Anton', Arial, sans-serif;
                    font-weight: normal;
                    margin-bottom: 3px;
                    line-height: 1;

                    text-shadow: 
                        0.4px 0 black,
                        -0.4px 0 black;
                }

                .precio-normal-quinto {
                    font-size: 14px;
                    font-weight: bold;
                    margin-bottom: 10px;
                    line-height: 1.0;
                }

                .datos-finales-quinto {
                    font-size: 9px;
                    line-height: 1.0;
                    text-align: center;
                    white-space: nowrap;
                }
            </style>
        </head>
        <body>
            ${partes.join("")}
        </body>
        </html>
    `;


    return contenido;
  }
  function print(rows, perPage) {
    const content = buildDocument(rows, perPage);
    const iframe = document.createElement('iframe');
    Object.assign(iframe.style, {position:'fixed', right:'0', bottom:'0', width:'0', height:'0', border:'0'});
    iframe.setAttribute('aria-hidden', 'true');
    iframe.title = 'Impresi?n de cenefas';
    document.body.appendChild(iframe);
    const cleanup = () => { if (iframe.parentNode) iframe.remove(); };
    const doc = iframe.contentWindow.document;
    doc.open();
    doc.write(content);
    doc.close();
    iframe.contentWindow.onafterprint = cleanup;
    const fontReady = doc.fonts ? doc.fonts.load('80px Anton').then(() => doc.fonts.ready).catch(() => {}) : Promise.resolve();
    fontReady.then(() => setTimeout(() => {
      try {
        iframe.contentWindow.focus();
        iframe.contentWindow.print();
      } catch (error) {
        cleanup();
        console.error('Error al imprimir cenefas:', error);
        alert('Ocurri? un error al generar la impresi?n.');
      }
    }, 100));
    return iframe;
  }
  window.CenefasPrint = Object.freeze({buildDocument, print});
})();
