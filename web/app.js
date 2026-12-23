'use strict'
const $=id=>document.getElementById(id), all=q=>[...document.querySelectorAll(q)]
const paths={
 layout:'M3 4h18v16H3zM9 4v16M9 10h12',film:'M3 4h18v16H3zM7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4',
 grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 monitor:'M3 4h18v13H3zM8 21h8M12 17v4',folder:'M2 6V4h7l3 3h10l-2 13H3zM3 10h18',
 save:'M4 3h13l4 4v14H3V3zM8 3v6h8V3M7 21v-8h10v8',arrowOut:'M4 14v6h16v-6M12 15V3m-5 5 5-5 5 5',
 search:'M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0zM15 15l6 6',
 undo:'M3 10h11a6 6 0 0 1 0 12M8 5l-5 5 5 5',redo:'M21 10H10a6 6 0 0 0 0 12M16 5l5 5-5 5',
 box:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6M8 8h8v8H8z',
 move:'M12 2v20M2 12h20M9 5l3-3 3 3M5 9l-3 3 3 3M19 9l3 3-3 3M9 19l3 3 3-3',
 reset:'M4 4v6h6M4 10a8.5 8.5 0 1 1 1 7',cx:'M12 2v20M4 8h16v8H4z',cy:'M2 12h20M8 4h8v16H8z',
 picture:'M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M17 8h.1',
 play:'M6 3l14 9-14 9z',stop:'M5 5h14v14H5z',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zM12 7v5l4 2',
 weather:'M6 18a4 4 0 0 1 0-8 6 6 0 1 1 12 0 4 4 0 0 1 0 8z',
 connection:'M4 18v1m5-6v6m5-11v11m5-16v16',
 circle:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zM16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0z',
 menu:'M4 6h16M4 12h16M4 18h16',trip:'M4 19l4-14m12 14L16 5m-4 1v3m0 5v3',
 gear:'M12 2l9 5v10l-9 5-9-5V7z',speed:'M3 18a10 10 0 1 1 18 0M12 15l5-6M6 19h12',
 park:'M6 20V4h7a5 5 0 0 1 0 10H6',speedUnit:'M4 5h16M12 5v14m-3 0h6',power:'M14 2L4 14h7l-1 8 10-12h-7z',
 battery:'M2 7h18v10H2zM22 11v2M6 10v4m4-4v4m4-4v4'
}
function icon(key){return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+(paths[key]||paths.circle)+'"/></svg>'}
all('[data-icon]').forEach(o=>o.insertAdjacentHTML('afterbegin',icon(o.dataset.icon)))
const pending=new Map(), delay=n=>new Promise(r=>setTimeout(r,n))
let serial=0, doc, state, current='speed', asset, screen='layout', busy=false, nextTest=false
let undo=[],redo=[],saved='',dirty=false,toastTimer,drag=null,sim='off',frameNo=0,shownPng={},lastError=''
const defaults=()=>({positions:{},assets:{},movie:'',name:''})
const stock=new Image();stock.src='stock.png'
const parked=new Image();parked.src='park.png'
let showPark=false
const flat=document.createElement('canvas');flat.width=854;flat.height=480
let back=new Image(),thumbGen=0
function rpc(op,args={}){return new Promise((resolve,reject)=>{
 const rid=++serial;pending.set(rid,{resolve,reject})
 window.webkit.messageHandlers.studio.postMessage({...args,op,rid})
})}
function receive(rid,r){let p=pending.get(rid);if(!p)return;pending.delete(rid);if(r.error)p.reject(Error(r.error));else p.resolve(r)}
function toast(msg){clearTimeout(toastTimer);$('toast').hidden=false;$('toast').textContent=msg;toastTimer=setTimeout(()=>$('toast').hidden=true,4200)}
async function task(label,fn){
 if(busy)return
 busy=true;$('waiting').textContent=label;$('busy').hidden=false
 try{return await fn()}catch(e){lastError=e.message;toast(e.message)}finally{busy=false;$('busy').hidden=true}
}
function enable(key,yes){all('[data-act="'+key+'"]').forEach(b=>b.disabled=!yes)}
function title(){return doc.title||'原厂仪表'}
function refresh(){
 const n=Object.keys(state.positions).length,m=Object.keys(state.assets).length
 dirty=JSON.stringify(state)!==saved
 rpc('dirty',{value:dirty})
 $('project').textContent=title()+(dirty?'  •':'')
 $('stats').textContent=[n+' 处位置',m+' 项素材',state.movie?'自定义开机':'原厂开机',dirty?'未保存':''].filter(Boolean).join('　·　')
 enable('undo',undo.length);enable('redo',redo.length);enable('resetAll',n);enable('resetBoot',state.movie)
 $('layers').querySelectorAll('button').forEach(b=>b.classList.toggle('changed',!!state.positions[b.dataset.layer]))
}
function go(name){
 if(!doc)return
 if(screen==='sim'&&name!=='sim')stopVM()
 if(name!=='boot')$('movie').pause()
 screen=name
 all('.page').forEach(s=>s.hidden=s.id!==name)
 all('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===name))
 if(name==='layout'){draw();select(current)}
 if(name==='assets'){gallery();assetInfo()}
 if(name==='boot')showMovie()
}
async function load(opt={}){
 await task('正在校验原厂组件和资源…',async()=>{
   const d=await rpc('open',opt.attach?{...opt,movie:state.movie}:opt)
   if(d.cancelled)return
   if(opt.attach){d.edits={...state,movie:d.attachedMovie||state.movie};d.title=doc.title;d.previews=shownPng}
   doc=d;state={...defaults(),...doc.edits};undo=[];redo=[];saved=opt.attach?'':JSON.stringify(state)
   $('attach').hidden=d.versions.length>=3
   current='speed';asset=doc.gallery[0].id;shownPng={};cache.clear();for(const [id,png] of Object.entries(d.previews||{}))cache.set(id+JSON.stringify(state.assets[id]),png)
   $('find').value='';$('query').value='';$('filter').value='all'
   $('versions').innerHTML='<span class="accent">●</span> 原厂 TFT　'+d.versions.join('　/　')
   $('version').replaceChildren(...d.versions.map(v=>new Option(v,v)))
   $('version').value=d.versions.at(-1)
   $('bootVersion').replaceChildren(...d.versions.map(v=>new Option(v,v)))
   $('bootVersion').hidden=d.versions.length===1
   $('bootVersion').onchange=()=>{$('version').value=$('bootVersion').value;showMovie()}
   $('nav').hidden=false;$('welcome').hidden=true;$('editor').hidden=false
   enable('save',true);enable('export',true)
   $('count').textContent=d.layers.length
   const dual=d.versions.length>1
   const out=document.querySelector('[data-act=export]')
   out.innerHTML=icon('arrowOut')+(dual?'导出 ZIP':'导出 BIN')
   out.title=dual?'将各版独立 BIN 打进一个压缩包  ⌘E':'导出当前固件  ⌘E'
   document.querySelector('[data-act=background]').hidden=!d.gallery.some(a=>a.id==='background')
   await Promise.all([stock.decode(),parked.decode()]);showPark=false;prepareCanvas();layers();hits();go('layout');refresh()
   await thumbnails()
   if(opt.attach)toast("已加入新版本，当前设计将同步导出。")
   else if(!doc.title)toast("车速与 P/R/H 已居中，导出时生效。可在右侧还原原厂位置。")
 })
}
const findLayer=id=>doc.layers.find(l=>l.id===id)
const place=l=>state.positions[l.id]||[l.x,l.y]
const snapshot=()=>JSON.stringify(state)
function changed(before){
 if(before===snapshot())return
 undo.push(before);if(undo.length>40)undo.shift()
 redo=[];refresh()
}
function modify(fn){const before=snapshot();fn();changed(before)}
async function history(source,target){
 if(!source.length)return
 target.push(snapshot());state=JSON.parse(source.pop());refresh()
 await thumbnails()
 go(screen)
}
function layers(){
 const query=$('find').value.trim().toLowerCase()
 const group=[['主屏',['speed','park','speedUnit','gear','dial','power','trip','menu']],['顶部状态栏',['clock','weather','connection','indicators','ready','alerts']],['底部信息',['frontTire','rearTire','battery','batteryBar','range','odometer']]]
 $('layers').replaceChildren()
 for(const [name,ids] of group){
   const matches=ids.map(findLayer).filter(l=>l&&(l.name+' '+l.id).toLowerCase().includes(query))
   if(!matches.length)continue
   const h=document.createElement('small');h.textContent=name;$('layers').append(h)
   for(const l of matches){
     const b=document.createElement('button')
     b.dataset.layer=l.id;b.classList.toggle('active',l.id===current);b.classList.toggle('changed',!!state.positions[l.id])
     b.innerHTML=icon(l.id)+l.name
     b.onclick=()=>select(l.id)
     $('layers').append(b)
   }
 }
 if(!$('layers').children.length)$('layers').innerHTML='<p>没有匹配的组件</p>'
}
function hits(){
 $('hits').replaceChildren()
 for(const l of [...doc.layers].sort((a,b)=>b.w*b.h-a.w*a.h)){
   const r=document.createElement('div')
   r.className='hit';r.dataset.id=l.id;r.title=l.name;r.id='hit-'+l.id
   r.style.width=l.w/854*100+'%';r.style.height=l.h/480*100+'%'
   r.onpointerdown=e=>startDrag(e,l,r);r.onpointermove=moveDrag
   r.onpointerup=r.onpointercancel=r.onlostpointercapture=endDrag
   $('hits').append(r)
 }
}
function prepareCanvas(){
 const c=flat.getContext('2d')
 c.drawImage(stock,0,0)
 for(const l of doc.layers)if(l.id!=='dial'&&l.id!=='park')c.clearRect(l.x,l.y,l.w,l.h)
}
function draw(){
 if(!doc)return
 const c=$('surface').getContext('2d')
 c.globalCompositeOperation='source-over';c.fillStyle='black';c.fillRect(0,0,854,480)
 if(back.naturalWidth&&state.assets.background)c.drawImage(back,0,0,854,480)
 c.globalCompositeOperation=state.assets.background?'lighten':'lighter'
 const dial=findLayer('dial')
 for(const l of doc.layers){
   const [x,y]=place(l),hit=$('hit-'+l.id)
   hit.style.left=x/854*100+'%';hit.style.top=y/480*100+'%'
   hit.hidden=(l.id==='speed'&&showPark)||(l.id==='park'&&!showPark)
   if(l.id==='dial'||hit.hidden)continue
   if(l.id==='park'){
    c.drawImage(parked,l.x,l.y,l.w,l.h,x,y,l.w,l.h)
   }else c.drawImage(l.id==='speedUnit'?parked:stock,l.x,l.y,l.w,l.h,x,y,l.w,l.h)
 }
 const [x,y]=place(dial)
 c.drawImage(flat,dial.x,dial.y,dial.w,dial.h,x,y,dial.w,dial.h)
}
function select(id,scroll=false){
 current=id
 if(id==='park'||id==='speed'){
   showPark=id==='park'
   for(const button of all('#readouts button')){
     const active=(button.dataset.act==='showPark')===showPark
     button.classList.toggle('active',active)
     button.setAttribute('aria-pressed',String(active))
   }
   draw()
 }
 all('#layers button').forEach(b=>{b.classList.toggle('active',b.dataset.layer===id);if(scroll&&b.dataset.layer===id)b.scrollIntoView({block:'nearest'})})
 all('.hit').forEach(r=>r.classList.toggle('selected',r.dataset.id===id))
 $('layerTitle').textContent=findLayer(id).name
 props()
}
function props(){
 const l=findLayer(current),[x,y]=place(l)
 for(const [k,xy] of [['X',x],['Y',y]]){const o=$(k.toLowerCase());o.value=xy;o.min=l['min'+k];o.max=l['max'+k]}
 $('width').textContent=l.w+' px';$('height').textContent=l.h+' px'
 $('limits').textContent='可移动范围　X '+l.minX+'–'+l.maxX+'，Y '+l.minY+'–'+l.maxY+'。'
 enable('reset',state.positions[current])
 enable('centerY',l.maxY>=(480-l.h)/2&&l.minY<=(480-l.h)/2)
 enable('centerX',l.maxX>=(854-l.w)/2&&l.minX<=(854-l.w)/2)
 const overlaps=doc.layers.filter(b=>{
  if((l.id==='speed'&&b.id==='park')||(l.id==='park'&&b.id==='speed'))return false
  if(l.id==='dial'||b.id==='dial'||b===l||(!state.positions[l.id]&&!state.positions[b.id]))return false
  const [u,v]=place(b)
  return x<u+b.w&&u<x+l.w&&y<v+b.h&&v<y+l.h
 })
 $('overlap').hidden=!overlaps.length
 $('overlap').textContent='可能与'+overlaps.map(q=>'「'+q.name+'」').join('、')+'重叠，请预览检查。'
}
function position(x,y,dragging=false){
 const l=findLayer(current)
 const axis=(n,k,center)=>{
  const match=dragging&&$('snap').checked&&Math.abs(center-n)<=3&&center>=l['min'+k]&&center<=l['max'+k]
  $('guide'+k).hidden=!match
  return Math.max(l['min'+k],Math.min(l['max'+k],Math.round(match?center:n)))
 }
 x=axis(x,'X',(854-l.w)/2);y=axis(y,'Y',(480-l.h)/2)
 if(x===l.x&&y===l.y)delete state.positions[l.id]
 else state.positions[l.id]=[x,y]
 draw();props()
}
function startDrag(e,l,r){
 if(drag||busy||e.button!==0)return
 e.preventDefault();document.activeElement?.blur();select(l.id,true)
 drag={id:e.pointerId,xy:place(l),x:e.clientX,y:e.clientY,rect:$('surface').getBoundingClientRect(),before:snapshot()}
 r.setPointerCapture(e.pointerId)
}
function moveDrag(e){
 if(!drag||drag.id!==e.pointerId)return
 const d=drag
 position(d.xy[0]+(e.clientX-d.x)*854/d.rect.width,d.xy[1]+(e.clientY-d.y)*480/d.rect.height,!e.altKey)
}
function endDrag(e){
 if(!drag||drag.id!==e.pointerId)return
 $('guideX').hidden=$('guideY').hidden=true;changed(drag.before);drag=null
}
function nudge(dx,dy,n){const [x,y]=place(findLayer(current));modify(()=>position(x+dx*n,y+dy*n))}
const dirs={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}
document.onkeydown=e=>{
 if(screen!=='layout'||!doc||busy||drag||$('report').open||['INPUT','SELECT'].includes(e.target.tagName))return
 if(dirs[e.key]){e.preventDefault();nudge(...dirs[e.key],e.shiftKey?10:1)}
}
for(const k of ['x','y']){
 $(k).onkeydown=e=>{if(e.key==='Enter')e.target.blur()}
 $(k).onchange=()=>{if($('x').value&&$('y').value)modify(()=>position(+$('x').value,+$('y').value));else props()}
}
$('find').oninput=layers
new ResizeObserver(()=>$('scale').textContent=Math.round($('surface').clientWidth/854*100)+'%').observe($('surface'))
function showMovie(){
 $('movieName').textContent=state.movie?state.name:'原厂开机视频'
 $('bootVersion').value=$('version').value
 const short=$('version').value==='2.6.2',family=short?'short':'long'
 $('frames').textContent=short?'22 帧':'30 帧'
 $('duration').textContent=short?'约 1.47 秒':'2 秒'
 const custom=typeof state.movie==='string'?state.movie:state.movie[family]
 const player=$('movie')
 player.src='data:video/mp4;base64,'+(custom||doc.boots[family])
 player.load()
}
async function importMovie(){
 await task('正在处理开机画面，按各版本检查视频…',async()=>{
  const r=await rpc('boot')
  if(r.cancelled)return
  modify(()=>{state.movie=r.movie;state.name=r.name})
  showMovie();$('movie').play().catch(()=>{})
 })
}
const uri=s=>'data:image/png;base64,'+s
const picture=a=>uri(shownPng[a.id]||a.png)
const item=()=>doc.gallery.find(a=>a.id===asset)
function label(a){return a.name||'素材 '+String(doc.gallery.indexOf(a)).padStart(3,'0')}
async function updateBack(){
 const img=new Image()
 if(shownPng.background){img.src=uri(shownPng.background);await img.decode()}
 back=img;draw()
}
const cache=new Map()
async function thumbnails(){
 const keep={}
 for(const [id,edit] of Object.entries(state.assets)){
   const key=id+JSON.stringify(edit)
   const png=cache.get(key)||(await rpc('asset',{id,edit})).png
   keep[id]=png;cache.set(key,png)
 }
 shownPng=keep
 while(cache.size>60)cache.delete(cache.keys().next().value)
 await updateBack()
}
function gallery(){
 const q=$('query').value.trim().toLowerCase().replaceAll('×','x').replaceAll(' ','')
 const type=$('filter').value
 const list=doc.gallery.filter(a=>{
  const ok=(label(a).replaceAll(' ','')+' '+a.w+'x'+a.h+' '+a.id).toLowerCase().includes(q)
  return ok&&(type==='all'||type==='edited'&&state.assets[a.id]||type==='large'&&Math.max(a.w,a.h)>=120||type==='small'&&Math.max(a.w,a.h)<120)
 })
 $('total').textContent=list.length
 const box=$('gallery'),pos=box.scrollTop
 const fragment=document.createDocumentFragment()
 for(const a of list){
  let b=document.createElement('button')
  b.className='tile'+(a.id===asset?' active':'')+(state.assets[a.id]?' changed':'')
  b.dataset.asset=a.id;b.innerHTML='<img loading="lazy"><span>'+label(a)+'</span><small>'+a.w+' × '+a.h+'</small>'
  b.firstChild.src=picture(a)
  b.onclick=()=>{
   asset=a.id;box.querySelector('.active')?.classList.remove('active')
   b.classList.add('active');assetInfo()
  }
  fragment.append(b)
 }
 box.replaceChildren(fragment);box.scrollTop=pos
 if(!list.length)box.innerHTML='<p>没有匹配的素材</p>'
}
function assetInfo(){
 const a=item(),bg=a.id==='background'
 $('thumb').src=picture(a)
 $('assetName').textContent=label(a)
 $('assetMeta').textContent=a.w+' × '+a.h+' px　·　'+(a.bytes/1024).toFixed(1)+' KB 上限'
 $('tintControls').hidden=bg
 if(typeof state.assets[a.id]==='string')$('tint').value=state.assets[a.id]
 $('imageHelp').textContent=bg?'图片会居中裁切铺满屏幕。原厂表盘与读数保留在上层，建议选深色底图。':'图片会等比缩放，留白透明。换色以原图为准，会覆盖替换图片。素材可能在多个页面共用。'
 enable('resetAsset',state.assets[a.id])
}
function bytes64(bytes){
 let s=''
 for(let i=0;i<bytes.length;i+=24576)s+=String.fromCharCode(...bytes.subarray(i,i+24576))
 return btoa(s)
}
async function assetChange(mode,source){
 await task('正在检查素材空间…',async()=>{
  const a=item(),request={id:a.id}
  if(mode==='restore'){
    modify(()=>delete state.assets[asset]);delete shownPng[asset]
  }else{
   if(mode==='tint')request.edit=$('tint').value
   else {
    const file=source||await rpc('assetImage')
    if(file.cancelled)return
    const img=new Image()
    img.src=file.url
    try{await img.decode()}catch{throw Error('无法解码图片，请选择 PNG 或 JPEG。')}
    const c=document.createElement('canvas');c.width=a.w;c.height=a.h
    const ctx=c.getContext('2d'),bg=a.id==='background'
    ctx.imageSmoothingQuality='high'
    if(bg){ctx.fillStyle='#000';ctx.fillRect(0,0,c.width,c.height)}
    const f=(bg?Math.max:Math.min)(a.w/img.width,a.h/img.height)
    ctx.drawImage(img,(a.w-img.width*f)/2,(a.h-img.height*f)/2,img.width*f,img.height*f)
    request.rgba=bytes64(ctx.getImageData(0,0,a.w,a.h).data)
   }
   const r=await rpc('asset',request)
   modify(()=>{state.assets[asset]=r.edit})
   shownPng[asset]=r.png;cache.set(asset+JSON.stringify(r.edit),r.png)
  }
  if(asset==='background')await updateBack()
  gallery();assetInfo()
 })
}
$('query').oninput=$('filter').onchange=()=>{gallery();$('gallery').scrollTop=0}
let values={gear:'A',mode:'',speed:25,soc:85,watts:0,charging:false}
function send(data){if(sim==='live'||sim==='boot')rpc('control',{data})}
function setMode(mode){
 values.mode=mode
 all('#modes button').forEach(b=>b.classList.toggle('active',b.dataset.mode===mode))
 send({mode})
}
function controller(){
 const modes=['','P','R','H']
 $('gear').replaceChildren(...['E','A','C','F','D','S','X1','X2'].map(v=>new Option(v+' 挡',v)))
 $('gear').value=values.gear
 $('gear').onchange=e=>{values.gear=e.target.value;send({gear:values.gear})}
 for(let key of modes){const b=document.createElement('button');b.textContent=key||'骑行';b.dataset.mode=key;b.onclick=()=>setMode(key);$('modes').append(b)}
 setMode('')
 for(const [id,title,min,max,step,unit] of [['speed','车速',0,99,1,' km/h'],['soc','电量',0,100,1,'%'],['watts','功率',-3000,5000,100,' W']]){
  const div=document.createElement('div')
  div.innerHTML='<div class="row"><label for="'+id+'">'+title+'</label><span></span></div><input type="range" id="'+id+'" min="'+min+'" max="'+max+'" step="'+step+'" value="'+values[id]+'">'
  const input=div.querySelector('input')
  input.oninput=()=>{values[id]=+input.value;div.querySelector('span').textContent=input.value+unit;send({[id]:values[id]})}
  input.oninput();$('sliders').append(div)
 }
 $('charging').onchange=e=>{values.charging=e.target.checked;send({charging:values.charging,minutes:306})}
 for(const [text,cell,vec,key] of [['↑',2,[0,-1],1],['←',4,[-1,0],5],['',5,null,3],['→',6,[1,0],6],['↓',8,[0,1],2]]){
   for(const dest of ['nudge','keys']){
    const b=document.createElement('button')
    b.textContent=text||(dest==='nudge'?'还原':'OK')
    b.style.gridColumn=(cell-1)%3+1;b.style.gridRow=Math.ceil(cell/3)
    if(dest==='keys')b.dataset.key=key
    else if(vec)b.onclick=()=>nudge(...vec,+$('step').value)
    else b.dataset.act='reset'
    $(dest).append(b)
   }
 }
 $('version').onchange=()=>{if(screen==='boot')showMovie();if(sim!=='off')runVM()}
}
function stopVM(){
 sim='off';rpc('stop');$('screen').hidden=true;$('screen').removeAttribute('src')
 $('empty').hidden=false;$('empty').textContent='选择固件版本，点击启动'
 $('status').textContent='未启动';$('powerOn').innerHTML=icon('play')+'启动';enable('stop',false)
}
function simEvent(evt){
 if(sim==='off')return
 if(evt.event==='frame'){
   frameNo++;$('screen').src=uri(evt.png);$('screen').hidden=false;$('empty').hidden=true
 }else if(evt.event==='ready'){
   sim='live';$('status').textContent='运行中　·　'+$('version').value
 }else if(evt.event==='error'||evt.event==='exit'){
   lastError=evt.message||'预览已停止';stopVM();toast(lastError)
 }
}
async function runVM(){
 if(!doc||busy)return
 if(screen==='layout'){
   if(showPark&&!values.mode)setMode('P')
   if(!showPark&&values.mode)setMode('')
 }
 go('sim');stopVM()
 await task('正在生成并回读预览镜像…',async()=>{
  frameNo=0;sim='boot'
  $('status').textContent='正在开机';$('empty').textContent='正在启动仪表…'
  try{
   await rpc('preview',{edits:state,version:$('version').value})
   send(values);enable('stop',true)
   $('powerOn').innerHTML=icon('reset')+'重新启动'
  }catch(e){stopVM();throw e}
 })
}
async function output(op){
 await task(op==='save'?'正在保存工程…':'正在封装并逐版校验…',async()=>{
  const r=await rpc(op,{edits:state,version:$('version').value})
  if(r.cancelled)return
  if(op==='save'){
    doc.title=r.saved.replace(/\.tftproj$/i,'');saved=snapshot();refresh();toast('工程已保存，请保留原厂文件。')
  }else{
   $('reportTitle').textContent='已导出并回读校验'
   $('details').replaceChildren()
   for(const row of r.report){
    const div=document.createElement('div');div.textContent='TFT '+row.version+'　·　SHA-256'
    const code=document.createElement('code');code.textContent=row.sha
    $('details').append(div,code)
   }
   const p=document.createElement('p');p.textContent=r.saved+'。校验通过表示文件结构完整，实车显示和兼容性仍需单独确认。';$('details').append(p)
   $('report').showModal()
  }
 })
}
async function action(key){
 if(busy||drag)return
 if(key==='open')return load()
 if(key==='attach')return load({attach:true})
 if(key==='files')return load({pending:true})
 if(key==='sample')return load({sample:true})
 if(!doc)return
 if(key==='save'||key==='export')return output(key)
 if(key==='undo'||key==='redo'){
   if(sim!=='off'){stopVM();go('layout')}
   return task('正在更新…',()=>key==='undo'?history(undo,redo):history(redo,undo))
 }
 if(key==='run')return runVM()
 if(key==='stop')return stopVM()
 if(key==='reveal')return rpc('reveal')
 if(key==='dismiss')return $('report').close()
 if(key==='movie')return importMovie()
 if(key==='replay'){$('movie').currentTime=0;return $('movie').play().catch(()=>toast('请在 QEMU 中预览此片段。'))}
 if(key==='resetBoot'){modify(()=>{state.movie='';state.name=''});return showMovie()}
 if(key==='background'){asset='background';$('query').value='';$('filter').value='all';go('assets');$('gallery').scrollTop=0;return}
 if(key==='replace'||key==='tint'||key==='resetAsset')return assetChange(key==='resetAsset'?'restore':key)
 if(key==='showPark'||key==='showSpeed')return select(key==='showPark'?'park':'speed',true)
 if(key==='boxes'){$('boxes').classList.toggle('active',$('hits').classList.toggle('all'));return}
 const l=findLayer(current),[x,y]=place(l)
 if(key==='reset')modify(()=>position(l.x,l.y))
 if(key==='centerX')modify(()=>position((854-l.w)/2,y))
 if(key==='centerY')modify(()=>position(x,(480-l.h)/2))
 if(key==='resetAll'){modify(()=>state.positions={});draw();props()}
}
function command(code){
 if($('report').open)return
 return action(({o:'open',s:'save',e:'export',z:'undo',Z:'redo',r:'run','.':'stop',files:'files'})[code])
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b||busy||b.disabled)return
 if(b.dataset.tab){
  if(b.dataset.tab==='sim'&&screen!=='sim')runVM()
  else go(b.dataset.tab)
 }
 if(b.dataset.act)action(b.dataset.act)
 if(b.dataset.key)send({key:+b.dataset.key,hold:$('hold').checked})
})
window.addEventListener('unhandledrejection',e=>{lastError=String(e.reason);toast(lastError)})
window.addEventListener('error',e=>{lastError=e.message+' '+e.lineno;toast(lastError)})
async function init(){
 controller()
 const r=await rpc('ready')
 $('welcome').querySelector('[data-act=sample]').hidden=!r.sample
 if(r.pending||r.sample)await load({pending:r.pending,sample:r.sample})
 if(r.test)await selftest()
}
async function selftest(){
 const info={}
 const capture=async()=>{await delay(420);await rpc('capture')}
 try{
  if(!doc)throw Error('未加载工程 '+lastError)
  info.versions=doc.versions;info.layers=doc.layers.length;info.assets=doc.gallery.length
  await capture()
  const rect=$('hit-speed').getBoundingClientRect()
  const pos={pointerId:11,button:0,clientX:rect.left+20,clientY:rect.top+50,preventDefault:()=>{}}
  startDrag(pos,findLayer('speed'),{setPointerCapture:()=>{}})
  moveDrag({...pos,clientY:pos.clientY-$('surface').getBoundingClientRect().height*9/480,altKey:true})
  endDrag(pos);info.drag=state.positions.speed
  if(info.drag[1]!==175)throw Error('拖动失败')
  await action('undo');if(state.positions.speed[1]!==184)throw Error('撤销失败')
  await action('redo');if(state.positions.speed[1]!==175)throw Error('恢复失败')
  await action('showPark');nudge(7,3,1);info.park=place(findLayer('park'))
  if(info.park.join()!=='354,185'||state.positions.speed[1]!==175||!$('hit-speed').hidden)throw Error('切换大字失败')
  await capture();await action('showSpeed')
  if(!$('hit-park').hidden)throw Error('切换车速失败')
  go('boot');await importMovie();await delay(500)
  info.boot=[(typeof state.movie==="string"?state.movie:state.movie.short).length,$('movie').readyState,$('movie').videoWidth,$('movie').duration]
  await capture()
  go('assets');asset='36d5cc';await assetChange('tint')
  asset='background'
  const c=document.createElement('canvas');c.width=854;c.height=480
  const ctx=c.getContext('2d'),g=ctx.createLinearGradient(0,0,854,480)
  g.addColorStop(0,'#073333');g.addColorStop(.5,'#0b1323');g.addColorStop(1,'#250f1f');ctx.fillStyle=g;ctx.fillRect(0,0,854,480)
  await assetChange('replace',{url:c.toDataURL()});await capture()
  info.modified=Object.keys(state.assets)
  go('layout');await output('save');await output('export')
  info.exported=$('report').open
  if(info.exported)$('report').close()
  for(const v of [...doc.versions].reverse()){
   $('version').value=v;await runVM()
   for(let i=0;i<240&&sim==='boot';i++)await delay(100)
   info[v]=[sim,frameNo];await capture()
   send({gear:'E',mode:'P',soc:78});await delay(1000);await capture()
   stopVM()
  }
 }catch(e){info.error=String(e)+' '+e.line}
 await rpc('finish',{info,lastError})
}
init()
