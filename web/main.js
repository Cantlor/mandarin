import {street,town,pixel,deliver,depart,park,crateFill,crateSpots} from './art.js'
import {ic,btn,num,money,signed,tint,esc,metric,pair,field,progress} from './ui.js'
import {guide,open,setGuide,guideOn,spotlight,setLens,lensOn,mark,buyers} from './guide.js'

// Номер растёт вместе с полями ответа сервера. Старый процесс узнаём сразу, а не по странному поведению.
const BUILD=6
const $=sel=>document.querySelector(sel)
const main=$('#main'), modal=$('#dialog')
let state, busy=false, tab='shop', sid=1, viewToken=0, toastTimer, searchTimer
let busyTimer, boxToken=0, planToken=0, planTimer, opener=()=>{}
let measure='profit', lastReport=null
let recap=null, pop='', part='main', scope=0, period='week', custom=[1,1], needForecast=false
let query='', filter='', page=1, productSearch='', productFilter='all', from=1, to=0

async function request(path,data){
  const response=await fetch('/api/'+path, data ? {
    method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({store:sid,revision:state.revision,...data})
  }:{})
  const result=await response.json().catch(()=>({}))
  if(!response.ok)throw Object.assign(new Error(result.detail||'Не удалось выполнить запрос.'),{status:response.status})
  return result
}
function notify(text,err=false){
  const el=$('#toast')
  clearTimeout(toastTimer)
  el.textContent=text
  el.className=err?'show error':'show'
  toastTimer=setTimeout(()=>el.className='',4400)
}
// Перерисовка заменяет разметку. Возвращаем фокус на то же действие, чтобы играть с клавиатуры.
function keepFocus(){
  const old=document.activeElement, root=old?.closest('header,main')
  const key=old?.id?'#'+old.id:old?.dataset?.action?`[data-action="${old.dataset.action}"]`:''
  if(!root||!key)return ()=>{}
  return ()=>{
    // При событии close активным ещё может числиться поле уже закрытого окна.
    const now=document.activeElement
    if(now!==document.body&&(modal.open||!modal.contains(now)))return
    const next=[key,'.order .orange'].map(k=>root.querySelector(k)).find(el=>el&&!el.disabled)
    next?.focus({preventScroll:true})
    if(next?.type==='search')next.setSelectionRange(next.value.length,next.value.length)
  }
}
function errorMessage(e){
  return e.status?e.message:'Нет связи с сервером. Проверьте запуск и обновите страницу.'
}
function setBusy(value){
  busy=value
  // Обычный ответ приходит за десятки миллисекунд. Курсор ожидания показываем только при заметной паузе.
  clearTimeout(busyTimer)
  if(value)busyTimer=setTimeout(()=>document.body.classList.add('busy'),300)
  else document.body.classList.remove('busy')
  // Настоящий disabled отнял бы фокус у нажатой кнопки. Сам щелчок отсекает проверка busy.
  document.querySelectorAll('.stores button,.pin').forEach(el=>el.setAttribute('aria-disabled',value))
}
async function load(){
  const token=++viewToken
  try {
    const data=await request('state?store='+sid)
    if(token!==viewToken||data.store.id!==sid)return
    if(data.build!==BUILD){outdated();return}
    state=data
    render()
  }catch(e){
    if(token!==viewToken)return
    main.innerHTML=`<div class="notice">${esc(errorMessage(e))} ${btn('retry','Повторить')}</div>`
  }
}
function outdated(){
  $('#top').innerHTML=`<div class="brand">${pixel('orange',39)}Мандарин</div>`
  main.innerHTML=`<div class="notice"><h1>Перезапустите игру</h1>
    <p>Файлы игры обновились, а сервер запущен раньше и работает на прежнем коде. Поэтому часть кнопок не сработает.</p>
    <p>В окне, где запущена игра, нажмите Ctrl+C и повторите команду запуска. Партия сохранится.</p>
    ${btn('retry','Проверить снова','green')}</div>`
}
async function act(route,data={}){
  if(busy)return
  setBusy(true)
  const submit=modal.querySelector('button[type=submit]'), day=state.day, cash=state.store.cash
  if(submit){submit.disabled=true;submit.textContent='Выполняем…'}
  try{
    const res=await request(route,data)
    modal.close()
    state=res.state
    if(route==='restart')startOver()
    // Новый покупатель у прилавка: вчерашний чек уже не нужен.
    if(['sell','skip'].includes(route))recap=null
    if(route==='sell')pop='+'+money(state.store.cash-cash)
    // Заказ оформляют на другой вкладке. Возвращаемся к прилавку, чтобы увидеть поставку.
    if(route==='order'){tab='shop';window.scrollTo(0,0)}
    for(const [store,cargo] of Object.entries(res.delivery??{}))deliver(store,cargo)
    for(const s of state.stores)if(s.coming)depart(s.id)
    render()
    notify(res.message)
    if(route==='grow'&&state.level===3)show('branch')
    if(route==='advance')closeDay(day,state.day-1)
  }catch(e){
    const message=errorMessage(e)
    if(e.status===409||!e.status){modal.close();await load()}
    if(modal.open){
      $('#modalError').textContent=message
      if(submit){submit.disabled=false;submit.textContent='Повторить'}
    }else notify(message,true)
  }finally{
    setBusy(false)
  }
}
// Всё, что относилось к прежней партии и живёт только на странице.
function startOver(){
  sid=1;tab='shop';part='main';scope=0;period='week';custom=[1,1];recap=lastReport=null;needForecast=false
  productSearch='';productFilter='all'
  resetFilters();park();window.scrollTo(0,0)
}
function header(){
  const can=open(state)
  const tabs=[['shop','Прилавок'],['supply','Закупки','cart'],['report','Отчёты','chart'],['journal','Журнал']].filter(([key])=>can[key]!==false)
  const wallet=state.stores.reduce((sum,s)=>sum+s.wallet,0)
  $('#top').innerHTML=`
    <div class="brand">${pixel('orange',39)}Мандарин</div>
    ${tabs.length>1?`<nav aria-label="Разделы" style="--tabs:${tabs.length}">${tabs.map(([key,label,icon])=>btn('tab:'+key,ic(icon||key)+label,
    tab===key?'nav active':'nav',tab===key?'aria-current="page"':'')).join('')}</nav>`:''}
    <div class="tools">${wallet?btn('wallet',ic('wallet')+'<span>Кошелёк</span> '+money(wallet),'wallet'):''}
    ${btn('lens',ic('lens',19)+'<span>Что это?</span>','ask',`aria-pressed="${lensOn()}" aria-label="Что это? Объяснить части экрана"`)}
    ${btn('menu',ic('menu',20),'circle','aria-label="Меню игры"')}</div>`
}
function toolbar(){
  const where=state.level===1?'Ларёк':'Магазин', can=open(state)
  const title={shop:where+' «'+state.store.name+'»',journal:'Журнал операций',supply:'Закупки',report:'Отчёты'}[tab]
  const switcher=state.stores.length>1?
    `<div class="stores" role="group" aria-label="Точка сети">${tab==='report'?btn('store:0','Вся сеть',scope?'':'active',`aria-pressed="${!scope}"`):''}${state.stores.map(s=>btn('store:'+s.id,s.name,
      (tab==='report'?scope:sid)===s.id?'active':'',`aria-pressed="${(tab==='report'?scope:sid)===s.id}"`)).join('')}</div>`:''
  return `<div class="toolbar">
    <div class="heading"><h1>${title}</h1>${switcher}</div>
    <div class="controls">${tab==='shop'?(can.simulate?btn('simulate',ic('fast')+'Симуляция','','data-hint="simulate"'):'')+(can.supply?btn('tomorrow','Завершить день '+ic('arrow'),'green'):''):
      `<div class="day">${ic('sun',20)} День ${num(state.day)}</div>`}</div>
  </div>`
}
// Доля дня, прошедшая у прилавка: её показывают солнце и вечерний свет.
const daytime=()=>state.store.opened>state.day?0:state.came+state.queue?state.came/(state.came+state.queue):1
function sky(){
  const p=daytime()
  return `<div class="sky" data-hint="day" style="--p:${p}"><div class="day">День ${num(state.day)}</div>
    <div class="path" role="img" aria-label="Прошло ${Math.round(p*100)}% дня"><i>${ic('sun',22)}</i></div>
    <div class="queue">${state.queue||!state.came?`${ic('people',16)} В очереди <b>${state.queue}</b>`:`Вечер. В очереди <b>0</b>`}</div></div>`
}
// Родительный падеж нужен только репликам покупателей.
const some={orange:'мандаринов',apple:'яблок',pear:'груш',grape:'винограда',berry:'клубники',lemon:'лимонов'}
const greets=['Здравствуйте! Мне','Добрый день! Взвесьте','Привет! Можно мне','Заверните, пожалуйста,','Мне, пожалуйста,','Как пахнет! Дайте','День добрый! Нужно','Соберите мне']
function orderCard(){
  const o=state.order, close=btn('tomorrow','Закрыть день '+ic('arrow'),'orange')
  if(!o&&state.store.opened>state.day)return `<div class="order quiet"><div class="face">${ic('clock',26)}</div>
    <div class="request"><b>Открываемся завтра</b><div>Утром приедет первая партия, и придут покупатели.</div></div>
    <div class="deal">${close}</div></div>`
  if(!o)return `<div class="order quiet"><div class="face">${ic('check',26)}</div>
    <div class="request"><b>Все обслужены</b><div>Новая очередь появится завтра.</div></div>
    <div class="deal">${close}</div></div>`
  const enough=o.available>=o.qty, coming=state.stock.find(p=>p.sku===o.sku).coming
  return `<div class="order" data-hint="order"><div class="face face${o.avatar}">${pixel(o.avatar,49)}</div>
    <div class="request"><b>${o.buyer}</b>
      <div class="need">«${greets[(state.day+state.came)%greets.length]} <b>${o.qty} кг ${some[o.sku]}</b>»</div>
      <small class="${enough?'':'negative'}">${enough?`${num(o.qty)} кг по ${money(o.price)}`:`в наличии ${o.available} кг${coming?`, утром приедет ${coming}`:''}`}</small></div>
    <div class="deal">${btn('skip','Пропустить','plain')}
    ${enough?btn('sell','Продать за '+money(o.qty*o.price),'orange'):btn('buy:'+o.sku,'Заказать на завтра','orange')}</div></div>`
}
function cashPlate(){
  const s=state.store, flown=pop
  pop=''
  return `<section class="cash" data-hint="cash"><div class="cashTitle">${pixel('coin',22)} Касса${flown?`<span class="pop" aria-hidden="true">${flown}</span>`:''}</div>
    <div class="amount">${money(s.cash)}</div>${s.debt?`<div class="debt">Долг ${money(s.debt)}</div>`:''}
    ${open(state).auto||s.available?btn('wallet','Вывести '+ic('up',14),'light mini'):''}</section>`
}
// Ценники и фургон лежат поверх рисунка обычными кнопками: их видят и клавиатура, и экранный диктор.
function tags(){
  const spots=crateSpots(state.level), units=state.stock.reduce((n,p)=>n+p.coming,0)
  return state.stock.map((p,i)=>{
    const [x,y]=spots[i]
    return btn('crate:'+p.sku,p.qty,'crateTag '+(p.qty?p.qty<=p.low&&open(state).supply?'low':'':'none'),`style="left:${(x+13)*100/384}%;top:${(y+13)*100/136}%" data-hint="crate" aria-label="${p.title}: ${p.qty} кг в ящике"`)
  }).join('')+(open(state).supply?btn('tab:supply',`<span>${units?`Привезёт ${num(units)} кг утром`:'Заказать товар'}</span>`,'vanSpot','data-hint="van"'):'')
}
function tape(){
  const d=state.today, due=state.store.due, can=open(state)
  return `<section class="card tape" data-hint="tape">
    <div class="between"><h2>Кассовая лента</h2>${can.journal?btn('tab:journal','Весь журнал '+ic('arrow',15),'link'):''}</div>
    <div class="recent">${state.recent.slice(0,4).map(r=>`<div class="entry"><span><b>${state.titles[r.kind]}</b><small>${r.title?r.title+', '+r.units+' кг':esc(r.note)}</small></span>
    ${r.kind==='delivery'?`<strong>+${r.units} кг</strong>`:`<strong class="${tint(r.amount)}">${r.amount?signed(r.amount):'—'}</strong>`}</div>`).join('')}</div>
    <div class="todayLine">${pair('Выручка за день',`<span class="positive">${money(d.revenue)}</span>`)}${pair('Расходы за день',money(d.purchases+d.fees+d.dues))}</div>
    <div class="due">${due.debt?pair('<span class="negative">Долг</span>',`<span class="negative">${money(due.debt)}</span>`)+btn('invest','Внести свои деньги','wide mini'):''}
    ${pair('Вечером: аренда '+money(due.rent)+', налог '+money(due.tax),money(due.total))}</div></section>`
}
function goal(){
  const g=state.growth, s=state.store
  const step=(n,name)=>`<li class="${state.level>n?'done':state.level===n?'now':''}" ${state.level===n?'aria-current="step"':''}><i>${state.level>n?ic('check',14):n}</i>${name}</li>`
  const way=`<ol class="way" aria-label="Развитие">${step(1,'Ларёк')}${step(2,'Магазин')}${step(3,'Сеть')}</ol>`
  if(!g)return way
  const cost=g.fee+g.capital, can=s.served>=g.goal&&s.cash>=cost
  return way+`<div class="goal" data-hint="goal"><h2>${g.title}</h2>
    ${pair('Покупатели',num(s.served)+' / '+g.goal)}${progress(s.served,g.goal)}
    ${pair('Деньги в кассе',money(s.cash)+' / '+money(cost))}${progress(s.cash,cost)}
    ${open(state).auto?btn('grow',can?'Расширить бизнес '+ic('arrow'):'Что для этого нужно '+ic('right',16),can?'wide green':'more'):''}</div>`
}
function townCard(){
  const network=state.stores.length>1
  const pins=[[1,'У парка'],[2,'У реки']].map(([id,name])=>state.stores.some(s=>s.id===id)?
    btn('place:'+id,ic('pin',14)+name,`pin pin${id} ${sid===id?'active':''}`,`aria-pressed="${sid===id}" aria-label="${name}, на карте"`):
    `<span class="pin pin${id} future">Будущий филиал</span>`).join('')
  return `<section class="card town ${network?'network':''}">
    <div class="map" data-hint="town"><canvas width="184" height="100" role="img" aria-label="Карта городка: парк слева, река справа"></canvas>${pins}</div>
    <div class="townBody">${goal()}
    ${network?`<div class="branches">${state.stores.map(x=>`<div><b>${x.name}</b><strong>${money(x.cash)}</strong>
      <small>${x.debt?`<span class="negative">Долг ${money(x.debt)}</span> · `:''}${x.opened>state.day?'Откроется завтра · ':`В очереди ${x.queue} · `}${x.opened>state.day?'товар в пути':x.empty?`<span class="negative">пустых полок: ${x.empty}</span>`:'товар есть на всех полках'} · автозаказ ${x.auto?'включён':'выключен'}</small></div>`).join('')}
    ${btn('transfer','Перевести деньги между кассами','link')}</div>`:''}</div></section>`
}
const autoSwitch=label=>btn('auto',label+' <i class="toggle"></i>',state.store.auto?'mini auto on':'mini auto','data-hint="auto" aria-pressed="'+!!state.store.auto+'"')
function inventory(){
  const can=open(state)
  return `<section class="card inventory">
    <div class="between invTitle"><h2>Полка</h2>
    ${can.auto?`<div class="invTools">
      <div class="search">${ic('search',17)}<input type="search" id="productSearch" placeholder="Поиск" aria-label="Поиск товаров" value="${esc(productSearch)}"></div>
      <select id="productFilter" aria-label="Показать товары">
        <option value="all">Все товары</option><option value="low">Мало товара</option>
        <option value="empty">Нет на складе</option><option value="stock">В наличии</option>
      </select>
      ${autoSwitch(ic('bolt',16)+'Автозаказ')}
    </div>`:''}</div>
    <table class="shelf" role="table" aria-label="Товары на полке"><thead role="rowgroup"><tr role="row">${['Товар','Остаток','Цены','Заказ'].map(x=>`<th role="columnheader">${x}</th>`).join('')}</tr></thead>
    <tbody id="products" role="rowgroup"></tbody></table></section>`
}
// Запас в днях при спросе из прогноза. Понятнее, чем штуки без сравнения.
const lasts=p=>p.qty?`хватит ≈ на ${num(Math.round(p.qty/p.forecast*10)/10)} дн.`:'закончился'
function productRows(){
  const rows=state.stock.filter(p=>{
    const fit={all:true,low:p.qty<=p.low,empty:p.qty===0,stock:p.qty>0}
    return fit[productFilter]&&p.title.toLowerCase().includes(productSearch.toLowerCase().trim())
  }), can=open(state)
  $('#products').innerHTML=rows.map(p=>`<tr role="row" data-hint="shelf" data-shelf="${p.sku}">
    <td role="cell"><div class="box" aria-hidden="true">${pixel(p.sku,24).repeat(crateFill(p))}</div><b>${p.title}</b></td>
    <td role="cell"><div class="quantity ${p.qty<=p.low&&can.supply?'warning':''}">${p.qty} кг</div><small><span>${lasts(p)}</span>${p.coming?`<span class="coming">едет ${p.coming} кг</span>`:''}${state.store.auto?`<span class="ruleNote">Автозаказ: до ${p.target} кг</span>`:''}</small></td>
    <td role="cell"><span>Продаём <b>${money(p.price)}</b></span><span>Берём <b>${money(p.cost)}</b></span></td>
    <td role="cell">${can.supply?btn('buy:'+p.sku,ic('plus',15)+'Заказать','mini','aria-label="Заказать '+p.title+'"'):''}</td></tr>`).join('')||
    '<tr role="row"><td role="cell" class="empty">Подходящих товаров нет</td></tr>'
  mark()
}
function render(){
  viewToken++
  clearTimeout(searchTimer)
  const refocus=keepFocus()
  if(open(state)[tab]===false)tab='shop'
  header()
  if(tab==='shop'){
    main.innerHTML=toolbar()+guide(state,tab)+`<section class="card counter">${sky()}<div class="stage"><div class="scene" style="--p:${daytime()}">
          <canvas width="384" height="136" role="img" aria-label="Фруктовая лавка. В ящиках: ${state.stock.map(p=>p.title.toLowerCase()+' '+p.qty).join(', ')}"></canvas>${tags()}</div>
        ${cashPlate()}${orderCard()}<div id="recap"></div></div></section>
      <div class="layout"><div class="column">${inventory()}</div><aside class="column">${tape()}${townCard()}</aside></div>`
    drawRecap()
    street($('.scene canvas'),state)
    town($('.map canvas'),state.level)
    if($('#productFilter'))$('#productFilter').value=productFilter
    productRows()
  }else if(tab==='journal'){
    main.innerHTML=toolbar()+guide(state,tab)+journal()
    $('#kind').value=filter
    refreshJournal()
  }else if(tab==='report'){
    main.innerHTML=toolbar()+guide(state,tab)+reportFrame()
    refreshReport()
  }else{
    main.innerHTML=toolbar()+guide(state,tab)+supply()
    orderTotal()
  }
  spotlight()
  mark()
  refocus()
}

function journal(){
  const types=Object.entries(state.titles).map(([key,t])=>`<option value="${key}">${t}</option>`).join('')
  const groups=[['supply','Заказы и поставки'],['dues','Аренда и налоги'],['lost','Ушли без покупки'],['money','Деньги бизнеса']]
  return `<section class="card ledger"><div class="filters">
    <div class="search">${ic('search',17)}<input type="search" maxlength="70" id="ledgerSearch" aria-label="Поиск записей" placeholder="Товар, имя или номер" value="${esc(query)}"></div>
    <select id="kind" aria-label="Вид операции"><option value="">Все операции</option>
      <optgroup label="Коротко">${groups.map(([key,t])=>`<option value="${key}">${t}</option>`).join('')}</optgroup>
      <optgroup label="Точный вид">${types}</optgroup></select>
    <div class="range">Дни <input id="start" type="number" aria-label="С дня" min="1" max="${state.day}" value="${from}"> — <input id="end" aria-label="По день" type="number" min="1" max="${state.day}" value="${to||state.day}"></div>
    ${btn('clear','Сбросить','plain')}${btn('audit',ic('shield')+'Сверить всё','green','data-hint="audit"')}</div>
    <div id="results" aria-live="polite"></div></section>`
}
async function refreshJournal(){
  const token=++viewToken, el=$('#results'), refocus=keepFocus()
  const params=new URLSearchParams({store:sid,kind:filter,start:from,end:to||state.day,q:query,page})
  el.innerHTML='<p class="empty">Читаем записи…</p>'
  try{
    const {rows,totals:d,pages,page:current,revision}=await request('ledger?'+params)
    if(token!==viewToken)return
    if(revision!==state.revision){await load();return}
    page=current
    el.innerHTML=`<div class="figures">
      ${metric('Записей',num(d.n))}${metric('Выручка',money(d.revenue),'positive')}
      ${metric('Расходы',money(d.purchases+d.fees+d.dues),'negative')}${metric('Выведено',money(d.withdrawals))}
      ${metric('Прибыль',money(d.profit))}${metric('Изменение кассы',signed(d.net))}</div>
      <details class="caption"><summary>Как посчитаны итоги</summary><p>Учтены все отобранные записи.${d.n?` Расходы: ${money(d.purchases)} за товар + ${money(d.dues)} аренда и налог + ${money(d.fees)} за расширение. ${profitFormula(d)}.`:''}</p>
      <p>Заказ сразу уменьшает кассу. Утром поставка увеличивает остаток. В прибыль закупочная цена попадает при продаже. Аренда и налог списываются вечером. Разбор по товарам и дням — на вкладке «Отчёты».</p></details>
      ${rows.length?`<div class="scroll"><table class="transactions"><thead><tr>
        <th>День</th><th>Операция</th><th>Товар</th><th>Склад, кг</th>
        <th>Сумма</th><th>Касса после</th><th>№</th></tr></thead>
        <tbody>${rows.map((r,i)=>`<tr class="${i&&rows[i-1].day!==r.day?'newDay':''}"><td><span class="${i&&rows[i-1].day===r.day?'muted':'dayMark'}">${r.day}</span></td>
        <td><b class="kind k-${r.kind}">${state.titles[r.kind]}</b><small>${esc(r.note)}</small></td>
        <td>${r.title?`<div class="fruit">${pixel(r.sku,26)}<div>${r.title}<small>${r.units} кг × ${money(r.unit_price)}</small></div></div>`:'—'}</td>
        <td>${r.movement?`${r.stock_after-r.movement} → ${r.stock_after}`:r.sku?`<span class="muted">${r.stock_after}, без изменений</span>`:'—'}</td>
        <td class="${tint(r.amount)}"><b>${r.amount?signed(r.amount):'—'}</b></td><td>${money(r.cash_after)}</td>
        <td class="muted">${r.id}</td></tr>`).join('')}</tbody></table></div>
      <div class="pagination">${btn('prev',ic('left',16)+'Назад','mini',page===1?'disabled':'')}
      <span>${page} из ${pages}</span>${btn('next','Вперёд '+ic('arrow',16),'mini',page===pages?'disabled':'')}</div>`:
        '<p class="empty">Нет записей. Измените фильтры или диапазон дней.</p>'}`
    refocus()
  }catch(e){
    if(token===viewToken)el.innerHTML=`<p class="empty">${esc(errorMessage(e))} ${btn('journalRetry','Повторить')}</p>`
  }
}
const planned=sku=>state.plan.lines.find(x=>x.sku===sku)
const step=(p,n)=>btn((n<0?'less:':'more:')+p.sku,ic(n<0?'minus':'plus',16),'step',`aria-label="${p.title}: ${n<0?'меньше':'больше'} на килограмм"`)
function supply(){
  const s=state.store, t=state.plan, can=open(state)
  return `<section class="card orderSheet"><div class="invTitle"><div class="between"><h2>Заказ на день ${num(state.day+1)}</h2>
      <div class="invTools">${btn('fill',ic('reset',15)+'По прогнозу','mini')}${can.auto?autoSwitch(ic('bolt',16)+(s.auto?'Автозаказ включён':'Автозаказ выключен')):''}</div></div>
      <p class="tomorrow">${s.auto?'Вечером лавка закажет сама. Можно дозаказать и сейчас. ':'Долейте ящики до пунктира: столько нужно к утру. '}Завтра ждём примерно ${buyers(t.customers)}, спрос <b>${num(t.demand)} кг</b>, выручку <b>${money(t.revenue)}</b> и прибыль <b class="${t.profit<0?'negative':'positive'}">${money(t.profit)}</b>.</p></div>
    <table class="sheet" role="table" aria-label="Заказ поставщику"><thead role="rowgroup"><tr role="row">${['Товар','Ящик к утру','Заказать, кг','Сумма'].map(x=>`<th role="columnheader">${x}</th>`).join('')}</tr></thead>
    <tbody role="rowgroup">${state.stock.map(p=>`<tr role="row" data-sku="${p.sku}">
      <td role="cell"><div class="fruit">${pixel(p.sku,38)}<div><b>${p.title}</b><small>${money(p.cost)} за кг</small></div></div></td>
      <td role="cell" data-hint="gauge"><div class="gauge"></div><small>${p.evening!==p.qty?`Сейчас ${p.qty} кг, к вечеру останется ≈ ${num(p.evening)}`:`Есть ${p.qty} кг`}${p.coming?`, едет ${p.coming}`:''}. Спрос завтра ${num(p.forecast)} ± ${num(p.sigma)}</small></td>
      <td role="cell"><div class="stepper">${step(p,-1)}<input type="number" inputmode="numeric" class="orderQty" name="${p.sku}" min="0" max="200" value="${planned(p.sku).units}" aria-label="${p.title}, заказать килограммов">${step(p,1)}</div></td>
      <td role="cell" class="lineSum"></td></tr>`).join('')}</tbody></table>
    <div class="gaugeKey" aria-hidden="true"><span class="left">останется к вечеру</span><span class="road">уже едет</span><span class="mine">заказываете</span><span class="wanted">нужно утром</span></div>
    <div class="orderFoot"><p>${t.short?`<span class="negative">На полный заказ сейчас не хватает ${money(t.short)}.</span> Деньги разделены так, чтобы рубль принёс больше прибыли.${state.queue?' После сегодняшних продаж денег станет больше.':''}`:'Деньги спишутся сразу, товар приедет утром.'}</p>
      <div id="orderTotal" role="status"></div>${btn('order','Заказать','orange')}</div></section>
    <details class="why" data-hint="why" ${needForecast?'open':''}><summary>Как рассчитан заказ</summary>${forecast()}</details>`
}
// Ящик наполняется прямо во время ввода. Пунктир стоит там, где нужно утром.
function gauge(p,order){
  const parts=[['left',p.evening],['road',p.coming],['mine',order]], total=p.evening+p.coming+order
  const scale=Math.max(1,p.target*1.25,total), at=n=>n*100/scale
  return `<div class="crateBar" role="img" aria-label="К утру будет ${num(total)} кг, нужно ${p.target} кг">${parts.filter(([,n])=>n>0).map(([key,n])=>`<i class="${key}" style="width:${at(n)}%"></i>`).join('')}
    <s style="left:${at(p.target)}%"><em>${p.target}</em></s></div>`
}
function orderLines(){
  const inputs=[...document.querySelectorAll('.orderQty')]
  return {valid:inputs.every(x=>x.validity.valid&&x.value!==''),lines:Object.fromEntries(inputs.filter(x=>Number(x.value)>0).map(x=>[x.name,Number(x.value)]))}
}
function orderTotal(){
  const {valid,lines}=orderLines(), button=$('[data-action="order"]')
  let total=0
  for(const p of state.stock){
    const sum=(lines[p.sku]||0)*p.cost
    total+=sum
    const row=$(`tr[data-sku="${p.sku}"]`)
    row.querySelector('.lineSum').textContent=sum?money(sum):'—'
    row.querySelector('.gauge').innerHTML=gauge(p,Math.max(0,lines[p.sku]||0))
  }
  const missing=total-state.store.cash, due=state.store.due.total
  $('#orderTotal').innerHTML=!valid?'<span class="negative">Количество — целое число от 0 до 200.</span>':
    missing>0?`<span class="negative">В кассе не хватает ${money(missing)}. Уменьшите заказ.</span>`:
    total?`Останется в кассе <b>${money(-missing)}</b>${-missing<due?`<br><small class="negative">Вечером нужно ${money(due)} на аренду и налог. Недостающее должна дать выручка.</small>`:''}`:'Ничего не выбрано'
  button.disabled=!valid||missing>0||!total
  button.textContent=total&&valid?'Заказать на '+money(total):'Заказать'
}
function forecast(){
  const max=Math.max(12,...state.stock.flatMap(p=>[p.forecast,...p.history.map(h=>h.demand)]))
  const percent=x=>num(Math.round(x*100))+'%'
  return `<section class="card explanation"><div>
    <h2>Прогноз спроса и запас</h2>
    <ol><li><b>Спрос.</b> Считаем всё, что просили: продажи, отказы и пропуски. Основной метод — среднее за ${state.window} дней. Каждый вечер проверяем пять методов на прошлых днях и меняем основной, только если другой заметно точнее.</li>
    <li><b>Страховой запас.</b> Спрос скачет, поэтому к среднему добавляем запас. Его размер зависит от того, насколько прогноз ошибался.</li>
    <li><b>Сколько страховаться.</b> Сравниваем прибыль, потерянную на килограмме, которого не хватило, и цену лишнего килограмма: ${state.hold}% закупочной цены за ночь. Отсюда вероятность, с которой товара должно хватить всем.</li></ol>
    </div><div>${btn('reset',ic('reset',16)+'Сбросить прогноз')}</div></section>
    <div class="forecastGrid">${state.stock.map(p=>{
      const h=p.history[0], buffer=Math.max(0,p.goal-p.forecast)
      return `<section class="card prediction">
        <div class="between"><h2 class="fruit">${pixel(p.sku,36)}${p.title}</h2><span class="tag">${num(p.forecast)} кг/день</span></div>
        <div class="bars">${[['Запросили',h?.demand||0],['Продано',h?.sold||0],['Прогноз',p.forecast]].map(([name,v])=>`<div><span>${name}</span>${progress(v,max)}<b>${num(v)}</b></div>`).join('')}</div>
        <p class="calc">${num(p.forecast)} + запас ${num(Math.round(buffer*100)/100)} → <b>${p.goal} кг</b> на утро</p>
        ${pair('Метод',p.samples?p.method:'Стартовая оценка')}
        ${pair('Обычная ошибка','± '+num(p.sigma)+' кг')}
        ${pair('Хватит всем с вероятностью','≥ '+percent(p.service))}
        ${p.target>p.goal?pair('Ваш минимум выше',p.target+' кг'):''}
        ${p.samples>1?`<details><summary>Сравнение методов</summary><table><thead><tr><th>Метод</th><th>Ошибка, кг</th></tr></thead>
          <tbody>${p.methods.map(m=>`<tr><td>${m.name===p.method?`<b>${m.name}</b>`:m.name}</td><td>${num(m.error)}</td></tr>`).join('')}</tbody></table>
          <small>Среднеквадратичная ошибка прогноза на день вперёд, проверок: ${Math.min(p.samples,state.window)-1}. Основной метод меняем не раньше шестого дня и только при разнице больше двух её стандартных ошибок.</small></details>`:`<p class="muted">${h&&!p.samples?'Прогноз сброшен. Выше — факты последнего дня.':'Пока мало закрытых дней: ошибку оцениваем по теории.'}</p>`}
        ${h?`<details><summary>Последние наблюдения</summary>
          <table><thead><tr><th>День</th><th>Ждали</th><th>Спрос</th><th>Продано</th></tr></thead>
          <tbody>${p.history.map(r=>`<tr><td>${r.day}</td><td>${num(r.previous)}</td><td>${r.demand}</td><td>${r.sold}</td></tr>`).join('')}</tbody></table></details>`:''}
      </section>`
    }).join('')}</div>`
}
async function closeDay(start,end){
  recap=null
  try{
    const data=await request(`report?store=0&start=${start}&end=${end}`)
    if(state.day!==end+1)return
    recap=data
    drawRecap()
  }catch{/* Итоги доступны на вкладке «Отчёты». */}
}
const span=(a,b)=>a===b?'день '+a:`дни ${a}–${b}`
function drawRecap(){
  const el=$('#recap')
  if(!el)return
  if(!recap){el.innerHTML='';return}
  const d=recap.totals
  const missed=recap.products.filter(p=>p.lost_units).map(p=>`${p.title.toLowerCase()} ${p.lost_units} кг`).join(', ')
  const lost=d.lost_profit+d.passed_profit, can=open(state)
  el.innerHTML=`<section class="recap" role="status"><h2>Итоги: ${span(recap.start,recap.end)}</h2>
    ${pair('Купили',num(d.receipts)+' чел.')}${pair('Выручка',money(d.revenue))}${pair('Аренда и налог',minus(d.rent+d.tax))}
    ${pair('Закупочная цена проданного',minus(d.cost_of_sales))}${d.fees?pair('Расширение',minus(d.fees)):''}
    <div class="sum">${pair('Прибыль',`<span class="${tint(d.profit)}">${money(d.profit)}</span>`)}</div>
    ${d.lost+d.passed?`<p>Ушли без покупки: ${num(d.lost+d.passed)} чел., упущено ${money(lost)}.${missed?` Не хватило: ${missed}.`:''}</p>`:'<p>Никто не ушёл с пустыми руками!</p>'}
    <div class="recapRow">${can.report?btn('recapReport','Подробнее','plain mini'):''}${btn('recapClose','Открыть лавку','green mini')}</div></section>`
}
const periods=[['today','Сегодня'],['yesterday','Вчера'],['week','7 дней'],['all','Всё время']]
function range(){
  const d=state.day
  if(period==='yesterday'&&d<2)period='today'
  return {today:[d,d],yesterday:[d-1,d-1],week:[Math.max(1,d-6),d],all:[1,d],custom:custom.map(x=>Math.min(d,x))}[period]
}
function reportFrame(){
  const [a,b]=range()
  if(state.stores.length<2)scope=sid
  const day=(id,label,value)=>`<input id="${id}" type="number" aria-label="${label}" min="1" max="${state.day}" value="${value}">`
  return `<div class="periods"><div class="stores" role="group" aria-label="Период">${periods.filter(([key])=>key!=='yesterday'||state.day>1).map(([key,label])=>
    btn('period:'+key,label,period===key?'active':'',`aria-pressed="${period===key}"`)).join('')}</div>
    <div class="range">Дни ${day('reportStart','Отчёт с дня',a)} — ${day('reportEnd','Отчёт по день',b)}</div>
    ${btn('reportJournal','Операции за период '+ic('arrow',16),'link')}</div>
    <div class="parts2 stores" role="group" aria-label="Часть отчёта">${[['main','Главное'],['buyers','Покупатели и план'],['tables','Деньги и товары']].map(([key,label])=>
      btn('part:'+key,label,part===key?'active':'',`aria-pressed="${part===key}"`)).join('')}</div>
    <div id="report" aria-live="polite"></div>`
}
async function refreshReport(){
  const token=++viewToken, el=$('#report'), [a,b]=range()
  el.innerHTML='<p class="empty">Считаем…</p>'
  try{
    const data=await request(`report?store=${scope}&start=${a}&end=${b}`)
    if(token!==viewToken)return
    if(data.revision!==state.revision){await load();return}
    lastReport=data
    el.innerHTML=reportBody(data)
    mark()
  }catch(e){
    if(token===viewToken)el.innerHTML=`<p class="empty">${esc(errorMessage(e))} ${btn('period:'+period,'Повторить')}</p>`
  }
}
const share=(part,whole)=>whole?num(Math.round(part*100/whole))+'%':'—'
const line=(label,value,cls='')=>`<div class="pair ${cls}"><span>${label}</span><strong>${value}</strong></div>`
const minus=n=>n?'−'+money(n):money(0)
function reportBody(r){
  const d=r.totals, gross=d.revenue-d.cost_of_sales, one=r.store>0
  const tile=(label,value,note,cls='')=>`<section class="card tile"><div>${label}</div><b class="${cls}">${value}</b><small>${note}</small></section>`
  const top=`<div class="tiles" data-hint="tiles">
    ${tile('Выручка',money(d.revenue),d.receipts?`Чеков: ${num(d.receipts)}, средний ${money(Math.round(d.revenue/d.receipts))}`:'Продаж не было')}
    ${tile('Прибыль',money(d.profit),`После аренды и налога${d.fees?` и ${money(d.fees)} за расширение`:''}`,d.profit<0?'negative':'positive')}
    ${tile('Заплатили поставщикам',money(d.purchases),`Заказано ${num(d.bought)} кг, приехало ${num(d.delivered)}`)}
    ${tile('Упущенная прибыль',money(d.lost_profit+d.passed_profit),d.lost+d.passed?`Ушли без покупки: ${num(d.lost+d.passed)} чел., выручка ${money(d.lost_amount+d.passed_amount)}`:'Купили все, кто пришёл',d.lost+d.passed?'negative':'')}
    </div>`
  if(part==='buyers')return top+plansCard(r)+demandChart(r)+goneCard(r)
  if(part==='main')return top+dashboard(r)+`
    ${r.advice.length?`<section class="card advice"><h2>На что обратить внимание</h2><ul>${r.advice.map(x=>`<li class="${x.tone}">${ic(x.tone==='bad'?'bell':'check',18)}<span>${esc(x.text)}</span></li>`).join('')}</ul>
      ${r.advice.some(x=>x.action==='supply')?btn('tab:supply','Перейти к закупкам '+ic('arrow',16),'green'):''}</section>`:''}`
  return top+`
    <div class="twoCards">
    <section class="card statement"><h2>Сколько заработали</h2>
      ${line('Выручка от продаж',money(d.revenue))}
      ${line('Закупочная цена проданного',minus(d.cost_of_sales))}
      ${line(`Валовая прибыль <small>${share(gross,d.revenue)} от выручки</small>`,money(gross),'sum')}
      ${line('Аренда',minus(d.rent))}
      ${line(`Налог <small>${state.tax_rate}% с выручки</small>`,minus(d.tax))}
      ${d.fees?line('Расширение бизнеса',minus(d.fees)):''}
      ${line('Прибыль',money(d.profit),'sum total')}
      <p>Валовая прибыль — выручка без закупочной цены. Товар попадает в расчёт, когда его продали, а не когда привезли.</p></section>
    <section class="card statement"><h2>Что стало с деньгами в кассе</h2>
      ${line('Было на начало',money(d.opening))}
      ${d.capital?line('Внесённый капитал',signed(d.capital)):''}
      ${line('Получили от покупателей',signed(d.revenue))}
      ${line('Заплатили поставщикам',minus(d.purchases))}
      ${line('Заплатили аренду и налог',minus(d.dues))}
      ${d.fees?line('Расширение бизнеса',minus(d.fees)):''}
      ${one&&d.transfers?line('Переводы между точками',signed(d.transfers)):''}
      ${d.withdrawals?line('Забрали в кошелёк',minus(d.withdrawals)):''}
      ${line('Стало',money(d.closing),'sum total')}
      <p>Ещё ${money(r.inventory_cost)} сейчас лежит в товаре на полках${r.coming_cost?` и ${money(r.coming_cost)} в товаре, который едет`:''}.${r.debt?` <span class="negative">Долг по аренде и налогу ${money(r.debt)}.</span>`:''}</p></section></div>
    <section class="card tableCard"><div class="between"><h2>Товары</h2><span class="muted">По убыванию прибыли</span></div>
      <div class="scroll"><table class="reportTable"><thead><tr><th>Товар</th><th>Продано</th><th>Выручка</th><th>Валовая прибыль</th><th>Маржа</th><th>Не хватило</th><th>Упущенная прибыль</th><th>Приехало</th><th>Остаток сейчас</th></tr></thead>
      <tbody>${[...r.products].sort((x,y)=>y.profit-x.profit).map(p=>`<tr><td><div class="fruit">${pixel(p.sku,26)}<b>${p.title}</b></div></td>
        <td>${num(p.sold)} кг</td><td>${money(p.revenue)}</td><td><b>${money(p.profit)}</b></td><td>${share(p.profit,p.revenue)}</td>
        <td>${p.lost_units?`<span class="negative">${num(p.lost_units)} кг · ${money(p.lost_amount)}</span>`:'<span class="muted">нет</span>'}</td>
        <td>${p.lost_profit+p.passed_profit?money(p.lost_profit+p.passed_profit):'<span class="muted">нет</span>'}</td>
        <td>${num(p.delivered)} кг</td><td>${num(p.qty)} кг <small>${lasts(p)}${p.coming?`, едет ${num(p.coming)}`:''}</small></td></tr>`).join('')}</tbody>
      <tfoot><tr><td>Всего</td><td>${num(d.sold)} кг</td><td>${money(d.revenue)}</td><td>${money(gross)}</td><td>${share(gross,d.revenue)}</td>
        <td>${d.lost_units?num(d.lost_units)+' кг · '+money(d.lost_amount):'нет'}</td><td>${money(d.lost_profit+d.passed_profit)}</td><td>${num(d.delivered)} кг</td><td>${num(r.products.reduce((n,p)=>n+p.qty,0))} кг</td></tr></tfoot></table></div></section>
    ${r.stores.length>1?`<section class="card tableCard"><div class="between"><h2>Сравнение точек</h2></div>
      <div class="scroll"><table class="reportTable"><thead><tr><th>Точка</th><th>Выручка</th><th>Аренда и налог</th><th>Прибыль</th><th>Чеков</th><th>Средний чек</th><th>Ушли без покупки</th><th>Упущенная прибыль</th><th>Ошибка прогноза</th><th>Касса сейчас</th><th>Товар на полках</th></tr></thead>
      <tbody>${r.stores.map(x=>`<tr><td><b>${x.name}</b></td><td>${money(x.revenue)}</td><td>${money(x.rent+x.tax)}</td><td><b>${money(x.profit)}</b></td><td>${num(x.receipts)}</td>
        <td>${x.receipts?money(Math.round(x.revenue/x.receipts)):'—'}</td><td>${x.lost+x.passed?`<span class="negative">${num(x.lost+x.passed)} чел.</span>`:'<span class="muted">нет</span>'}</td><td>${money(x.lost_profit+x.passed_profit)}</td>
        <td>${x.accuracy.error===null?'—':`± ${num(x.accuracy.error)} кг <small>при спросе ${num(x.accuracy.demand)}</small>`}</td>
        <td>${money(x.cash)}</td><td>${money(x.inventory_cost)}</td></tr>`).join('')}</tbody></table></div></section>`:''}`
}
// Кто ушёл без покупки и сколько прибыли унёс. Причину сервер берёт из остатка на момент отказа.
function goneCard(r){
  const d=r.totals, many=d.lost+d.passed
  if(!many)return ''
  const reason=(label,note,k)=>d[k]?`<tr><td><b>${label}</b><small>${note}</small></td><td>${num(d[k])} чел.</td><td>${num(d[k+'_units'])} кг</td><td>${money(d[k+'_amount'])}</td><td><b class="negative">${money(d[k+'_profit'])}</b></td></tr>`:''
  return `<section class="card tableCard gone" data-hint="gone"><div class="between"><h2>Кого не обслужили</h2>${r.store||r.stores.length<2?btn('reportJournal:lost','Все в журнале '+ic('arrow',15),'link'):''}</div>
    <div class="scroll"><table class="reportTable"><thead><tr><th>Причина</th><th>Ушли</th><th>Хотели купить</th><th>Выручка</th><th>Упущенная прибыль</th></tr></thead>
    <tbody>${reason('Не хватило товара','Помог бы больший заказ накануне','lost')}${reason('Вы пропустили сами','Товар на полке был','passed')}</tbody></table></div>
    <h3>${many>r.gone.length?'Последние '+r.gone.length+' из '+num(many):'Все ушедшие'}</h3>
    <div class="scroll"><table class="reportTable goneList"><thead><tr><th>Покупатель</th><th>День</th>${r.stores.length>1?'<th>Точка</th>':''}<th>Хотел купить</th><th>Было на полке</th><th>Причина</th><th>Упущенная прибыль</th></tr></thead>
    <tbody>${r.gone.map(x=>`<tr><td><b>${esc(x.buyer)}</b></td><td>${x.day}</td>${r.stores.length>1?`<td>${r.stores.find(y=>y.id===x.store).name}</td>`:''}
      <td><div class="fruit">${pixel(x.sku,22)}${x.title} ${x.units} кг</div></td><td>${x.stock_after} кг</td>
      <td>${x.short?'<span class="negative">Не хватило товара</span>':'Пропустили'}</td><td>${money(x.profit)}</td></tr>`).join('')}</tbody></table></div>
    <p class="caption">Упущенная прибыль = наценка − налог ${state.tax_rate}%. Аренда не вычитается: её платят в любом случае.</p></section>`
}
function plansCard(r){
  return `<section class="card tableCard"><div class="between"><h2>План на завтра</h2><span class="muted">День ${num(r.day+1)}</span></div>
    <div class="scroll"><table class="reportTable"><thead><tr><th>Точка</th><th>Ждём покупателей</th><th>Спрос</th><th>Рекомендуем заказать</th><th>Ждём выручку</th><th>Ждём прибыль</th><th></th></tr></thead>
    <tbody>${r.stores.map(({id,name,plan:t})=>`<tr><td><b>${name}</b></td><td>${t.customers}</td><td>${num(t.demand)} кг</td>
      <td>${t.units?`${num(t.units)} кг · ${money(t.total)}`:'<span class="muted">товара хватает</span>'}${t.missing?`<small class="negative">не хватает ${money(t.missing)}</small>`:''}</td>
      <td>${money(t.revenue)}</td><td><b class="${t.profit<0?'negative':''}">${money(t.profit)}</b></td><td>${btn('planStore:'+id,'Открыть заказ','mini',`aria-label="Открыть заказ точки «${name}»"`)}</td></tr>`).join('')}</tbody></table></div></section>`
}
const measures={
  profit:['Валовая прибыль',money,x=>x.profit],revenue:['Выручка',money,x=>x.revenue],
  sold:['Продано',n=>num(n)+' кг',x=>x.sold],missed:['Упущено',money,x=>x.lost_profit+x.passed_profit]}
function dashboard(r){
  return `<div class="twoCards dash">${productsChart(r)}${moneyChart(r)}${storesChart(r)}${trendChart(r)}${daysCard(r)}</div>`
}
const shopKeys=r=>r.stores.length>1?`<div class="legend">${r.stores.map(x=>`<span class="shop${x.id}">${x.name}</span>`).join('')}</div>`:''
const tip=(title,rows)=>`<div class="tip"><b>${title}</b>${rows.map(([k,v])=>`<div><strong>${v}</strong> ${k}</div>`).join('')}</div>`
const spoken=rows=>rows.map(x=>x.join(' ')).join(', ')
// Бублик показывает доли целого. Те же числа всегда есть в списке рядом, поэтому цвет не единственная подсказка.
// Порядок дуг постоянный: соседние цвета подобраны так, чтобы их различали и при дальтонизме.
function donut(parts,center,caption,size=''){
  const all=parts.reduce((n,x)=>n+x.n,0), shown=parts.filter(x=>x.n>0), gap=shown.length>1?.55:0
  let start=0
  const arcs=shown.map(x=>{
    const length=x.n*100/all, arc={...x,length,middle:(start+length/2)*Math.PI/50}
    arc.svg=`<circle class="arc ${x.cls}" data-part="${x.key}" cx="60" cy="60" r="48" pathLength="100" stroke-dasharray="${Math.max(.3,length-gap)} 100" stroke-dashoffset="${-start-gap/2}"/>`
    start+=length
    return arc
  })
  return `<div class="donut ${size}" role="img" aria-label="${caption}: ${spoken(shown.map(x=>[x.name,x.text,share(x.n,all)]))}">
    <svg viewBox="0 0 120 120" aria-hidden="true"><g transform="rotate(-90 60 60)">${arcs.map(x=>x.svg).join('')}</g></svg>
    ${arcs.map(x=>x.sku&&x.length>=9?`<span class="onArc" style="left:${50+40*Math.sin(x.middle)}%;top:${50-40*Math.cos(x.middle)}%">${pixel(x.sku,20)}</span>`:'').join('')}
    <div class="hole"><b>${center}</b><small>${caption}</small></div></div>`
}
function donutCard(parts,center,caption){
  const all=parts.reduce((n,x)=>n+x.n,0)
  return `<div class="donutBox">${donut(parts,center,caption)}<ul class="parts">${[...parts].sort((a,b)=>b.n-a.n).map(x=>
    `<li data-part="${x.key}" data-name="${x.name}" data-value="${x.text}" tabindex="0"><i class="${x.cls}"></i><span class="fruit">${x.sku?pixel(x.sku,22):''}${x.name}${x.note?`<small>${x.note}</small>`:''}</span><b>${x.text}</b><small>${share(x.n,all)}</small></li>`).join('')}</ul></div>`
}
const RING=['orange','apple','lemon','berry','pear','grape']
const noSales=()=>`<p class="empty">${measure==='missed'?'Все, кто пришёл, ушли с покупкой.':'За эти дни продаж не было.'}</p>`
function productsChart(r){
  const [title,show,pick]=measures[measure]
  const parts=RING.map(sku=>r.products.find(p=>p.sku===sku)).filter(Boolean).map(p=>({key:p.sku,sku:p.sku,cls:'c-'+p.sku,name:p.title,n:pick(p),text:show(pick(p))}))
  const all=parts.reduce((n,x)=>n+x.n,0)
  return `<section class="card chartCard" id="productsChart" data-hint="products"><h2>Что приносит деньги</h2>
    <div class="stores measures" role="group" aria-label="Показатель">${Object.entries(measures).map(([key,[label]])=>btn('measure:'+key,label,measure===key?'active':'',`aria-pressed="${measure===key}"`)).join('')}</div>
    ${all?donutCard(parts,show(all),title):noSales()}</section>`
}
// Тот же показатель, что выбран для товаров.
function storesChart(r){
  if(r.stores.length<2)return ''
  const [title,show,pick]=measures[measure]
  const parts=r.stores.map(s=>{
    const mine=r.mix.filter(x=>x.store===s.id), n=mine.reduce((sum,x)=>sum+pick(x),0)
    const best=mine.reduce((a,b)=>pick(b)>pick(a)?b:a,mine[0])
    return {key:'s'+s.id,cls:'shop'+s.id,name:s.name,n,text:show(n),note:n?'Больше всего: '+r.products.find(p=>p.sku===best.sku).title.toLowerCase():''}
  })
  const all=parts.reduce((n,x)=>n+x.n,0)
  return `<section class="card chartCard" id="storesChart"><h2>Вклад точек</h2><p class="lead">${title} за выбранные дни.</p>${all?donutCard(parts,show(all),title):noSales()}</section>`
}
// Расходы и прибыль складываются в выручку, только если прибыль есть.
function moneyChart(r){
  const d=r.totals, part=(key,name,n)=>({key,cls:'m-'+key,name,n,text:money(n)})
  const parts=[part('cost','Закупочная цена',d.cost_of_sales),part('rent','Аренда',d.rent),part('tax','Налог',d.tax),part('fees','Расширение',d.fees),part('profit','Прибыль',d.profit)].filter(x=>x.n||x.key==='profit')
  return `<section class="card chartCard" id="moneyChart" data-hint="money"><h2>Куда уходит выручка</h2>
    ${!d.revenue?'<p class="empty">За эти дни продаж не было.</p>':
    d.profit<0?`<p class="lead">Расходы больше выручки на <b class="negative">${money(-d.profit)}</b>, поэтому долей прибыли нет.</p><div class="summary">${parts.filter(x=>x.n>0).map(x=>pair(x.name,x.text)).join('')}${pair('Выручка',money(d.revenue))}</div>`:
    `<p class="lead">Из каждых 100 ₽ выручки вам остаётся <b>${money(Math.round(d.profit*100/d.revenue))}</b>.</p>`+donutCard(parts,money(d.revenue),'Выручка')}</section>`
}
function demandChart(r){
  const rows=r.products.map(p=>({...p,asked:p.sold+p.lost_units+p.passed_units})).sort((a,b)=>b.asked-a.asked)
  const max=Math.max(1,rows[0].asked), d=r.totals, asked=d.sold+d.lost_units+d.passed_units
  return `<section class="card chartCard" id="demandChart"><div class="between"><h2>Как продаётся</h2>
    <div class="legend"><span class="keySold">Купили</span><span class="keyGone">Ушли без покупки</span></div></div>
    ${asked?`<div class="served">${donut([{key:'sold',cls:'keySold',name:'Купили',n:d.sold,text:num(d.sold)+' кг'},{key:'gone',cls:'keyGone',name:'Ушли без покупки',n:asked-d.sold,text:num(asked-d.sold)+' кг'}],share(d.sold,asked),'закрыто','small')}
      <p class="lead">Продали <b>${num(d.sold)} из ${num(asked)} кг</b>, которые спрашивали.${d.lost_units?` Не хватило товара на ${num(d.lost_units)} кг.`:''}${d.passed_units?` Вы пропустили ${num(d.passed_units)} кг.`:''}</p></div>`:'<p class="lead">Покупателей ещё не было.</p>'}
    <div class="rows">${rows.map(p=>{
      const info=[['спросили',num(p.asked)+' кг'],['купили',num(p.sold)+' кг'],['не хватило товара',num(p.lost_units)+' кг'],['вы пропустили',num(p.passed_units)+' кг']]
      return `<div class="hbar" tabindex="0" role="img" aria-label="${p.title}. ${spoken(info)}">
        <span class="fruit">${pixel(p.sku,24)}${p.title}</span>
        <div class="track">${p.sold?`<i class="keySold" style="width:${p.sold*100/max}%"></i>`:''}${p.asked>p.sold?`<i class="keyGone" style="width:${(p.asked-p.sold)*100/max}%"></i>`:''}</div>
        <b>${num(p.sold)}${p.asked>p.sold?' из '+num(p.asked):''} кг<small>${share(p.sold,p.asked)}</small></b>${tip(p.title,info)}</div>`}).join('')}</div></section>`
}
const niceStep=n=>[1,1.5,2,2.5,3,4,5,7.5,10].map(k=>k*10**Math.floor(Math.log10(n)||0)).find(k=>k>=n)||n
// Прибыль закрытых дней после аренды и налога. Сегодняшний день без вечерних платежей сравнивать нельзя.
function trendChart(r){
  const last=Math.min(r.end,r.day-1), size=last-r.start+1>31?7:1, points=[]
  for(let from=r.start;from<=last;from+=size){
    const to=Math.min(last,from+size-1), rows=r.trend.filter(x=>x.day>=from&&x.day<=to)
    points.push({from,to,values:r.stores.map(s=>to<s.opened?null:rows.filter(x=>x.store===s.id).reduce((n,x)=>n+x.profit,0))})
  }
  if(points.length<2)return ''
  const all=points.flatMap(x=>x.values).filter(x=>x!==null), step=niceStep(Math.max(1,Math.max(...all,0)-Math.min(...all,0))/3)
  const top=Math.ceil(Math.max(...all,0)/step)*step, bottom=Math.floor(Math.min(...all,0)/step)*step, height=top-bottom||step
  const x=i=>(i+.5)*100/points.length, y=v=>(top-v)*100/height, every=Math.ceil(points.length/8)
  const ticks=Array.from({length:Math.round(height/step)+1},(_,i)=>top-i*step)
  return `<section class="card chartCard" id="trendChart" data-hint="trend"><div class="between"><h2>Прибыль по ${size>1?'неделям':'дням'}</h2>${shopKeys(r)}</div>
    <div class="chart"><div class="axis free">${ticks.map(v=>`<span style="top:${y(v)}%">${num(v)}</span>`).join('')}</div>
    <div class="plot lines">${ticks.map(v=>`<hr class="${v?'':'zero'}" style="top:${y(v)}%">`).join('')}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${r.stores.map((s,k)=>`<polyline class="shop${s.id}" points="${points.map((p,i)=>p.values[k]===null?'':x(i)+','+y(p.values[k])).join(' ')}"/>`).join('')}</svg>
      ${points.map((p,i)=>{
        const info=r.stores.map((s,k)=>[s.name,p.values[k]===null?'ещё закрыта':money(p.values[k])])
        if(info.length>1)info.push(['вместе',money(p.values.reduce((a,b)=>a+(b||0),0))])
        return `<div class="bar" tabindex="0" role="img" aria-label="${span(p.from,p.to)}. Прибыль: ${spoken(info)}">
          ${p.values.map((v,k)=>v===null?'':`<i class="dot shop${r.stores[k].id}" style="top:${y(v)}%"></i>`).join('')}
          <span>${i%every?'':p.from}</span><div class="tip ${i>=points.length*.4?'left':''}"><b>${span(p.from,p.to)}</b>${info.map(([k,v])=>`<div><strong>${v}</strong> ${k}</div>`).join('')}</div></div>`}).join('')}</div></div>
    <p class="note">После аренды, налога и платы за расширение. Только закрытые дни.</p>
    <details><summary>Показать таблицей</summary><div class="scroll"><table class="reportTable"><thead><tr><th>Дни</th>${r.stores.map(s=>`<th>${s.name}</th>`).join('')}</tr></thead><tbody>
      ${points.map(p=>`<tr><td>${p.from===p.to?p.from:p.from+'–'+p.to}</td>${p.values.map(v=>`<td>${v===null?'ещё закрыта':money(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details></section>`
}
// Столбец — выручка: закупочная цена проданного снизу, валовая прибыль сверху. Длинный период складываем по неделям.
function daysCard(r){
  const size=r.days.length>31?7:1, bars=[]
  if(r.days.length<2)return ''
  for(let i=0;i<r.days.length;i+=size){
    const part=r.days.slice(i,i+size), sum=k=>part.reduce((n,x)=>n+x[k],0)
    bars.push({from:part[0].day,to:part.at(-1).day,revenue:sum('revenue'),cost:sum('cost_of_sales'),dues:sum('rent')+sum('tax'),profit:sum('profit'),receipts:sum('receipts'),lost:sum('lost')+sum('passed')})
  }
  const top=Math.max(1,...bars.map(x=>x.revenue)), step=niceStep(top/2)
  const max=step*2, every=Math.ceil(bars.length/10)
  const info=x=>[['Выручка',money(x.revenue)],['Закупочная цена',money(x.cost)],['Валовая прибыль',money(x.revenue-x.cost)],['Аренда и налог',money(x.dues)],['Прибыль',money(x.profit)],['Чеков',num(x.receipts)],['Ушли без покупки',num(x.lost)]]
  return `<section class="card daysCard"><div class="between"><h2>Выручка по ${size>1?'неделям':'дням'}</h2>
    <div class="legend"><span class="keyCost">Закупочная цена проданного</span><span class="keyGain">Валовая прибыль</span></div></div>
    <div class="chart"><div class="axis">${[max,step,0].map(v=>`<span>${num(v)}</span>`).join('')}</div>
    <div class="plot">${bars.map((x,i)=>`<div class="bar" tabindex="0" role="img" aria-label="${span(x.from,x.to)}. ${info(x).map(y=>y.join(' ')).join(', ')}">
      <div class="stack"><i class="gain" style="height:${(x.revenue-x.cost)*100/max}%"></i><i class="cost" style="height:${x.cost*100/max}%"></i></div>
      <span>${i%every?'':x.from}</span>
      <div class="tip ${i>=bars.length*.4?'left':''}"><b>${span(x.from,x.to)}</b>${info(x).map(([k,v])=>`<div><strong>${v}</strong> ${k.toLowerCase()}</div>`).join('')}</div></div>`).join('')}</div></div>
    <details><summary>Показать таблицей</summary><div class="scroll"><table class="reportTable"><thead><tr><th>${size>1?'Дни':'День'}</th>${info(bars[0]).map(([k])=>`<th>${k}</th>`).join('')}</tr></thead>
      <tbody>${bars.map(x=>`<tr><td>${x.from===x.to?x.from:x.from+'–'+x.to}</td>${info(x).map(([,v])=>`<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details></section>`
}
function box(title,body,action='',submit=''){
  boxToken++
  modal.innerHTML=`<div class="between"><h2 id="dialogTitle">${title}</h2>${btn('close',ic('x',21),'circle','aria-label="Закрыть"')}</div>
    <form data-route="${action}">${body}
    <div id="modalError" class="negative" role="alert"></div>
    ${submit?`<button type="submit" class="green wide">${submit}</button>`:''}</form>`
  if(!modal.open){opener=keepFocus();modal.showModal()}
}


function show(name,key){
  const s=state.store, g=state.growth
  if(name==='buy'){
    const p=state.stock.find(p=>p.sku===key)
    box('Заказать на завтра',`<div class="fruit big">${pixel(key,40)}<b>${p.title}</b> · ${money(p.cost)} за кг</div>
      <input type="hidden" name="sku" value="${key}">
      ${field('qty','Размер партии, кг',Math.min(10,Math.max(1,Math.floor(s.cash/p.cost))),1,200)}
      <div class="summary" id="purchase" aria-live="polite"></div>`,'buy','Заказать')
    const input=modal.querySelector('[name=qty]')
    const submit=modal.querySelector('[type=submit]')
    input.oninput=()=>{
      if(!input.validity.valid){
        submit.disabled=true
        $('#purchase').innerHTML=`<span class="negative">Введите целое число от ${input.min} до ${input.max}.</span>`
        return
      }
      const n=Number(input.value), total=n*p.cost
      $('#purchase').innerHTML=pair('Сейчас на складе',p.qty+' кг')+pair('Приедет завтра утром',(p.coming+n)+' кг')+pair('Сумма заказа',money(total))+
        pair('Касса после заказа',total>s.cash?`<span class="negative">Не хватает ${money(total-s.cash)}</span>`:money(s.cash-total))
      submit.disabled=total>s.cash
    }
    input.oninput()
    input.select()
  }else if(name==='auto'){
    const other=state.stores.find(x=>x.id!==sid)
    const same=other&&(!s.auto||other.auto&&other.low===s.low&&other.target===s.target)
    box('Автозаказ',`<p>«${s.name}»: сейчас <b>${s.auto?'включён':'выключен'}</b>. Каждый вечер магазин заказывает столько, сколько нужно на завтра по прогнозу. Здесь можно задать минимум, ниже которого запас не опустится.</p>
      <div class="fields">${field('low','Минимальный порог, кг',s.low,0,199)}${field('target','Пополнять хотя бы до, кг',s.target,1,200)}</div>
      ${other?`<label class="checkbox"><input type="checkbox" name="everywhere" ${same?'checked':''}> Такое же правило в точке «${other.name}»</label>`:''}
      <div class="summary"><div id="planTotal" role="status"></div><div id="plan"></div></div>
      ${s.auto?btn('autoOff','Выключить автозаказ','wide'):''}
      <details><summary>Когда проверяем остатки</summary><p>Каждый вечер после аренды и налога, при расширении ассортимента и сразу после сохранения правила. Товар в пути считаем вместе с остатком. Днём оставляем в кассе деньги на вечерние платежи. Прогноз поднимает порог и цель выше ваших минимумов, если спрос этого требует. Когда денег на всё не хватает, сначала покупаем то, что принесёт больше прибыли на рубль. Недокупленное пишем в журнал.</p></details>`,
      'auto',s.auto?'Сохранить правило':'Включить автозаказ')
    modal.querySelector('form').oninput=previewAuto
    previewAuto()
  }else if(name==='wallet'){
    const total=state.stores.reduce((a,b)=>a+b.wallet,0)
    box('Личный кошелёк',`<div class="amount">${money(total)}</div>
      <p>Здесь деньги, которые вы забрали из бизнеса. Вывести можно накопленную прибыль за вычетом прошлых выводов. Деньги на сегодняшние аренду и налог остаются в кассе.</p>
      <div class="summary">${pair('Касса «'+s.name+'»',money(s.cash))}${pair('Прибыль за всё время',money(s.earned))}
      ${pair('Уже выведено из этой точки',money(s.wallet))}${pair('Вечером уйдёт на аренду и налог',money(s.due.total))}${pair('Доступно сейчас',money(s.available))}</div>
      ${s.available?field('amount','Забрать из кассы, ₽',Math.min(500,s.available),1,s.available):'<p>Пока выводить нечего. Обслужите покупателей, чтобы получить прибыль.</p>'}`,
      'withdraw',s.available?'Забрать себе':'')
  }else if(name==='grow'&&g){
    const can=s.served>=g.goal&&s.cash>=g.fee+g.capital
    box(g.title,`<p>${state.level===1?'В продаже появятся клубника и лимоны. С завтрашнего дня придут 24 покупателя вместо 12. Закажите новый товар сегодня, чтобы утром он был на полках.':'Откроется вторая точка «У реки» со своим складом, кассой и очередью. Сегодня она закупится, а торговать начнёт завтра утром.'}</p>
      <div class="summary">${pair('Обслужено',s.served+' из '+g.goal)}${pair('Плата за расширение',money(g.fee))}
      ${g.capital?pair('Перевод в новую кассу',money(g.capital)):''}
      ${pair('Денег в кассе',money(s.cash))}
      ${pair(state.level===1?'Аренда в день':'Аренда второй точки в день',state.level===1?money(state.rent)+' → '+money(state.next_rent):money(state.next_rent))}</div>
      ${can?'':'<p>Для открытия выполните цель по покупателям и накопите нужную сумму.</p>'}`,'grow',can?'Открыть за '+money(g.fee+g.capital):'')
  }else if(name==='branch'){
    box('Вторая точка открыта',`<p>Магазин «У реки» заказал первую партию товара и откроется завтра утром. Дни у точек общие, но склад, касса, аренда и очередь у каждой свои.</p>
      ${s.auto?`<p>Автозаказ там пока выключен.</p>${btn('branchAuto','Открыть и включить автозаказ','green wide')}${btn('switch','Открыть без автозаказа','wide')}`:btn('switch','Открыть «У реки»','green wide')}`)
  }else if(name==='invest'){
    box('Внести свои деньги',`<p>Точке не хватило денег на аренду и налог. Внесите свои: сначала погасится долг, остаток поступит в кассу. Это вложение, а не прибыль.</p>
      <div class="summary">${pair('Долг',money(s.debt))}${pair('Касса',money(s.cash))}</div>
      ${field('amount','Сумма, ₽',Math.min(50000,s.debt+5000),1,50000)}`,'invest','Внести')
  }else if(name==='transfer'){
    const other=state.stores.find(x=>x.id!==sid)
    box('Перевод между кассами',`<p>Деньги остаются в бизнесе: это не доход, не расход и не вывод в кошелёк.</p>
      <div class="summary">${pair('Из кассы «'+s.name+'»',money(s.cash))}${pair('В кассу «'+other.name+'»',money(other.cash))}</div>
      ${s.cash?field('amount','Сколько перевести, ₽',Math.min(1000,s.cash),1,s.cash):'<p>В этой кассе нет денег.</p>'}`,'transfer',s.cash?`Перевести в «${other.name}»`:'')
  }else if(name==='simulate'||name==='tomorrow'){
    const many=name==='simulate', can=open(state), left=state.stores.some(x=>x.queue)
    box(many?'Симуляция продаж':'Завершить день',`<p>${many||left?'Продавцы обслужат оставшуюся очередь'+(state.stores.length>1?' во всех точках':'')+'. Если товара мало, заказ пропустят целиком. ':''}Вечером спишутся аренда и налог ${state.tax_rate}% с выручки${can.auto?', обновится прогноз и сработает автозаказ':''}. Утром ${can.supply?'приедет всё заказанное и ':''}придут новые покупатели.</p>
      ${many?field('days','Сколько дней пройти (1–60)',7,1,60):'<input type="hidden" name="days" value="1">'}
      ${can.auto?`<div class="summary">${pair('Сейчас','День '+state.day)}${state.stores.map(x=>pair('Автозаказ «'+x.name+'»',x.auto?'Включён':'<span class="negative">Выключен</span>')).join('')}</div>`:''}
      ${can.auto&&!s.auto?`<p>Без пополнения полки могут опустеть. ${btn('auto','Настроить автозаказ','link')}</p>`:''}`,
      'advance',many?'Запустить симуляцию':'Перейти к дню '+(state.day+1))
  }else if(name==='reset'){
    box('Сбросить прогноз?',`<p>Оценка по каждому товару магазина «${s.name}» вернётся к стартовой: покупатель с равной вероятностью берёт любой товар. Правило автозаказа и все операции сохранятся. Запросы текущего дня будут учтены при закрытии.</p>`,'adaptation/reset','Сбросить прогноз')
  }else if(name==='menu'){
    box('Меню',`<div class="menuList">${btn('help',ic('help',20)+'Как играть')}
      ${btn(guideOn()?'guideOff':'guideOn',pixel('guide',24)+(guideOn()?'Выключить подсказки Мандарика':'Включить подсказки Мандарика'))}
      ${btn('restart',ic('reset',20)+'Начать игру заново')}</div><p>Игра сохраняется сама после каждого действия.</p>`)
  }else if(name==='restart'){
    box('Начать игру заново?',`<p>Снова первый день: ларёк «У парка», 12 покупателей, первая партия товара и стартовый капитал. Прогноз, отчёты и журнал тоже начнутся с нуля.</p>
      <div class="summary">${pair('Сейчас','День '+num(state.day))}${state.stores.map(x=>pair('Касса «'+x.name+'»',money(x.cash))).join('')}${pair('В кошельке',money(state.stores.reduce((n,x)=>n+x.wallet,0)))}</div>
      <p>Текущая партия не пропадёт: её копия останется в папке с сохранением.</p>`,'restart','Начать заново')
  }else if(name==='help'){
    box('Как играть',`<ol>
      <li><b>Продайте первую партию.</b> Покупатель берёт весь заказ сразу. Пропуск не меняет кассу.</li>
      <li><b>Закажите товар на завтра.</b> Поставщик едет до утра, поэтому запас нужен минимум на день вперёд. На вкладке «Закупки» можно заказать всё сразу или включить автозаказ.</li>
      <li><b>Оставьте деньги на вечер.</b> После закрытия списываются аренда и налог. Если денег мало, остаток станет долгом: с ним нельзя расширяться.</li>
      <li><b>Завершите день.</b> Оставшуюся очередь обслужат продавцы. Для быстрой игры запустите симуляцию.</li>
      <li><b>Откройте магазин и филиал.</b> Для этого нужны продажи и деньги в кассе. Вывод в кошелёк уменьшает доступные средства.</li>
      <li><b>Смотрите отчёты.</b> Там видно, на чём вы зарабатываете и каких продаж лишились. Каждая операция есть в журнале. Кнопка «Что это?» вверху объяснит любую часть экрана.</li></ol>${btn('close','Понятно','green wide')}`)
  }
}
function planLine(p){
  const rule=`Есть ${p.qty}${p.evening!==p.qty?`, к вечеру ≈ ${p.evening}`:''}${p.coming?`, в пути ${p.coming}`:''}. Цель ${p.target}`
  const lack=`<span class="negative">Не хватит ${money(p.missing)}</span>`
  const [note,result]={
    buy:[`${rule}. Закажем ${p.units} кг`,money(p.total)],
    part:[`${rule}. Закажем ${p.units} из ${p.want} кг`,money(p.total)+lack],
    blocked:[`${rule}. Нужно ещё ${p.want} кг`,lack],
    enough:[rule,'<span class="muted">Хватает</span>'],
  }[p.status]
  return `<div class="pair" data-plan="${p.sku}"><span>${p.title}<small>${note}</small></span><strong>${result}</strong></div>`
}
// Решение принимает сервер той же функцией, что и при сохранении. Здесь только показ.
function previewAuto(){
  const token=++planToken, form=modal.querySelector('form'), f=form.elements
  const total=$('#planTotal'), lines=$('#plan'), submit=form.querySelector('[type=submit]')
  clearTimeout(planTimer)
  const problem=!f.low.validity.valid?'Порог — целое число от 0 до 199.':
    !f.target.validity.valid?'Цель — целое число от 1 до 200.':
    Number(f.low.value)>=Number(f.target.value)?'Цель должна быть выше порога.':''
  submit.disabled=!!problem
  // Прежний расчёт убираем сразу. Высоту держим, чтобы кнопка не прыгала.
  lines.style.minHeight=lines.offsetHeight+'px'
  lines.innerHTML=''
  total.innerHTML=problem?`<span class="negative">${problem}</span>`:'Считаем по текущим остаткам…'
  if(problem)return
  const params=new URLSearchParams({store:sid,enabled:true,everywhere:!!f.everywhere?.checked,low:f.low.value,target:f.target.value})
  const current=()=>token===planToken&&modal.open&&total.isConnected
  planTimer=setTimeout(async()=>{
    try{
      const plan=await request('auto/preview?'+params)
      if(!current())return
      if(plan.revision!==state.revision){
        // В другом окне уже сделан ход. Обновляем игру под формой и считаем заново.
        await load()
        if(current())previewAuto()
        return
      }
      const skipped=plan.lines.filter(p=>p.short).length
      const all=plan.total+plan.others.reduce((sum,x)=>sum+x.total,0)
      submit.textContent=(state.store.auto?'Сохранить':'Включить')+(all?' и заказать на '+money(all):state.store.auto?' правило':' автозаказ')
      total.innerHTML=(plan.total?pair('Закажем сразу',money(plan.total))+
        pair('Касса',money(plan.cash)+' → '+money(plan.cash_after)):
        pair('Сейчас заказывать нечего','Касса '+money(plan.cash)))+
        (plan.reserve&&plan.lines.some(p=>p.units)?pair('Оставляем на аренду и налог',money(plan.reserve)):'')+
        (skipped?pair('Не хватит денег на полный заказ',`<span class="negative">${skipped} из ${plan.lines.length} товаров</span>`):'')+
        plan.others.map(x=>pair('«'+x.name+'»: '+(x.total?'закажем сразу':'заказывать нечего'),x.total?money(x.total):'Касса '+money(x.cash_after))+
          (x.blocked?pair('«'+x.name+'»: не хватит денег',`<span class="negative">товаров: ${x.blocked}</span>`):'')).join('')
      lines.style.minHeight=''
      lines.innerHTML='<hr>'+plan.lines.map(planLine).join('')+
        `<small>Расчёт для дня ${plan.day} по остаткам и ценам этого момента. Если денег мало, первыми идут килограммы с большей прибылью на рубль. При сохранении сервер всё проверит ещё раз.</small>`
    }catch(e){
      if(current())total.innerHTML=`<span class="negative">Расчёт не получен. ${esc(errorMessage(e))}</span> ${btn('planRetry','Повторить','link')}`
    }
  },150)
}
function balance(a){
  const d=a.totals, same=a.assets_plus_draws===a.funding_plus_profit
  const sum=(label,value)=>`<hr>${pair(label,`<span class="${same?'':'negative'}">${money(value)}</span>`)}`
  return `<b>Где сейчас деньги</b><div class="summary" id="assets">${pair('Касса',money(a.store.cash))}
    ${pair('Товар на складе по закупке',money(a.inventory_cost))}${pair('Оплаченный товар в пути',money(a.coming_cost))}${pair('Выведено в кошелёк',money(a.store.wallet))}
    ${sum('Всего',a.assets_plus_draws)}</div>
    <b>Откуда они взялись</b><div class="summary" id="sources">${pair('Капитал и переводы',money(d.funding))}
    ${pair('Прибыль',money(a.store.earned))}${a.store.debt?pair('Долг по аренде и налогу',money(a.store.debt)):''}${sum(same?'Всего, столько же':'Всего, не совпадает',a.funding_plus_profit)}</div>
    <p id="profitNote">${profitFormula(d)}. Поэтому касса не равна прибыли: часть денег лежит в товаре, а капитал и переводы не заработаны.</p>`
}
const profitFormula=d=>`Прибыль: ${money(d.revenue)} выручки − ${money(d.cost_of_sales)} себестоимости проданного − ${money(d.rent)} аренды − ${money(d.tax)} налога − ${money(d.fees)} за расширение = <b>${money(d.profit)}</b>`
async function reconcile(){
  box('Сверка по журналу','<p>Проверяем операции…</p>')
  const token=boxToken
  try{
    const a=await request('audit?store='+sid)
    // Окно могли закрыть или заменить другим, пока шла проверка.
    if(!modal.open||token!==boxToken)return
    if(a.revision!==state.revision){
      // Другая вкладка провела операции. Обновляем и журнал под открытой сверкой.
      await load()
      if(!modal.open||token!==boxToken)return
      if(a.revision!==state.revision){
        modal.close()
        notify('Состояние изменилось. Повторите сверку.',true)
        return
      }
    }
    const d=a.totals
    box(a.ok?'Итоги сходятся':'Обнаружены расхождения',`<p>«${a.store.name}» · За все дни без фильтров · Записей ${num(d.n)}</p>
      ${a.errors.length?`<div class="alert negative" role="alert">${a.errors.map(esc).join('<br>')}</div>`:''}
      <b>Движение кассы</b>
      <div class="summary">${pair('Капитал и переводы',signed(d.funding))}${pair('Выручка',signed(d.revenue))}
      ${pair('Оплата товара',signed(-d.purchases))}${pair('Аренда и налог',signed(-d.dues))}${pair('Расширение',signed(-d.fees))}${pair('Выведено',signed(-d.withdrawals))}
      <hr>${pair('По журналу / касса',money(d.net)+' / '+money(a.store.cash))}</div>
      ${balance(a)}
      <details ${a.ok?'':'open'}><summary>Остатки: по журналу / в наличии</summary><div class="summary">${a.stock.map(p=>pair(p.title,p.expected+' / '+p.actual+' кг')).join('')}</div></details>
      ${btn('close','Готово','wide green')}`)
    modal.scrollTop=0
  }catch(e){
    if(token!==boxToken)return
    modal.close();notify(errorMessage(e),true)
  }
}

function resetFilters(){
  filter=query=productSearch=''
  productFilter='all'
  page=from=1
  to=0
}
async function changeStore(id){
  if(busy)return
  modal.close()
  // Не смешиваем ответ старой точки и действия по новой.
  viewToken++
  setBusy(true)
  try{
    const data=await request('state?store='+id)
    sid=id
    state=data
    resetFilters()
    render()
  }catch(e){notify(errorMessage(e),true);render()}
  finally{setBusy(false)}
}
// Наведение или фокус на доле показывает её в центре бублика и приглушает остальные.
function pickPart(e){
  // Мышь ушла с доли, а фокус клавиатуры остался на строке: возвращаемся к ней.
  const at=el=>el?.closest?.('.donutBox [data-part]'), part=at(e.target)??at(document.activeElement)
  const box=part?.closest('.donutBox'), key=part?.dataset.part
  for(const x of document.querySelectorAll('.donutBox.picked'))if(x!==box){
    x.classList.remove('picked')
    x.querySelectorAll('.on').forEach(el=>el.classList.remove('on'))
    x.querySelector('.hole').outerHTML=x.rest
  }
  if(!box)return
  const hole=box.querySelector('.hole'), {name,value}=box.querySelector(`li[data-part="${key}"]`).dataset
  if(!box.classList.contains('picked'))box.rest=hole.outerHTML
  box.classList.add('picked')
  box.querySelectorAll('[data-part]').forEach(el=>el.classList.toggle('on',el.dataset.part===key))
  hole.innerHTML=`<b>${value}</b><small>${name}</small>`
}
for(const type of ['pointerover','focusin'])document.addEventListener(type,pickPart)
document.addEventListener('click',e=>{
  const button=e.target.closest('[data-action]')
  if(!button||busy)return
  const [name,key]=button.dataset.action.split(':')
  switch(name){
    case 'close': modal.close();break
    case 'retry': load();break
    case 'lens':setLens(!lensOn());$('#top [data-action="lens"]').focus();break
    case 'guideOn':case 'guideOff':setGuide(name==='guideOn');modal.close();render();notify(guideOn()?'Подсказки включены.':'Подсказки выключены. Вернуть их можно в меню.');break
    case 'crate':{
      const card=$(`[data-shelf="${key}"]`)
      if(!card){productSearch='';productFilter='all';$('#productSearch').value='';$('#productFilter').value='all';productRows()}
      const found=$(`[data-shelf="${key}"]`)
      found.scrollIntoView({block:'nearest'});found.classList.add('found')
      setTimeout(()=>found.classList.remove('found'),1600)
      break
    }
    case 'less':case 'more':{
      const input=$(`.orderQty[name="${key}"]`)
      input.value=Math.min(200,Math.max(0,(Math.trunc(Number(input.value))||0)+(name==='more'?1:-1)))
      orderTotal();break
    }
    case 'part':
      part=key
      if(lastReport)$('#report').innerHTML=reportBody(lastReport)
      document.querySelectorAll('.parts2 button').forEach(x=>{const on=x===button;x.classList.toggle('active',on);x.setAttribute('aria-pressed',on)})
      mark();break
    case 'tab': tab=key;resetFilters();render();window.scrollTo(0,0);break
    case 'switch':changeStore(3-sid);break
    case 'branchAuto':{
      const {low,target}=state.store
      changeStore(3-sid).then(()=>act('auto',{enabled:true,low,target}));break
    }
    case 'store':
      if(tab==='report'){scope=Number(key);if(!scope||scope===sid){render();break}}
    case 'place':if(Number(key)!==sid)changeStore(Number(key));break
    case 'autoOff':act('auto',{enabled:false,low:state.store.low,target:state.store.target});break
    case 'order':act('order',{lines:orderLines().lines});break
    case 'period':period=key;render();break
    case 'measure':
      measure=key
      if(lastReport){
        $('#productsChart').outerHTML=productsChart(lastReport)
        if($('#storesChart'))$('#storesChart').outerHTML=storesChart(lastReport)
        $(`[data-action="measure:${key}"]`).focus()
      }
      break
    case 'recapClose':recap=null;drawRecap();break
    case 'recapReport':tab='report';part='main';scope=0;period='custom';custom=[recap.start,recap.end];render();window.scrollTo(0,0);break
    case 'reportJournal':{
      const [a,b]=range()
      tab='journal';resetFilters();from=a;to=b;filter=key||'';render();window.scrollTo(0,0);break
    }
    case 'sell':case 'skip':act(name);break
    case 'audit':reconcile();break
    case 'clear':resetFilters();render();break
    case 'next':case 'prev':page+=name==='next'?1:-1;refreshJournal();main.scrollIntoView();break
    case 'journalRetry':refreshJournal();break
    case 'planRetry':previewAuto();break
    case 'fill':for(const x of document.querySelectorAll('.orderQty'))x.value=planned(x.name).units;orderTotal();notify('Заказ заполнен по прогнозу.');break
    case 'planStore':tab='supply';window.scrollTo(0,0);if(Number(key)===sid)render();else changeStore(Number(key));break
    default:show(name,key)
  }
})
modal.addEventListener('close',()=>opener())
modal.addEventListener('submit',e=>{
  e.preventDefault()
  const route=e.target.dataset.route
  if(!route)return
  const data=Object.fromEntries(new FormData(e.target))
  if(route==='auto'){data.enabled=true;data.everywhere=!!data.everywhere}
  for(const k of ['days','low','target','amount','qty'])if(k in data)data[k]=Number(data[k])
  act(route,data)
})
document.addEventListener('input',({target:t})=>{
  if(t.classList.contains('orderQty'))orderTotal()
  if(t.id==='productSearch'){productSearch=t.value;productRows()}
  if(t.id==='ledgerSearch'){
    query=t.value;page=1
    clearTimeout(searchTimer)
    searchTimer=setTimeout(refreshJournal,180)
  }
})
document.addEventListener('toggle',({target:t})=>{if(t.classList?.contains('why'))needForecast=t.open},true)
document.addEventListener('change',({target:t})=>{
  if(t.id==='productFilter'){productFilter=t.value;productRows()}
  if(t.id==='reportStart'||t.id==='reportEnd'){
    if(!t.validity.valid||!t.value)return
    custom=[Number($('#reportStart').value),Number($('#reportEnd').value)].sort((a,b)=>a-b);period='custom';render()
  }
  if(['start','end','kind'].includes(t.id)){
    from=Number($('#start').value)
    to=Number($('#end').value)||-1
    filter=$('#kind').value;page=1;refreshJournal()
  }
})
load()
