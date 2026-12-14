/* No network, analytics or remote assets. BLE writes are serialized. */
(()=>{'use strict';
const P=window.ButterflyProtocol,$=id=>document.getElementById(id);
let device,gatt,rx,tx,debugChar,connected=false,nonce=0,seq=0,lastTelemetry=0,info=null,dbg=null;
let debugLog=[];
let debugAssembler=new window.ButterflyAnalysis.Assembler();
let debugTrial=0,lastDebugState=0,lastDebugFault=0,lastRender=0,lastTelemetryState=0;
const DEBUG_KEY='butterfly-debug-v2';
try{const old=JSON.parse(localStorage.getItem(DEBUG_KEY)||'null');
  if(old?.version===2&&Array.isArray(old.rows)){debugLog=old.rows.slice(-6000);debugTrial=Math.max(0,...debugLog.map(d=>Number(d.trial)||0));}
}catch(_){}
let holding=false,armed=false,armTimer=0,throttle=0,roll=0,pitch=0,throttlePointer=null,stickPointer=null;
let busy=false,pendingControl=null,priority=[],nativeWrite=null,connectTimer=0;
const native=!!window.NativeBLE;
const stateNames=['已锁定','可解锁','运行中','保护停机','校准中'];
function message(s,error=false){$('message').textContent=s;$('message').classList.toggle('error',error);}
function persistDebug(){
  try{localStorage.setItem(DEBUG_KEY,JSON.stringify({version:2,rows:debugLog}));}
  catch(_){$('diagQuality').textContent='本机保存失败，请导出 CSV';}
}
function appendDebug(d){debugLog.push(d);if(debugLog.length>6000)debugLog.shift();}
function recordEvent(fault,source){
  if(!debugLog.length)return;
  const last=debugLog[debugLog.length-1];
  if(last.kind==='event'&&last.fault===fault&&last.trial===debugTrial)return;
  appendDebug({kind:'event',trial:debugTrial,time:Date.now(),session:nonce||last.session,timestamp:null,context:$('testContext').value,state:3,fault,source});
}
function renderAnalysis(){
  const result=window.ButterflyAnalysis.analyze(debugLog);
  $('diagTitle').textContent=result.title;
  $('diagQuality').textContent=result.quality;
  $('diagExplain').textContent=result.findings[0]?.text||'连接后记录运动数据。停机后可查看可能原因与证据。';
  $('diagFindings').innerHTML=result.findings.map(f=>`<article class="finding"><small>${f.level}</small><h3>${f.title}</h3><p>${f.text}</p><p class="evidence">证据：${f.evidence}</p></article>`).join('');
  $('debugPlot').innerHTML=window.ButterflyAnalysis.plot(debugLog);
}
function updateDebug(d){
  dbg=d;
  $('metricRollRate').textContent=`${d.rollRate.toFixed(1)}°/s`;
  $('metricForce').textContent=`${d.verticalSpecific.toFixed(2)} g`;
  $('metricVibration').textContent=`${d.vibrationRms.toFixed(3)} g`;
  $('metricMix').textContent=`${d.mix.toFixed(1)}°`;
  $('logCount').textContent=`已记录 ${debugLog.length} 点`;
  if(performance.now()-lastRender>1000){lastRender=performance.now();renderAnalysis();}
}
function exportDebug(){
  if(holding||info?.state===2){message('请先停机，再导出记录');return;}
  if(!debugLog.length){message('还没有调试数据，请先连接并运行台架测试');return;}
  const filename=`butterfly-flight-${Date.now()}.csv`,csv=window.ButterflyAnalysis.csv(debugLog);
  if(native&&window.NativeBLE.saveFile){window.NativeBLE.saveFile(filename,csv,'text/csv');return;}
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);message('已生成调试 CSV；也可用 JSON 备份在电脑离线复盘。');
}
function fresh(){return connected&&nonce!==0&&performance.now()-lastTelemetry<400;}
function ready(){return fresh()&&info?.outputs&&info?.imuReady&&info.state!==4;}
function updateControls(){
  $('calibrate').disabled=!fresh()||holding||armed||info?.state===4;
  $('assist').disabled=!fresh()||!info?.assistAllowed||holding||armed;
  $('assistLabel').textContent=info?.assistAllowed?(info?.assistActive?'已介入':'小幅阻尼'):'待台架验证';
  for(const id of ['exportDebug','exportJson','clearDebug','reviewDebug','testContext'])$(id).disabled=holding||info?.state===2;
}
function draw(){
  $('power').innerHTML=`${Math.round(throttle/10)}<small>%</small>`;
  $('throttlePad').setAttribute('aria-valuenow',Math.round(throttle/10));
  $('throttleFill').style.height=`${throttle/10}%`;
  $('throttleHandle').style.bottom=`calc(13px + ${throttle/1000} * (100% - 30px))`;
  $('throttlePad').classList.toggle('holding',holding);
  $('holdLabel').innerHTML=holding?(armed?'保持按住<br><b>上滑加力 · 松手停机</b>':'保持底部按住…<br><b>等待解锁</b>'):'在底部按住 1 秒<br><b>解锁后上滑 · 松手停机</b>';
  const radius=$('joystick').clientWidth*.30;
  $('stick').style.transform=`translate(${roll/1000*radius}px,${-pitch/1000*radius}px)`;
  $('steering').textContent=`${Math.round(roll/10)} / ${Math.round(pitch/10)}`;
  updateControls();
}
function command(op){return {op,nonce,c:{throttle,roll,pitch,deadman:holding,assist:$('assist').checked}};}
async function writeBytes(bytes){
  if(native){
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{nativeWrite=null;reject(Error('蓝牙写入超时'));},500);
      nativeWrite=ok=>{clearTimeout(timer);nativeWrite=null;ok?resolve():reject(Error('蓝牙写入失败'));};
      try{window.NativeBLE.write(Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join(''));}catch(e){clearTimeout(timer);nativeWrite=null;reject(e);}
    });
  }
  if(rx.writeValueWithResponse)await rx.writeValueWithResponse(bytes);
  else await rx.writeValue(bytes); // compatibility with earlier Bluefy versions
}
async function pump(){
  if(busy||!connected)return;
  const item=priority.shift()||pendingControl;
  if(!item)return;
  if(item===pendingControl)pendingControl=null;
  if(item.op!==3&&(item.nonce!==nonce||!fresh()))return;
  busy=true;
  try{await writeBytes(P.packet(item.op,item.nonce,++seq,item.c));}
  catch(e){message(e.message,true);disconnect();}
  finally{busy=false;if(priority.length||pendingControl)queueMicrotask(pump);}
}
function queue(item){
  if(!connected)return;
  if(item.op===1)pendingControl=item;
  else if(item.op===3){pendingControl=null;priority=[item];}
  else if(priority.length<3)priority.push(item);
  pump();
}
function stop(reason='已停机；重新操作需要再次按住解锁',send=true){
  holding=false;armed=false;clearTimeout(armTimer);throttle=roll=pitch=0;
  throttlePointer=null;stickPointer=null;pendingControl=null;priority=[];
  if(send&&connected)queue({op:3,nonce,c:{}});
  draw();if(reason)message(reason);
}
function disconnected(){
  if(connected){recordEvent(11,'phone-disconnect');persistDebug();}
  clearTimeout(connectTimer);connected=false;nonce=0;info=null;lastTelemetry=0;
  debugAssembler.reset();lastDebugState=0;lastDebugFault=0;renderAnalysis();$('logCount').textContent=`已保留 ${debugLog.length} 点`;
  if(nativeWrite)nativeWrite(false);
  stop('蓝牙未连接，舵机已锁定',false);
  $('linkStatus').textContent='未连接';$('linkStatus').classList.remove('live');
  $('connect').innerHTML='连接蝴蝶 <span>↗</span>';$('connect').disabled=false;
  $('flightState').textContent='未连接';$('roll').innerHTML='—<small>°</small>';$('pitch').innerHTML='—<small>°</small>';
  $('detail').textContent='BLE · 等待设备';
}
function disconnect(){
  stop(null,true);
  try{if(native)window.NativeBLE.disconnect();else if(device?.gatt.connected)device.gatt.disconnect();}catch(_){}
  disconnected();
}
function onTelemetry(value){
  let next;try{next=P.telemetry(value);}catch(_){return;}
  if(!connected)return;
  const oldNonce=nonce;
  nonce=next.nonce;
  if(oldNonce&&oldNonce!==nonce){stop('蓝牙会话已重建，请重新解锁');seq=0;debugAssembler.reset();debugTrial++;lastDebugState=0;}
  info=next;lastTelemetry=performance.now();
  if(next.state===2&&lastTelemetryState!==2)debugTrial++;
  lastTelemetryState=next.state;
  if(next.state===3 && (lastDebugState!==3 || lastDebugFault!==next.fault)){
    recordEvent(next.fault,'firmware-status');lastDebugFault=next.fault;persistDebug();
  }
  if(next.state!==2&&armed)stop('飞控已停机：'+next.reason,false);
  armed=holding&&next.state===2;
  if(next.state===3&&holding)stop('飞控保护：'+next.reason,false);
  if(holding&&next.state===2)message('运行中。保持按住；松手立即请求停机。');
  $('roll').innerHTML=`${next.imuReady?next.roll.toFixed(1):'—'}<small>°</small>`;
  $('pitch').innerHTML=`${next.imuReady?next.pitch.toFixed(1):'—'}<small>°</small>`;
  $('flightState').textContent=stateNames[next.state]||'未知';
  $('detail').textContent=`BLE · ${next.imuReady?'IMU 就绪':next.imuPresent?'IMU 待校准':'IMU 未识别'}`;
  if(!next.outputs)message('诊断模式：舵机输出尚未确认，当前禁止解锁。');
  else if(!holding&&next.state===4)message('校准中，请放平并静止约 3 秒…');
  else if(!holding&&next.fault)message(next.reason,next.fault!==4&&next.fault!==5);
  else if(!holding&&next.imuReady)message('准备就绪。在左侧底部按住 1 秒，再保持按住上滑。');
  draw();
}
function onDebug(value){
  let piece;try{piece=P.debug(value);}catch(_){return;}
  if(!connected||!fresh())return;
  const next=debugAssembler.push(piece,nonce);
  if(next){
    next.session=nonce;next.trial=debugTrial;next.context=$('testContext').value;
    next.kind=next.state===2?'sample':'event';
    const prev=debugLog[debugLog.length-1];
    next.receivedGapMs=prev?.timestamp!=null&&prev.session===nonce?((next.timestamp-prev.timestamp)>>>0):null;
    if(next.state===2 || (next.state===3 && (lastDebugState!==3||lastDebugFault!==next.fault)))appendDebug(next);
    const stopped=lastDebugState===2&&next.state!==2;
    lastDebugState=next.state;lastDebugFault=next.fault;updateDebug(next);
    if(stopped){persistDebug();renderAnalysis();}
  }
}
function onConnected(){
  clearTimeout(connectTimer);connected=true;nonce=0;seq=0;lastTelemetry=0;debugTrial++;debugAssembler.reset();lastDebugState=0;lastDebugFault=0;lastTelemetryState=0;
  $('linkStatus').textContent='已连接';$('linkStatus').classList.add('live');
  $('connect').textContent='断开连接';$('connect').disabled=false;
  message('蓝牙已连接，等待飞控状态…');updateControls();
}
async function connect(){
  if(connected){disconnect();return;}
  $('connect').disabled=true;message('请选择 Butterfly-BLE-v1…');
  connectTimer=setTimeout(()=>{disconnect();message('连接超时，请确认飞控已供电、靠近手机，再重试',true);},15000);
  if(native){window.NativeBLE.connect();return;}
  if(!navigator.bluetooth){clearTimeout(connectTimer);$('connect').disabled=false;message('此浏览器没有网页蓝牙。安卓请使用 APK / Chrome，iPhone 请使用 Bluefy。',true);return;}
  try{
    device=await navigator.bluetooth.requestDevice({filters:[{services:[P.SERVICE]}]});
    device.addEventListener('gattserverdisconnected',disconnected);
    gatt=await device.gatt.connect();
    const service=await gatt.getPrimaryService(P.SERVICE);
    rx=await service.getCharacteristic(P.RX);tx=await service.getCharacteristic(P.TX);debugChar=await service.getCharacteristic(P.DBG);
    await tx.startNotifications();tx.addEventListener('characteristicvaluechanged',e=>onTelemetry(e.target.value));
    await debugChar.startNotifications();debugChar.addEventListener('characteristicvaluechanged',e=>onDebug(e.target.value));
    onConnected();onTelemetry(await tx.readValue());
  }catch(e){disconnect();message('连接未完成：'+e.message,true);}
}
window.onNativeConnected=onConnected;
window.onNativeDisconnected=disconnected;
window.onNativeError=s=>{disconnect();message(s,true);};
window.onNativeWrite=ok=>{if(nativeWrite)nativeWrite(ok);};
window.onNativeTelemetry=hex=>{if(/^[0-9a-f]{40}$/i.test(hex))onTelemetry(Uint8Array.from(hex.match(/../g),s=>parseInt(s,16)));};
window.onNativeDebug=hex=>{if(/^[0-9a-f]{40}$/i.test(hex))onDebug(Uint8Array.from(hex.match(/../g),s=>parseInt(s,16)));};
window.onNativePause=()=>{stop('已离开遥控界面，停止运行');};
window.onNativeExport=s=>message(s);
$('connect').addEventListener('click',connect);
$('stop').addEventListener('click',()=>stop('急停已发送；再次运行须重新解锁'));
$('exportDebug').addEventListener('click',exportDebug);
$('exportJson').addEventListener('click',()=>{
  const text=JSON.stringify({version:2,rows:debugLog},null,2),filename=`butterfly-flight-${Date.now()}.json`;
  if(native&&window.NativeBLE.saveFile){window.NativeBLE.saveFile(filename,text,'application/json');return;}
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{type:'application/json'}));a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);message('已生成 JSON 记录备份。');
});
$('reviewDebug').addEventListener('click',()=>{renderAnalysis();message(debugLog.length>=10?'已根据本次窗口完成复盘':'记录还太短，至少保留 10 个调试点');});
$('clearDebug').addEventListener('click',()=>{debugLog=[];dbg=null;debugAssembler.reset();persistDebug();renderAnalysis();$('logCount').textContent='已记录 0 点';message('调试记录已清空');});
$('testContext').addEventListener('change',renderAnalysis);
$('calibrate').addEventListener('click',()=>{
  if(!fresh()||holding||armed)return;
  stop(null,false);queue({op:4,nonce,c:{}});message('请求校准，请放平并静止约 3 秒…');
});
const pad=$('throttlePad');
pad.addEventListener('pointerdown',e=>{
  if(throttlePointer!==null)return;
  e.preventDefault();
  if(!ready()){message(!info?.outputs?'请先核实引脚并启用舵机输出':!info?.imuReady?'请先让 IMU 静止校准成功':'等待飞控状态',true);return;}
  const rect=pad.getBoundingClientRect();
  if(e.clientY<rect.bottom-rect.height*.22){message('请从左侧运行区底部开始按住',true);return;}
  throttlePointer=e.pointerId;pad.setPointerCapture(e.pointerId);holding=true;throttle=roll=pitch=0;
  queue(command(1));draw();
  armTimer=setTimeout(()=>{
    if(!holding||!ready()||throttle||roll||pitch){stop('解锁取消：保持零力度与方向归中');return;}
    // A fresh neutral control is sent before an explicit ARM, never on reconnect.
    pendingControl=null;queue(command(1));queue(command(2));message('正在解锁，保持按住…');
  },1000);
});
pad.addEventListener('pointermove',e=>{
  if(e.pointerId!==throttlePointer)return;e.preventDefault();
  const r=pad.getBoundingClientRect();let fraction=Math.max(0,Math.min(1,(r.bottom-e.clientY-22)/(r.height-44)));
  if(!armed){if(fraction>.2)stop('解锁前请保持手指在底部');return;}
  throttle=Math.round(fraction*1000);queue(command(1));draw();
});
['pointerup','pointercancel','lostpointercapture'].forEach(name=>pad.addEventListener(name,e=>{if(e.pointerId===throttlePointer)stop('已松手，停止扑翼');}));
const joy=$('joystick');
function steer(e){
  const r=joy.getBoundingClientRect(),radius=r.width*.30;
  let x=(e.clientX-r.left-r.width/2)/radius,y=-(e.clientY-r.top-r.height/2)/radius;
  const n=Math.hypot(x,y);if(n>1){x/=n;y/=n;}
  roll=Math.round(x*1000);pitch=Math.round(y*1000);if(holding&&armed)queue(command(1));draw();
}
joy.addEventListener('pointerdown',e=>{if(stickPointer!==null||!armed)return;e.preventDefault();stickPointer=e.pointerId;joy.setPointerCapture(e.pointerId);steer(e);});
joy.addEventListener('pointermove',e=>{if(e.pointerId===stickPointer){e.preventDefault();steer(e);}});
['pointerup','pointercancel','lostpointercapture'].forEach(name=>joy.addEventListener(name,e=>{if(e.pointerId===stickPointer){stickPointer=null;roll=pitch=0;if(holding)queue(command(1));draw();}}));
setInterval(()=>{
  if(connected&&lastTelemetry&&performance.now()-lastTelemetry>400){
    if(holding)stop('状态反馈超时，已停机');
    $('linkStatus').textContent='反馈超时';updateControls();
  }
  if(holding&&fresh())queue(command(1));
},50);
document.addEventListener('visibilitychange',()=>{if(document.hidden)disconnect();});
window.addEventListener('pagehide',()=>{disconnect();persistDebug();});
window.addEventListener('blur',()=>{if(holding)stop('界面失去焦点，已停机');});
window.addEventListener('keydown',e=>{if(e.code==='Escape'||e.code==='Space'){e.preventDefault();stop('快捷急停已发送');}});
draw();renderAnalysis();$('logCount').textContent=`已保留 ${debugLog.length} 点`;
})();
