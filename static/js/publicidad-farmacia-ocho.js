/* Plantilla de Publicidad; no modifica FarmaciaImpresion ni sus precios. */
(() => {
  'use strict';
  const escape = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function build(rows, widthMm=70.02) {
    if(!Array.isArray(rows)||!rows.length) throw new Error('No hay datos de ejemplo.');
    if(!Number.isFinite(widthMm)||widthMm<50||widthMm>70.25)throw new Error('El ancho debe estar entre 50 y 70,25 mm.');
    // Reuse the current price/date formatting, without duplicating or recalculating values.
    const source=new DOMParser().parseFromString(window.FarmaciaImpresion.generarDocumento(rows.map(r=>({...r,seleccionado:true,cantidad_imprimir:1})),4,'Ejemplo'),'text/html');
    const labels=Array.from(source.querySelectorAll('.farmacia-cenefa'),node=>{
      const read=selector=>escape(node.querySelector(selector)?.textContent||'');
      return `<article class="botica-cenefa"><img class="botica-marco" alt="Marco de farmacia" src="/static/img/publicidad/botica-marco-base.svg"><div class="botica-area">
        <div class="botica-descripcion">${read('.farmacia-descripcion')}</div><div class="botica-promocion">${read('.farmacia-promocion')}</div>
        <div class="botica-texto-paga">${read('.farmacia-texto-paga')}</div><div class="botica-oferta">${read('.farmacia-precio-oferta')}</div>
        <div class="botica-normal">${read('.farmacia-precio-normal')}</div><div class="botica-datos">${read('.farmacia-datos')}</div><div class="botica-vigencia">${read('.farmacia-vigencia')}</div>
      </div></article>`;
    });
    let pages='';for(let i=0;i<labels.length;i+=8)pages+=`<section class="botica-pagina">${labels.slice(i,i+8).join('')}</section>`;
    return `<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Farmacia · 8 por hoja horizontal · borrador</title><style>
      @page{size:A4 landscape;margin:0}*{box-sizing:border-box}html,body{margin:0;padding:0;font-family:Arial,sans-serif;background:white}
      .botica-pagina{width:297mm;height:210mm;padding:5mm;display:grid;grid-template-columns:repeat(4,${widthMm}mm);grid-template-rows:repeat(2,${widthMm*983/827}mm);gap:2mm;align-content:center;justify-content:center;break-after:page;page-break-after:always}.botica-pagina:last-child{break-after:auto;page-break-after:auto}
      .botica-cenefa{position:relative;width:${widthMm}mm;height:${widthMm*983/827}mm;break-inside:avoid;container-type:inline-size}
      .botica-marco{position:absolute;inset:0;width:100%;height:100%;z-index:0;pointer-events:none;object-fit:fill}
      .botica-area{position:absolute;left:4.836759%;top:45.77823%;width:90.326481%;height:49.542218%;z-index:1;text-align:center;color:#111}
      .botica-area>div{position:absolute;left:0;width:100%;overflow-wrap:anywhere;line-height:1.05;margin:0}
      .botica-descripcion{top:2%;height:15%;font-size:3.8cqw;font-weight:bold}
      .botica-promocion{top:18%;height:33%;font-family:Arial,sans-serif;font-size:18cqw;font-weight:900;letter-spacing:-.6px;line-height:1!important}
      .botica-texto-paga{top:53%;height:6%;font-size:3cqw}
      .botica-oferta{top:59%;height:15%;font-weight:bold;font-size:8cqw}
      .botica-normal{top:76%;height:7%;font-size:3.8cqw;font-weight:bold}
      .botica-datos{top:85%;height:6%;font-size:2.8cqw}
      .botica-vigencia{top:92%;height:6%;font-size:2.8cqw}
      .botica-warning{outline:2px solid #b52e26!important}.botica-guides .botica-area{outline:1px dashed #168f9a}
      @media print{.botica-warning,.botica-guides .botica-area{outline:none!important}}
    </style></head><body>${pages}</body></html>`;
  }
  function fit(document) {
    // Reduce only typography when needed; never change the text or price value.
    document.querySelectorAll('.botica-area>[data-design-id]').forEach(node=>{
      let size=parseFloat(document.defaultView.getComputedStyle(node).fontSize);
      let attempts=0;
      while((node.scrollHeight>node.clientHeight+1||node.scrollWidth>node.clientWidth+1)&&size>6&&attempts++<100){size=Math.max(6,size-.25);node.style.fontSize=size+'px';}
    });
    return validate(document);
  }
  function validate(document) {
    const warnings=new Set();
    document.querySelectorAll('.botica-area').forEach(area=>{
      const bound=area.getBoundingClientRect(), nodes=Array.from(area.querySelectorAll('[data-design-id]'));
      const rects=[];
      nodes.forEach(node=>{
        node.classList.remove('botica-warning');if(!node.textContent.trim()&&!node.dataset.custom)return;
        const r=node.getBoundingClientRect();
        const bad=r.left<bound.left-1||r.right>bound.right+1||r.top<bound.top-1||r.bottom>bound.bottom+1||node.scrollHeight>node.clientHeight+1||node.scrollWidth>node.clientWidth+1;
        if(bad){warnings.add(node.dataset.designId);node.classList.add('botica-warning');}
        rects.push({node,r});
      });
      for(let i=0;i<rects.length;i++)for(let j=i+1;j<rects.length;j++){
        const a=rects[i],b=rects[j];if(Math.min(a.r.right,b.r.right)-Math.max(a.r.left,b.r.left)>1&&Math.min(a.r.bottom,b.r.bottom)-Math.max(a.r.top,b.r.top)>1){warnings.add(a.node.dataset.designId);warnings.add(b.node.dataset.designId);a.node.classList.add('botica-warning');b.node.classList.add('botica-warning');}
      }
    });
    return Array.from(warnings);
  }
  window.PublicidadFarmaciaOcho=Object.freeze({build,fit,validate});
})();
