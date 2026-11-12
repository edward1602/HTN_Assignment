#pragma once
#include <pgmspace.h>
// Local web page (embedded in firmware). No external network/CDN. UI text is English, uppercase.
// The MOCK panel is only shown when the firmware is built with ENABLE_MOCK (status.mock = true).
static const char INDEX_HTML[] PROGMEM = R"HTML(<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SMART PARKING - YOLOUNO</title>
<style>
:root{--bg:#eef1ec;--ink:#1d2a24;--mut:#5d6b63;--line:#d3dad2;--panel:#fff;
--free:#1f8a4c;--occ:#b3382c;--unk:#b9851a;--bar:#2b3a33;--acc:#1f6f4a}
@media(prefers-color-scheme:dark){:root{--bg:#141a16;--ink:#e6ece7;--mut:#93a39a;--line:#2c3830;--panel:#1c241f;
--free:#4cc07a;--occ:#e0685b;--unk:#e0ae43;--bar:#e6ece7;--acc:#4cc07a}}
*{box-sizing:border-box}
body{text-transform:uppercase;margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,"Segoe UI",sans-serif;letter-spacing:.02em}
main{max-width:720px;margin:0 auto;padding:18px 14px 40px}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;margin-bottom:14px}
h1{font-size:1.2rem;margin:0;font-weight:700}
.sub{color:var(--mut);font-size:.72rem;margin:2px 0 0}
.badge{font-size:.72rem;padding:4px 10px;border-radius:99px;border:1px solid var(--line);background:var(--panel);color:var(--mut);white-space:nowrap}
.warn{display:none;background:var(--occ);color:#fff;padding:9px 12px;border-radius:8px;margin-bottom:12px;font-size:.8rem}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-top:14px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.chead{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}
h2{font-size:.78rem;margin:0;color:var(--mut);font-weight:700;letter-spacing:.08em}
.big{display:flex;gap:14px;align-items:baseline;margin:4px 0 2px}
.big .n{font-size:3rem;font-weight:800;line-height:1}.big .t{color:var(--mut);font-size:.85rem}
.lot{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.slot{background:var(--panel);border:1px solid var(--line);border-top:4px solid var(--unk);border-radius:10px;padding:14px 6px 12px;text-align:center}
.slot.FREE{border-top-color:var(--free)}.slot.OCCUPIED{border-top-color:var(--occ)}
.slot b{display:block;font-size:1.5rem}
.dot{width:12px;height:12px;border-radius:50%;margin:8px auto 6px;background:var(--unk)}
.FREE .dot{background:var(--free)}.OCCUPIED .dot{background:var(--occ)}
.UNKNOWN .dot{animation:bl 1s steps(2) infinite}
@keyframes bl{50%{opacity:.15}}@media(prefers-reduced-motion:reduce){.UNKNOWN .dot{animation:none}}
.st{font-size:.75rem;font-weight:700;letter-spacing:.06em}
.FREE .st{color:var(--free)}.OCCUPIED .st{color:var(--occ)}.UNKNOWN .st{color:var(--unk)}
.pl{margin-top:8px;min-height:1.5em;font-size:.8rem;font-weight:700;font-variant-numeric:tabular-nums}
dl{display:grid;grid-template-columns:auto 1fr;gap:7px 14px;margin:0}
dt{color:var(--mut);font-size:.78rem}dd{margin:0;text-align:right;font-weight:600;font-variant-numeric:tabular-nums;font-size:.85rem}
.pill{font-size:.72rem;font-weight:700;padding:3px 10px;border-radius:99px;background:var(--bar);color:var(--bg)}
.btns{display:grid;grid-template-columns:1fr 1fr;gap:10px}
button,select,input[type=text]{font:inherit;font-size:.85rem;font-weight:600;padding:11px 14px;border-radius:8px;border:1.5px solid var(--bar);background:var(--panel);color:var(--ink);cursor:pointer;text-transform:uppercase}
button:active{transform:translateY(1px)}
button.pri{background:var(--acc);border-color:var(--acc);color:#fff}
button.dng{border-color:var(--occ);color:var(--occ)}
button:focus-visible,select:focus-visible,input:focus-visible{outline:3px solid var(--unk);outline-offset:2px}
.hint{color:var(--mut);font-size:.7rem;margin:10px 0 0}
#msg{min-height:1.3em;margin-top:8px;color:var(--mut);font-size:.78rem}
#mock{display:none;border:1.5px dashed var(--unk);background:transparent;box-shadow:none}
.row{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;align-items:center}
.row label{font-size:.8rem}
input[type=text]{width:9.5em;cursor:text}
@media(max-width:420px){.btns{grid-template-columns:1fr}}
</style></head><body><main>
<header><div><h1>SMART PARKING LOT</h1><p class="sub">LOCAL WEB SERVER ON YOLOUNO - RUNS WITHOUT THE PC</p></div>
<span class="badge" id="mbadge">-</span></header>
<div class="warn" id="w1"></div>

<div class="big"><span class="n" id="free">-</span><span class="t">FREE OF 3 &middot; SUGGESTED: <b id="sg">-</b></span></div>
<div class="lot" id="lot"></div>

<section class="card" aria-label="Status">
<div class="chead"><h2>STATUS</h2></div>
<dl>
<dt>GATE</dt><dd id="gate">-</dd>
<dt>AVAILABLE</dt><dd id="avail">-</dd>
<dt>PENDING (ENTERED, WAITING FOR SNAPSHOT)</dt><dd id="pend">-</dd>
<dt>SENSORS F_IN / F_OUT</dt><dd id="fio">-</dd>
<dt>LAST PLATE</dt><dd id="plate">-</dd>
<dt>SENSOR DATA</dt><dd id="age">-</dd>
</dl></section>

<section class="card" aria-label="Gate control">
<div class="chead"><h2>GATE CONTROL</h2><span class="pill" id="gpill">-</span></div>
<div class="btns">
<button id="bo" class="pri">OPEN GATE</button><button id="bc">CLOSE GATE</button>
<button id="bf" class="dng">FORCE OPEN</button><button id="bm">SWITCH MODE</button>
</div>
<p class="hint">FORCE OPEN OPENS THE GATE EVEN WHEN THE LOT IS FULL.</p>
<div id="msg" role="status" aria-live="polite"></div>
</section>

<section class="card" id="mock" aria-label="Simulation">
<div class="chead"><h2>SIMULATION (MOCK) - TEST BUILD ONLY</h2></div>
<p class="hint" style="margin:0 0 6px">FAKE SNAPSHOTS AND PLATES GO THROUGH THE SAME PATH AS REAL DATA.</p>
<div class="row">
<label>P1 <select id="m1"><option value="0">FREE</option><option value="1">OCCUPIED</option><option value="2">UNKNOWN</option></select></label>
<label>P2 <select id="m2"><option value="0">FREE</option><option value="1">OCCUPIED</option><option value="2">UNKNOWN</option></select></label>
<label>P3 <select id="m3"><option value="0">FREE</option><option value="1">OCCUPIED</option><option value="2">UNKNOWN</option></select></label>
</div>
<div class="row">
<button id="ms">SEND SNAPSHOT NOW</button>
<label><input type="checkbox" id="ma" checked> AUTO SEND EVERY 5 S</label>
</div>
<div class="row">
<label>PLATE <input type="text" id="mt" value="51A-12345" maxlength="15"></label>
<label>SLOT <select id="mslot"><option value="1">P1</option><option value="2">P2</option><option value="3">P3</option></select></label>
<button id="mp">SEND PLATE</button>
</div></section>
</main><script>
const $=i=>document.getElementById(i);let cur={};
const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function poll(){try{const r=await fetch('/api/status');const s=await r.json();cur=s;
$('free').textContent=s.free;$('sg').textContent=s.suggested?('P'+s.suggested):'NONE';
// Each OCCUPIED slot shows the plate TV3 sent for THAT slot (status.plates[i]); FREE/UNKNOWN never show a plate.
const pls=s.plates||[];
$('lot').innerHTML=s.slots.map((x,i)=>`<div class="slot ${x}"><b>P${i+1}</b><div class="dot"></div><div class="st">${x}</div><div class="pl">${(x==='OCCUPIED'&&pls[i]&&pls[i].text)?esc(pls[i].text):'&nbsp;'}</div></div>`).join('');
$('gate').textContent=s.gate+' ('+s.servo+')'+(s.denied?' - LOT FULL, CAR WAITING':'');
$('gpill').textContent=s.gate;
$('mbadge').textContent='MODE: '+(s.mode==='AUTO'?'AUTO':'MANUAL');
$('avail').textContent=s.available;$('pend').textContent=s.pending;
$('fio').textContent=(s.f_in?'BLOCKED':'CLEAR')+' / '+(s.f_out?'BLOCKED':'CLEAR')+((s.f_in_fault||s.f_out_fault)?' - SENSOR FAULT':'');
$('plate').textContent=s.plate?`${s.plate.slot?s.plate.slot+': ':''}${s.plate.text||'UNREADABLE'} (${s.plate.age_s}S AGO)`:'NONE (PC OFFLINE OR NOT RECOGNIZED YET)';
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
$('mp').onclick=()=>act('/api/mock/plate?text='+encodeURIComponent($('mt').value||'51A-12345')+'&conf=0.93&slot='+$('mslot').value);
poll();setInterval(poll,1000);
</script></body></html>)HTML";
