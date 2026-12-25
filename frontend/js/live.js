// Signed-in actions go to the backend. Demo visitors keep the local versions.
(function(){
const live=()=>logged&&token, T=id=>trips.find(x=>x.id==id), K=id=>tanks.find(x=>x.id==id);
async function run(fn,msg){try{await fn();await loadLive();say(msg);draw()}catch(e){say(e.message||"Could not save. Check the connection.")}}
const wrap=(name,fn)=>{const local=window[name];window[name]=(...a)=>live()?fn(...a):local(...a)};
const gps=()=>new Promise((ok,no)=>navigator.geolocation?navigator.geolocation.getCurrentPosition(p=>ok({lat:p.coords.latitude,lng:p.coords.longitude}),()=>no(new Error("Turn on location to continue")),{enableHighAccuracy:true,timeout:15000}):no(new Error("This phone has no GPS")));
let watch=null,last=0,busy=false;
// GPS points wait on the phone until the server has them
const read=()=>{try{return JSON.parse(localStorage.getItem("NW_GPS"))||[]}catch(e){return []}};
const write=q=>{try{localStorage.setItem("NW_GPS",JSON.stringify(q))}catch(e){}};
async function flush(){if(busy||!live())return;busy=true;try{let q;while((q=read()).length){const id=q[0].id,batch=q.filter(x=>x.id===id).slice(0,100);try{await api.post(`/trips/${id}/gps`,{points:batch.map(x=>x.p)})}catch(e){if(![403,404,409,422].includes(e.status))break}write(read().slice(batch.length))}}finally{busy=false}}
function queue(id,p){write(read().concat({id,p}));flush()}
addEventListener("online",flush);
async function sendPhoto(tripId,inputId,kind,stopId){const f=$(inputId).files[0];if(!f)throw new Error("Take a photo first");const at=await gps(),fd=new FormData();fd.append("photo",f);fd.append("kind",kind);fd.append("lat",at.lat);fd.append("lng",at.lng);if(stopId)fd.append("stop_id",stopId);await api.postForm(`/trips/${tripId}/photos`,fd)}
function track(t){if(watch!==null||!navigator.geolocation)return;watch=navigator.geolocation.watchPosition(p=>{if(Date.now()-last<20000)return;last=Date.now();queue(t.rawId,{lat:p.coords.latitude,lng:p.coords.longitude,recorded_at:new Date().toISOString()})},()=>{},{enableHighAccuracy:true})}
window.startTrip=id=>run(async()=>{if(!confirm("Share your GPS during this trip?"))throw new Error("GPS consent is required");await api.post(`/trips/${T(id).rawId}/start`,{consent_gps:true});track(T(id))},"Trip started");
window.askCode=(id,i)=>{const v=+$("#v"+id+i).value;if(!v)return say("Enter the litres pumped first");run(()=>api.post(`/trips/${T(id).rawId}/stops/${T(id).stops[i].id}/otp`,{volume_pumped_litres:v}),"Code and figure sent to the household")};
window.noConfirm=(id,i)=>{const t=T(id),v=+$("#v"+id+i).value;if(!v)return say("Enter the litres pumped first");run(async()=>{await sendPhoto(t.rawId,"#p"+id+i,"pickup",t.stops[i].id);await api.post(`/trips/${t.rawId}/stops/${t.stops[i].id}/confirm`,{household_unconfirmed:true,volume_pumped_litres:v,...await gps()})},"Saved. This trip will be reviewed")};
const base=window.drvTrip;
window.drvTrip=tr=>{if(!live())return base(tr);if(["in_progress","awaiting_plant"].includes(tr.raw))track(tr);
if(tr.raw==="planned")return `<div class="card"><h2>${tr.id} · ${tr.veh}</h2><p>${tr.stops.length} stops</p><button class="btn g" onclick="startTrip('${tr.id}')">Start trip</button></div>`;
let h=base(tr).replace("demo: 1234","");
tr.stops.forEach((s,i)=>{if(!s.d)h=h.replace(`<input id="o${tr.id}${i}"`,`<button class="btn" onclick="askCode('${tr.id}',${i})">Send code</button><button class="btn" onclick="noConfirm('${tr.id}',${i})">Household cannot confirm</button><input id="v${tr.id}${i}" type="number" placeholder="Litres" style="width:90px"><input id="p${tr.id}${i}" type="file" accept="image/*" capture="environment" aria-label="Pick-up photo"><input id="o${tr.id}${i}"`)});return h};
wrap("otpc",(id,i)=>{const t=T(id),otp=$("#o"+id+i).value,v=+$("#v"+id+i).value;if(!v)return say("Enter the litres pumped");run(async()=>{await sendPhoto(t.rawId,"#p"+id+i,"pickup",t.stops[i].id);const at=await gps();await api.post(`/trips/${t.rawId}/stops/${t.stops[i].id}/confirm`,{otp,volume_pumped_litres:v,...at})},"Pick-up saved")});
wrap("stt",(id,s)=>run(async()=>{const u=`/trips/${T(id).rawId}/`;if(s==="enroute")await api.post(u+"finish");else await api.post(u+"arrived",await gps())},s==="enroute"?"Heading to plant":"Arrival saved"));
wrap("conf",id=>{const v=+$("#r"+id).value;if(!v)return say("Enter the volume received");run(async()=>{await sendPhoto(T(id).rawId,"#pp"+id,"plant");await api.post("/plant/disposals",{trip_id:T(id).rawId,volume_received_litres:v})},"Load saved")});
wrap("dec",(id,d)=>run(()=>api.post(`/flags/${flags.find(x=>x.id==id).rawId}/decision`,{decision:/clear|dismiss|fault/i.test(d)?"dismissed":/more|info|ask|explain/i.test(d)?"needs_more_info":"confirmed",note:d}),"Decision saved"));
wrap("acc",id=>run(()=>api.post(`/jobs/${K(id).jobId}/accept`),"Job accepted"));
wrap("rej",id=>run(()=>api.post(`/jobs/${K(id).jobId}/decline`),"Job declined"));
wrap("mk",()=>run(async()=>{const r=await api.post("/trips/plan",{});if(!r.trips.length)throw new Error("No accepted jobs could be routed")},"Trip created"));
wrap("sendA",()=>run(async()=>{const a=$("#aa").value,[lng,lat]=ll2(areas[a][0],areas[a][1]);const symptoms=[...document.querySelectorAll(".chip input:checked")].map(c=>c.parentElement.textContent.trim());await api.post("/health-signals",{case_count:+$("#ac").value,symptoms,lat,lng})},"Count saved"));
// keep phones in step
setInterval(()=>{flush();const a=document.activeElement;if(live()&&!(a&&/INPUT|SELECT|TEXTAREA/.test(a.tagName))&&![...document.querySelectorAll("input[type=file]")].some(f=>f.files.length))loadLive().then(draw)},15000);
})();
