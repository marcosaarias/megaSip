/* Editor aislado: los motores actuales sólo se usan con datos ficticios. */
(() => {
  'use strict';
  const config = JSON.parse(document.getElementById('pub-config').textContent);
  const $ = id => document.getElementById(id);
  const clone = value => JSON.parse(JSON.stringify(value));
  let doc, current = null, revision = 0, selected = null, dirty = false, zoom = .6;
  let undo = [], redo = [], savedTitle = '', rendering = 0, busy = false;
  let toastTimer;
  const template = () => config.catalog.find(t => t.id === doc.template);
  function toast(message) {
    clearTimeout(toastTimer); $('toast').textContent = message; $('toast').hidden = false;
    toastTimer = setTimeout(() => { $('toast').hidden = true; }, 7500);
  }
  function confirm(title, message) {
    const dialog = $('confirmation');
    if (dialog.open) return Promise.resolve(false);
    $('dialog-title').textContent = title; $('dialog-message').textContent = message;
    dialog.returnValue = 'cancel'; dialog.showModal();
    return new Promise(resolve => dialog.addEventListener('close', () => resolve(dialog.returnValue === 'confirm'), {once:true}));
  }
  function status() {
    $('status').textContent = busy ? 'Guardando…' : dirty ? 'Cambios sin guardar · sin publicar' : current ? `Borrador guardado · versión ${revision}` : 'Borrador nuevo · sin publicar';
    $('undo').disabled = !undo.length; $('redo').disabled = !redo.length;
    $('save').disabled = busy; $('save-copy').disabled = busy;
  }
  function changed(before) {
    if (before && JSON.stringify(before) !== JSON.stringify(doc)) {
      undo.push(before); if (undo.length > 50) undo.shift(); redo = [];
    }
    dirty = true; status();
  }
  async function api(path = '', options = {}) {
    const response = await fetch(config.api + path, {...options, headers: {'Content-Type':'application/json', 'X-CSRF-Token':config.csrf, ...(options.headers || {})}});
    const result = await response.json().catch(() => null);
    if (!response.ok) throw new Error(result?.error || (response.status === 403 ? 'Tu sesión no permite acceder. Volvé a iniciar sesión en Publicidad.' : 'No se pudo completar la operación. Reintentá.'));
    return result;
  }
  async function drafts() {
    try {
      const rows = await api(); $('draft-list').replaceChildren();
      if (!rows.length) { const p = document.createElement('p'); p.className='pub-hint'; p.textContent='Todavía no hay borradores guardados.'; $('draft-list').append(p); }
      rows.forEach(row => {
        const button = document.createElement('button'); button.dataset.draft = row.id;
        const title = document.createElement('span'); title.textContent=row.title;
        const detail = document.createElement('small'); detail.textContent=`${config.catalog.find(t => t.id===row.template)?.name || row.template} · v${row.revision}`;
        button.append(title, detail); button.onclick = () => load(row.id); $('draft-list').append(button);
      });
    } catch (error) { $('draft-list').textContent='No se pudieron cargar los borradores.'; toast(error.message); }
  }
  async function load(id) {
    if (busy || (dirty && !await confirm('Abrir otro borrador', 'Hay cambios sin guardar. ¿Querés descartarlos y abrir el borrador elegido?'))) return;
    try {
      const row = await api('/' + encodeURIComponent(id));
      doc = row.document; current = row.id; revision = row.revision; $('title').value = savedTitle = row.title;
      selected = null; dirty = false; undo=[]; redo=[]; syncTemplate(); render(); status();
    } catch (error) { toast(error.message); }
  }
  async function save(copy = false) {
    if (busy) return;
    const title = $('title').value.trim();
    if (!title) return toast('Ingresá un nombre para el diseño.');
    if (!await confirm(copy ? 'Guardar una copia' : 'Guardar borrador', 'Se guardará únicamente el diseño de Publicidad. Las cenefas en uso seguirán con su diseño actual.')) return;
    const payload = {title, document:clone(doc), id:copy ? null : current, revision:copy ? 0 : revision};
    // Avoid editing or navigation while a save is in flight.
    busy=true; status(); document.querySelector('main').inert=true; $('title').disabled=true;
    try {
      const row = await api('', {method:'POST', body:JSON.stringify(payload)});
      current=row.id; revision=row.revision; savedTitle=title; $('title').value=title; dirty=false;
      toast(copy ? 'Copia guardada. No se ha publicado.' : 'Borrador guardado. No se ha publicado.'); await drafts();
    } catch (error) { toast(error.message); }
    finally { busy=false; document.querySelector('main').inert=false; $('title').disabled=false; status(); }
  }
  function syncTemplate() {
    $('family').value=template().family; $('background').value=doc.background; $('template-name').textContent=template().name;
    const landscape=!!template().landscape;
    $('page-size').textContent=landscape?'A4 horizontal · 297 × 210 mm':'A4 · 210 × 297 mm';
    $('botica-options').hidden=!landscape;
    $('label-width').value=doc.labelWidthMm||70.02;
    $('label-height').textContent=((doc.labelWidthMm||70.02)*983/827).toFixed(2)+' mm de alto';
    $('artwork-status').textContent=doc.artwork?'Marco personalizado cargado. Fuente actual: Arial.':'Marco recreado de referencia · fuente Arial. Faltan el arte original y Coolvetica para igualar el diseño final.';
    $('layout-warning').hidden=true;
    $('templates').replaceChildren();
    config.catalog.filter(t => t.family===$('family').value).forEach(t => {
      const b=document.createElement('button'); b.dataset.template=t.id; b.classList.toggle('selected',t.id===doc.template);
      const icon=document.createElement('span'); icon.className='pub-template-icon'; icon.style.gridTemplateRows=`repeat(${t.variant},1fr)`;
      if(t.landscape){icon.style.width='58px';icon.style.height='39px';icon.style.gridTemplateColumns='repeat(4,1fr)';icon.style.gridTemplateRows='repeat(2,1fr)';}
      for(let i=0;i<t.variant;i++) icon.append(document.createElement('i'));
      const text=document.createElement('span'); text.textContent=t.name; b.append(icon,text); b.onclick=()=>choose(t.id); $('templates').append(b);
    });
  }
  async function choose(id) {
    if (busy || id===doc?.template) return syncTemplate();
    if (dirty && !await confirm('Cambiar plantilla', 'Hay cambios sin guardar. ¿Querés descartarlos y empezar con la plantilla elegida?')) return syncTemplate();
    doc={template:id,background:'#ffffff',fields:{},elements:[]}; current=null; revision=0; selected=null; dirty=false; undo=[];redo=[];
    if(template().landscape)$('sample').value='3x2';
    $('title').value=savedTitle=`Diseño ${template().name}`; syncTemplate();render();status();
  }
  function sampleHTML() {
    const t=template(), mode=$('sample').value;
    const description=mode==='largo' ? 'Producto de ejemplo con una descripción extensa para revisar el espacio disponible en la cenefa' : t.family==='farmacia' ? 'Producto de farmacia · ejemplo 500 ml' : 'Helado de chocolate · ejemplo 500 g';
    const promo=mode==='oferta' ? 'Oferta' : mode==='3x2'?'3x2':'20%Desc';
    if(t.landscape)return window.PublicidadFarmaciaOcho.build(Array.from({length:8},()=>({descripcion:description,promo,oferta:'8279.19',normal:'10348.99',troquel:'51610',cod_barra:'7790000000001',fecha_desde:'2026-11-01',fecha_hasta:'2026-11-30'})),doc.labelWidthMm||70.02);
    if(t.family==='farmacia') return window.FarmaciaImpresion.generarDocumento([{seleccionado:true,cantidad_imprimir:t.variant,troquel:'51610',cod_barra:'7790000000001',descripcion:description,normal:'10348.99',oferta:'8279.19',promo,fecha_desde:'2026-11-01',fecha_hasta:'2026-11-30'}],t.variant,'Diseño de ejemplo');
    return window.CenefasPrint.buildDocument(Array.from({length:t.variant},()=>({Codigo:'51610',ean:'7790000000001',descripcion:description,Normal:'10348.99',Oferta:'8279.19',cenefa:promo,desde:'01/11/2026',hasta:'30/11/2026'})),t.variant);
  }
  function applyStyle(node, style) {
    Object.entries(style).forEach(([key,value])=>{
      if(key==='x'||key==='y') return;
      if(['fontSize','letterSpacing','width','height'].includes(key)) node.style[key]=value+'px';
      else if(key==='bold') node.style.fontWeight=value?'700':'400';
      else if(key==='italic') node.style.fontStyle=value?'italic':'normal';
      else if(key==='underline') node.style.textDecoration=value?'underline':'none';
      else node.style[key]=value;
    });
    if ('x' in style || 'y' in style) {
      if(template().landscape&&!node.dataset.custom)node.style.transform=`translate(${style.x||0}px,${style.y||0}px)`;
      else{node.style.position=node.dataset.custom?'absolute':'relative';node.style.left=(style.x||0)+'px';node.style.top=(style.y||0)+'px';}
    }
  }
  function decorate(frame, editable) {
    const d=frame.contentDocument, t=template();
    const css=d.createElement('style'); css.textContent=`html,body{margin:0!important;padding:0!important;background:white!important;overflow-x:hidden}.pagina-impresion,.farmacia-pagina{margin:0!important;box-shadow:none!important}[data-design-id]{touch-action:none}${editable?'[data-design-id]{cursor:move;user-select:none}[data-design-id]:hover{outline:1px dashed #5398e2} .pub-selected{outline:2px solid #2072cf!important;outline-offset:2px}':''}`;d.head.append(css);
    d.querySelectorAll(t.root).forEach(root=>{
      root.style.position='relative';root.style.backgroundColor=doc.background;
      if(t.landscape){root.querySelector('.botica-marco').src=doc.artwork||'/static/img/publicidad/botica-marco-base.svg';root.classList.toggle('botica-guides',editable&&$('show-guides').checked);}
      Object.entries(t.selectors).forEach(([id,selector])=>{
        const node=root.querySelector(selector); if(!node) return;
        node.dataset.designId=id; applyStyle(node, doc.fields[id]||{});
      });
      doc.elements.forEach((item,index)=>{
        const node=d.createElement(item.type==='image'?'img':'div');
        node.dataset.designId=item.id;node.dataset.custom='true';node.style.position='absolute';node.style.zIndex=String(index+1);
        if(item.type==='image') {node.src=item.src;node.alt='Imagen del diseño';node.draggable=false;node.style.objectFit='contain';}
        if(item.type==='text') {node.textContent=item.text;node.style.whiteSpace='pre-wrap';node.style.overflowWrap='anywhere';}
        applyStyle(node,item.style);(t.landscape?root.querySelector('.botica-area'):root).append(node);
      });
    });
    if(editable) {
      d.addEventListener('pointerdown',event=>{
        const node=event.target.closest('[data-design-id]');
        if(!node || busy) return;
        event.preventDefault(); selected=node.dataset.designId; markSelection();inspect();
        const before=clone(doc), style=selectedStyle(), sx=event.clientX, sy=event.clientY, ox=style.x||0, oy=style.y||0;
        let moved=false;
        node.setPointerCapture(event.pointerId);
        const move=e=>{const dx=e.clientX-sx,dy=e.clientY-sy;if(Math.abs(dx)+Math.abs(dy)<2&&!moved)return;moved=true;style.x=Math.round(Math.max(-800,Math.min(800,ox+dx)));style.y=Math.round(Math.max(-1123,Math.min(1123,oy+dy)));d.querySelectorAll(`[data-design-id="${selected}"]`).forEach(n=>applyStyle(n,style));};
        const end=()=>{node.removeEventListener('pointermove',move);node.removeEventListener('pointerup',end);node.removeEventListener('pointercancel',end);if(moved){changed(before);inspect();if(t.landscape)layoutWarnings(d,true);}};
        node.addEventListener('pointermove',move);node.addEventListener('pointerup',end,{once:true});node.addEventListener('pointercancel',end,{once:true});
      });
      d.addEventListener('keydown',keyboard);
      markSelection();
    }
    if(t.landscape)d.fonts.ready.then(()=>{if(frame.contentDocument===d){window.PublicidadFarmaciaOcho.fit(d);layoutWarnings(d,editable);}});
  }
  function layoutWarnings(d,editable){
    const warnings=window.PublicidadFarmaciaOcho.validate(d), node=$(editable?'layout-warning':'preview-warning');
    node.hidden=!warnings.length;node.textContent=warnings.length?'Revisá los elementos marcados: hay contenido fuera del área blanca o superpuesto.':'';
  }
  function render() {
    const orientationChanged=parseFloat($('canvas').style.width||'794')!==(template().pageWidth||794);
    const version=++rendering;
    $('canvas').onload=()=>{if(version!==rendering)return;decorate($('canvas'),true);inspect();};
    $('canvas').srcdoc=sampleHTML();layers();if(orientationChanged)fit();else scale();
  }
  function selectedElement() {return doc.elements.find(e=>e.id===selected);}
  function selectedStyle() {const element=selectedElement();return element?element.style:(doc.fields[selected] ||= {});}
  function markSelection() {
    $('canvas').contentDocument?.querySelectorAll('[data-design-id]').forEach(n=>n.classList.toggle('pub-selected',n.dataset.designId===selected));
    document.querySelectorAll('[data-layer]').forEach(n=>n.classList.toggle('selected',n.dataset.layer===selected));
  }
  function layers() {
    $('layer-list').replaceChildren();
    const entries=[...Object.keys(template().selectors).map(id=>({id,label:config.labels[id]})),...doc.elements.map(e=>({id:e.id,label:e.type==='text'?e.text.slice(0,30)||'Texto':e.type==='image'?'Imagen / logo':'Forma'}))];
    entries.forEach(item=>{const b=document.createElement('button');b.dataset.layer=item.id;b.textContent=item.label;b.classList.toggle('selected',selected===item.id);b.onclick=()=>{selected=item.id;markSelection();inspect();};$('layer-list').append(b);});
  }
  function inspect() {
    const element=selectedElement(), valid=selected&&(element||template().selectors[selected]);
    $('properties').hidden=!valid;$('selected-label').textContent=valid?(element?element.type==='text'?'Texto propio':element.type==='image'?'Imagen / logo':'Forma':config.labels[selected]):'Seleccioná un elemento del lienzo.';
    if(!valid) return;
    const style=element?element.style:doc.fields[selected]||{};
    $('text-label').hidden=element?.type!=='text';$('bound-note').hidden=!!element;$('prop-text').value=element?.text||'';
    $('typography').hidden=!!element&&element.type!=='text';$('size-props').hidden=!element;$('fill-label').hidden=element?.type!=='shape';$('delete-element').hidden=!element;
    document.querySelectorAll('[data-prop]').forEach(n=>{const v=style[n.dataset.prop];n.value=v??(n.type==='color'?(n.dataset.prop==='backgroundColor'?'#ffc400':'#000000'):'');});
    document.querySelectorAll('[data-toggle]').forEach(n=>n.setAttribute('aria-pressed',String(!!style[n.dataset.toggle])));
  }
  function update(property,value) {if(!selected)return;const before=clone(doc);const style=selectedStyle();if(value==='')delete style[property];else style[property]=value;changed(before);render();}
  function add(type,src) {
    if(doc.elements.length>=30) return toast('El diseño admite hasta 30 elementos.');
    if(type==='image'&&doc.elements.filter(e=>e.type==='image').length>=4)return toast('El diseño admite hasta 4 imágenes.');
    const id='e'+Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
    const before=clone(doc), element={id,type,style:{x:30,y:30,width:type==='image'?140:220,height:type==='text'?50:80}};
    if(template().landscape)Object.assign(element.style,{x:8,y:8,width:140,height:20});
    if(type==='text'){element.text='Texto de tu diseño';Object.assign(element.style,{fontSize:template().landscape?12:24,color:'#000000',fontFamily:'Arial',textAlign:'center'});}
    if(type==='shape')element.style.backgroundColor='#ffc400';if(type==='image')element.src=src;
    doc.elements.push(element);selected=element.id;changed(before);render();
  }
  function scale() {const w=template().pageWidth||794,h=template().pageHeight||1123;zoom=Math.max(.2,Math.min(1.5,zoom));$('canvas').style.width=w+'px';$('canvas').style.height=h+'px';$('canvas').style.transform=`scale(${zoom})`;$('page-space').style.width=w*zoom+'px';$('page-space').style.height=h*zoom+'px';$('zoom-label').textContent=Math.round(zoom*100)+'%';}
  function fit() {zoom=Math.min(1,Math.max(.2,($('canvas-scroll').clientWidth-65)/(template().pageWidth||794)));scale();}
  function history(reverse) {
    const source=reverse?redo:undo,target=reverse?undo:redo;if(!source.length||busy)return;
    target.push(clone(doc));doc=source.pop();if(selected&&!selectedElement()&&!template().selectors[selected])selected=null;dirty=true;syncTemplate();render();status();
  }
  function keyboard(event) {
    if(event.target.matches('input,textarea,select')||$('confirmation').open||$('preview-dialog').open) return;
    if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'){event.preventDefault();history(event.shiftKey);}
    if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){event.preventDefault();save();}
  }
  document.addEventListener('keydown',keyboard);
  $('save').onclick=()=>save();$('save-copy').onclick=()=>save(true);$('refresh').onclick=drafts;
  $('title').oninput=()=>{dirty=$('title').value!==savedTitle||dirty;status();};
  $('family').onchange=()=>choose(config.catalog.find(t=>t.family===$('family').value).id);
  $('background').onchange=()=>{const before=clone(doc);doc.background=$('background').value;changed(before);render();};
  $('sample').onchange=render;
  $('label-width').onchange=()=>{if(!$('label-width').checkValidity())return $('label-width').reportValidity();const before=clone(doc);doc.labelWidthMm=Number($('label-width').value);changed(before);syncTemplate();render();};
  $('show-guides').onchange=render;
  $('upload-artwork').onclick=()=>$('artwork-file').click();
  $('reset-artwork').onclick=async()=>{if(!await confirm('Restaurar marco','¿Querés volver al marco recreado de referencia?'))return;const before=clone(doc);delete doc.artwork;changed(before);syncTemplate();render();};
  $('artwork-file').onchange=async()=>{
    const file=$('artwork-file').files[0];$('artwork-file').value='';if(!file)return;
    if(!['image/png','image/jpeg'].includes(file.type)||file.size>10000000)return toast('Elegí un marco PNG o JPG de hasta 10 MB.');
    let url;try{url=URL.createObjectURL(file);const img=new Image();img.src=url;await img.decode();
      if(Math.abs(img.naturalWidth/img.naturalHeight-827/983)>.02)return toast('El marco debe conservar la proporción 827 × 983 px.');
      const c=document.createElement('canvas');c.width=827;c.height=983;c.getContext('2d').drawImage(img,0,0,827,983);const png=c.toDataURL('image/png');
      if(png.length>1400000)return toast('El marco convertido supera 1 MB. Usá una imagen más sencilla.');
      if(!await confirm('Reemplazar marco','El marco quedará detrás de los datos en las ocho cenefas. ¿Querés cargarlo en este borrador?'))return;
      const before=clone(doc);doc.artwork=png;changed(before);syncTemplate();render();
    }catch(error){toast('No se pudo leer el marco.');}finally{if(url)URL.revokeObjectURL(url);}
  };
  $('add-text').onclick=()=>add('text');$('add-shape').onclick=()=>add('shape');$('add-image').onclick=()=>$('image-file').click();
  $('image-file').onchange=async()=>{
    const file=$('image-file').files[0];$('image-file').value='';if(!file)return;
    if(!['image/png','image/jpeg'].includes(file.type)||file.size>10000000)return toast('Elegí una imagen PNG o JPG de hasta 10 MB.');
    let url;
    try {
      url=URL.createObjectURL(file);const img=new Image();img.src=url;await img.decode();
      const factor=Math.min(1,2048/Math.max(img.naturalWidth,img.naturalHeight));const canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(img.naturalWidth*factor));canvas.height=Math.max(1,Math.round(img.naturalHeight*factor));canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);
      const png=canvas.toDataURL('image/png');if(png.length>1400000)return toast('La imagen tiene demasiado detalle. Usá una versión más pequeña (PNG de hasta 1 MB).');add('image',png);
    }catch(error){toast('No se pudo leer la imagen. Probá con otro archivo.');}finally{if(url)URL.revokeObjectURL(url);}
  };
  document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{document.querySelectorAll('[data-tab]').forEach(n=>n.classList.toggle('selected',n===b));$('elements').hidden=b.dataset.tab!=='elements';$('layers').hidden=b.dataset.tab!=='layers';});
  document.querySelectorAll('[data-prop]').forEach(n=>n.onchange=()=>{if(!n.checkValidity())return n.reportValidity();update(n.dataset.prop,n.value===''?'':n.type==='number'?Number(n.value):n.value);});
  document.querySelectorAll('[data-toggle]').forEach(n=>n.onclick=()=>update(n.dataset.toggle,n.getAttribute('aria-pressed')!=='true'));
  $('prop-text').onchange=()=>{const element=selectedElement();if(element?.type!=='text')return;const before=clone(doc);element.text=$('prop-text').value;changed(before);render();};
  $('reset-style').onclick=async()=>{if(!selected||!await confirm('Restaurar estilo', '¿Querés restaurar el estilo del elemento seleccionado?'))return;const before=clone(doc),e=selectedElement();if(e)e.style={x:30,y:30,width:220,height:80,...(e.type==='shape'?{backgroundColor:'#ffc400'}:{})};else delete doc.fields[selected];changed(before);render();};
  $('delete-element').onclick=async()=>{if(!selectedElement()||!await confirm('Eliminar elemento', '¿Querés quitar este elemento del borrador?'))return;const before=clone(doc);doc.elements=doc.elements.filter(e=>e.id!==selected);selected=null;changed(before);render();};
  $('undo').onclick=()=>history(false);$('redo').onclick=()=>history(true);$('zoom-in').onclick=()=>{zoom+=.1;scale();};$('zoom-out').onclick=()=>{zoom-=.1;scale();};$('fit').onclick=fit;
  $('preview').onclick=()=>{if(busy)return;$('preview-warning').hidden=true;$('preview-frame').onload=()=>decorate($('preview-frame'),false);$('preview-frame').srcdoc=sampleHTML();$('preview-dialog').showModal();const w=template().pageWidth||794,h=template().pageHeight||1123,z=Math.min(1,($('preview-stage').clientWidth-20)/w);$('preview-frame').style.cssText=`width:${w}px;height:${h}px;transform:scale(${z});transform-origin:top left;flex:none`; $('preview-paper').style.cssText=`width:${w*z}px;height:${h*z}px;margin:10px auto`;};
  $('close-preview').onclick=()=>$('preview-dialog').close();
  document.querySelector('.pub-back').onclick=async event=>{const href=event.currentTarget.href;if(busy||dirty){event.preventDefault();if(!busy&&await confirm('Salir del editor', 'Hay cambios sin guardar. ¿Querés descartarlos y volver a Publicidad?')){dirty=false;location.href=href;}}};
  window.addEventListener('beforeunload',event=>{if(dirty||busy){event.preventDefault();event.returnValue='';}});
  choose(config.catalog[0].id);drafts();requestAnimationFrame(fit);
})();
