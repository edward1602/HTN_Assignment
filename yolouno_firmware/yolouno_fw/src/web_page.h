#pragma once
#include <pgmspace.h>
// Trang web local (nhung trong firmware). Khong phu thuoc mang ngoai/CDN.
// Bang "Gia lap" chi hien khi firmware duoc build voi ENABLE_MOCK (status.mock = true).
static const char INDEX_HTML[] PROGMEM = R"HTML(<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bai do xe - YoloUNO</title>
<style>
:root{--bg:#eef1ec;--ink:#1d2a24;--mut:#5d6b63;--line:#c9d1c8;--panel:#fafbf8;
--free:#1f8a4c;--occ:#b3382c;--unk:#b9851a;--bar:#2b3a33}
@media(prefers-color-scheme:dark){:root{--bg:#161c18;--ink:#e6ece7;--mut:#93a39a;--line:#2f3b34;--panel:#1d2520;
--free:#4cc07a;--occ:#e0685b;--unk:#e0ae43;--bar:#e6ece7}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 system-ui,"Segoe UI",sans-serif}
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
<h1>Bai do xe thong minh</h1><p class="sub">Webserver local tren YoloUNO - chay doc lap voi PC</p>
<div class="warn" id="w1"></div>
<div class="big"><span class="n" id="free">-</span><span class="t">o trong tren 3 &middot; De xuat: <b id="sg">-</b></span></div>
<div class="lot" id="lot"></div>
<dl>
<dt>Cong</dt><dd id="gate">-</dd>
<dt>Che do</dt><dd id="mode">-</dd>
<dt>Con nhan duoc</dt><dd id="avail">-</dd>
<dt>Xe da vao, cho snapshot</dt><dd id="pend">-</dd>
<dt>Cam bien F_IN / F_OUT</dt><dd id="fio">-</dd>
<dt>Bien so gan nhat</dt><dd id="plate">-</dd>
<dt>Du lieu Sensor</dt><dd id="age">-</dd>
</dl>
<div class="row">
<button id="bo">Mo cong</button><button id="bc" class="alt">Dong cong</button>
<button id="bf" class="alt">Mo cong (ghi de het cho)</button><button id="bm" class="alt">Doi che do</button>
</div><div id="msg" role="status" aria-live="polite"></div>

<section id="mock" aria-label="Gia lap du lieu">
<h2>Gia lap (MOCK) - chi co o ban test</h2>
<p>Bom snapshot/bien so gia vao cung duong xu ly voi du lieu that.</p>
<div class="row">
<label>P1 <select id="m1"><option value="0">Trong</option><option value="1">Co xe</option><option value="2">Chua ro</option></select></label>
<label>P2 <select id="m2"><option value="0">Trong</option><option value="1">Co xe</option><option value="2">Chua ro</option></select></label>
<label>P3 <select id="m3"><option value="0">Trong</option><option value="1">Co xe</option><option value="2">Chua ro</option></select></label>
</div>
<div class="row">
<button id="ms">Gui snapshot ngay</button>
<label><input type="checkbox" id="ma" checked> Tu dong gui moi 5 s</label>
<button id="mp" class="alt">Gui bien so mau</button>
</div></section>
</main><script>
const $=i=>document.getElementById(i);let cur={};
const VN={FREE:'Trong',OCCUPIED:'Co xe',UNKNOWN:'Chua ro'};
async function poll(){try{const r=await fetch('/api/status');const s=await r.json();cur=s;
$('free').textContent=s.free;$('sg').textContent=s.suggested?('P'+s.suggested):'khong co';
$('lot').innerHTML=s.slots.map((x,i)=>`<div class="slot ${x}"><b>P${i+1}</b><div class="dot"></div><div class="st">${VN[x]} ${s.conf[i]?('('+s.conf[i]+'%)'):''}</div></div>`).join('');
$('gate').textContent=s.gate+' ('+s.servo+')'+(s.denied?' - het cho, xe dang cho':'');
$('mode').textContent=s.mode==='AUTO'?'Tu dong':'Thu cong (can lenh)';
$('avail').textContent=s.available;$('pend').textContent=s.pending;
$('fio').textContent=(s.f_in?'co xe':'trong')+' / '+(s.f_out?'co xe':'trong')+((s.f_in_fault||s.f_out_fault)?' - LOI cam bien':'');
$('plate').textContent=s.plate?`${s.plate.text||'khong doc duoc'} (${s.plate.age_s}s truoc)`:'chua co (PC offline hoac chua nhan dang)';
$('age').textContent=s.data_age_s!==undefined?(s.data_age_s+' giay truoc'):'chua nhan';
$('mock').style.display=s.mock?'block':'none';
const w=[];if(!s.sensor_online)w.push('Mat ket noi Sensor - cac o co the dang hien thi "Chua ro".');
if(!s.pc_online)w.push('PC offline - khong co nhan dien bien so / CoreIOT.');
$('w1').style.display=w.length?'block':'none';$('w1').textContent=w.join(' ');
}catch(e){$('w1').style.display='block';$('w1').textContent='Khong ket noi duoc YoloUNO.'}}
async function act(url){try{const r=await fetch(url,{method:'POST'});const j=await r.json();
$('msg').textContent='Ket qua: '+j.result+(j.gate?' - cong: '+j.gate:'');poll()}catch(e){$('msg').textContent='Gui lenh that bai.'}}
$('bo').onclick=()=>act('/api/gate?cmd=open');
$('bc').onclick=()=>act('/api/gate?cmd=close');
$('bf').onclick=()=>{if(confirm('Mo cong du khong con cho trong?'))act('/api/gate?cmd=open&force=1')};
$('bm').onclick=()=>act('/api/mode?m='+(cur.mode==='AUTO'?'manual':'auto'));
$('ms').onclick=()=>act('/api/mock/slots?s='+[$('m1').value,$('m2').value,$('m3').value].join(','));
$('ma').onchange=()=>act('/api/mock/auto?on='+($('ma').checked?1:0));
$('mp').onclick=()=>act('/api/mock/plate?text=51A-12345&conf=0.93');
poll();setInterval(poll,1000);
</script></body></html>)HTML";
