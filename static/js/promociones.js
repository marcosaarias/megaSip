(() => {
  'use strict';
  const table = document.getElementById('tablaPromos');
  if (!table) return;
  const normalize = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const rows = Array.from(table.querySelectorAll('tr[data-promotion]')).map(element => {
    const period = element.querySelector('.col-vigencia').textContent.trim();
    const dates = /^(\d{2})\/(\d{2})\/(\d{4}) - (\d{2})\/(\d{2})\/(\d{4})$/.exec(period);
    return {element, type:element.dataset.type, state:element.dataset.state,
      group:element.dataset.type.startsWith('Feria') ? 'ferias' : 'otras',
      search:normalize(element.cells[0].textContent+' '+element.cells[1].textContent),
      from:dates ? `${dates[3]}-${dates[2]}-${dates[1]}` : '',
      to:dates ? `${dates[6]}-${dates[5]}-${dates[4]}` : ''};
  });
  if (!rows.length) return;
  const get = id => document.getElementById(id);
  let group = rows.some(row => row.group === 'ferias') ? 'ferias' : 'otras';
  let page = 1;
  let matching = [];
  const titles = {ferias:'Ferias', otras:'Otras promociones', todas:'Todas las promociones'};
  const buttons = Array.from(document.querySelectorAll('[data-promo-group]'));
  function updateTypes() {
    const select = get('filtroTipo');
    select.replaceChildren(new Option('Todos los tipos',''));
    const types = [...new Set(rows.filter(row => group==='todas'||row.group===group).map(row=>row.type))];
    types.sort((a,b)=>a.localeCompare(b,'es')).forEach(type=>select.add(new Option(type,type)));
  }
  function showPage() {
    const size = Number(get('promo-page-size').value);
    const pages = Math.max(1,Math.ceil(matching.length/size));
    page = Math.max(1,Math.min(page,pages));
    rows.forEach(row=>{row.element.hidden=true;});
    const start = (page-1)*size;
    matching.slice(start,start+size).forEach(row=>{row.element.hidden=false;});
    get('promo-empty').hidden=matching.length!==0;
    get('promo-results-count').textContent=matching.length ? `${start+1}–${Math.min(start+size,matching.length)} de ${matching.length} registros` : '0 registros';
    get('promo-page-label').textContent=`Página ${page} de ${pages}`;
    get('promo-prev').disabled=page===1;
    get('promo-next').disabled=page===pages;
  }
  function apply() {
    const search = normalize(get('buscadorMaterial').value.trim());
    const state = get('filtroEstado').value;
    const type = get('filtroTipo').value;
    const from = get('filtroFechaDesde').value;
    const to = get('filtroFechaHasta').value;
    const invalid = Boolean(from && to && from>to);
    get('promo-filter-error').hidden=!invalid;
    const filtered = rows.filter(row => !invalid && (!search||row.search.includes(search)) && (!state||row.state===state) &&
      (!from||(row.to && row.to>=from)) && (!to||(row.from && row.from<=to)));
    ['ferias','otras','todas'].forEach(category=>{
      const count=filtered.filter(row=>(category==='todas'||row.group===category)&&(!type||row.type===type)).length;
      get('count-'+category).textContent=count.toLocaleString('es-AR');
    });
    matching=filtered.filter(row=>(group==='todas'||row.group===group)&&(!type||row.type===type));
    get('promo-group-title').textContent=type||titles[group];
    buttons.forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.promoGroup===group)));
    page=1;showPage();
  }
  buttons.forEach(button=>button.addEventListener('click',()=>{group=button.dataset.promoGroup;updateTypes();apply();}));
  get('buscadorMaterial').addEventListener('input',apply);
  ['filtroEstado','filtroTipo','filtroFechaDesde','filtroFechaHasta'].forEach(id=>get(id).addEventListener('change',apply));
  get('promo-page-size').addEventListener('change',()=>{page=1;showPage();});
  get('promo-prev').addEventListener('click',()=>{page--;showPage();});
  get('promo-next').addEventListener('click',()=>{page++;showPage();});
  get('limpiarFiltros').addEventListener('click',()=>{
    ['buscadorMaterial','filtroEstado','filtroTipo','filtroFechaDesde','filtroFechaHasta'].forEach(id=>{get(id).value='';});apply();
  });
  updateTypes();apply();
})();