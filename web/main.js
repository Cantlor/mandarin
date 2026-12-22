import {street,town,pixel,deliver,depart} from './art.js'
import {ic,btn,num,money,signed,tint,esc,metric,pair,field,progress} from './ui.js'

// Номер растёт вместе с полями ответа сервера. Старый процесс узнаём сразу, а не по странному поведению.
const BUILD=3
const $=sel=>document.querySelector(sel)
const main=$('#main'), modal=$('#dialog')
let state, busy=false, tab='shop', sid=1, viewToken=0, toastTimer, searchTimer
let busyTimer, boxToken=0, planToken=0, planTimer, opener=()=>{}
let recap=null, scope=0, period='week', custom=[1,1], needForecast=false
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
  const submit=modal.querySelector('button[type=submit]'), day=state.day
  if(submit){submit.disabled=true;submit.textContent='Выполняем…'}
  try{
    const res=await request(route,data)
    modal.close()
    state=res.state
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
function header(){
  const tabs=[['shop','Прилавок'],['supply','Закупки','cart'],['report','Отчёты','chart'],['journal','Журнал']]
  const wallet=state.stores.reduce((sum,s)=>sum+s.wallet,0)
  $('#top').innerHTML=`
    <div class="brand">${pixel('orange',39)}Мандарин</div>
    <nav aria-label="Разделы">${tabs.map(([key,label,icon])=>btn('tab:'+key,ic(icon||key)+label,
    tab===key?'nav active':'nav',tab===key?'aria-current="page"':'')).join('')}</nav>
    <div class="tools">${btn('wallet',ic('wallet')+'<span>Кошелёк</span> '+money(wallet),'wallet')}
    ${btn('help',ic('help',21),'circle','aria-label="Как играть"')}</div>`
}
function toolbar(){
  const where=state.level===1?'Ларёк':'Магазин'
  const title={shop:where+' «'+state.store.name+'»',journal:'Журнал операций',supply:'Закупки',report:'Отчёты'}[tab]
  const switcher=state.stores.length>1?
    `<div class="stores" role="group" aria-label="Точка сети">${tab==='report'?btn('store:0','Вся сеть',scope?'':'active',`aria-pressed="${!scope}"`):''}${state.stores.map(s=>btn('store:'+s.id,s.name,
      (tab==='report'?scope:sid)===s.id?'active':'',`aria-pressed="${(tab==='report'?scope:sid)===s.id}"`)).join('')}</div>`:''
  const level=state.level===3?'Сеть · 2 точки':'Уровень '+state.level
  return `<div class="toolbar">
    <div class="heading"><h1>${title}</h1>${tab==='shop'?`<span class="tag level">${level}</span>`:''}${switcher}</div>
    <div class="controls"><div class="day">${ic('sun',20)} День ${num(state.day)}</div>
    ${tab==='shop'?btn('simulate',ic('fast')+'Симуляция')+btn('tomorrow','Завершить день '+ic('arrow'),'green'):''}</div>
  </div>`
}
function orderCard(){
  const o=state.order
  if(!o&&state.store.opened>state.day)return `<div class="order"><div class="face">${ic('clock',26)}</div>
    <div class="request"><b>Открываемся завтра</b><div>Утром приедет первая партия, и придут покупатели.</div></div>
    ${btn('tomorrow','Дальше '+ic('arrow'),'orange')}</div>`
  if(!o)return `<div class="order"><div class="face">${ic('check',26)}</div>
    <div class="request"><b>Все обслужены</b><div>Новая очередь появится завтра.</div></div>
    ${btn('tomorrow','Дальше '+ic('arrow'),'orange')}</div>`
  const enough=o.available>=o.qty, coming=state.stock.find(p=>p.sku===o.sku).coming
  return `<div class="order"><div class="face face${o.avatar}">${pixel(o.avatar,49)}</div>
    <div class="request"><b>${o.buyer}</b>
      <div class="need">${pixel(o.sku,23)} ${o.title} <b>${o.qty} кг</b>
      ${enough?`<span class="price">по ${money(o.price)}</span>`:''}</div>
      ${enough?'':`<small class="negative">в наличии ${o.available} кг${coming?`, утром приедет ${coming}`:''}</small>`}</div>
    <div class="deal">${btn('skip','Пропустить','plain')}
    ${enough?btn('sell','Продать за '+money(o.qty*o.price),'orange'):btn('buy:'+o.sku,'Заказать на завтра','orange')}</div></div>`
}
function cashCard(){
  const d=state.today, due=state.store.due
  return `<section class="card cash">
    <div class="between"><span class="cashTitle">${ic('wallet',19)} Касса</span>
    ${btn('wallet','Вывести '+ic('up',15),'light mini')}</div>
    <div class="amount">${money(state.store.cash)}</div>
    <div class="cashFigures">
    ${metric('Выручка за день',money(d.revenue),'positive')}
    ${metric('Расходы за день',money(d.purchases+d.fees+d.dues),'negative')}
    </div>
    <div class="due">${due.debt?pair('<span class="negative">Долг</span>',`<span class="negative">${money(due.debt)}</span>`)+btn('invest','Внести свои деньги','wide mini'):''}
    ${pair('Вечером: аренда '+money(due.rent)+', налог '+money(due.tax),money(due.total))}</div></section>`
}
function goal(){
  const g=state.growth, s=state.store
  if(!g)return ''
  const cost=g.fee+g.capital, can=s.served>=g.goal&&s.cash>=cost
  return `<section class="card goal">
    <div class="goalTitle">${ic('flag',17)} Следующая цель</div>
    <h2>${g.title}</h2>
    ${pair('Покупатели',num(s.served)+' / '+g.goal)}${progress(s.served,g.goal)}
    ${pair('Нужно в кассе',money(cost)+(s.cash>=cost?ic('check',16):''))}
    ${pair('Аренда',state.level===1?`${money(state.rent)} → ${money(state.next_rent)} в день`:`ещё ${money(state.next_rent)} в день`)}
    ${btn('grow',can?'Расширить бизнес '+ic('arrow'):'Условия и возможности '+ic('right',16),can?'wide green':'more')}</section>`
}
function townCard(){
  const network=state.stores.length>1
  const pins=[[1,'У парка'],[2,'У реки']].map(([id,name])=>state.stores.some(s=>s.id===id)?
    btn('place:'+id,ic('pin',14)+name,`pin pin${id} ${sid===id?'active':''}`,`aria-pressed="${sid===id}" aria-label="${name}, на карте"`):
    `<span class="pin pin${id} future">Будущий филиал</span>`).join('')
  return `<section class="card town ${network?'network':''}">
    <div class="between"><h2>Городок</h2><span class="tag">${network?'2 точки':'1 точка'}</span></div>
    <div class="map"><canvas width="184" height="100" role="img" aria-label="Карта городка: парк слева, река справа"></canvas>${pins}</div>
    <div class="branches">${state.stores.map(x=>`<div><b>${x.name}</b><strong>${money(x.cash)}</strong>
      <small>${x.debt?`<span class="negative">Долг ${money(x.debt)}</span> · `:''}${x.opened>state.day?'Откроется завтра · ':`В очереди ${x.queue} · `}${x.opened>state.day?'товар в пути':x.empty?`<span class="negative">пустых полок: ${x.empty}</span>`:'товар есть на всех полках'} · автозаказ ${x.auto?'включён':'выключен'}</small></div>`).join('')}
    ${network?btn('transfer','Перевести деньги между кассами','link'):''}</div></section>`
}
function recent(){
  return `<section class="card recent">
    <div class="between"><h2>Операции</h2>${btn('tab:journal','Все '+ic('arrow',15),'link')}</div>
    ${state.recent.map(r=>`<div class="entry"><div class="square ${tint(r.amount)}">${ic(r.kind==='auto'?'bolt':r.kind==='delivery'?'box':r.amount>0?'down':r.amount<0?'up':'clock',17)}</div>
    <div><b>${state.titles[r.kind]}</b><small>${r.title?r.title+', '+r.units+' кг':esc(r.note)}</small></div>
    ${r.kind==='delivery'?`<strong>+${r.units} кг</strong>`:`<strong class="${tint(r.amount)}">${signed(r.amount)}</strong>`}</div>`).join('')}
    </section>`
}
function inventory(){
  return `<section class="card inventory">
    <div class="between invTitle"><h2>Склад</h2>
    <div class="invTools">
      <div class="search">${ic('search',17)}<input type="search" id="productSearch" placeholder="Поиск" aria-label="Поиск товаров" value="${esc(productSearch)}"></div>
      <select id="productFilter" aria-label="Показать товары">
        <option value="all">Все товары</option><option value="low">Мало товара</option>
        <option value="empty">Нет на складе</option><option value="stock">В наличии</option>
      </select>
      ${btn('tab:supply',ic('cart',16)+'Заказ поставщику','mini')}
      ${btn('auto',ic('bolt',16)+'Автозаказ <i class="toggle"></i>',state.store.auto?'mini auto on':'mini auto','aria-pressed="'+!!state.store.auto+'"')}
    </div></div>
    <div class="scroll"><table class="items"><thead><tr><th>Товар</th><th>Остаток</th><th>Закупка, кг</th><th>Продажа, кг</th><th></th></tr></thead>
    <tbody id="products"></tbody></table></div></section>`
}
// Запас в днях при спросе из прогноза. Понятнее, чем штуки без сравнения.
const lasts=p=>p.qty?`≈ на ${num(Math.round(p.qty/p.forecast*10)/10)} дн.`:'закончился'
function productRows(){
  const rows=state.stock.filter(p=>{
    const fit={all:true,low:p.qty<=p.low,empty:p.qty===0,stock:p.qty>0}
    return fit[productFilter]&&p.title.toLowerCase().includes(productSearch.toLowerCase().trim())
  })
  $('#products').innerHTML=rows.map(p=>`<tr>
    <td><div class="fruit">${pixel(p.sku,32)}<b>${p.title}</b></div></td>
    <td><div class="quantity ${p.qty<=p.low?'warning':''}">${p.qty} кг${progress(p.qty,p.target)}</div><small><span>${lasts(p)}</span>${p.coming?`<span class="coming">едет ${p.coming} кг</span>`:''}${state.store.auto?`<span class="ruleNote">Автозаказ: ${p.low} → ${p.target}</span>`:''}</small></td>
    <td>${money(p.cost)}</td><td>${money(p.price)}</td>
    <td>${btn('buy:'+p.sku,ic('plus',15)+'Заказать','mini','aria-label="Заказать '+p.title+'"')}</td></tr>`).join('')||
    '<tr><td class="empty" colspan="5">Подходящих товаров нет</td></tr>'
}
function render(){
  viewToken++
  clearTimeout(searchTimer)
  const refocus=keepFocus()
  header()
  if(tab==='shop'){
    main.innerHTML=toolbar()+`<div id="recap"></div><div class="layout">
      <div class="column"><section class="card counter">
        <div class="scene">
          <canvas width="384" height="136" role="img" aria-label="Фруктовая лавка. В ящиках: ${state.stock.map(p=>p.title.toLowerCase()+' '+p.qty).join(', ')}"></canvas>
          <div class="queue">${ic('people',16)} В очереди <b>${state.queue}</b></div>
        </div>${orderCard()}</section>
      ${inventory()}</div>
      <aside class="column">${cashCard()}${goal()}${townCard()}${recent()}</aside>
      </div>`
    drawRecap()
    street($('.scene canvas'),state)
    town($('.map canvas'),state.level)
    $('#productFilter').value=productFilter
    productRows()
  }else if(tab==='journal'){
    main.innerHTML=toolbar()+journal()
    $('#kind').value=filter
    refreshJournal()
  }else if(tab==='report'){
    main.innerHTML=toolbar()+reportFrame()
    refreshReport()
  }else{
    main.innerHTML=toolbar()+supply()
    orderTotal()
  }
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
    ${btn('clear','Сбросить','plain')}${btn('audit',ic('shield')+'Сверить всё','green')}</div>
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
function supply(){
  const s=state.store
  return `<section class="card explanation autoState ${s.auto?'on':''}"><div>
    <h2>${ic('bolt',20)} Автозаказ ${s.auto?'включён':'выключен'}</h2>
    <p>${s.auto?'Вечером магазин сам заказывает товар, которого осталось не больше порога. Утром он уже на полках.':
    'Товар едет до утра, поэтому заказывать нужно накануне. Включите автозаказ, и магазин будет делать это сам каждый вечер.'}</p>
    </div><div>${btn('auto',s.auto?'Изменить правило':'Включить автозаказ',s.auto?'':'green')}</div></section>
    <section class="card orderSheet"><div class="between invTitle"><h2>Заказ поставщику</h2>
      <span class="muted">Касса «${s.name}»: <b>${money(s.cash)}</b></span></div>
    <div class="scroll"><table class="sheet"><thead><tr><th>Товар</th><th>Остаток</th><th>Едет</th><th>Спрос в день</th><th>Порог → цель</th><th>Заказать, кг</th><th>Сумма</th></tr></thead>
    <tbody>${state.stock.map(p=>`<tr data-sku="${p.sku}">
      <td><div class="fruit">${pixel(p.sku,30)}<div><b>${p.title}</b><small>${money(p.cost)} за кг</small></div></div></td>
      <td data-label="Остаток"><span class="${p.qty<=p.low?'negative':''}">${p.qty} кг</span> <small>${lasts(p)}</small></td>
      <td data-label="Едет">${p.coming?p.coming+' кг':'—'}</td>
      <td data-label="Спрос в день">${num(p.forecast)} кг</td>
      <td data-label="Порог → цель">${p.low} → ${p.target}</td>
      <td><input type="number" inputmode="numeric" class="orderQty" name="${p.sku}" min="0" max="200" value="${advised(p)}" aria-label="${p.title}, заказать килограммов"></td>
      <td class="lineSum"></td></tr>`).join('')}</tbody></table></div>
    <div class="orderFoot"><p>Товар приедет завтра утром, деньги спишутся сразу. Количество подставлено по правилу автозаказа с учётом товара в пути. Числа можно менять.</p>
      <div id="orderTotal" role="status"></div>${btn('order','Заказать','orange')}</div></section>
    <details class="why" ${needForecast?'open':''}><summary>Откуда берутся спрос, порог и цель</summary>${forecast()}</details>`
}
const advised=p=>p.qty+p.coming<=p.low?p.target-p.qty-p.coming:0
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
    $(`tr[data-sku="${p.sku}"] .lineSum`).textContent=sum?money(sum):'—'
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
  return `<section class="card explanation"><div>
    <h2>Прогноз спроса</h2>
    <p>Берём 60% прошлой оценки и 40% запросов за закрытый день. Считаем и отказы. Начальная оценка — ${state.initial} кг в день.</p>
    <p>Товар едет до утра, поэтому порог — минимум прогноз на день, цель — полтора прогноза. Округляем вверх и учитываем ваши настройки.</p>
    </div><div>${btn('reset',ic('reset',16)+'Сбросить прогноз')}</div></section>
    <div class="forecastGrid">${state.stock.map(p=>{
      const h=p.history[0], learned=p.samples>0
      return `<section class="card prediction">
        <div class="between"><h2 class="fruit">${pixel(p.sku,36)}${p.title}</h2><span class="tag">${num(p.forecast)} кг/день</span></div>
        <div class="bars">${[['Запросили',h?.demand||0],['Продано',h?.sold||0],['Прогноз',p.forecast]].map(([name,v])=>`<div><span>${name}</span>${progress(v,max)}<b>${num(v)}</b></div>`).join('')}</div>
        <p class="calc">${learned?`День ${h.day} · ${num(h.previous)} × 0,6 + ${h.demand} × 0,4 → <b>${num(h.forecast)}</b>`:
        h?'Прогноз сброшен. Выше — факты последнего дня.':'Пока нет закрытых дней. Действует базовый прогноз.'}</p>
        ${pair('Порог → запас',p.low+' → '+p.target+' кг')}
        ${h?`<details><summary>Последние наблюдения</summary>
          <table><thead><tr><th>День</th><th>Спрос</th><th>Продано</th><th>Прогноз</th></tr></thead>
          <tbody>${p.history.map(r=>`<tr><td>${r.day}</td><td>${r.demand}</td><td>${r.sold}</td><td>${num(r.forecast)}</td></tr>`).join('')}</tbody></table></details>`:''}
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
  el.innerHTML=`<section class="card recap" role="status"><div class="between"><h2>Итоги: ${span(recap.start,recap.end)}</h2>
    ${btn('recapClose',ic('x',18),'circle','aria-label="Скрыть итоги"')}</div>
    <div class="recapRow">${metric('Выручка',money(d.revenue))}${metric('Прибыль',money(d.profit),d.profit<0?'negative':'positive')}
    ${metric('Аренда и налог',money(d.rent+d.tax))}${metric('Купили',num(d.receipts)+' чел.')}${metric('Ушли без товара',num(d.lost)+' чел.',d.lost?'negative':'')}
    ${btn('recapReport','Подробный отчёт '+ic('arrow',16))}</div>
    ${missed?`<p>Не хватило: ${missed}. ${btn('tab:supply','Заказать товар','link')}</p>`:''}</section>`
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
    <div id="report" aria-live="polite"></div>`
}
async function refreshReport(){
  const token=++viewToken, el=$('#report'), [a,b]=range()
  el.innerHTML='<p class="empty">Считаем…</p>'
  try{
    const data=await request(`report?store=${scope}&start=${a}&end=${b}`)
    if(token!==viewToken)return
    if(data.revision!==state.revision){await load();return}
    el.innerHTML=reportBody(data)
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
  return `<div class="tiles">
    ${tile('Выручка',money(d.revenue),d.receipts?`Чеков: ${num(d.receipts)}, средний ${money(Math.round(d.revenue/d.receipts))}`:'Продаж не было')}
    ${tile('Прибыль',money(d.profit),`После аренды и налога${d.fees?` и ${money(d.fees)} за расширение`:''}`,d.profit<0?'negative':'positive')}
    ${tile('Заплатили поставщикам',money(d.purchases),`Заказано ${num(d.bought)} кг, приехало ${num(d.delivered)}`)}
    ${tile('Не продали из-за пустых полок',money(d.lost_amount),d.lost?`Ушли без товара: ${num(d.lost)} чел., ${num(d.lost_units)} кг`:'Товара хватило всем',d.lost?'negative':'')}
    </div>
    ${r.advice.length?`<section class="card advice"><h2>На что обратить внимание</h2><ul>${r.advice.map(x=>`<li class="${x.tone}">${ic(x.tone==='bad'?'bell':'check',18)}<span>${esc(x.text)}</span></li>`).join('')}</ul>
      ${r.advice.some(x=>x.action==='supply')?btn('tab:supply','Перейти к закупкам '+ic('arrow',16),'green'):''}</section>`:''}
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
    ${daysCard(r)}
    <section class="card tableCard"><div class="between"><h2>Товары</h2><span class="muted">По убыванию прибыли</span></div>
      <div class="scroll"><table class="reportTable"><thead><tr><th>Товар</th><th>Продано</th><th>Выручка</th><th>Валовая прибыль</th><th>Маржа</th><th>Не хватило</th><th>Приехало</th><th>Остаток сейчас</th></tr></thead>
      <tbody>${[...r.products].sort((x,y)=>y.profit-x.profit).map(p=>`<tr><td><div class="fruit">${pixel(p.sku,26)}<b>${p.title}</b></div></td>
        <td>${num(p.sold)} кг</td><td>${money(p.revenue)}</td><td><b>${money(p.profit)}</b></td><td>${share(p.profit,p.revenue)}</td>
        <td>${p.lost_units?`<span class="negative">${num(p.lost_units)} кг · ${money(p.lost_amount)}</span>`:'<span class="muted">нет</span>'}</td>
        <td>${num(p.delivered)} кг</td><td>${num(p.qty)} кг <small>${lasts(p)}${p.coming?`, едет ${num(p.coming)}`:''}</small></td></tr>`).join('')}</tbody>
      <tfoot><tr><td>Всего</td><td>${num(d.sold)} кг</td><td>${money(d.revenue)}</td><td>${money(gross)}</td><td>${share(gross,d.revenue)}</td>
        <td>${d.lost_units?num(d.lost_units)+' кг · '+money(d.lost_amount):'нет'}</td><td>${num(d.delivered)} кг</td><td>${num(r.products.reduce((n,p)=>n+p.qty,0))} кг</td></tr></tfoot></table></div></section>
    ${r.stores.length>1?`<section class="card tableCard"><div class="between"><h2>Сравнение точек</h2></div>
      <div class="scroll"><table class="reportTable"><thead><tr><th>Точка</th><th>Выручка</th><th>Аренда и налог</th><th>Прибыль</th><th>Чеков</th><th>Средний чек</th><th>Ушли без товара</th><th>Касса сейчас</th><th>Товар на полках</th></tr></thead>
      <tbody>${r.stores.map(x=>`<tr><td><b>${x.name}</b></td><td>${money(x.revenue)}</td><td>${money(x.rent+x.tax)}</td><td><b>${money(x.profit)}</b></td><td>${num(x.receipts)}</td>
        <td>${x.receipts?money(Math.round(x.revenue/x.receipts)):'—'}</td><td>${x.lost?`<span class="negative">${num(x.lost)} чел.</span>`:'<span class="muted">нет</span>'}</td>
        <td>${money(x.cash)}</td><td>${money(x.inventory_cost)}</td></tr>`).join('')}</tbody></table></div></section>`:''}`
}
// Столбец — выручка: закупочная цена проданного снизу, валовая прибыль сверху. Длинный период складываем по неделям.
function daysCard(r){
  const size=r.days.length>31?7:1, bars=[]
  if(r.days.length<2)return ''
  for(let i=0;i<r.days.length;i+=size){
    const part=r.days.slice(i,i+size), sum=k=>part.reduce((n,x)=>n+x[k],0)
    bars.push({from:part[0].day,to:part.at(-1).day,revenue:sum('revenue'),cost:sum('cost_of_sales'),dues:sum('rent')+sum('tax'),profit:sum('profit'),receipts:sum('receipts'),lost:sum('lost')})
  }
  const top=Math.max(1,...bars.map(x=>x.revenue)), step=[1,1.5,2,2.5,3,4,5,7.5,10].map(k=>k*10**Math.floor(Math.log10(top/2)||0)).find(k=>k*2>=top)||top/2
  const max=step*2, every=Math.ceil(bars.length/10)
  const info=x=>[['Выручка',money(x.revenue)],['Закупочная цена',money(x.cost)],['Валовая прибыль',money(x.revenue-x.cost)],['Аренда и налог',money(x.dues)],['Прибыль',money(x.profit)],['Чеков',num(x.receipts)],['Ушли без товара',num(x.lost)]]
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
    box('Автозаказ',`<p>«${s.name}»: сейчас <b>${s.auto?'включён':'выключен'}</b>. Вечером магазин проверяет остатки и заказывает до цели всё, что опустилось до порога. Утром товар на полках.</p>
      <div class="fields">${field('low','Порог, кг',s.low,0,199)}${field('target','Пополнить до, кг',s.target,1,200)}</div>
      ${other?`<label class="checkbox"><input type="checkbox" name="everywhere" ${same?'checked':''}> Такое же правило в точке «${other.name}»</label>`:''}
      <div class="summary"><div id="planTotal" role="status"></div><div id="plan"></div></div>
      ${s.auto?btn('autoOff','Выключить автозаказ','wide'):''}
      <details><summary>Когда проверяем остатки</summary><p>Каждый вечер после аренды и налога, при расширении ассортимента и сразу после сохранения правила. Товар в пути считаем вместе с остатком. Днём оставляем в кассе деньги на вечерние платежи. Если спрос растёт, прогноз поднимает порог и цель. Партию, на которую не хватает денег, пропускаем целиком и пишем отказ в журнал.</p></details>`,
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
    const many=name==='simulate'
    box(many?'Симуляция продаж':'Завершить день',`<p>Продавцы обслужат оставшуюся очередь во всех точках. Если товара мало, заказ пропустят целиком. Вечером спишутся аренда и налог ${state.tax_rate}% с выручки, обновится прогноз и сработает автозаказ. Утром приедет всё заказанное.</p>
      ${many?field('days','Сколько дней пройти (1–60)',7,1,60):'<input type="hidden" name="days" value="1">'}
      <div class="summary">${pair('Сейчас','День '+state.day)}${state.stores.map(x=>pair('Автозаказ «'+x.name+'»',x.auto?'Включён':'<span class="negative">Выключен</span>')).join('')}</div>
      ${!s.auto?`<p>Без пополнения полки могут опустеть. ${btn('auto','Настроить автозаказ','link')}</p>`:''}`,
      'advance',many?'Запустить симуляцию':'Перейти к дню '+(state.day+1))
  }else if(name==='reset'){
    box('Сбросить прогноз?',`<p>Оценка по каждому товару магазина «${s.name}» вернётся к ${state.initial} кг в день. Правило автозаказа и все операции сохранятся. Запросы текущего дня будут учтены при закрытии.</p>`,'adaptation/reset','Сбросить прогноз')
  }else if(name==='help'){
    box('Как играть',`<ol>
      <li><b>Продайте первую партию.</b> Покупатель берёт весь заказ сразу. Пропуск не меняет кассу.</li>
      <li><b>Закажите товар на завтра.</b> Поставщик едет до утра, поэтому запас нужен минимум на день вперёд. На вкладке «Закупки» можно заказать всё сразу или включить автозаказ.</li>
      <li><b>Оставьте деньги на вечер.</b> После закрытия списываются аренда и налог. Если денег мало, остаток станет долгом: с ним нельзя расширяться.</li>
      <li><b>Завершите день.</b> Оставшуюся очередь обслужат продавцы. Для быстрой игры запустите симуляцию.</li>
      <li><b>Откройте магазин и филиал.</b> Для этого нужны продажи и деньги в кассе. Вывод в кошелёк уменьшает доступные средства.</li>
      <li><b>Смотрите отчёты.</b> Там видно, на чём вы зарабатываете и каких продаж лишились. Каждая операция есть в журнале. Игра сохраняется автоматически.</li></ol>${btn('close','Понятно','green wide')}`)
  }
}
function planLine(p){
  const rule=`Есть ${p.qty}${p.coming?` и ${p.coming} в пути`:''}, порог ${p.low} → цель ${p.target}`
  const [note,result]={
    buy:[`${rule}. Закажем ${p.units} кг`,money(p.total)],
    blocked:[`${rule}. Пропустим ${p.units} кг за ${money(p.total)}`,`<span class="negative">Не хватит ${money(p.missing)}</span>`],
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
      const skipped=plan.lines.filter(p=>p.status==='blocked').length
      const all=plan.total+plan.others.reduce((sum,x)=>sum+x.total,0)
      submit.textContent=(state.store.auto?'Сохранить':'Включить')+(all?' и заказать на '+money(all):state.store.auto?' правило':' автозаказ')
      total.innerHTML=(plan.total?pair('Закажем сразу',money(plan.total))+
        pair('Касса',money(plan.cash)+' → '+money(plan.cash_after)):
        pair('Сейчас заказывать нечего','Касса '+money(plan.cash)))+
        (plan.reserve&&plan.lines.some(p=>p.units)?pair('Оставляем на аренду и налог',money(plan.reserve)):'')+
        (skipped?pair('Не хватит денег на партии',`<span class="negative">${skipped} из ${plan.lines.length} товаров</span>`):'')+
        plan.others.map(x=>pair('«'+x.name+'»: '+(x.total?'закажем сразу':'заказывать нечего'),x.total?money(x.total):'Касса '+money(x.cash_after))+
          (x.blocked?pair('«'+x.name+'»: не хватит денег',`<span class="negative">товаров: ${x.blocked}</span>`):'')).join('')
      lines.style.minHeight=''
      lines.innerHTML='<hr>'+plan.lines.map(planLine).join('')+
        `<small>Расчёт для дня ${plan.day} по остаткам и ценам этого момента. Деньги расходуются сверху вниз. При сохранении сервер всё проверит ещё раз.</small>`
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
document.addEventListener('click',e=>{
  const button=e.target.closest('[data-action]')
  if(!button||busy)return
  const [name,key]=button.dataset.action.split(':')
  switch(name){
    case 'close': modal.close();break
    case 'retry': load();break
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
    case 'recapClose':recap=null;drawRecap();break
    case 'recapReport':tab='report';scope=0;period='custom';custom=[recap.start,recap.end];render();window.scrollTo(0,0);break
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
