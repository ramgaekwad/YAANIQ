const $ = s => document.querySelector(s), main=$('main'), modal=$('dialog')
const esc = v => String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const paths={
 search:'M15 15l6 6 M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0',
 pin:'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0 M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 home:'M2 11 12 3l10 8M5 10v11h14V10M10 21v-7h4v7',
 public:'M4 21V4h11v17M2 21h15M7 8h5M15 12h2q2 0 2 2v3a1.5 1.5 0 0 0 3 0V9l-4-4',
 bolt:'M14 2 4 14h7l-1 8 10-12h-7z',
 arrow:'M4 12h16m-7-7 7 7-7 7',clock:'M12 7v5l4 2M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0',
 plug:'M9 3v5m6-5v5M6 8h12v4a6 6 0 0 1-12 0zM12 18v4'
}
const icon=k=>'<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[k]+'"/></svg>'
let data, query='', kind='All', plug='', selected, zoom=1, timer, page, pending=false
const coords=[[47,56],[72,37],[28,43],[79,15],[46,22],[84,71],[16,64],[35,84]]
const hour=n=>String(n).padStart(2,'0')+':00'
const station=id=>data.stations.find(s=>s.id===id)
const options=(arr,value)=>arr.map(([v,l])=>'<option value="'+v+'" '+(v==value?'selected':'')+'>'+esc(l)+'</option>').join('')
function notify(text){$('#toast').textContent=text; clearTimeout(timer);timer=setTimeout(()=>$('#toast').textContent='',3700)}
async function api(path,body){
 const res=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})
 const json=await res.json()
 if(!res.ok)throw Error(typeof json.detail==='string'?json.detail:'Check your form entries.')
 return json
}
async function refresh(){
 try{data=await api('market'); render()}catch(e){notify(e.message)}
}
function render(){
 if(!data)return
 page=['host','bookings'].includes(location.hash.slice(1))?location.hash.slice(1):'explore'
 document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.hash==='#'+page))
 $('#account').textContent=data.user||'Sign in'
 if(page!=='explore')return dashboard()
 main.innerHTML=`<section class="panel"><div class="top"><div class="city">${icon('pin')} Pune, Maharashtra</div>
 <h1>Find a charger</h1>
 <label class="search">${icon('search')}<input type="search" placeholder="Search area or station" aria-label="Search area or station" value="${esc(query)}"></label>
 <div class="filters">${['All','Home','Public'].map(s=>`<button data-kind="${s}" class="${s===kind?'selected':''}">${s==='All'?'All':icon(s.toLowerCase())+s}</button>`).join('')}
 <select id="plug" aria-label="Connector">${options([['','All plugs'],['Type 2','Type 2'],['CCS2','CCS2']],plug)}</select></div></div>
 <div class="count"></div><div id="list"></div></section>
 <section id="map" aria-label="Illustrative map of Pune"><div id="canvas"><div id="pins"></div></div>
 <span class="demo">Pune demo · Illustrative map</span><div class="zoom"><button aria-label="Zoom in" data-zoom="1">+</button><button aria-label="Zoom out" data-zoom="-1">−</button></div>
 <div class="legend"><i></i> Home <i></i> Public</div></section>`
 $('input[type=search]').oninput=e=>{query=e.target.value;results()}
 $('#plug').onchange=e=>{plug=e.target.value;results()}
 results()
}
function results(){
 let items=data.stations.filter(s=>s.enabled&&(kind==='All'||s.kind===kind)&&(!plug||s.plug===plug)&&(s.title+' '+data.areas[s.area]).toLowerCase().includes(query.trim().toLowerCase()))
 if(!items.some(s=>s.id===selected))selected=items[0]?.id
 $('.count').textContent=items.length+' charging spot'+(items.length===1?'':'s')+' · Demo listings'
 $('#list').innerHTML=items.map(s=>`<button class="spot ${s.id===selected?'chosen':''}" data-spot="${s.id}">
 <span class="symbol ${s.kind}">${icon(s.kind.toLowerCase())}</span>
 <span class="detail"><strong>${esc(s.title)}</strong><small>${data.areas[s.area]} · ${s.kind}</small>
 <span class="spec">${icon('plug')}${s.plug} <b>·</b> ${icon('bolt')}${s.kw} kW</span></span>
 <span class="price">₹${s.price}<small>/hr</small><span>${icon('arrow')}</span></span></button>`).join('')||'<p>No matching chargers. Try a different area or plug.</p>'
 const used={}
 $('#pins').innerHTML=items.map(s=>{
 const [x,y]=coords[s.area], n=used[s.area]||0; used[s.area]=n+1
 return `<button data-spot="${s.id}" aria-label="${esc(s.title)}, ₹${s.price} per hour" class="pin ${s.kind} ${s.id===selected?'chosen':''}" style="left:${x+(n%3)*5}%;top:${y+(s.area>4?-1:1)*n*7}%">${icon('bolt')}₹${s.price}</button>`}).join('')
 scale()
}
function scale(){
 let s=station(selected), [x,y]=s?coords[s.area]:[50,50]
 $('#canvas').style.transformOrigin=x+'% '+y+'%'
 $('#canvas').style.transform='scale('+zoom+')'
}
function popup(title,html){
 modal.innerHTML=`<button class="close" aria-label="Close" data-close>×</button><h2>${title}</h2>${html}<p class="error" role="alert"></p>`
 if(!modal.open)modal.showModal()
}
function auth(register=false,after=()=>{}){
 popup(register?'Create account':'Sign in',`<p>Local demo only. Use a test name and a unique demo password.</p>
 <form><label>Username<input name="name" required pattern="[a-zA-Z0-9_\\-]{3,24}" placeholder="3–24 letters, digits, _ or -"></label>
 <label>Password<input type="password" name="password" minlength="8" maxlength="128" placeholder="At least 8 characters" required></label>
 <button class="primary">${register?'Create account':'Sign in'}</button></form>
 <button id="switch">${register?'Already registered? Sign in':'New here? Create account'}</button>`)
 $('#switch').onclick=()=>auth(!register,after)
 submit(async body=>{await api('account/'+(register?'register':'login'),body);modal.close();await refresh();after()})
}
function submit(fn){
 $('dialog form').onsubmit=async e=>{
 e.preventDefault(); if(pending)return; pending=true
 try{await fn(Object.fromEntries(new FormData(e.target)))}
 catch(error){$('.error').textContent=error.message}finally{pending=false}
 }
}
function booking(s){
 const details=`<p>${data.areas[s.area]} · ${s.kind} charger</p><div class="summary">${s.plug} · ${s.kw} kW · ₹${s.price}/hr<br>${hour(s.opens)} – ${hour(s.closes)} IST</div>`
 const title=esc(s.title)
 if(s.kind==='Public'||s.mine)return popup(title,details+(s.mine?'<p>You manage this listing in Host space.</p>':'<p>Public demo station. Reservations are available only for home chargers.</p>'))
 if(!data.user){popup(title,details+'<button class="primary" id="login">Sign in to reserve</button>');$('#login').onclick=()=>auth(false,()=>booking(station(s.id)||s));return}
 const today=data.now.slice(0,10), dates=Array.from({length:8},(_,n)=>{
 const day=new Date(Date.parse(today)+n*86400000)
 return [day.toISOString().slice(0,10),day.toLocaleDateString('en-IN',{weekday:'short',day:'numeric',month:'short',timeZone:'UTC'})]})
 popup(title,details+`<form><label>Day<select name="day">${options(dates,dates[1][0])}</select></label>
 <div class="pair"><label>Duration<select name="hours">${options([1,2,3,4].map(i=>[i,i+' hr']),1)}</select></label>
 <label>Start (IST)<select required name="start"></select></label></div>
 <p>Demo reservation · No payment</p><button class="primary"></button></form>`)
 const f=$('dialog form'),fields=f.elements
 function slots(){
 const day=fields.day.value, duration=+fields.hours.value, available=[]
 for(let t=s.opens;t+duration<=s.closes;t++){
 if(day===today&&t<=+data.now.slice(11,13))continue
 if(!data.busy.some(b=>b.station===s.id&&b.day===day&&t<b.end&&t+duration>b.start))available.push([t,hour(t)])
 }
 fields.start.innerHTML=options(available,fields.start.value)||'<option value="">No slots</option>'
 $('dialog .primary').disabled=!available.length
 $('dialog .primary').textContent=(s.instant?'Confirm booking':'Request host approval')+' · ₹'+duration*s.price
 }
 fields.hours.onchange=fields.day.onchange=slots;slots()
 submit(async b=>{
 const result=await api('bookings',{station:s.id,day:b.day,start:+b.start,hours:+b.hours})
 modal.close();location.hash='bookings';await refresh();notify('Booking '+result.status.toLowerCase())
 })
}
function publish(){
 popup('List a home charger',`<p>Use fictional details only. Leave out street addresses.</p><form>
 <label>Listing name<input name="title" required minlength="3" maxlength="50"></label>
 <label>Neighbourhood<select name="area">${options(data.areas.map((a,i)=>[i,a]),0)}</select></label>
 <div class="pair"><label>Connector<select name="plug"><option>Type 2</option><option>CCS2</option></select></label>
 <label>Power (kW)<input name="kw" type="number" min="0.1" max="350" step=".1" required value="7.4"></label></div>
 <label>Hourly price (₹)<input name="price" type="number" min="1" max="5000" required value="60"></label>
 <div class="pair">${['opens','closes'].map((k,i)=>`<label>${i?'Closes':'Opens'} (IST)<select name="${k}">${options(Array.from({length:24},(_,n)=>[n+i,hour(n+i)]),i?22:7)}</select></label>`).join('')}</div>
 <button class="primary">Publish listing</button></form>`)
 submit(async b=>{for(const k of ['area','kw','price','opens','closes'])b[k]=+b[k]
 await api('stations',b);modal.close();await refresh();notify('Listing published')})
}
function dashboard(){
 const host=page==='host', bookings=data.bookings.filter(b=>!!b.hosting===host)
 const action=(path,label)=>`<button data-action="${path}">${label}</button>`
 main.innerHTML=`<section class="dash"><div class="city">${icon('pin')} Pune demo</div><h1>${host?'Host space':'My bookings'}</h1>
 ${!data.user?'<p>Sign in to view your '+(host?'listings and requests':'reservations')+'.</p><button class="primary" id="enter">Sign in</button>':
 (host?`<button class="primary" id="publish">+ List a charger</button>
 ${data.stations.filter(s=>s.mine).map(s=>`<article><div><strong>${esc(s.title)}</strong><p>${data.areas[s.area]} · ₹${s.price}/hr · ${s.enabled?'Listed':'Paused'}</p></div>${action('stations/'+s.id+'/'+(s.enabled?'pause':'resume'),s.enabled?'Pause':'Resume')}</article>`).join('')}<h2>Booking requests</h2>`:'')+
 (bookings.map(b=>`<article><div><small>#${b.id} · ${b.status}</small><strong>${esc(b.title)}</strong><p>${b.day} · ${hour(b.start)} – ${hour(b.end)} IST · ₹${b.amount}</p></div>
 ${(host&&b.status==='Requested'?['accept','decline']:['Confirmed','Requested'].includes(b.status)?['cancel']:[]).map(a=>action('bookings/'+b.id+'/'+a,a)).join('')}</article>`).join('')||'<p>No reservations yet.</p>')}
 </section>`
 if($('#enter'))$('#enter').onclick=()=>auth()
 if($('#publish'))$('#publish').onclick=publish
}
document.onclick=async e=>{
 const b=e.target.closest('button');if(!b||pending)return
 const d=b.dataset
 try{
 if('close' in d)modal.close()
 if(b.id==='account'){
 if(!data.user)return auth()
 popup(esc(data.user),'<button class="primary" data-action="logout">Sign out</button>')
 }
 if(d.kind){kind=d.kind;render()}
 if(d.zoom){zoom=Math.min(1.9,Math.max(1,zoom+Number(d.zoom)*.3));scale()}
 if(d.spot){selected=+d.spot;results();booking(station(selected))}
 if(d.action){
 if(d.action.endsWith('/cancel')&&!confirm('Cancel this reservation?'))return
 pending=true;await api(d.action,{});modal.close();await refresh()
 }
 }catch(err){notify(err.message);await refresh()}finally{pending=false}
}
window.onhashchange=render
window.onfocus=()=>{if(!modal.open&&!pending&&page!=='explore')refresh()}
refresh()
