'use strict';
const chamber = document.querySelector('#specimen');
const customer = document.querySelector('#customer-view');
const xray = document.querySelector('#xray-view');
const trigger = document.querySelector('#reveal-trigger');
const statusText = document.querySelector('#illustration-status');
let mode = 'customer';
function setView(next) {
 mode=next;
 chamber.classList.toggle('xray',next==='xray');
 chamber.classList.toggle('repaired',next==='repaired');
 const under=next==='xray';
 customer.classList.toggle('active',!under);xray.classList.toggle('active',under);
 customer.setAttribute('aria-pressed',String(!under));xray.setAttribute('aria-pressed',String(under));
 document.querySelector('#view-mode-label').textContent=under?'ROOT-CAUSE PERSPECTIVE':next==='repaired'?'ILLUSTRATED RECOVERY':'CUSTOMER PERSPECTIVE';
 document.querySelector('#core-symbol').textContent=under?'≠':next==='repaired'?'✓':'=';
 document.querySelector('#core-caption').textContent=under?'DIFFERENT CAUSES':next==='repaired'?'TARGETED REPAIRS':'SAME SYMPTOM';
 for(const error of document.querySelectorAll('.sample-error')){
  error.querySelector('span').textContent=next==='repaired'?'✓':'!';
  error.querySelector('b').textContent=next==='repaired'?'Checkout restored. Different repairs.':'Checkout failed. Please try again.';
  error.querySelector('small').textContent=next==='repaired'?'200':'503';
 }
 trigger.replaceChildren(document.createTextNode(under?'See the repair outcomes ':next==='repaired'?'Reset the illustration ':'Reveal the difference '));
 const arrow=document.createElement('span');arrow.textContent='↗';trigger.append(arrow);
 statusText.textContent=under?'One needs a new signing credential. The other needs free connections. The same fix won’t solve both.':next==='repaired'?'Different causes. Different repairs. Now enter the lab and prove recovery with executed checkout transactions.':'Same product. Same price. Same failure. What would you check first?';
}
customer.addEventListener('click',()=>setView('customer'));
xray.addEventListener('click',()=>setView('xray'));
trigger.addEventListener('click',()=>setView(mode==='customer'?'xray':mode==='xray'?'repaired':'customer'));
const menu=document.querySelector('.menu-toggle'), links=document.querySelector('#nav-links');
menu.addEventListener('click',()=>{const open=menu.getAttribute('aria-expanded')!=='true';menu.setAttribute('aria-expanded',String(open));links.classList.toggle('open',open);});
for(const link of links.querySelectorAll('a'))link.addEventListener('click',()=>{links.classList.remove('open');menu.setAttribute('aria-expanded','false');});
fetch('/health').then(response=>response.ok?response.json():Promise.reject()).then(health=>{document.querySelector('#availability').lastChild.textContent=health.nemotron_configured?' Live model configured ↗':' Local lab · baseline ready ↗';}).catch(()=>{});
