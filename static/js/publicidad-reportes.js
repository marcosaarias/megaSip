(() => {
 'use strict';
 const $=id=>document.getElementById(id),cfg=JSON.parse($('cr-config').textContent);
 const labels={queued:'En espera',running:'Recopilando',complete:'Consultado',partial:'Parcial',failed:'Error',pending:'Pendiente',confirmed:'Confirmado',rejected:'Descartado'};
 const date=text=>text?new Date(text).toLocaleString('es-AR',{timeZone:'America/Argentina/Buenos_Aires',dateStyle:'short',timeStyle:'short'}):'Sin consultar';
 const price=cents=>(cents/100).toLocaleString('es-AR',{minimumFractionDigits:2,maximumFractionDigits:2});
 let page=1,total=0,current=null,busy=false,timer,toastTimer;
 function node(tag,text,className){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(className)n.className=className;return n;}
 function message(text){clearTimeout(toastTimer);$('cr-message').textContent=text;$('cr-message').hidden=false;toastTimer=setTimeout(()=>$('cr-message').hidden=true,8000);}
 async function api(path,options={}){const r=await fetch(cfg.api+path,{...options,headers:{'Content-Type':'application/json','X-CSRF-Token':cfg.csrf,...options.headers}});const value=await r.json().catch(()=>null);if(!r.ok)throw new Error(value?.error||(r.status===403?'Volvé a iniciar sesión con el perfil Publicidad.':'No se pudo completar la consulta.'));return value;}
 function params(){const p=new URLSearchParams();if($('cr-source').value)p.set('source',$('cr-source').value);if($('cr-status').value)p.set('status',$('cr-status').value);if($('cr-search').value.trim())p.set('q',$('cr-search').value.trim());if($('cr-history').checked)p.set('history','1');return p;}
 function confirm(title,text){const d=$('cr-confirmation');if(d.open)return Promise.resolve(false);$('cr-confirmation-title').textContent=title;$('cr-confirmation-text').textContent=text;d.returnValue='cancel';d.showModal();return new Promise(resolve=>d.addEventListener('close',()=>resolve(d.returnValue==='confirm'),{once:true}));}
 function badge(status){return node('span',labels[status]||'Sin consultar','cr-badge '+status);}
 async function sources(){
  try{const rows=await api('/fuentes');$('cr-sources').replaceChildren();let active=false;
   rows.forEach(source=>{
    const card=node('article',undefined,'cr-source-card'),head=node('header');head.append(node('h2',source.name),badge(source.job?.status||''));card.append(head,node('p',source.branch,'cr-branch'),node('p',source.note,'cr-note'));
    const job=source.job;active ||= job?.status==='running'||job?.status==='queued';
    card.append(node('p',job?.message||'Todavía no se consultaron los folletos de este comercio.','cr-progress'));
    card.append(node('p','Última consulta completa: '+date(source.last_success?.finished_at),'cr-last'));
    const footer=node('footer'),link=node('a','Abrir fuente');link.href=source.url;link.target='_blank';link.rel='noopener';
    const collecting=!!job&&['queued','running'].includes(job.status),remaining=job?Math.max(0,(job.status==='failed'?300:3600)-(Date.now()-new Date(job.created_at).getTime())/1000):0;
    const button=node('button',collecting?'Actualizando…':remaining>0?'Actualizar en '+Math.ceil(remaining/60)+' min':'Actualizar','btn btn-warning');button.disabled=collecting||remaining>0;button.onclick=()=>update(source.id,source.name);footer.append(link,button);card.append(footer);$('cr-sources').append(card);
   });
   clearTimeout(timer);timer=setTimeout(()=>refresh(false),active?6000:45000);
  }catch(e){message(e.message);clearTimeout(timer);timer=setTimeout(()=>refresh(false),30000);}
 }
 async function update(source,name){if(!await confirm('Actualizar '+name,'Se consultarán sus folletos públicos. La recopilación puede demorar varios minutos. Los resultados quedarán pendientes de revisión.'))return;try{await api('/actualizar',{method:'POST',body:JSON.stringify({source})});message('Recopilación en espera. Podés seguir usando el sistema.');await refresh(false);}catch(e){message(e.message);}}
 async function table(){
  try{const p=params();p.set('page',page);const data=await api('/filas?'+p);total=data.total;$('cr-count').textContent='· '+total+' registros';$('cr-rows').replaceChildren();
   if(!data.rows.length){const tr=node('tr'),td=node('td','No hay precios para estos filtros. Si la recopilación está en curso, los resultados aparecerán al finalizar.');td.colSpan=8;tr.append(td);$('cr-rows').append(tr);}
   data.rows.forEach(row=>{
    const tr=node('tr'),source=node('td');source.append(node('strong',row.source_name),node('small',row.branch));
    const product=node('td');product.append(node('strong',row.product),node('small',row.document_title+' · pág. '+row.page));
    const amount=node('td',row.incomplete_price&&row.status==='pending'?row.raw_price+' · centavos por revisar':'$ '+price(row.amount_cents),'cr-money'),conditions=node('td',row.conditions),validity=node('td',row.validity||'No identificada; revisar folleto'),captured=node('td',date(row.captured_at)),state=node('td');state.append(badge(row.status));
    const action=node('td'),button=node('button','Revisar','btn btn-outline-dark');button.dataset.review=row.id;button.onclick=()=>review(row.id);action.append(button);
    tr.append(source,product,amount,conditions,validity,captured,state,action);$('cr-rows').append(tr);
   });
   $('cr-prev').disabled=page<=1;$('cr-next').disabled=page*60>=total;$('cr-page').textContent='Página '+page+' de '+Math.max(1,Math.ceil(total/60));$('cr-updated').textContent='Vista actualizada '+date(new Date().toISOString());$('cr-excel').href=cfg.excel+'?'+params();
  }catch(e){message(e.message);}
 }
 async function documents(){try{const docs=await api('/folletos');$('cr-documents').replaceChildren();if(!docs.length)$('cr-documents').textContent='Todavía no hay folletos consultados.';docs.forEach(d=>{const div=node('article',undefined,'cr-document'),text=node('div');text.append(node('strong',d.source+' · '+d.title),node('p',d.branch+' · '+(d.validity||'Vigencia por verificar')+' · '+d.pages+' páginas · '+date(d.captured_at)));const a=node('a','Abrir PDF guardado');a.href=d.url;a.target='_blank';a.rel='noopener';div.append(text,a);$('cr-documents').append(div);});}catch(e){message(e.message);}}
 async function refresh(reset=true){if(reset)page=1;await sources();await table();await documents();}
 async function review(id){
  try{const row=await api('/observaciones/'+encodeURIComponent(id));current=row;$('cr-review-source').textContent=row.source_name+' · '+row.branch+' · página '+row.page;$('cr-product').value=row.product;$('cr-price').value=row.incomplete_price&&row.status==='pending'?'':price(row.amount_cents);$('cr-conditions').value=row.conditions;$('cr-context').textContent=row.context;$('cr-validity').textContent='Vigencia: '+(row.validity||'no identificada')+' · Consulta: '+date(row.captured_at)+' · '+row.method;
   $('cr-review-error').hidden=true;$('cr-evidence').src=row.image_url;$('cr-full-image').href=row.image_url;$('cr-pdf').href=row.pdf_url;$('cr-original').href=row.source_url;const rect=$('cr-box').querySelector('rect');['x','y','width','height'].forEach((name,i)=>rect.setAttribute(name,row.box[i]));$('cr-review').showModal();
  }catch(e){message(e.message);}
 }
 async function save(status){if(busy||!current)return;if(status==='confirmed'&&!$('cr-review-form').reportValidity())return;
  const title=status==='confirmed'?'Confirmar precio revisado':'Descartar detección';if(!await confirm(title,status==='confirmed'?'Confirmá que el producto, el importe y las condiciones coinciden con el folleto. Sólo se guardará esta revisión en el reporte de competencia.':'La detección quedará descartada en este reporte.'))return;
  busy=true;$('cr-confirm').disabled=true;$('cr-reject').disabled=true;$('cr-close').disabled=true;
  const values=status==='rejected'?{product:current.product,price:price(current.amount_cents),conditions:current.conditions}:{product:$('cr-product').value,price:$('cr-price').value,conditions:$('cr-conditions').value};
  try{await api('/observaciones/'+current.id,{method:'POST',body:JSON.stringify({revision:current.revision,status,...values})});$('cr-review').close();message(status==='confirmed'?'Precio confirmado en el reporte.':'Detección descartada.');await table();}catch(e){$('cr-review-error').textContent=e.message;$('cr-review-error').hidden=false;}finally{busy=false;$('cr-confirm').disabled=false;$('cr-reject').disabled=false;$('cr-close').disabled=false;}
 }
 $('cr-filter').onclick=()=>refresh();$('cr-search').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();refresh();}};$('cr-prev').onclick=()=>{if(page>1){page--;table();}};$('cr-next').onclick=()=>{if(page*60<total){page++;table();}};
 $('cr-review-form').onsubmit=e=>{e.preventDefault();save('confirmed');};$('cr-reject').onclick=()=>save('rejected');$('cr-close').onclick=()=>{if(!busy)$('cr-review').close();};$('cr-review').addEventListener('cancel',e=>{if(busy)e.preventDefault();});
 refresh();
})();
