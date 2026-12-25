// Worker records, equipment checklist and carbon tracker
(function(){
const KIT=[["gloves","Gloves"],["mask","Mask"],["boots","Boots"],["gas_detector","Gas detector"],["pump_and_hose","Pump and hose working"]];
const ticks={}, live=()=>logged&&token, today=()=>new Date().toISOString().slice(0,10);
let data={workers:[{name:"Sample driver",training_valid_until:"2027-06-30",medical_fit:true,fit_valid_until:"2027-03-31",blockers:[]},{name:"Sample helper",training_valid_until:"2026-11-30",medical_fit:true,fit_valid_until:"2027-03-31",blockers:["safety training missing or expired"]}],drivers:[],operators:[]},
co2=[{trip_id:"Sample",optimised:{km:18,litres:4.5,co2_kg:12.1},unoptimised:{km:31,litres:7.8,co2_kg:20.9}}], loaded=false;
async function load(){loaded=true;try{co2=await api.get("/carbon");data=myRole()=="officer"?null:await api.get("/workers")}catch(e){loaded=false;return say(e.message)}draw()}
const kit=id=>`<fieldset style="border:0;padding:0"><legend><b>Equipment check</b> (does not permit entering a tank)</legend>${KIT.map(([k,n])=>`<label style="display:block"><input type="checkbox" style="width:auto" ${ticks[id+k]?"checked":""} onchange="nwTick('${id}${k}',this.checked)"> ${n}</label>`).join("")}</fieldset>`;
window.nwTick=(k,v)=>{ticks[k]=v};
const base=window.drvTrip;
window.drvTrip=tr=>{let h=base(tr);const extra=(!live()&&tr.st=="planned")||(live()&&tr.raw=="planned")?kit(tr.id):live()?`<div class="row"><input id="f${tr.id}" type="number" placeholder="Diesel used, litres" style="width:170px"><button class="btn" onclick="nwFuel('${tr.id}')">Save fuel</button></div>`:"";return h.replace(/<\/div>$/,extra+"</div>")};
const start=window.startTrip;
window.startTrip=async id=>{const items=KIT.map(k=>k[0]).filter(k=>ticks[id+k]);try{await api.post(`/trips/${trips.find(x=>x.id==id).rawId}/checklist`,{items})}catch(e){return say(e.message)}start(id)};
window.nwFuel=async id=>{try{await api.post(`/trips/${trips.find(x=>x.id==id).rawId}/fuel`,{litres:+$("#f"+id).value});say("Fuel saved")}catch(e){say("Enter the litres of diesel used")}};
window.nwSave=async()=>{const v=i=>$("#w"+i).value,name=v("n").trim();if(!name)return say("Enter the worker's name");
const w={name,driver_id:+v("d")||null,operator_id:+($("#wo")||{}).value||null,namaste_id:v("m")||null,training_valid_until:v("t")||null,medical_fit:$("#wf").checked,fit_valid_until:v("u")||null};
if(live()){try{await api.post("/workers",w);loaded=false}catch(e){return say(e.message)}}else{w.blockers=[];if(!(w.training_valid_until>=today()))w.blockers.push("safety training missing or expired");if(!w.medical_fit||!(w.fit_valid_until>=today()))w.blockers.push("medical fitness missing or expired");data.workers.push(w)}say("Worker saved")};
const opts=a=>a.map(x=>`<option value="${x.id}">${esc(x.name)}</option>`).join("");
function view(){if(live()&&!loaded)load();
const people=myRole()=="officer"||!data?"":`<div class="card tw"><h2>Workers</h2><table class="dt"><tr><th>Name</th><th>Training until</th><th>Fit until</th><th>Status</th></tr>${data.workers.map(w=>`<tr><td>${esc(w.name)}</td><td>${w.training_valid_until||"None"}</td><td>${w.medical_fit&&w.fit_valid_until||"Not fit or unknown"}</td><td><span class="tag ${w.blockers.length?"t-r":"t-g"}">${w.blockers.length?esc(w.blockers.join(", ")):"Cleared"}</span></td></tr>`).join("")}</table></div>
<div class="card"><h2>Add or renew a worker</h2><label for="wn">Name</label><input id="wn"><label for="wd">Linked driver login</label><select id="wd"><option value="">None (helper)</option>${opts(data.drivers)}</select>${data.operators.length>1?`<label for="wo">Company (for helpers)</label><select id="wo">${opts(data.operators)}</select>`:""}<label for="wm">NAMASTE ID (optional)</label><input id="wm"><label for="wt">Training valid until</label><input id="wt" type="date"><label for="wu">Fitness valid until</label><input id="wu" type="date"><label><input id="wf" type="checkbox" style="width:auto"> Certified medically fit</label><button class="btn g" onclick="nwSave()">Save worker</button></div>`;
return `<h1>Worker safety and carbon</h1>${people}<div class="card tw"><h2>Carbon estimate per trip</h2><p>Straight-line distance, diesel at 4 km per litre, 2.68 kg CO₂ per litre. Unoptimised means one round trip per house.</p><table class="dt"><tr><th>Trip</th><th>Batched</th><th>Separate trips</th><th>CO₂ saved</th><th>Actual fuel</th></tr>${co2.map(r=>`<tr><td>${r.trip_id}</td>${[r.optimised,r.unoptimised].map(x=>`<td>${x.km} km, ${x.litres} L, ${x.co2_kg} kg</td>`).join("")}<td>${(r.unoptimised.co2_kg-r.optimised.co2_kg).toFixed(1)} kg</td><td>${r.actual_litres?r.actual_litres+" L":"Not entered"}</td></tr>`).join("")||'<tr><td colspan="5">No planned trips yet.</td></tr>'}</table></div>`}
V.welfare=view;["operator","admin","officer"].forEach(r=>ACCESS[r].push("welfare"));
T.en.welfare="Safety and CO₂";T.hi.welfare="सुरक्षा और CO₂";
P.welfare='<path d="M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z"/>';
BN.welfare=["Worker safety and carbon","Who is cleared to work, and what each route costs in fuel"];BNH.welfare=["कर्मी सुरक्षा और कार्बन","प्रशिक्षण, फिटनेस और ईंधन"];
draw();
})();
