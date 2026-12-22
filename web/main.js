import {street,town,pixel,deliver} from './art.js'
import {ic,btn,num,money,signed,tint,esc,metric,pair,field,progress} from './ui.js'

const $=sel=>document.querySelector(sel)
const main=$('#main'), modal=$('#dialog')
let state, busy=false, tab='shop', sid=1, viewToken=0, toastTimer, searchTimer
let busyTimer, boxToken=0, planToken=0, planTimer, opener=()=>{}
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
    state=data
    render()
  }catch(e){
    if(token!==viewToken)return
    main.innerHTML=`<div class="notice">${esc(errorMessage(e))} ${btn('retry','Повторить')}</div>`
  }
}
async function act(route,data={}){
  if(busy)return
  setBusy(true)
  const submit=modal.querySelector('button[type=submit]')
  if(submit){submit.disabled=true;submit.textContent='Выполняем…'}
  try{
    const res=await request(route,data)
    modal.close()
    state=res.state
    for(const [store,cargo] of Object.entries(res.delivery??{}))deliver(store,cargo)
    render()
    notify(res.message)
    if(route==='grow'&&state.level===3)show('branch')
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
  const tabs=[['shop','Прилавок'],['journal','Журнал'],['chart','Спрос']]
  const wallet=state.stores.reduce((sum,s)=>sum+s.wallet,0)
  $('#top').innerHTML=`
    <div class="brand">${pixel('orange',39)}Мандарин</div>
    <nav aria-label="Разделы">${tabs.map(([key,label])=>btn('tab:'+key,ic(key)+label,
    tab===key?'nav active':'nav',tab===key?'aria-current="page"':'')).join('')}</nav>
    <div class="tools">${btn('wallet',ic('wallet')+'<span>Кошелёк</span> '+money(wallet),'wallet')}
    ${btn('help',ic('help',21),'circle','aria-label="Как играть"')}</div>`
}
function toolbar(){
  const where=state.level===1?'Ларёк':'Магазин'
  const title={shop:where+' «'+state.store.name+'»',journal:'Журнал операций',chart:'Прогноз спроса'}[tab]
  const switcher=state.stores.length>1?
    `<div class="stores" role="group" aria-label="Точка сети">${state.stores.map(s=>btn('store:'+s.id,s.name,
      sid===s.id?'active':'',`aria-pressed="${sid===s.id}"`)).join('')}</div>`:''
  const level=state.level===3?'Сеть · 2 точки':'Уровень '+state.level
  return `<div class="toolbar">
    <div class="heading"><h1>${title}</h1>${tab==='shop'?`<span class="tag level">${level}</span>`:''}${switcher}</div>
    <div class="controls"><div class="day">${ic('sun',20)} День ${num(state.day)}</div>
    ${tab==='shop'?btn('simulate',ic('fast')+'Симуляция')+btn('tomorrow','Завершить день '+ic('arrow'),'green'):''}</div>
  </div>`
}
function orderCard(){
  const o=state.order
  if(!o)return `<div class="order"><div class="face">${ic('check',26)}</div>
    <div class="request"><b>Все обслужены</b><div>Новая очередь появится завтра.</div></div>
    ${btn('tomorrow','Дальше '+ic('arrow'),'orange')}</div>`
  const enough=o.available>=o.qty
  return `<div class="order"><div class="face face${o.avatar}">${pixel(o.avatar,49)}</div>
    <div class="request"><b>${o.buyer}</b>
      <div class="need">${pixel(o.sku,23)} ${o.title} <b>× ${o.qty}</b>
      ${enough?`<span class="price">по ${money(o.price)}</span>`:''}</div>
      ${enough?'':`<small class="negative">в наличии ${o.available} шт.</small>`}</div>
    <div class="deal">${btn('skip','Пропустить','plain')}
    ${enough?btn('sell','Продать за '+money(o.qty*o.price),'orange'):btn('buy:'+o.sku,'Докупить товар','orange')}</div></div>`
}
function cashCard(){
  const d=state.today
  return `<section class="card cash">
    <div class="between"><span class="cashTitle">${ic('wallet',19)} Касса</span>
    ${btn('wallet','Вывести '+ic('up',15),'light mini')}</div>
    <div class="amount">${money(state.store.cash)}</div>
    <div class="cashFigures">
    ${metric('Выручка за день',money(d.revenue),'positive')}
    ${metric('Расходы за день',money(d.purchases+d.fees),'negative')}
    </div></section>`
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
    ${network?`<div class="tills">${state.stores.map(x=>pair('Касса «'+x.name+'»',money(x.cash))).join('')}</div>`:''}</section>`
}
function recent(){
  return `<section class="card recent">
    <div class="between"><h2>Операции</h2>${btn('tab:journal','Все '+ic('arrow',15),'link')}</div>
    ${state.recent.map(r=>`<div class="entry"><div class="square ${tint(r.amount)}">${ic(r.kind==='auto'?'bolt':r.amount>0?'down':r.amount<0?'up':'clock',17)}</div>
    <div><b>${state.titles[r.kind]}</b><small>${r.title?r.title+' × '+r.units:esc(r.note)}</small></div>
    <strong class="${tint(r.amount)}">${signed(r.amount)}</strong></div>`).join('')}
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
      ${btn('auto',ic('bolt',16)+'Автозаказ <i class="toggle"></i>',state.store.auto?'mini auto on':'mini auto','aria-pressed="'+!!state.store.auto+'"')}
    </div></div>
    <div class="scroll"><table class="items"><thead><tr><th>Товар</th><th>Остаток</th><th>Закупка</th><th>Продажа</th><th></th></tr></thead>
    <tbody id="products"></tbody></table></div></section>`
}
function productRows(){
  const rows=state.stock.filter(p=>{
    const fit={all:true,low:p.qty<=p.low,empty:p.qty===0,stock:p.qty>0}
    return fit[productFilter]&&p.title.toLowerCase().includes(productSearch.toLowerCase().trim())
  })
  $('#products').innerHTML=rows.map(p=>`<tr>
    <td><div class="fruit">${pixel(p.sku,32)}<b>${p.title}</b></div></td>
    <td><div class="quantity ${p.qty<=p.low?'warning':''}">${p.qty} шт.${progress(p.qty,p.target)}</div>${state.store.auto?`<small>Автозаказ: ${p.low} → ${p.target}</small>`:''}</td>
    <td>${money(p.cost)}</td><td>${money(p.price)}</td>
    <td>${btn('buy:'+p.sku,ic('plus',15)+'Закупить','mini','aria-label="Закупить '+p.title+'"')}</td></tr>`).join('')||
    '<tr><td class="empty" colspan="5">Подходящих товаров нет</td></tr>'
}
function render(){
  viewToken++
  clearTimeout(searchTimer)
  const refocus=keepFocus()
  header()
  if(tab==='shop'){
    main.innerHTML=toolbar()+`<div class="layout">
      <div class="column"><section class="card counter">
        <div class="scene">
          <canvas width="384" height="136" role="img" aria-label="Фруктовая лавка. В ящиках: ${state.stock.map(p=>p.title.toLowerCase()+' '+p.qty).join(', ')}"></canvas>
          <div class="queue">${ic('people',16)} В очереди <b>${state.queue}</b></div>
        </div>${orderCard()}</section>
      ${inventory()}</div>
      <aside class="column">${cashCard()}${goal()}${townCard()}${recent()}</aside>
      </div>`
    street($('.scene canvas'),state)
    town($('.map canvas'),state.level)
    $('#productFilter').value=productFilter
    productRows()
  }else if(tab==='journal'){
    main.innerHTML=toolbar()+journal()
    $('#kind').value=filter
    refreshJournal()
  }else{
    main.innerHTML=toolbar()+forecast()
  }
  refocus()
}

function journal(){
  const types=Object.entries(state.titles).map(([key,t])=>`<option value="${key}">${t}</option>`).join('')
  return `<section class="card ledger"><div class="filters">
    <div class="search">${ic('search',17)}<input type="search" maxlength="70" id="ledgerSearch" aria-label="Поиск записей" placeholder="Товар, имя или номер" value="${esc(query)}"></div>
    <select id="kind" aria-label="Вид операции"><option value="">Все операции</option>${types}</select>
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
      ${metric('Расходы',money(d.purchases+d.fees),'negative')}${metric('Выведено',money(d.withdrawals))}
      ${metric('Прибыль',money(d.profit))}${metric('Изменение кассы',signed(d.net))}</div>
      <div class="caption"><p>Итоги по всем отобранным записям.${d.n?` Расходы: ${money(d.purchases)} поставок + ${money(d.fees)} за расширение. ${profitFormula(d)}.`:''}</p>
      <p>Поставка сразу уменьшает кассу, а в прибыль попадает только при продаже товара. Склад и баланс за всю историю точки — в «Сверить всё».</p></div>
      ${rows.length?`<div class="scroll"><table class="transactions"><thead><tr>
        <th>№</th><th>День</th><th>Операция</th><th>Товар / партия</th><th>Склад, шт.</th>
        <th>Сумма</th><th>Касса после</th><th>Детали</th></tr></thead>
        <tbody>${rows.map(r=>`<tr><td>${r.id}</td><td>${r.day}</td>
        <td><b class="kind k-${r.kind}">${state.titles[r.kind]}</b></td>
        <td>${r.title?`<div class="fruit">${pixel(r.sku,26)}<div>${r.title}<small>${r.units} × ${money(r.unit_price)}</small></div></div>`:'—'}</td>
        <td>${r.sku?`${r.stock_after-r.movement} → ${r.stock_after}`:'—'}</td>
        <td class="${tint(r.amount)}"><b>${signed(r.amount)}</b></td><td>${money(r.cash_after)}</td>
        <td>${esc(r.note)}</td></tr>`).join('')}</tbody></table></div>
      <div class="pagination">${btn('prev',ic('left',16)+'Назад','mini',page===1?'disabled':'')}
      <span>${page} из ${pages}</span>${btn('next','Вперёд '+ic('arrow',16),'mini',page===pages?'disabled':'')}</div>`:
        '<p class="empty">Нет записей. Измените фильтры или диапазон дней.</p>'}`
    refocus()
  }catch(e){
    if(token===viewToken)el.innerHTML=`<p class="empty">${esc(errorMessage(e))} ${btn('journalRetry','Повторить')}</p>`
  }
}
function forecast(){
  const max=Math.max(12,...state.stock.flatMap(p=>[p.forecast,...p.history.map(h=>h.demand)]))
  return `<section class="card explanation"><div>
    <h2>Как меняются закупки</h2>
    <p>Берём 60% прошлой оценки и 40% запросов за закрытый день. Считаем и отказы. Начальная оценка — ${state.initial} шт. в день.</p>
    <p>Порог — минимум половина прогноза, цель — полтора прогноза. Округляем вверх и учитываем ваши настройки. Автозаказ <b>${state.store.auto?'включён':'выключен'}</b>.</p>
    </div><div>${btn('auto',ic('bolt')+'Автозаказ','green')}${btn('reset',ic('reset',16)+'Сбросить прогноз')}</div></section>
    <div class="forecastGrid">${state.stock.map(p=>{
      const h=p.history[0], learned=p.samples>0
      return `<section class="card prediction">
        <div class="between"><h2 class="fruit">${pixel(p.sku,36)}${p.title}</h2><span class="tag">${num(p.forecast)} шт./день</span></div>
        <div class="bars">${[['Запросили',h?.demand||0],['Продано',h?.sold||0],['Прогноз',p.forecast]].map(([name,v])=>`<div><span>${name}</span>${progress(v,max)}<b>${num(v)}</b></div>`).join('')}</div>
        <p class="calc">${learned?`День ${h.day} · ${num(h.previous)} × 0,6 + ${h.demand} × 0,4 → <b>${num(h.forecast)}</b>`:
        h?'Прогноз сброшен. Выше — факты последнего дня.':'Пока нет закрытых дней. Действует базовый прогноз.'}</p>
        ${pair('Порог → запас',p.low+' → '+p.target+' шт.')}
        ${h?`<details><summary>Последние наблюдения</summary>
          <table><thead><tr><th>День</th><th>Спрос</th><th>Продано</th><th>Прогноз</th></tr></thead>
          <tbody>${p.history.map(r=>`<tr><td>${r.day}</td><td>${r.demand}</td><td>${r.sold}</td><td>${num(r.forecast)}</td></tr>`).join('')}</tbody></table></details>`:''}
      </section>`
    }).join('')}</div>`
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
    box('Принять поставку',`<div class="fruit big">${pixel(key,40)}<b>${p.title}</b> · ${money(p.cost)} за шт.</div>
      <input type="hidden" name="sku" value="${key}">
      ${field('qty','Размер партии, шт.',Math.min(10,Math.max(1,Math.floor(s.cash/p.cost))),1,200)}
      <div class="summary" id="purchase" aria-live="polite"></div>`,'buy','Закупить')
    const input=modal.querySelector('[name=qty]')
    const submit=modal.querySelector('[type=submit]')
    input.oninput=()=>{
      if(!input.validity.valid){
        submit.disabled=true
        $('#purchase').innerHTML=`<span class="negative">Введите целое число от ${input.min} до ${input.max}.</span>`
        return
      }
      const n=Number(input.value), total=n*p.cost
      $('#purchase').innerHTML=pair('Товар на складе',p.qty+' → '+(p.qty+n)+' шт.')+pair('Сумма заказа',money(total))+
        pair('Касса после закупки',total>s.cash?`<span class="negative">Не хватает ${money(total-s.cash)}</span>`:money(s.cash-total))
      submit.disabled=total>s.cash
    }
    input.oninput()
    input.select()
  }else if(name==='auto'){
    box('Автозаказ',`<label class="checkbox"><input type="checkbox" name="enabled" ${s.auto?'checked':''}> Включить в точке «${s.name}»</label>
      <div class="fields">${field('low','Порог, шт.',s.low,0,199)}${field('target','Пополнить до, шт.',s.target,1,200)}</div>
      <div class="summary"><div id="planTotal" role="status"></div><div id="plan"></div></div>
      <p>Проверяем остатки после продажи, при открытии дня, расширении ассортимента и сохранении правила. Прогноз может поднять оба значения. Если остаток не выше порога, закупаем до цели. Партию, на которую не хватает денег, пропускаем целиком и пишем отказ в журнал.</p>`,'auto','Сохранить правило')
    modal.querySelector('form').oninput=previewAuto
    previewAuto()
  }else if(name==='wallet'){
    const total=state.stores.reduce((a,b)=>a+b.wallet,0)
    box('Личный кошелёк',`<div class="amount">${money(total)}</div>
      <p>Здесь деньги, которые вы забрали из бизнеса. Вывод доступен в пределах кассы и накопленной прибыли за вычетом прошлых выводов.</p>
      <div class="summary">${pair('Касса «'+s.name+'»',money(s.cash))}${pair('Прибыль за всё время',money(s.earned))}
      ${pair('Уже выведено из этой точки',money(s.wallet))}${pair('Доступно сейчас',money(s.available))}</div>
      ${s.available?field('amount','Забрать из кассы, ₽',Math.min(100,s.available),1,s.available):'<p>Пока выводить нечего. Обслужите покупателей, чтобы получить прибыль.</p>'}`,
      'withdraw',s.available?'Забрать себе':'')
  }else if(name==='grow'&&g){
    const can=s.served>=g.goal&&s.cash>=g.fee+g.capital
    box(g.title,`<p>${state.level===1?'В продаже появятся клубника и лимоны. С завтрашнего дня придут 24 покупателя вместо 12. Новые полки нужно заполнить.':'Откроется вторая точка «У реки» со своим складом, кассой и очередью. Правила у точек отдельные.'}</p>
      <div class="summary">${pair('Обслужено',s.served+' из '+g.goal)}${pair('Плата за расширение',money(g.fee))}
      ${g.capital?pair('Перевод в новую кассу',money(g.capital)):''}
      ${pair('Денег в кассе',money(s.cash))}</div>
      ${can?'':'<p>Для открытия выполните цель по покупателям и накопите нужную сумму.</p>'}`,'grow',can?'Открыть за '+money(g.fee+g.capital):'')
  }else if(name==='branch'){
    box('Вторая точка открыта',`<p>У магазина «У реки» уже есть первая партия товара. Автозаказ там выключен. Оба магазина работают в один день.</p>${btn('switch','Открыть «У реки»','green wide')}`)
  }else if(name==='simulate'||name==='tomorrow'){
    const many=name==='simulate'
    box(many?'Симуляция продаж':'Завершить день',`<p>Продавцы обслужат оставшуюся очередь во всех точках. Если товара мало, заказ пропустят целиком. После закрытия обновится прогноз спроса.</p>
      ${many?field('days','Сколько дней пройти (1–60)',7,1,60):'<input type="hidden" name="days" value="1">'}
      <div class="summary">${pair('Сейчас','День '+state.day)}${pair('Автозаказ «'+s.name+'»',s.auto?'Включён':'Выключен')}</div>
      ${!s.auto?`<p>Без пополнения полки могут опустеть. ${btn('auto','Настроить автозаказ','link')}</p>`:''}`,
      'advance',many?'Запустить симуляцию':'Перейти к дню '+(state.day+1))
  }else if(name==='reset'){
    box('Сбросить прогноз?',`<p>Оценка по каждому товару магазина «${s.name}» вернётся к ${state.initial} шт. в день. Правило автозаказа и все операции сохранятся. Запросы текущего дня будут учтены при закрытии.</p>`,'adaptation/reset','Сбросить прогноз')
  }else if(name==='help'){
    box('Как играть',`<ol>
      <li><b>Продайте первую партию.</b> Покупатель берёт весь заказ сразу. Пропуск не меняет кассу.</li>
      <li><b>Пополните склад.</b> Закупайте вручную или настройте автозаказ. Прогноз меняет порог и объём закупки.</li>
      <li><b>Завершите день.</b> Оставшуюся очередь обслужат продавцы. Для быстрой игры запустите симуляцию.</li>
      <li><b>Откройте магазин и филиал.</b> Для этого нужны продажи и деньги в кассе. Вывод в кошелёк уменьшает доступные средства.</li>
      <li><b>Загляните в журнал.</b> Там можно сверить деньги и остатки. Игра сохраняется автоматически.</li></ol>${btn('close','Понятно','green wide')}`)
  }
}
function planLine(p){
  const rule=`Есть ${p.qty}, порог ${p.low} → цель ${p.target}`
  const [note,result]={
    buy:[`${rule}. Купим ${p.units} шт.`,money(p.total)],
    blocked:[`${rule}. Пропустим ${p.units} шт. за ${money(p.total)}`,`<span class="negative">Не хватит ${money(p.missing)}</span>`],
    enough:[rule,'<span class="muted">Хватает</span>'],
    off:[rule,'<span class="muted">Не закупаем</span>'],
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
  const params=new URLSearchParams({store:sid,enabled:f.enabled.checked,low:f.low.value,target:f.target.value})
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
      total.innerHTML=(plan.total?pair('Спишем при сохранении',money(plan.total))+
        pair('Касса',money(plan.cash)+' → '+money(plan.cash_after)):
        pair(plan.enabled?'Сейчас ничего не купим':'Автозаказ выключен','Касса '+money(plan.cash)))+
        (skipped?pair('Не хватит денег на партии',`<span class="negative">${skipped} из ${plan.lines.length} товаров</span>`):'')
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
    ${pair('Товар на складе по закупке',money(a.inventory_cost))}${pair('Выведено в кошелёк',money(a.store.wallet))}
    ${sum('Всего',a.assets_plus_draws)}</div>
    <b>Откуда они взялись</b><div class="summary" id="sources">${pair('Капитал и переводы',money(d.funding))}
    ${pair('Прибыль',money(a.store.earned))}${sum(same?'Всего, столько же':'Всего, не совпадает',a.funding_plus_profit)}</div>
    <p id="profitNote">${profitFormula(d)}. Поэтому касса не равна прибыли: часть денег лежит в товаре, а капитал и переводы не заработаны.</p>`
}
const profitFormula=d=>`Прибыль: ${money(d.revenue)} выручки − ${money(d.cost_of_sales)} себестоимости проданного − ${money(d.fees)} за расширение = <b>${money(d.profit)}</b>`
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
      ${pair('Поставки и расширение',signed(-d.purchases-d.fees))}${pair('Выведено',signed(-d.withdrawals))}
      <hr>${pair('По журналу / касса',money(d.net)+' / '+money(a.store.cash))}</div>
      ${balance(a)}
      <details ${a.ok?'':'open'}><summary>Остатки: по журналу / в наличии</summary><div class="summary">${a.stock.map(p=>pair(p.title,p.expected+' / '+p.actual+' шт.')).join('')}</div></details>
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
    case 'store':case 'place':if(Number(key)!==sid)changeStore(Number(key));break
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
  if(route==='auto')data.enabled=!!data.enabled
  for(const k of ['days','low','target','amount','qty'])if(k in data)data[k]=Number(data[k])
  act(route,data)
})
document.addEventListener('input',({target:t})=>{
  if(t.id==='productSearch'){productSearch=t.value;productRows()}
  if(t.id==='ledgerSearch'){
    query=t.value;page=1
    clearTimeout(searchTimer)
    searchTimer=setTimeout(refreshJournal,180)
  }
})
document.addEventListener('change',({target:t})=>{
  if(t.id==='productFilter'){productFilter=t.value;productRows()}
  if(['start','end','kind'].includes(t.id)){
    from=Number($('#start').value)
    to=Number($('#end').value)||-1
    filter=$('#kind').value;page=1;refreshJournal()
  }
})
load()
