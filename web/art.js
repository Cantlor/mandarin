// Фон меняется при расширении. Поверх него рисуем фургон, очередь и птиц.
const sprites = {
  orange: [
    '.........ggg....','......b.gGGGg...','......bgGGgg....','...oooobooo.....','..oOOOYYOOOo....',
    '.oOYYOOOOOOOo...', '.oYYOOOOOOOOo...', '.oYOOOOOOOOOo...', '.oOOOOOOOOOAo...',
    '.oOOOOOOOOAAo...', '..oOOOOOOAAo....','...ooAAAAoo.....','.....oooo.......'
  ],
  apple: [
    '.....bb..ggg....','......b.gGGg....','......bgGGg.....','...rrr.brrr.....','..rRRRrRRRRr....',
    '.rRWWRRRRRRRr...', '.rWwRRRRRRRRr...', '.rWRRRRRRRRRr...', '.rRRRRRRRRRrr...',
    '..rRRRRRRRrr....','..rRRRRRRrrr....','...rrRRRrrr.....','....rr.rr.......'
  ],
  pear: [
    '........bb......','...ggg.b........','....gGgb........','......lll.......','.....lLLLl......',
    '.....lYLLl......','....lYLLLLl.....','...lYLLLLLLl....','..lYLLLLLLLLl...',
    '..lYLLLLLLLgl...', '..lLLLLLLLggl...', '...lLLLLgggl....','....lllllll.....'
  ],
  grape: [
    '.........bb.....','...gggg.b.......','..gGGGGgbgg.....','...ggGgbgGGg....','....pppp.ggg....',
    '..ppPHpPPpp.....','.pHPpppPpHPp....','.pPPpHPppPPp....','..pppPPpppp.....',
    '...pHPpHPp......','...pPPpPPp......','....ppHPp.......','.....pPPp.......','......pp........'
  ],
  berry: [
    '.......g........','...g..gGg..g....','...gGgGGggGg....','..rrgGggGggr....',
    '.rRRgRRRggRRr...', '.rRYRRRYRRRRr...', '.rRRRYRRRYRrr...', '..rRYRRRYRrr....',
    '..rRRRYRRRrr....','...rYRRRYrr.....','....rRYRrr......','.....rRrr.......','......rr........'
  ],
  lemon: [
    '.........ggg....','.......bgGGg....','......bbggg.....','......yyyyyy....','....yyYYYYYy....',
    '...yYWWWYYYYy...', '..yYWWYYYYYYy...', '..yYWYYYYYYYy...', '..yYYYYYYYYy....',
    '..yYYYYYYYyy....','..yyyyyyyy......','..yy............'
  ],
  coin: [
    '.....yyyyyy.....','...yyYYYYYYyy...','..yYYWWWWWWYYy..','..yYWyyyyyyYyy..','..yWyyYWWYyyyy..',
    '..yWyyYYYYyyyy..','..yWyyYYYYyyyy..','..yYYyyyyyyYYy..','..oyyYYYYYYyyo..','...ooyyyyyyoo...','.....oooooo.....'
  ],
}
// Те же товары в размере ящика на прилавке.
const small = {
  orange: ['..gG..','.OOOO.','oYOOOO','oOOOOA','oOOOAo','.oooo.'],
  apple: ['...bg.','.RRbR.','rWRRRR','rwRRRR','rRRRRr','.rrrr.'],
  pear: ['..bg..','..LL..','..LL..','.YLLL.','.LLLLl','.llll.'],
  grape: ['..bGg.','PpPpPp','HPpHPp','.PPpP.','.pHPp.','..pp..'],
  berry: ['.gGGg.','rRGGRr','RYRRYR','RRRYRr','.RYRr.','..rr..'],
  lemon: ['....g.','.yYYy.','yYWYYy','YWYYYY','yYYYYy','.yyyy.'],
}
const palette = {g:'#237444', G:'#65b63a',b:'#6c3a29',o:'#d45322',O:'#ff8822',A:'#f46a16',
  Y:'#ffdc54',y:'#e69b22',W:'#fff3ad',w:'#ffa884',R:'#f64d45',r:'#b92a32',
  P:'#9866d4',p:'#643e98',H:'#ddbcfa',l:'#719631',L:'#b5d545'}
function rect(c,x,y,w,h,fill) {
  c.fillStyle = fill
  c.fillRect(Math.round(x),Math.round(y),w,h)
}
function icon(c,name,x,y,set=sprites) {
  set[name].forEach((row,i)=>[...row].forEach((k,j)=>{
    if(palette[k]) rect(c,x+j,y+i,1,1,palette[k])
  }))
}
const looks = [
  ['#62322b','#994f35','#ffbb88','#f3793e','#bd4230'],
  ['#283450','#465979','#d99162','#37b39d','#197976'],
  ['#693848','#a35550','#f2a476','#f195b7','#b35583'],
  ['#372a33','#64423c','#dc8951','#527acb','#334b87'],
  ['#ab5a29','#f39a43','#ffbc8b','#8f74cd','#6358a5'],
  ['#613d30','#8f5b38','#ffc790','#e3b43c','#aa6c31'],
  ['#412d37','#673c40','#b96c49','#80bf3e','#498438'],
  ['#273139','#43425c','#eb9a73','#3ba0d1','#2a6f91'],
]
function person(c,x,y,n,step=0,seller=false) {
  const [hair,light,skin,shirt,dark]=looks[n]
  const b=(dx,dy,w,h,color)=>rect(c,x+dx,y+dy,w,h,color)
  const pants='#34465a',shoe='#37333c'
  b(-5,-9,10,6,pants)
  for(const side of [-1,1]){
    const dx=side>0?1:-5
    b(dx+side*step,-5,4,4,pants)
    b(dx+side*step-1,-2,5,2,shoe)
  }
  b(-5,-17,10,10,dark);b(-4,-18,8,10,shirt)
  b(-7,-15,3,6,dark);b(-7,-11,2,3,skin)
  b(4,-16,3,6,shirt);b(5,-11,2,3,skin)
  b(-2,-18,4,2,'#ffe2c0')
  b(-7,-28,14,10,hair);b(-5,-30,10,3,hair)
  if(n%2===0){ b(5,-26,4,9,hair);b(7,-24,3,5,light);b(5,-26,3,2,shirt) }
  b(-6,-25,10,7,skin);b(-4,-19,7,2,skin)
  b(-7,-27,12,3,light);b(-4,-29,8,2,light)
  b(-7,-25,4,2,hair);b(2,-25,4,3,hair);b(4,-21,2,2,skin)
  b(-5,-22,1,2,shoe);b(0,-22,1,2,shoe)
  b(1,-20,2,1,'#dd705b');b(-3,-19,2,1,'#903f34')
  if(n%3===0){b(-5,-31,7,3,hair);b(-3,-32,5,2,light);b(-5,-28,8,1,'#ffcc59')}
  if(seller){
    b(-7,-29,13,3,'#fff2d6');b(-5,-31,9,2,'#fff7e6');b(-9,-27,13,2,'#fff2d6')
    b(-4,-15,7,8,'#fbecd4');b(-3,-17,1,3,'#fff');b(2,-17,1,3,'#fff')
  }
}

const cache = {}
export function pixel(name, width=30) {
  if(!cache[name]){
    const c=document.createElement('canvas')
    const portrait=typeof name==='number'
    c.width=c.height=portrait?22:16
    const ctx=c.getContext('2d')
    if(portrait) person(ctx,10,34,name)
    else icon(ctx,name,1,1)
    cache[name]=c.toDataURL()
  }
  return '<img class="pixel" alt="" width="'+width+'" height="'+width+'" src="'+cache[name]+'">'
}

// Короткая вывеска набрана пиксельным шрифтом 5×7.
const letters = {
  М:[17,27,21,21,17,17,17],А:[14,17,17,31,17,17,17],Н:[17,17,17,31,17,17,17],
  Д:[7,9,9,9,9,31,17],Р:[30,17,17,30,16,16,16],И:[17,17,19,21,25,17,17],
  У:[17,17,17,15,1,1,14],Е:[31,16,16,30,16,16,31],К:[17,18,20,24,20,18,17],
}
function sign(c,str,x,y) {
  for(const [j,ch] of [...str].entries()){
    letters[ch]?.forEach((line,i)=>{
      for(let k=0;k<5;k++) if(line&(1<<(4-k))) rect(c,x+k+6*j,y+i,1,1,'#fff5cc')
    })
  }
}
// Наполнение ящика совпадает с полосой остатка в таблице склада. Пустой ящик — только при нуле.
export const crateFill=({qty,target})=>qty>0?Math.min(10,Math.max(1,Math.round(10*qty/target))):0
function blob(c,x,y,r,col) {
  for(let j=-r;j<=r;j+=3){
    const w=Math.round(Math.sqrt(r*r-j*j))
    rect(c,x-w,y+j,w*2,3,col)
  }
}

// Фургон поставщика. На кузове то, что он привёз последним.
const VAN=94, DRIVE=800, LOAD=350
const vans={}
function vanAt(store,now) {
  const trip=vans[store]
  if(!trip)return {x:0,cargo:['orange']}
  const ms=now-trip.start, back=ms-DRIVE-LOAD
  if(ms<DRIVE)return {x:-VAN*ms/DRIVE,cargo:trip.old,leaving:true,moving:true}
  if(back<0)return {x:-VAN,cargo:trip.cargo,leaving:true,moving:true}
  return back<DRIVE?{x:-VAN*(1-back/DRIVE),cargo:trip.cargo,moving:true}:{x:0,cargo:trip.cargo}
}
// Поездка хранится отдельно от сцены, поэтому перерисовка игры её не прерывает.
export function deliver(store,cargo) {
  const now=performance.now(), van=vanAt(store,now)
  // Ещё не загрузился: новый товар поедет тем же рейсом. Уже возвращается: разворачиваем.
  if(van.leaving)vans[store].cargo=[...new Set([...vans[store].cargo,...cargo])]
  else vans[store]={old:van.cargo,cargo,start:now+DRIVE*van.x/VAN}
}
function drawVan(cargo) {
  const canvas=document.createElement('canvas')
  canvas.width=VAN;canvas.height=136
  const c=canvas.getContext('2d'), b=(...args)=>rect(c,...args)
  b(6,108,79,4,'#ca9469');b(7,70,50,34,'#965436');b(8,68,48,35,'#fff5d3')
  b(8,71,47,2,'#fac07e');b(8,98,47,4,'#eb9a57');b(8,103,74,4,'#315449')
  b(56,79,19,24,'#287565');b(58,77,14,24,'#48ab87');b(72,82,5,21,'#48ab87')
  b(60,81,13,11,'#25465b');b(61,82,11,8,'#85d1d3');b(69,82,3,4,'#d8f2d5')
  b(75,91,9,13,'#348a77');b(74,91,9,3,'#74c694');b(81,96,4,4,'#ffe184')
  b(80,102,7,3,'#fff7d5');b(60,94,5,2,'#246558')
  for(const x of [20,68]){blob(c,x,104,6,'#353c43');blob(c,x,104,3,'#879695');b(x-1,103,2,3,'#f5dfad')}
  // Один или два товара — крупные знаки, больше — мелкие в два ряда.
  if(cargo.length<3)cargo.forEach((sku,i)=>icon(c,sku,(cargo.length>1?18:23)+18*i,77))
  else cargo.forEach((sku,i)=>icon(c,sku,19+12*(i%3),(cargo.length>3?77:82)+10*Math.floor(i/3),small))
  return canvas
}
function road(c,front,level,branch,stock) {
  const b=(...args)=>rect(c,...args)
  let seed=1373
  const rand=n=>{seed=(1664525*seed+1013904223)>>>0;return Math.floor(n*seed/4294967296)}
  b(0,0,384,136,'#8cd4eb')
  b(0,24,384,55,'#a1e2ef');b(0,45,384,42,'#beece4')
  function cloud(x,y){
    for(const [dx,dy,w,h] of [[0,0,47,4],[6,-4,33,6],[11,-7,18,4],[16,-10,10,6],[32,-6,10,7]])
      b(x+dx,y+dy,w,h,'#fffce4')
    b(x+5,y+4,35,2,'#d3f0e4')
  }
  cloud(2,27);cloud(65,16);cloud(211,16);cloud(316,30);cloud(359,10)
  for(let j=0;j<384;j+=3){
    const hill=Math.round(47+7*Math.sin(j*.04)+5*Math.cos(j*.073))
    b(j,hill,3,44,'#94c7c6');b(j,hill+8,3,40,'#7bb6ac')
  }
  for(let x=2;x<384;x+=17+rand(8)){
    const h=17+rand(26), wall=['#f2d9ad','#f8c698','#efbc8f','#ffe7bb'][rand(4)]
    b(x,82-h,19,h,wall);b(x+13,82-h,6,h,'#d69d82')
    b(x-1,80-h,21,3,'#ad7770');b(x+3,77-h,3,4,'#bb8573')
    for(let y=86-h;y<77;y+=7)for(let i=0;i<3;i++) {
      b(x+2+5*i,y,3,4,'#779da0');b(x+2+5*i,y,3,1,'#527881')
    }
  }
  b(0,78,384,58,'#bfd463');b(0,89,384,46,'#eec48b');b(0,93,384,43,'#f8d59e')
  for(let i=0;i<145;i++) b(rand(384),94+rand(43),rand(8)+2,rand(2)+1,i%2?'#eebc83':'#ffe7b3')
  function crown(x,y,r){
    const greens=branch?['#225d55','#317858','#50a174','#77ba72','#a4db75']:['#24634a','#368254','#65a944','#8cc948','#b8db53']
    blob(c,x,y,r,greens[0])
    for(let i=0;i<15;i++){
      const dx=rand(r*2)-r,dy=rand(r*2)-r
      if(dx*dx+dy*dy>r*r)continue
      const size=Math.max(3,Math.floor(r*.53))
      blob(c,x+dx,y+dy,size,greens[1])
      blob(c,x+dx-1,y+dy-3,size-1,greens[2])
    }
    for(let i=0;i<28;i++){
      const dx=rand(2*r)-r,dy=rand(2*r)-r
      if(dx*dx+dy*dy<r*r)b(x+dx,y+dy-3,2+rand(5),2,greens[dy<0?3+rand(2):2])
    }
  }
  for(let x=0;x<400;x+=14)crown(x,78,8+rand(4))
  if(branch){b(0,82,384,10,'#6fbfc6');for(let j=0;j<43;j++)b(rand(384),83+rand(8),9,1,'#afe3dd')}
  b(0,86,384,2,'#fff2c2');b(0,91,384,2,'#c18a5b')
  for(let j=0;j<384;j+=7){b(j,82,4,11,'#ffebc4');b(j,82,1,11,'#dfa574');b(j+1,81,2,2,'#fff5cd')}
  function tree(x,y,r){
    b(x-4,y,8,95-y,'#704c3a');b(x-2,y,3,94-y,'#aa6e40')
    b(x-7,92,14,3,'#63442b');b(x-14,y+15,14,4,'#9a673a')
    crown(x-r+4,y+5,r-3);crown(x+r-4,y+3,r-3);crown(x,y-9,r+2)
  }
  tree(6,36,26);tree(83,59,18);tree(307,56,17);tree(373,34,30)
  function lamp(x){
    b(x,55,3,40,'#31544d');b(x-2,92,7,4,'#264843');b(x-3,49,9,11,'#254f4d')
    b(x-2,50,7,8,'#fff2b0');b(x-4,47,11,3,'#2a5c52');b(x-2,45,7,2,'#2a5c52');b(x+1,42,1,4,'#2a5c52')
  }
  lamp(59);lamp(336)
  // Дальше передний план: фургон проезжает между ним и парком.
  c=front
  // Крыша, фасад и окна
  const shop=level>1, x=shop?83:103, w=shop?154:114, mid=x+w/2
  const shade=branch?'#166562':'#ac4027', stripe=branch?'#29a086':'#f65d2e'
  b(x-11,103,w+21,9,'#c38d61');b(x-4,109,w+7,5,'#dfab71')
  b(x,38,w,68,'#7b4128');b(x+3,40,w-6,64,'#d98340')
  b(x+6,47,w-12,39,'#633a2b');b(x+8,51,w-16,30,'#382e2a')
  if(shop){
    b(x+2,13,w-4,28,'#ffdd92');b(x-1,11,w+2,5,'#28594b')
    for(let j=x+7;j<x+w-18;j+=18){b(j,19,13,16,'#a6673f');b(j+1,20,11,15,'#689497');b(j+6,20,1,15,'#fff1ac')}
  }
  for(let j=x+7;j<x+w-17;j+=12){
    b(j,55,8,8,'#9c5431');b(j+1,56,6,5,'#f4bd78')
    b(j,66,8,8,'#875432');b(j+1,67,5,4,'#cd803d')
  }
  b(x+5,63,w-10,2,'#bc713d')
  for(let i=0;i<29;i++){b(x+5,80+i,w-10,1,i%6?'#d27d3d':'#a55c33')}
  b(x-3,78,w+6,6,'#743e26');b(x-4,77,w+8,4,'#fdce7f')
  for(const j of [x+2,x+w-7]){b(j,47,5,57,'#8f4c2e');b(j,47,2,57,'#f4a454')}
  person(c,mid+2,85,3,0,true)
  // Деревянная вывеска
  b(mid-44,18,88,22,'#753c2b');b(mid-42,16,84,24,'#995330')
  b(mid-42,18,84,19,'#f4ba66');b(mid-40,20,80,15,'#224d41')
  icon(c,'orange',mid-36,21);sign(c,'МАНДАРИН',mid-17,24)
  for(let i=0;i<12;i++){
    const piece=(w+6)/12
    const lx=x-3+i*piece
    const white=i%2
    for(let y=0;y<12;y++){
      const L=lx+Math.floor((6-i)*(11-y)/14)
      const R=lx+piece+Math.floor((5-i)*(11-y)/14)
      b(Math.round(L),37+y,Math.round(R)-Math.round(L),1,white?'#fff2ce':stripe)
    }
    b(lx,49,Math.ceil(piece),4,white?'#f4c187':shade)
    b(lx+2,53,Math.round(piece)-4,2,white?'#eab073':shade)
    b(lx,48,Math.ceil(piece),2,white?'#ffefbb':stripe)
  }
  function crate(cx,cy,p){
    b(cx,cy,26,14,'#75412d');b(cx+1,cy+1,24,12,'#412e2b')
    // Сначала дальний ряд, но заполняется он вторым: остаток лежит у переднего края.
    const n=crateFill(p)
    for(let j=5;j<n;j++)icon(c,p.sku,cx+5*(j-5),cy-5,small)
    for(let j=0;j<Math.min(n,5);j++)icon(c,p.sku,cx+5*j,cy-1,small)
    b(cx,cy+6,26,3,'#e39b4b');b(cx,cy+10,26,3,'#cf783d')
    b(cx+1,cy+4,3,10,'#f5bb6c');b(cx+22,cy+4,3,10,'#f5bb6c')
  }
  // У каждого товара свой ящик. Порядок мест совпадает с порядком строк на складе.
  const places=shop?[[x+7,72],[x+35,72],[x+w-61,72],[x+w-33,72],[x+5,96],[x+w-27,96]]:
    [[x+7,72],[x+w-33,72],[x-4,96],[x+w-25,96]]
  stock.forEach((p,i)=>crate(...places[i],p))
  b(mid-10,87,24,17,'#f2b969');b(mid-9,88,22,15,'#2d5c4a');icon(c,'orange',mid-5,89)
  for(let x=0;x<384;x+=9)if(x<53||x>328){
    crown(x,135,rand(6)+7);b(x,127+rand(7),2,2,'#ffe072')
  }
}

// Парк и лавка меняются только с уровнем, точкой и наполнением ящиков. Между продажами берём готовые.
let scene={}
function layers(level,branch,stock) {
  const key=[level,branch,...stock.map(p=>p.sku+crateFill(p))].join()
  if(scene.key!==key){
    const [background,front]=[0,1].map(()=>Object.assign(document.createElement('canvas'),{width:384,height:136}))
    road(background.getContext('2d'),front.getContext('2d'),level,branch,stock)
    scene={key,background,front}
  }
  return scene
}

export function street(canvas, state) {
  const ctx=canvas.getContext('2d')
  const stage=state.level, branch=state.store.id===2
  const {background,front}=layers(stage,branch,state.stock)
  const reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const start=performance.now()
  let van, cargo
  function drive(){
    // Без анимации фургон сразу стоит на месте с новым знаком.
    const at=vanAt(state.store.id,reduced?Infinity:performance.now())
    if(cargo!==at.cargo.join())van=drawVan(at.cargo)
    cargo=at.cargo.join()
    ctx.save()
    ctx.translate(Math.round(at.x),0)
    if(at.leaving){ctx.translate(VAN,0);ctx.scale(-1,1)}
    ctx.drawImage(van,0,0)
    ctx.restore()
    return at.moving
  }
  function draw(){
    if(!canvas.isConnected)return
    const t=reduced?1600:performance.now()-start
    ctx.drawImage(background,0,0)
    const moving=drive()
    ctx.drawImage(front,0,0)
    const b=(...a)=>rect(ctx,...a)
    if(state.order){
      for(let j=Math.min(state.queue,4)-1;j>=0;j--){
        const x=(stage===1?225:245)+j*27
        const y=114+(j%2)*4
        const n=state.portraits[j]
        const walk=Math.max(0,1-t/330)
        b(x-10,y-1,22,3,'#cf9e6f')
        person(ctx,x+Math.round(10*walk),y+(Math.sin(t/430+j)>0.65?1:0),n,walk?1:0)
        if(!j){
          const hy=y-58+(Math.sin(t/370)>0?1:0)
          for(const [shift,col] of [[0,'#40594b'],[1,'#fffcf0']]){
            b(x-12+shift,hy+2+shift,24-2*shift,17-2*shift,col)
            b(x-10+shift,hy+shift,20-2*shift,21-2*shift,col)
            b(x-4+shift,hy+20-shift,6-2*shift,4,col)
          }
          icon(ctx,state.order.sku,x-7,hy+4)
        }
      }
    }
    for(let k=0;k<3;k++){
      const x=Math.round(240+((t/290+k*12)%94)), y=14+k%2*6
      b(x,y,2,1,'#528994');b(x-2,y-1,2,1,'#528994');b(x+2,y-1,2,1,'#528994')
    }
    if(!reduced)window.setTimeout(draw,moving?33:100)
  }
  draw()
}
