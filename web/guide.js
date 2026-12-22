// Обучение, советы и режим «Что это?». Здесь только объяснения: правила игры считает сервер.
import {pixel} from './art.js'
import {btn,ic,money,num} from './ui.js'

const KEY='mandarin-guide'
let off=false
try{off=localStorage.getItem(KEY)==='off'}catch{/* Хранилище закрыто: обучение просто покажется снова. */}
export const guideOn=()=>!off
export function setGuide(on){
  off=!on
  try{localStorage.setItem(KEY,on?'on':'off')}catch{/* Запомним до закрытия страницы. */}
}
// Первые три дня первой лавки. Каждый день открывает одну новую задачу.
const training=s=>!off&&s.level===1&&s.day<=3
export function open(s){
  const day=training(s)?s.day:9
  return {supply:day>1,report:day>2,journal:day>2,auto:day>2,simulate:day>2}
}

const many=(n,one,few,lots)=>num(n)+' '+(n%10===1&&n%100!==11?one:n%10>1&&n%10<5&&(n%100<10||n%100>20)?few:lots)
export const buyers=n=>many(n,'покупатель','покупателя','покупателей')

function lesson(s,tab){
  const o=s.order, coming=s.stock.some(p=>p.coming)
  if(tab==='report')return {text:'Здесь видно, на чём лавка зарабатывает и куда уходят деньги. Нажмите на вкладку внутри отчёта, чтобы увидеть покупателей или точные таблицы.'}
  if(tab==='journal')return {text:'Каждая продажа, поставка и платёж записаны здесь. Кнопка «Сверить всё» заново пересчитает кассу по этим записям.'}
  if(s.day===1){
    if(!s.queue)return {text:'Первый день позади! Закройте лавку, и я напечатаю чек с итогами.',spot:'.order [data-action=tomorrow]'}
    if(!s.came)return {text:`Привет, я Мандарик! У прилавка ${o.buyer}. Нажмите оранжевую кнопку: товар уйдёт с полки, а деньги попадут в кассу.`,spot:'.order [data-action=sell]'}
    if(s.came===1)return {text:'Есть первая продажа! Смотрите: касса выросла, а в ящике стало меньше. Солнце над лавкой показывает, сколько осталось до вечера.',spot:'.queue'}
    if(s.came<5)return {text:'Сегодня товара хватит всем и ещё останется. Просто обслуживайте очередь.'}
    return {text:`Вечером лавка заплатит аренду ${money(s.store.due.rent)} и налог ${s.tax_rate}% с выручки. Они уже отмечены на кассовой ленте.`,spot:'.due'}
  }
  if(s.day===2&&!s.store.auto){
    if(tab==='supply')return coming?{text:'Готово, фургон уехал. Вернёмся за прилавок?',action:'tab:shop',label:'К покупателям'}:
      {text:'Долейте каждый ящик до пунктирной черты: столько понадобится завтра. Я уже посчитал, но числа можно менять.',spot:'main [data-action=order]'}
    if(!coming)return {text:'На сегодня товара хватит, а на завтра уже нет. Поставщик приезжает только утром, поэтому заказывают накануне.',action:'tab:supply',label:'Заказать на завтра'}
    return s.queue?{text:'Деньги за заказ уже списаны, товар приедет утром. А пока обслужим покупателей.'}:
      {text:'Все довольны. Закройте день, и утром приедет фургон.',spot:'.order [data-action=tomorrow]'}
  }
  if(!s.store.auto)return {text:'Теперь вы умеете и продавать, и заказывать. Чтобы не считать вручную каждый вечер, включите автозаказ: он считает так же, как я.',action:'auto',label:'Настроить автозаказ'}
  return {text:'Лавка теперь заказывает сама. Осталось накопить на магазин: обслуживайте очередь или промотайте несколько дней симуляцией.',spot:'[data-action=simulate]'}
}
// После обучения Мандарик говорит одно, самое важное сейчас.
function advice(s,tab){
  const g=s.growth, t=s.plan, shop=tab==='shop', coming=s.stock.some(p=>p.coming)
  if(s.store.debt)return {tone:'bad',text:`Не хватило денег на аренду и налог, долг ${money(s.store.debt)}. С долгом нельзя расширяться. Он погасится из выручки, или внесите свои деньги.`,action:'invest',label:'Внести деньги'}
  if(!shop)return null
  if(s.store.opened>s.day)return {text:'Эта точка откроется завтра. Первая партия уже едет.'}
  if(g&&s.store.served>=g.goal&&s.store.cash>=g.fee+g.capital)return {text:s.level===1?'Покупателей достаточно, деньги есть. Можно открыть настоящий магазин!':'Пора открывать вторую точку у реки. Денег хватает.',action:'grow',label:g.title}
  if(!s.store.auto&&t.units&&!coming)return {tone:'bad',text:`На завтра не хватает товара: я бы заказал ${num(t.units)} кг на ${money(t.total)}.`,action:'tab:supply',label:'Посмотреть заказ'}
  if(t.missing)return {tone:'bad',text:`На полный заказ для завтра не хватит ${money(t.missing)}. Продавайте то, что есть: деньги уйдут на самое выгодное.`}
  if(!s.queue)return {text:'Все обслужены. Можно закрывать день.'}
  const best=[...s.stock].sort((a,b)=>b.forecast*(b.price-b.cost)-a.forecast*(a.price-a.cost))[0]
  return {text:`Больше всего пользы сейчас приносят ${best.title.toLowerCase()}: около ${num(Math.round(best.forecast))} кг в день, с каждого ${money(best.price-best.cost)}.`}
}
export function guide(s,tab){
  if(off)return ''
  const learn=training(s), tip=learn?lesson(s,tab):advice(s,tab)
  if(!tip)return ''
  return `<section class="guide ${tip.tone??''}" aria-live="polite" data-spot="${tip.spot??''}"><div class="mascot">${pixel('guide',52)}</div>
    <p>${tip.text}</p>${tip.action?btn(tip.action,tip.label+' '+ic('arrow',15),'green mini'):''}
    ${learn?btn('guideOff','Пропустить обучение','link'):''}</section>`
}
// Обводим то, о чём говорит подсказка.
export function spotlight(){
  const target=document.querySelector('.guide')?.dataset.spot
  if(target)document.querySelector(target)?.classList.add('spot')
}

const HINTS={
  day:['Солнце и очередь','Каждый покупатель приближает вечер. Когда солнце дойдёт до края, очередь закончится и можно закрыть день.'],
  cash:['Касса','Деньги этой точки. Растёт от продаж, уменьшается от заказов, аренды и налога. «Вывести» переносит заработанное в ваш личный кошелёк.'],
  order:['Покупатель','Берёт заказ целиком или уходит. Пропуск не стоит денег, но прибыль с этого заказа потеряна.'],
  van:['Фургон поставщика','Заказ оплачивается сразу, а товар приезжает следующим утром. На кузове нарисовано то, что он привёз последним.'],
  crate:['Ящик на прилавке','Столько килограммов лежит на полке. Когда ящик пуст, покупатели этого товара уходят ни с чем.'],
  shelf:['Полка','Цена продажи, закупочная цена и на сколько дней хватит запаса при обычном спросе.'],
  auto:['Автозаказ','Каждый вечер лавка сама заказывает столько, сколько понадобится завтра по прогнозу.'],
  tape:['Кассовая лента','Последние операции и итог дня. Внизу платежи, которые спишутся вечером.'],
  goal:['Дорога к сети','Что нужно для следующего шага. После расширения приходит больше покупателей, но растёт и аренда.'],
  town:['Городок','Ваши точки на карте. Нажмите на отметку, чтобы перейти. У каждой точки своя касса и склад, а дни общие.'],
  simulate:['Симуляция','Проматывает от 1 до 60 дней. Продавцы работают сами, заказы делает автозаказ.'],
  gauge:['Ящик на завтра','Зелёное останется к вечеру, полосатое уже едет, оранжевое вы заказываете сейчас. Пунктир — сколько нужно утром.'],
  why:['Как рассчитан заказ','Прогноз спроса плюс страховой запас. Внутри видно метод, его обычную ошибку и последние наблюдения.'],
  tiles:['Главное за период','Выручка — всё, что заплатили покупатели. Прибыль — то, что осталось после товара, аренды, налога и расширения.'],
  products:['Доли товаров','Какие товары кормят лавку. Показатель можно переключить: прибыль, выручка, килограммы или потери.'],
  money:['Куда уходит выручка','На что потрачен каждый рубль покупателей и сколько осталось вам.'],
  trend:['Прибыль по дням','Ниже нуля — день в убыток. Провал бывает в день расширения: плата за него списывается сразу.'],
  gone:['Ушедшие покупатели','Кому не хватило товара и кого вы пропустили. Упущенная прибыль — наценка на их заказ за вычетом налога.'],
  audit:['Сверка','Заново проходит все записи и проверяет, что касса, склад и прибыль получаются из них до рубля.'],
}
let lens=false
export const lensOn=()=>lens
function say(name){
  const [title,text]=HINTS[name]??['Что это?','Нажмите на любую часть экрана в рамке, и я расскажу, зачем она. Ничего не купится и не продастся.']
  document.querySelector('#lens').innerHTML=`<div class="mascot">${pixel('guide',46)}</div><p><b>${title}</b>${text}</p>${btn('lens','Понятно','green mini')}`
}
export function setLens(on){
  lens=on
  document.body.classList.toggle('lens',on)
  document.querySelector('header [data-action=lens]')?.setAttribute('aria-pressed',on)
  document.querySelectorAll('.asked').forEach(el=>el.classList.remove('asked'))
  mark()
  if(on)say()
  else document.querySelector('#lens').innerHTML=''
}
// Блоки без кнопок в этом режиме тоже должны получать фокус с клавиатуры.
export function mark(){
  document.querySelectorAll('[data-hint]').forEach(el=>{
    if(lens&&!el.matches('button'))el.tabIndex=0
    else if(!el.matches('button'))el.removeAttribute('tabindex')
  })
}
function ask(e){
  if(!lens||e.type==='click'&&e.target.closest('#lens,[data-action=lens]'))return
  const el=e.target.closest('[data-hint]')
  if(e.type==='keydown'&&e.key==='Escape'){setLens(false);return}
  if(e.type==='keydown'&&(!['Enter',' '].includes(e.key)||e.target.closest('#lens,[data-action=lens]')))return
  // Смена вкладки работает как обычно: на другой странице есть что спросить.
  if(!el&&e.target.closest('nav'))return
  e.preventDefault();e.stopPropagation()
  if(!el)return
  document.querySelectorAll('.asked').forEach(x=>x.classList.remove('asked'))
  el.classList.add('asked')
  say(el.dataset.hint)
}
for(const type of ['click','keydown'])document.addEventListener(type,ask,true)
