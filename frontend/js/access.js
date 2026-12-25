// Which screens each role gets. The first one is that role's home screen.
// This only shapes the UI. The API enforces data access (backend app/deps.py).
const ACCESS={household:["household","report","bot","pub"],driver:["driver"],operator:["operator"],admin:["admin","officer","flags","plant","asha"],
// Not offered in the demo dropdown. These keep existing backend accounts limited to their own screens.
reporter:["report","bot","pub"],officer:["officer","flags"],plant:["plant"],asha:["asha","report"]};
const DEMO_ROLES=["household","driver","operator","admin"];
const ROLE_NAME={household:"Citizen",reporter:"Reporter",driver:"Driver",operator:"Operator",admin:"Admin",officer:"Ward officer",plant:"Plant staff",asha:"ASHA worker"};
let demoRole="household";
try{const r=sessionStorage.getItem("NW_DEMO_ROLE");if(DEMO_ROLES.includes(r))demoRole=r}catch(e){}
const myRole=()=>logged&&me&&ACCESS[me.role]?me.role:demoRole;
function setDemoRole(r){demoRole=r;try{sessionStorage.setItem("NW_DEMO_ROLE",r)}catch(e){}}
function pickRole(r){setDemoRole(r);sel=null;const h=ACCESS[r][0];if(location.hash=="#"+h)draw();else go(h)}
// Returns the screen to show. Signed-in users are sent home; demo visitors switch to the role that owns the screen.
function guard(k){if(k=="home"||k=="pub"||!V[k]||ACCESS[myRole()].includes(k))return k;
if(!logged){setDemoRole(Object.keys(ACCESS).find(r=>ACCESS[r].includes(k)));return k}
const h=ACCESS[myRole()][0];history.replaceState(null,"","#"+h);return h}
