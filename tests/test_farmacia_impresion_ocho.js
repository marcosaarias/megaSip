// Ejecutar desde la raíz: node --test tests/test_farmacia_impresion_ocho.js
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { resolve } = require("node:path");
const vm = require("node:vm");
const root = resolve(__dirname, "..");
const source = readFileSync(resolve(root, "static/js/farmacia-impresion.js"), "utf8");
const template = readFileSync(resolve(root, "templates/farmacia/cenefas_farmacia.html"), "utf8");
const window = {};
vm.runInNewContext(source, { window });
const generar = window.FarmaciaImpresion.generarDocumento;
const row = {
    descripcion: "Producto <A> & test", promo: "3x2", oferta: 151.45, normal: 227.18,
    troquel: "002528", cod_barra: "7790040258013", fecha_desde: "2026-12-31",
    fecha_hasta: "2027-01-03", seleccionado: true, cantidad_imprimir: 1
};
function counts(html) {
    return [...html.matchAll(/<section class="farmacia-ocho-pagina">([\s\S]*?)<\/section>/g)]
        .map(m => (m[1].match(/<article class="farmacia-ocho-cenefa">/g) || []).length);
}
test("opción exclusiva del rol farmacia; 4 permanece por defecto", () => {
    assert.match(template, /{% if session\.get\("usuario_rol"\) == "farmacia" %}\s*<option value="8">8 por hoja<\/option>\s*{% endif %}/);
    assert.match(template, /<option value="4" selected>4 por hoja<\/option>/);
    assert.match(template, /session\.get\('usuario_rol'\) == 'farmacia'\)\|tojson/);
    assert.equal(generar([row], 8, "Folder"), generar([row], 4, "Folder"));
    assert.equal(generar([row], 8, "Folder", false), generar([row], 4, "Folder"));
});
test("los cuatro formatos anteriores conservan su orientación y resultado", () => {
    for (const n of [1, 2, 3, 4]) {
        const html = generar([row], n, "Folder");
        assert.match(html, /size: A4 portrait/);
        assert.ok(html.includes("farmacia-por-hoja-" + n));
        assert.equal(generar([row], n, "Folder", true), html);
    }
});
test("paginación de ocho: 1, 8, 9, 16, 18 copias y selección", () => {
    for (const [n, expected] of [[1,[1]], [8,[8]], [9,[8,1]], [16,[8,8]], [18,[8,8,2]]]) {
        const html = generar([{ ...row, cantidad_imprimir: n }, { ...row, seleccionado: false, cantidad_imprimir: 99 }], "8", "Folder", true);
        assert.deepEqual(counts(html), expected);
    }
    assert.throws(() => generar([{ ...row, seleccionado: false }], 8, "Folder", true), /No hay registros/);
});
test("A4 horizontal y coordenadas del PDF, sin fondo ni borde ni imágenes", () => {
    const html = generar([row], 8, "Folder", true);
    for (const s of ["size: A4 landscape", "left: 10.947mm", "top: 56.540mm", "repeat(4, 63.272mm)", "repeat(2, 41.235mm)", "column-gap: 7.321mm", "row-gap: 50.840mm"]) assert.ok(html.includes(s), s);
    assert.doesNotMatch(html, /<img\b|<svg\b|background(?:-image)?:|border:|OFERTA IMPERDIBLE/i);
});
test("los datos dinámicos no se modifican, se escapan y se conservan las etiquetas", () => {
    const html = generar([row], 8, "Folder", true);
    for (const s of ["Producto &lt;A&gt; &amp; test", "3x2", "151,45", "227,18", "Precio Unitario", "Ud paga", "002528", "7790040258013", "31/12/2026", "03/01/2027"]) assert.ok(html.includes(s), s);
    const oferta = generar([{ ...row, promo: "Oferta" }], 8, "Folder", true);
    assert.ok(oferta.includes("Precio Normal"));
    assert.ok(!oferta.includes("Ud paga"));
});

test("las fechas HTTP de Flask se abrevían sin cambiar el día por zona horaria", () => {
    const html = generar([{ ...row, fecha_desde: "Thu, 31 Dec 2026 00:00:00 GMT", fecha_hasta: "Thu, 07 Jan 2027 00:00:00 GMT" }], 8, "Folder", true);
    assert.ok(html.includes("Desde: 31/12/2026 Hasta: 07/01/2027"));
    assert.ok(!html.includes("GMT"));
});
test("el iframe de ocho tiene dimensiones A4 y conserva el iframe original para cuatro", () => {
    for (const n of [4, 8]) {
        let frame;
        const fakeWindow = {};
        const document = { createElement: () => ({ style: {}, setAttribute() {} }), body: { appendChild(f) { frame = f; } } };
        vm.runInNewContext(source, { window: fakeWindow, document });
        fakeWindow.FarmaciaImpresion.imprimir([row], n, "Folder", true);
        assert.ok(frame.srcdoc.includes(n === 8 ? "A4 landscape" : "A4 portrait"));
        assert.match(frame.style.cssText, n === 8 ? /width:297mm;height:210mm/ : /width:0;height:0/);
    }
});
