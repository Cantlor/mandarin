const paths={
  shop:'M3 11v10h18V11 M2 7l2-4h16l2 4v2a3.33 3.33 0 0 1-6.66 0 3.34 3.34 0 0 1-6.68 0A3.33 3.33 0 0 1 2 9z M9 21v-7h6v7',
  journal:'M5 3h14v18l-3-2-4 2-4-2-3 2z M9 7h6 M9 11h6 M9 15h3',
  chart:'M3 3v18h18 M7 16v-4 M12 16V7 M17 16v-6',
  wallet:'M19 8V4L5 6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h16V9H5 M21 12h-5v5h5 M17.5 14.5h.1',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M9 9a3 3 0 1 1 4 2.85Q12 12.5 12 14 M12 17h.01',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 1v2 M12 21v2 M1 12h2 M21 12h2 M4 4l1.5 1.5 M18.5 18.5L20 20 M4 20l1.5-1.5 M18.5 5.5L20 4',
  calendar:'M4 5h16v16H4z M4 10h16 M8 3v4 M16 3v4 M8 14h.1 M12 14h.1 M16 14h.1 M8 17h.1 M12 17h.1',
  fast:'M3 5l8 7-8 7z M13 5l8 7-8 7z',
  arrow:'M4 12h16m-6-6 6 6-6 6',
  left:'M20 12H4m6-6-6 6 6 6',
  right:'M9 6l6 6-6 6',
  up:'M6 18 18 6H8m10 0v10',
  down:'M18 6 6 18h10M6 18V8',
  plus:'M5 12h14 M12 5v14',
  people:'M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M2 20v-2q0-4 7-4t7 4v2M17 5q5 3 0 6M19 14q3 1 3 5',
  box:'M3 7 12 2l9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M8 4.5l9 5',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  flag:'M5 21V4q3-2 7 0t8 0v10q-4 2-8 0t-7 0',
  check:'m4 12 5 5L20 6',
  x:'m6 6 12 12M6 18 18 6',
  reset:'M4 5v6h6M4 11a8.5 8.5 0 1 1 1 6',
  bell:'M12 3 2 20h20z M12 10v4 M12 17h.01',
  bolt:'M13 2 4 14h7l-1 8 10-13h-8z',
  cart:'M2 4h3l3 12h11l3-9H6 M10 20a1 1 0 1 1-2 0 1 1 0 0 1 2 0 M20 20a1 1 0 1 1-2 0 1 1 0 0 1 2 0',
  clock:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M12 6v6l4 2',
  shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5z M8 11l3 3 5-5',
  filter:'M3 6h18M6 12h12M9 18h6',
  lens:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6M8.5 8.5a1.7 1.7 0 1 1 2.3 1.6q-.8.3-.8 1.2M10 13.3h.01',
  minus:'M5 12h14',
  menu:'M4 6h16M4 12h16M4 18h16',
  pin:'M19 9q0 5-7 13Q5 14 5 9a7 7 0 1 1 14 0M15 9a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
}
export const ic=(name,size=18)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`
export const num=n=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(n===0?0:n)
export const money=n=>num(n)+' ₽'
export const signed=n=>(n>0?'+':'')+money(n)
export const tint=n=>n>0?'positive':n<0?'negative':'muted'
export const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
export const btn=(key,label,cls='',extra='')=>`<button type="button" class="${cls}" data-action="${key}" ${extra}>${label}</button>`
export const pair=(label,value)=>`<div class="pair"><span>${label}</span><strong>${value}</strong></div>`
export const metric=(label,value,cls='')=>`<div class="metric"><div>${label}</div><b class="${cls}">${value}</b></div>`
export const field=(name,label,value,min,max)=>`<label>${label}<input name="${name}" type="number" inputmode="numeric" required value="${value}" min="${min}" max="${max}"></label>`
export const progress=(value,limit)=>`<div class="meter"><i style="width:${Math.min(value*100/limit,100)}%"></i></div>`
