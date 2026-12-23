'use strict';
const $ = s => document.querySelector(s);
const fallbackStorage=new Map();
const storage={getItem(key){try{return sessionStorage.getItem(key);}catch{return fallbackStorage.get(key)||null;}},setItem(key,value){fallbackStorage.set(key,String(value));try{sessionStorage.setItem(key,String(value));}catch{}},removeItem(key){fallbackStorage.delete(key);try{sessionStorage.removeItem(key);}catch{}}};
function savedJSON(key){try{return JSON.parse(storage.getItem(key)||'null');}catch{storage.removeItem(key);return null;}}
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = cents => new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(cents/100);
const titles = {logs:'Inspect checkout logs',payment_probe:'Test payment authentication',database_probe:'Inspect database capacity',config_probe:'Compare catalog configuration',release_probe:'Test release calculation',inventory_probe:'Inspect inventory reservations',rotate_credential:'Rotate payment credential',recycle_pool:'Recycle connection pool',invalidate_cache:'Refresh catalog cache',rollback_release:'Roll back deployment',expire_reservations:'Release expired reservations',verify:'Verify checkout',escalate:'Escalate incident',purchase:'Attempt customer checkout'};
const causes = {credential:'The payment signing credential was out of sync.',pool:'Orphaned connections exhausted the application pool.',cache:'A stale checkout cache disagreed with the catalog.',release:'The deployed release converted cents twice.',inventory:'Expired reservations blocked available stock.'};
const systems = [['payment_probe','Payment','◇','rotate_credential'],['database_probe','Database','▤','recycle_pool'],['config_probe','Config','⚙','invalidate_cache'],['release_probe','Release','↗','rollback_release'],['inventory_probe','Inventory','▧','expire_reservations']];
let stores = [], configured = false, automatic = false, generation = 0, creating = false, automationEpoch = 0, sessionMode = false;
let policy = storage.getItem('ss-policy') || 'checklist';
if(!['checklist','nemotron','symptom_rules','all_checks'].includes(policy))policy='checklist';
const policyNames = {nemotron:'Nemotron 3.5 Decision',checklist:'Checklist baseline',symptom_rules:'Symptom rules baseline',all_checks:'All-checks baseline',human:'Manual action'};

async function api(path, {method='GET',body,key}={}) {
  const headers = {'Content-Type':'application/json'};
  if(method==='POST')headers['X-Same-Symptom']='1';
  const token = storage.getItem('ss-token');
  if(token&&!sessionMode) headers.Authorization = 'Bearer '+token;
  if(key) headers['Idempotency-Key'] = key;
  const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),40000);
  let response,result;
  try{response = await fetch(path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),signal:abort.signal});result=await response.json();}
  catch{throw new Error('Connection interrupted. The request may still be running; retry the pending request or reload to inspect its state.');}
  finally{clearTimeout(timer);}
  if(!response.ok) {const error = new Error(result.error || 'The backend could not complete this request.'); error.status=response.status; throw error;}
  return result;
}
function notify(message) {
  const notice=$('#notice'); notice.hidden=false; notice.replaceChildren();
  const close=document.createElement('button');close.textContent='×';close.setAttribute('aria-label','Dismiss message');close.onclick=()=>notice.hidden=true;
  notice.append(close,document.createTextNode(message));
}
function toast(message) {$('#toast').textContent=message;$('#toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').hidden=true,3500);}
function describe(event) {
 const o=event.observation;
 if(event.action==='logs') {
   if(!o.errors.length)return 'No checkout errors recorded.';
   const error=o.errors.at(-1);
   const text={'DB_POOL_TIMEOUT':'All database connection leases are occupied. Checkout cannot acquire a connection.','STOCK_UNAVAILABLE':'Inventory cannot reserve an item for this checkout.','CONFIG_CONFLICT':'Checkout’s cached catalog disagrees with the authoritative price.','GATEWAY_UNAUTHORIZED':'The local payment gateway rejected checkout’s signing credential.','AMOUNT_MISMATCH':'The calculated payment amount differs from the catalog quote.'};
   return text[error.split(':')[0]] || error;
 }
 if(event.action==='payment_probe')return o.ok?'The signed test request was accepted by the local gateway.':'The gateway rejected the signature. Checkout and gateway credentials do not match.';
 if(event.action==='database_probe')return `${o.leased_connections} of ${o.pool_capacity} connection leases occupied. ${o.ok?'A connection is available.':'No connection is available for checkout.'}`;
 if(event.action==='config_probe')return `Catalog: ${money(o.catalog_price_cents)}. Checkout cache: ${money(o.cached_price_cents)}. ${o.ok?'The values match.':'The cache is stale.'}`;
 if(event.action==='release_probe')return `A ${money(o.fixture_input_cents)} test produces a ${money(o.actual_charge_cents)} charge. ${o.ok?'Amount calculation passes.':'The release is converting cents twice.'}`;
 if(event.action==='inventory_probe')return `${o.physical_stock} items on hand, ${o.expired_reservations} expired reservations, ${o.available} available. ${o.ok?'Stock can be reserved.':'Expired reservations are blocking checkout.'}`;
 if(o.verification)return o.verification.ok?'Repair applied. The checkout transaction passed verification.':'Repair applied, but checkout still fails. Investigate the remaining evidence.';
 if(event.action==='escalate')return 'Run ended for review. Recovery has not been claimed.';
 return o.ok?'The checkout transaction passed all checks.':'Checkout still fails. The customer sees the same error message.';
}
function eventState(event){const o=event.observation;if(o.verification)return o.verification.ok?'passed':'failed';if('ok' in o)return o.ok?'passed':'failed';if(o.errors?.length)return 'failed';return 'observed';}
function headphones(letter){return `<svg viewBox="0 0 100 100" aria-label="Orbit over-ear headphones" role="img"><defs><linearGradient id="head-${letter}" x1="0" x2="1" y2="1"><stop stop-color="#59644b"/><stop offset=".5" stop-color="#2e3e31"/><stop offset="1" stop-color="#78836a"/></linearGradient></defs><ellipse cx="50" cy="84" rx="27" ry="4" fill="#9eaa902f"/><path d="M23 57V43a27 27 0 0 1 54 0v14" fill="none" stroke="#879078" stroke-width="10"/><path d="M23 55V43a27 27 0 0 1 54 0v12" fill="none" stroke="url(#head-${letter})" stroke-width="7"/><rect x="16" y="49" width="17" height="30" rx="8" fill="url(#head-${letter})" transform="rotate(-10 24 64)"/><rect x="67" y="49" width="17" height="30" rx="8" fill="url(#head-${letter})" transform="rotate(10 75 64)"/><path d="M28 53v20M71 53v20" stroke="#a3ab8f" stroke-width="2" opacity=".4"/></svg>`;}
function renderCard(store,index){
 const v=store.view, letter=index?'B':'A', recovered=v.status==='recovered', active=v.status==='active', last=store.events.at(-1);
 const badge=recovered?'RECOVERED':store.busy?'INVESTIGATING':active?'CHECKOUT DOWN':v.status==='exhausted'?'BUDGET REACHED':'ESCALATED';
 const options=`<optgroup label="Investigate">${['logs',...systems.map(s=>s[0]),'verify'].map(k=>`<option value="${k}" ${store.selected===k?'selected':''}>${titles[k]}</option>`).join('')}</optgroup><optgroup label="Repair">${systems.map(s=>`<option value="${s[3]}" ${store.selected===s[3]?'selected':''}>${titles[s[3]]}</option>`).join('')}</optgroup><optgroup label="End run"><option value="escalate" ${store.selected==='escalate'?'selected':''}>Escalate for review</option></optgroup>`;
 const systemMarkup=systems.map(([probe,name,icon,fix])=>{
   const event=store.events.filter(e=>e.action===probe||e.action===fix).at(-1);
   const state=recovered?'passed':!event?'unknown':event.action===fix?'passed':event.observation.ok?'passed':'failed';
   const label=recovered?'verified':!event?'uninspected':event.action===fix?'repaired':state==='passed'?'healthy':'fault found';
   return `<div class="system ${state}"><div class="system-icon" aria-hidden="true">${icon}</div><b>${name}</b><small>${label}</small></div>`;
 }).join('');
 let evidence=last?`<div class="evidence-box has-evidence ${eventState(last)}"><strong>${escapeHTML(titles[last.action])}</strong><p>${escapeHTML(describe(last))}</p></div>`:'<div class="evidence-box"><span aria-hidden="true">⌕</span><div>No evidence collected yet.<br>Inspect a subsystem to see beyond the symptom.</div></div>';
 const resolution=store.reveal?`<div class="resolution"><strong>${recovered?'The cause, uncovered.':'Incident ground truth'}</strong>${store.reveal.injected_faults.map(f=>escapeHTML(causes[f])).join('<br>')}<br><code>Replay seed: ${escapeHTML(store.reveal.seed)}</code><br><button class="text-button" data-replay="${index}" ${store.busy||automatic||creating?'disabled':''}>Replay this exact incident ↻</button></div>`:'';
 const pending=savedJSON('ss-pending-'+v.id);
 const pendingNotice=pending&&active&&!store.busy?`<div class="resolution"><strong>A request needs confirmation.</strong>Its response was interrupted. Retry the original request safely before making another move.<br><button class="text-button" data-retry="${index}" ${store.busy||automatic||creating?'disabled':''}>Retry pending request ↻</button></div>`:'';
 const disabled=!active||store.busy||automatic||creating||Boolean(pending);
 return `<article class="store-card ${recovered?'recovered':''}" aria-label="Store ${letter} incident"><div class="card-header"><div class="store-id"><span class="case-letter">${letter}</span><div><strong>Store ${letter}</strong><small>INCIDENT ${v.id.slice(0,6).toUpperCase()}</small></div></div><span class="badge">${store.busy?'<span class="busy-indicator"></span>':'<i></i>'}${badge}</span></div><div class="customer-view"><div class="view-label"><span>CUSTOMER VIEW</span><span>orbit.store / checkout</span></div><div class="product"><div class="product-art">${headphones(letter)}</div><div class="product-info"><span>ORBIT AUDIO</span><h3>Orbit headphones</h3><small>Forest green &nbsp; / &nbsp; Qty 1</small></div><div class="product-price">${money(v.catalog.price_cents)}<small>USD · TOTAL</small></div></div><div class="checkout-banner" role="status"><span class="banner-icon">${recovered?'✓':'!'}</span><strong>${recovered?'Checkout verified. Ready for orders.':'Checkout failed. Please try again.'}</strong><span>${recovered?'200 OK':'503 ERROR'}</span></div><button class="checkout-button" data-do="verify" data-index="${index}" ${disabled?'disabled':''}>${recovered?'✓ Checkout transaction verified':'Retry checkout →'}</button><div class="divider-label">BEHIND THE STOREFRONT</div></div><div class="systems">${systemMarkup}</div><div class="card-bottom"><div class="evidence-heading"><span>LATEST FINDING</span><small>${String(v.steps).padStart(2,'0')} / ${v.budget} ACTIONS</small></div>${evidence}${resolution}${pendingNotice}<div class="card-controls"><select data-selection="${index}" aria-label="Choose action for Store ${letter}" ${disabled?'disabled':''}>${options}</select><button class="button secondary" data-apply="${index}" ${disabled?'disabled':''}>Apply ↗</button><button class="button step-button" data-step="${index}" aria-label="Run next controller decision for Store ${letter}" title="Run one controller decision" ${disabled?'disabled':''}>Next step →</button></div><div class="card-footer"><span>${store.busy?'EXECUTING AGAINST BACKEND':active?'WAITING FOR EVIDENCE':recovered?'RECOVERY VERIFIED':'RUN ENDED'}</span><span><b>${v.metrics.diagnostics}</b> investigations · <b>${v.metrics.model_calls}</b> model calls</span></div></div></article>`;
}
function renderActivity(){
 const entries=stores.flatMap((s,i)=>s.events.map(e=>({...e,store:i?'B':'A',order:e.uiOrder||0}))).sort((a,b)=>b.order-a.order||b.seq-a.seq);
 $('#event-count').textContent=`${entries.length} EVENTS RECORDED`;
 if(!entries.length){$('#activity-content').innerHTML='<div class="empty-activity"><span class="empty-icon">↳</span><div><strong>The storefront only tells half the story.</strong><p>Start an investigation. Every observation, repair, and verification will appear here.</p></div></div>';return;}
 $('#activity-content').innerHTML=entries.map(e=>{
  const state=eventState(e);const top=e.decision?Object.entries(e.decision.probabilities).sort((a,b)=>b[1]-a[1]).slice(0,3):[];
  return `<div class="event-row"><span class="event-seq">${String(e.seq).padStart(2,'0')}</span><span class="event-store">STORE ${e.store}</span><div class="event-text"><strong>${escapeHTML(titles[e.action])}</strong><p>${escapeHTML(describe(e))}</p>${top.length?`<div class="decision-scores">${top.map(([k,p])=>`<div class="score-row"><span>${escapeHTML(k)}</span><progress class="score-track" max="1" value="${p}" aria-label="${escapeHTML(titles[k])} model score"></progress><span>${(p*100).toFixed(1)}%</span></div>`).join('')}</div>`:''}<details class="raw-details"><summary>Inspect recorded evidence</summary><pre>${escapeHTML(JSON.stringify(e.observation,null,2))}</pre></details></div><div class="event-right"><span class="${state}-text">${state==='passed'?'✓ PASSED':state==='failed'?'! FINDING':'OBSERVED'}</span><br>${escapeHTML(policyNames[e.actor]||e.actor)}<br>${e.execution_ms.toFixed(1)} ms execution${e.decision?`<br>${Math.round(e.decision.latency_ms)} ms model`:''}</div></div>`;
 }).join('');
}
function render(){
 $('#stores').innerHTML=stores.length?stores.map(renderCard).join(''):'<div class="loading-card">No incidents loaded. Choose New pair to begin.</div>';
 const recovered=stores.filter(s=>s.view.status==='recovered').length;
 const busy=stores.some(s=>s.busy);
 $('#recovered-count').textContent=recovered;
 $('#total-actions').textContent=stores.reduce((n,s)=>n+s.view.steps,0);
 $('#pair-status').textContent=creating?'Creating incident pair':automatic?'Following the evidence':recovered===2?'Both checkouts recovered':recovered?'One recovered. One to investigate.':'Ready to investigate';
 $('#new-pair').disabled=creating||busy||automatic;
 $('#scenario').disabled=creating||busy||automatic;
 $('#policy').disabled=busy||automatic||creating;
 $('#run-both').disabled=creating||(!automatic&&(busy||stores.some(s=>s.view.status==='active'&&savedJSON('ss-pending-'+s.view.id))||!stores.some(s=>s.view.status==='active')));
 $('#run-both').innerHTML=automatic?'Pause after this step <span>Ⅱ</span>':'Investigate both <span>↗</span>';
 $('#export-button').disabled=!stores.length;
 renderActivity();
 if(stores.length)storage.setItem('ss-incidents',JSON.stringify(stores.map(s=>s.view.id)));
}
let eventOrder=0;
function updateEvents(store,events){const old=new Map(store.events.map(e=>[e.seq,e.uiOrder]));store.events=events.map(e=>({...e,uiOrder:old.get(e.seq)||++eventOrder}));}
async function reveal(store){if(store.view.status!=='active'&&!store.reveal){store.reveal=await api(`/v1/incidents/${store.view.id}/reveal`);}}
async function refresh(store){const [view,events]=await Promise.all([api(`/v1/incidents/${store.view.id}`),api(`/v1/incidents/${store.view.id}/events`)]);store.view=view;updateEvents(store,events);await reveal(store);}
async function execute(index,action=null,retry=false){
 const store=stores[index];if(!store||store.busy||store.view.status!=='active')return false;
 const pendingKey='ss-pending-'+store.view.id;
 const previous=savedJSON(pendingKey);
 if(previous&&!retry){notify('Retry the pending request using its dedicated button before starting a new action.');return false;}
 const pending=previous&&typeof previous.key==='string'&&['human',...Object.keys(policyNames)].includes(previous.policy)?previous:{action,policy:action?'human':policy,key:crypto.randomUUID()};
 if(previous)toast('Retrying the previous request with its original key.');
 action=pending.action;const chosenPolicy=pending.policy;
 storage.setItem(pendingKey,JSON.stringify(pending));
 store.busy=true;render();
 try{
  if(action){const result=await api(`/v1/incidents/${store.view.id}/actions`,{method:'POST',body:{action},key:pending.key});store.view=result.incident;updateEvents(store,[...store.events.filter(e=>e.seq!==result.event.seq),result.event]);}
  else{const result=await api(`/v1/incidents/${store.view.id}/run`,{method:'POST',body:{policy:chosenPolicy,max_steps:1},key:pending.key});store.view=result.incident;updateEvents(store,result.events);}
  storage.removeItem(pendingKey);await reveal(store);
  return true;
 }catch(error){if(error.status&&error.status!==409)storage.removeItem(pendingKey);notify(error.status===401?'This backend requires a token. Open connection settings to authenticate.':error.message);try{await refresh(store);}catch{}return false;}
 finally{store.busy=false;render();}
}
async function newPair(){
 if(creating||stores.some(s=>s.busy))return;
 creating=true;automatic=false;const version=++generation;render();$('#notice').hidden=true;
 try{const result=await api('/v1/pairs',{method:'POST',body:{scenario:$('#scenario').value}});if(version!==generation)return;storage.setItem('ss-scenario',result.scenario);stores=result.incidents.map(view=>({view,events:[],busy:false,selected:'logs',reveal:null}));toast('Two matching failures. Different hidden causes.');}
 catch(error){notify(error.status===401?'Enter your backend API token in connection settings to start.':error.message);}
 finally{creating=false;render();}
}
async function investigateBoth(){
 if(automatic){automatic=false;++automationEpoch;render();return;}
 automatic=true;const version=generation, epoch=++automationEpoch;render();
 async function worker(index){while(automatic&&generation===version&&automationEpoch===epoch&&stores[index]?.view.status==='active'){if(!await execute(index))break;await new Promise(resolve=>setTimeout(resolve,650));}}
 await Promise.all(stores.map((_,i)=>worker(i)));
 if(automationEpoch!==epoch)return;
 automatic=false;render();
 if(stores.length&&stores.every(s=>s.view.status==='recovered'))toast('Both stores recovered. Every repair verified.');
}
$('#policy').value=policy;
$('#policy').addEventListener('change',()=>{policy=$('#policy').value;storage.setItem('ss-policy',policy);updateMode();});
function updateMode(){const option=$('#policy option[value="nemotron"]');option.disabled=!configured;$('#model-note').textContent=policy==='nemotron'?'Live model · GMI Cloud':'Deterministic baseline · live backend';}
$('#new-pair').onclick=newPair;
$('#run-both').onclick=investigateBoth;
$('#stores').addEventListener('change',e=>{if(e.target.matches('[data-selection]'))stores[Number(e.target.dataset.selection)].selected=e.target.value;});
$('#stores').addEventListener('click',async e=>{const button=e.target.closest('button');if(!button||button.disabled)return;if(button.dataset.retry!==undefined){execute(Number(button.dataset.retry),null,true);}else if(button.dataset.replay!==undefined){const i=Number(button.dataset.replay);stores[i].busy=true;render();try{const view=await api(`/v1/incidents/${stores[i].view.id}/replay`,{method:'POST',body:{}});stores[i]={view,events:[],busy:false,selected:'logs',reveal:null};toast('Exact incident replay created.');}catch(error){notify(error.message);}finally{stores[i].busy=false;render();}}else if(button.dataset.apply!==undefined){const i=Number(button.dataset.apply);execute(i,stores[i].selected);}else if(button.dataset.step!==undefined)execute(Number(button.dataset.step));else if(button.dataset.do)execute(Number(button.dataset.index),button.dataset.do);});
for(const id of ['how-button','help-button'])$('#'+id).onclick=()=>$('#about-dialog').showModal();
$('#settings-button').onclick=()=>{if(sessionMode){toast('Your private browser session secures access. No shared backend token is needed.');return;}$('#api-token').value=storage.getItem('ss-token')||'';$('#settings-dialog').showModal();};
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>$('#'+b.dataset.close).close());
$('#save-settings').onclick=()=>{storage.setItem('ss-token',$('#api-token').value.trim());$('#settings-dialog').close();initialize();};
$('#export-button').onclick=async()=>{const path='/v1/export?ids='+stores.map(s=>s.view.id).join(',');if(sessionMode||!storage.getItem('ss-token')){const a=document.createElement('a');a.href=path;a.download='same-symptom-replay.json';document.body.append(a);a.click();a.remove();toast('Downloading the recorded replay.');return;}try{const data=await api(path);const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='same-symptom-replay.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('Replay exported with recorded evidence.');}catch(error){notify(error.message);}};
async function initialize(restore=true){
 try{const health=await api('/health');sessionMode=Boolean(health.session_auth);if(sessionMode)await api('/v1/session');configured=health.nemotron_configured;$('#connection').textContent=sessionMode?'Private session connected':'Local engine connected';if(policy==='nemotron'&&!configured){policy='checklist';$('#policy').value=policy;}updateMode();
  const ids=restore?savedJSON('ss-incidents'):null;
  if(Array.isArray(ids)&&ids.length===2&&ids.every(id=>typeof id==='string'&&/^[a-f0-9]{32}$/.test(id))){$('#scenario').value=storage.getItem('ss-scenario')==='compound'?'compound':'single';stores=await Promise.all(ids.map(async id=>{const store={view:await api(`/v1/incidents/${id}`),events:[],busy:false,selected:'logs',reveal:null};await refresh(store);return store;}));render();}
  else await newPair();
 }catch(error){if(error.status===404&&restore){storage.removeItem('ss-incidents');stores=[];await newPair();return;}$('#connection').textContent='Connection needs attention';notify(error.status===401?'Open connection settings and enter your backend API token.':'Could not load the lab. Check that the Python backend is running, then choose New pair.');render();}
}
render();initialize();
