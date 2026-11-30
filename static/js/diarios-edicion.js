(() => {
    'use strict';
    const cards = [...document.querySelectorAll('.hoja-diario')];
    const states = new Map();
    let navigating = false;
    let transmitting = false;

    function message(card, text, error = false) {
        const target = card.querySelector('.estado-edicion');
        target.textContent = text;
        target.classList.toggle('text-danger', error);
        target.classList.toggle('text-success', !error);
    }
    async function api(card, options) {
        const response = await fetch(card.dataset.editUrl, {credentials: 'same-origin', cache: 'no-store', ...options});
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || 'No se pudieron guardar los cambios. Intente nuevamente.');
        return data;
    }
    function setDirty(card, state, dirty) {
        state.dirty = dirty;
        card.classList.toggle('cambios-pendientes', dirty);
    }
    function buildEditor(card, data) {
        const state = {version: data.version, columnas: data.columnas, dirty: false, inputs: []};
        states.set(card, state);
        const table = document.createElement('table');
        table.className = 'table table-sm table-striped';
        const header = table.createTHead().insertRow();
        for (const field of data.columnas) {
            const th = document.createElement('th');
            th.textContent = field;
            th.scope = 'col';
            header.append(th);
        }
        const body = table.createTBody();
        data.filas.forEach((row, index) => {
            const tr = body.insertRow();
            const inputs = {};
            for (const field of data.columnas) {
                const input = document.createElement('input');
                input.type = 'text';
                input.value = row[field] ?? '';
                input.className = 'celda-editor';
                input.dataset.campo = field;
                input.setAttribute('aria-label', `${field}, fila ${index + 1}`);
                if (field === 'Normal' || field === 'Oferta') input.inputMode = 'decimal';
                if (field === 'CODIGO' || field === 'EAN') input.inputMode = 'numeric';
                if (field === 'desde' || field === 'hasta') input.placeholder = 'DD/MM/AAAA';
                input.addEventListener('input', () => {
                    setDirty(card, state, true);
                    message(card, 'Cambios pendientes de guardar.');
                });
                tr.insertCell().append(input);
                inputs[field] = input;
            }
            state.inputs.push(inputs);
        });
        card.querySelector('.tabla-scroll').replaceChildren(table);
        card.querySelector('.guardar-diario').hidden = false;
        message(card, 'Edite los campos y guarde los cambios. Fechas: DD/MM/AAAA. Precios: 1234,56 o 1234.56.');
    }
    async function save(card) {
        const state = states.get(card);
        if (!state || !state.dirty) return;
        if (state.saving) return state.saving;
        state.saving = (async () => {
            const button = card.querySelector('.guardar-diario');
            button.disabled = true;
            state.inputs.forEach(row => Object.values(row).forEach(input => { input.disabled = true; }));
            try {
                const filas = state.inputs.map(row => Object.fromEntries(state.columnas.map(field => [field, row[field].value])));
                const data = await api(card, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({version: state.version, filas})});
                state.version = data.version;
                data.filas.forEach((row, index) => state.columnas.forEach(field => { state.inputs[index][field].value = row[field] ?? ''; }));
                setDirty(card, state, false);
                message(card, data.mensaje);
            } catch (error) {
                message(card, error.message, true);
                card.querySelector('.estado-edicion').scrollIntoView({block: 'nearest'});
                throw error;
            } finally {
                button.disabled = false;
                state.inputs.forEach(row => Object.values(row).forEach(input => { input.disabled = false; }));
                state.saving = null;
            }
        })();
        return state.saving;
    }
    async function saveAll() {
        for (const card of cards) await save(card);
    }
    for (const card of cards) {
        const edit = card.querySelector('.editar-diario');
        if (edit) edit.addEventListener('click', async () => {
            edit.disabled = true;
            try {
                buildEditor(card, await api(card));
                edit.textContent = 'Edición habilitada';
            } catch (error) {
                message(card, error.message, true);
                edit.disabled = false;
            }
        });
        card.querySelector('.guardar-diario')?.addEventListener('click', () => { save(card).catch(() => {}); });
        card.querySelector('.descargar-diario')?.addEventListener('click', async event => {
            event.preventDefault();
            const href = event.currentTarget.href;
            try {
                await saveAll();
                // La descarga no abandona la página: se mantienen las demás hojas.
                window.location.assign(href);
            } catch (_) { /* El error se muestra junto a la hoja. */ }
        });
    }
    document.querySelectorAll('.form-transmitir-diario').forEach(form => {
        form.addEventListener('submit', async event => {
            event.preventDefault();
            if (transmitting) return;
            const sheet = form.dataset.hoja || '';
            if (!window.confirm(`¿Está seguro que desea transmitir la hoja "${sheet}" a las sucursales con los datos actuales?`)) return;
            transmitting = true;
            try {
                await saveAll();
                if (window.revisarPreciosAntesDeTransmitir &&
                    !await window.revisarPreciosAntesDeTransmitir(form, event.submitter)) {
                    transmitting = false;
                    return;
                }
                document.querySelectorAll('.btn-transmitir').forEach(button => { button.disabled = true; });
                const button = form.querySelector('.btn-transmitir');
                if (button) button.textContent = `Transmitiendo ${sheet}...`;
                navigating = true;
                HTMLFormElement.prototype.submit.call(form);
            } catch (_) {
                transmitting = false;
            }
        });
    });
    window.addEventListener('beforeunload', event => {
        if (!navigating && [...states.values()].some(state => state.dirty)) {
            event.preventDefault();
            event.returnValue = '';
        }
    });
})();