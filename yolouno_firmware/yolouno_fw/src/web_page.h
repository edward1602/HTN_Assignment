#pragma once
#include <pgmspace.h>
// Local web page (embedded in firmware). No external network/CDN. UI text is English, uppercase.
// Bang "Gia lap" chi hien khi firmware duoc build voi ENABLE_MOCK (status.mock = true).
static const char INDEX_HTML[] PROGMEM = R"HTML(<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SMART PARKING - YOLOUNO</title>
<style>
:root{--bg:#eef1ec;--ink:#1d2a24;--mut:#5d6b63;--line:#c9d1c8;--panel:#fafbf8;
--free:#1f8a4c;--occ:#b3382c;--unk:#b9851a;--bar:#2b3a33}
@media(prefers-color-scheme:dark){:root{--bg:#161c18;--ink:#e6ece7;--mut:#93a39a;--line:#2f3b34;--panel:#1d2520;
--free:#4cc07a;--occ:#e0685b;--unk:#e0ae43;--bar:#e6ece7}}
*{box-sizing:border-box}body{text-transform:uppercase;margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 system-ui,"Segoe UI",sans-serif}
main{max-width:680px;margin:0 auto;padding:20px 16px 40px}
h1{font-size:1.15rem;margin:0 0 2px;font-weight:650}
.sub{color:var(--mut);font-size:.9rem;margin:0 0 18px}
.warn{display:none;background:#b3382c;color:#fff;padding:8px 12px;border-radius:6px;margin-bottom:10px;font-size:.92rem}
.lot{border:2px solid var(--bar);border-radius:6px;display:grid;grid-template-columns:repeat(3,1fr);background:var(--panel)}
.slot{padding:18px 8px 14px;text-align:center;border-right:2px dashed var(--line)}
.slot:last-child{border-right:0}
.slot b{display:block;font-size:1.5rem}
.dot{width:14px;height:14px;border-radius:50%;margin:8px auto;background:var(--unk)}
.FREE .dot{background:var(--free)}.OCCUPIED .dot{background:var(--occ)}
.UNKNOWN .dot{animation:bl 1s steps(2) infinite}
@keyframes bl{50%{opacity:.15}}@media(prefers-reduced-motion:reduce){.UNKNOWN .dot{animation:none}}
.st{font-size:.85rem;color:var(--mut)}
.big{display:flex;gap:16px;align-items:baseline;margin:18px 0 6px}
.big .n{font-size:2.6rem;font-weight:700;line-height:1}.big .t{color:var(--mut)}
dl{display:grid;grid-template-columns:auto 1fr;gap:6px 16px;margin:14px 0;padding:12px 14px;border:1px solid var(--line);border-radius:6px;background:var(--panel)}
dt{color:var(--mut)}dd{margin:0;font-variant-numeric:tabular-nums}
.row{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;align-items:center}
button,select{font:inherit;padding:10px 16px;border-radius:6px;border:1.5px solid var(--bar);background:var(--bar);color:var(--bg);cursor:pointer}
select{background:var(--panel);color:var(--ink);padding:8px 10px}
button.alt{background:transparent;color:var(--ink)}button:focus-visible,select:focus-visible{outline:3px solid var(--unk);outline-offset:2px}
#msg{min-height:1.4em;margin-top:10px;color:var(--mut);font-size:.92rem}
#mock{display:none;margin-top:22px;padding:12px 14px;border:1.5px dashed var(--unk);border-radius:6px}
#mock h2{font-size:1rem;margin:0 0 4px}#mock p{margin:0 0 8px;color:var(--mut);font-size:.88rem}
</style></head><body><main>
<h1>SMART PARKING LOT</h1><p class="sub">LOCAL WEB SERVER ON YOLOUNO - RUNS WITHOUT THE PC</p>
<div class="warn" id="w1"></div>
<div class="big"><span class="n" id="free">-</span><span class="t">FREE OF 3 &middot; SUGGESTED: <b id="sg">-</b></span></div>
<div class="lot" id="lot"></div>
<dl>
<dt>GATE</dt><dd id="gate">-</dd>
<dt>MODE</dt><dd id="mode">-</dd>
<dt>AVAILABLE</dt><dd id="avail">-</dd>
<dt>PENDING (ENTERED, WAITING FOR SNAPSHOT)</dt><dd id="pend">-</dd>
<dt>SENSORS F_IN / F_OUT</dt><dd id="fio">-</dd>
<dt>LAST PLATE</dt><dd id="plate">-</dd>
<dt>SENSOR DATA</dt><dd id="age">-</dd>
</dl>
<div class="row">
<button id="bo">OPEN GATE</button><button id="bc" class="alt">CLOSE GATE</button>
<button id="bf" class="alt">FORCE OPEN (OVERRIDE FULL)</button><button id="bm" class="alt">SWITCH MODE</button>
</div><div id="msg" role="status" aria-live="polite"></div>

<section id="mock" aria-label="Simulation">
<h2>SIMULATION (MOCK) - TEST BUILD ONLY</h2>
<p>FAKE SNAPSHOTS AND PLATES GO THROUGH THE SAME PATH AS REAL DATA.</p>
<div class="row">
<label>P1 <select id="m1"><option value="0">FREE</option><option value="1">OCCUPIED</option><option value="2">UNKNOWN</option></select></label>
<label>P2 <select id="m2"><option value="0">FREE</option><option value="1">OCCUPIED</option><option value="2">UNKNOWN</option></select></label>
<label>P3 <select id="m3"><option value="0">FREE</option><option value="1">OCCUPIED</option><option value="2">UNKNOWN</option></select></label>
</div>
<div class="row">
<button id="ms">SEND SNAPSHOT NOW</button>
<label><input type="checkbox" id="ma" checked> AUTO SEND EVERY 5 S</label>
<button id="mp" class="alt">SEND SAMPLE PLATE</button>
</div></section>
</main><script>
const $=i=>document.getElementById(i);let cur={};
async function poll(){try{const r=await fetch('/api/status');const s=await r.json();cur=s;
$('free').textContent=s.free;$('sg').textContent=s.suggested?('P'+s.suggested):'NONE';
// Plate shows only on an OCCUPIED slot: on its own slot if the PC sent plate.slot ("P1".."P3"), else on the only OCCUPIED slot.
const nOcc=s.slots.filter(x=>x==='OCCUPIED').length,pt=(s.plate&&s.plate.text)||'',ps=(s.plate&&s.plate.slot)||'';
$('lot').innerHTML=s.slots.map((x,i)=>`<div class="slot ${x}"><b>P${i+1}</b><div class="dot"></div><div class="st">${x}${(x==='OCCUPIED'&&pt&&(ps?ps==='P'+(i+1):nOcc===1))?(' ('+pt+')'):''}</div></div>`).join('');
$('gate').textContent=s.gate+' ('+s.servo+')'+(s.denied?' - LOT FULL, CAR WAITING':'');
$('mode').textContent=s.mode==='AUTO'?'AUTO':'MANUAL (COMMAND REQUIRED)';
$('avail').textContent=s.available;$('pend').textContent=s.pending;
$('fio').textContent=(s.f_in?'BLOCKED':'CLEAR')+' / '+(s.f_out?'BLOCKED':'CLEAR')+((s.f_in_fault||s.f_out_fault)?' - SENSOR FAULT':'');
$('plate').textContent=s.plate?`${s.plate.text||'UNREADABLE'} (${s.plate.age_s}S AGO)`:'NONE (PC OFFLINE OR NOT RECOGNIZED YET)';
$('age').textContent=s.data_age_s!==undefined?(s.data_age_s+' S AGO'):'NOT RECEIVED';
$('mock').style.display=s.mock?'block':'none';
const w=[];if(!s.sensor_online)w.push('SENSOR OFFLINE - SLOTS MAY SHOW UNKNOWN.');
if(!s.pc_online)w.push('PC OFFLINE - NO PLATE RECOGNITION / COREIOT.');
$('w1').style.display=w.length?'block':'none';$('w1').textContent=w.join(' ');
}catch(e){$('w1').style.display='block';$('w1').textContent='CANNOT CONNECT TO YOLOUNO.'}}
async function act(url){try{const r=await fetch(url,{method:'POST'});const j=await r.json();
$('msg').textContent='RESULT: '+j.result+(j.gate?' - GATE: '+j.gate:'');poll()}catch(e){$('msg').textContent='COMMAND FAILED.'}}
$('bo').onclick=()=>act('/api/gate?cmd=open');
$('bc').onclick=()=>act('/api/gate?cmd=close');
$('bf').onclick=()=>{if(confirm('OPEN THE GATE EVEN THOUGH THE LOT IS FULL?'))act('/api/gate?cmd=open&force=1')};
$('bm').onclick=()=>act('/api/mode?m='+(cur.mode==='AUTO'?'manual':'auto'));
$('ms').onclick=()=>act('/api/mock/slots?s='+[$('m1').value,$('m2').value,$('m3').value].join(','));
$('ma').onchange=()=>act('/api/mock/auto?on='+($('ma').checked?1:0));
$('mp').onclick=()=>act('/api/mock/plate?text=51A-12345&conf=0.93');
poll();setInterval(poll,1000);
</script></body></html>)HTML";