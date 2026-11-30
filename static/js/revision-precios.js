/* Revisa sin transmitir y presenta el aviso sobre la previsualización actual. */
(() => {
    'use strict';
    const confirmationField = '_confirmacion_revision_precios';
    const preflightField = '_revision_precios_previa';
    const busy = new WeakSet();

    function isTransmission(form, submitter) {
        if (form.method.toLowerCase() !== 'post') return false;
        const url = new URL(form.action, window.location.href);
        if (url.origin !== window.location.origin) return false;
        const path = url.pathname.replace(/\/+$/, '');
        if (/^\/compras\/(transmitir_ofertas|folder\/transmitir|folder\/mayorista\/tucuman\/transmitir|diario\/transmitir\/[^/]+)$/.test(path)) return true;
        const action = submitter?.name === 'accion' ? submitter.value : new FormData(form).get('accion');
        return action === 'transmitir' && /^\/(farmacia_folder|farmacia\/cenefas\/(diarios|nutricia|ofertas\/(interna|competencia)))$/.test(path);
    }

    function hidden(form, name, value) {
        let input = form.querySelector(`input[data-revision-precios="${name}"]`);
        if (!input) {
            input = document.createElement('input');
            input.type = 'hidden'; input.name = name; input.dataset.revisionPrecios = name;
            form.appendChild(input);
        }
        input.value = value;
    }

    async function review(form, submitter) {
        if (busy.has(form)) return false;
        if (typeof HTMLDialogElement === 'undefined' || typeof HTMLDialogElement.prototype.showModal !== 'function') {
            if (submitter?.name) hidden(form, submitter.name, submitter.value);
            return true; // El servidor mantiene el aviso como respaldo.
        }
        busy.add(form);
        form.querySelectorAll(`input[data-revision-precios], input[name="${confirmationField}"]`).forEach(input => input.remove());
        const data = new FormData(form);
        // FormData no incluye por defecto el botón utilizado para enviar.
        if (submitter?.name) data.append(submitter.name, submitter.value);
        data.set(preflightField, '1');
        const dialog = document.createElement('dialog');
        dialog.setAttribute('aria-labelledby', 'revision-precios-titulo');
        dialog.style.cssText = 'width:min(900px,calc(100% - 32px));max-height:90vh;border:1px solid #ddd;border-radius:12px;padding:28px;';
        dialog.innerHTML = '<h3 id="revision-precios-titulo">Revisando precios…</h3>'
            + '<p data-description>Esperá un momento. Todavía no se transmitió el archivo.</p>'
            + '<div data-details style="max-height:45vh;overflow:auto;"></div>'
            + '<p data-footnote></p><div class="d-flex gap-3 flex-wrap">'
            + '<button type="button" class="btn btn-secondary" data-cancel>Cancelar</button>'
            + '<button type="button" class="btn btn-primary" data-confirm disabled>Confirmar y continuar</button></div>';
        document.body.appendChild(dialog);
        const controller = new AbortController();
        let active = true;
        let acceptedToken = null;
        const result = new Promise(resolve => {
            function finish(accepted) {
                if (!active) return;
                active = false; controller.abort(); busy.delete(form);
                if (accepted) {
                    if (acceptedToken) hidden(form, confirmationField, acceptedToken);
                    if (submitter?.name) hidden(form, submitter.name, submitter.value);
                }
                if (dialog.open) dialog.close();
                dialog.remove(); resolve(accepted);
            }
            dialog.querySelector('[data-cancel]').addEventListener('click', () => finish(false));
            dialog.addEventListener('cancel', event => { event.preventDefault(); finish(false); });
            dialog.querySelector('[data-confirm]').addEventListener('click', () => finish(true));
            dialog.showModal();
            fetch(form.action, {method: 'POST', body: data, credentials: 'same-origin',
                headers: {Accept: 'application/json'}, signal: controller.signal})
                .then(async response => {
                    if (!active) return;
                    if (!response.ok || !(response.headers.get('content-type') || '').includes('application/json')) {
                        throw new Error('No se pudo completar la revisión. No se transmitió el archivo. Cancelá y revisá los datos antes de volver a intentar.');
                    }
                    const payload = await response.json();
                    if (!active) return;
                    if (!Array.isArray(payload.afectados)) throw new Error('No se pudo completar la revisión. No se transmitió el archivo.');
                    if (!payload.afectados.length) { finish(true); return; }
                    if (typeof payload.token !== 'string' || !payload.token) throw new Error('No se pudo confirmar la revisión. No se transmitió el archivo.');
                    acceptedToken = payload.token;
                    dialog.querySelector('h3').textContent = payload.titulo || 'Precio posiblemente inconsistente';
                    dialog.querySelector('[data-description]').textContent = payload.descripcion || 'Se detectaron precios enteros superiores al límite de revisión de $1.000.000,00. Verificá los separadores decimales del archivo antes de transmitir.';
                    const table = document.createElement('table'); table.className = 'table table-striped';
                    const header = table.createTHead().insertRow();
                    for (const name of ['Fila', 'Producto', 'Normal', 'Oferta', 'Advertencia']) {
                        const th = document.createElement('th'); th.textContent = name; header.appendChild(th);
                    }
                    const body = table.createTBody();
                    for (const item of payload.afectados) {
                        const row = body.insertRow();
                        for (const value of [item.fila, item.codigo, item.normal ? '$ ' + item.normal : (item.campo === 'Normal' ? '$ ' + item.importe : '\u2014'), item.oferta ? '$ ' + item.oferta : (item.campo === 'Oferta' ? '$ ' + item.importe : '\u2014'), item.detalle || (item.campo + ' superior al l\u00edmite de revisi\u00f3n')]) row.insertCell().textContent = String(value);
                    }
                    dialog.querySelector('[data-details]').appendChild(table);
                    dialog.querySelector('[data-footnote]').textContent = 'Confirmar permite continuar con estos importes sin corregirlos ni recalcularlos. Las demás validaciones siguen vigentes.';
                    dialog.querySelector('[data-confirm]').disabled = false;
                }).catch(error => {
                    if (!active) return;
                    dialog.querySelector('h3').textContent = 'No se pudo revisar el archivo';
                    dialog.querySelector('[data-description]').textContent = error.message || 'No se transmitió el archivo. Intentá nuevamente.';
                });
        });
        return result;
    }

    window.revisarPreciosAntesDeTransmitir = review;
    document.addEventListener('submit', async event => {
        const form = event.target;
        // Diarios guarda sus ediciones de forma asíncrona e invoca review explícitamente.
        if (event.defaultPrevented || !(form instanceof HTMLFormElement) || !isTransmission(form, event.submitter)) return;
        event.preventDefault();
        if (await review(form, event.submitter)) HTMLFormElement.prototype.submit.call(form);
    });
})();
