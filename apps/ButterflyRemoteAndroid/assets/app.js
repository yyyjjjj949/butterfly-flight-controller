'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const native = typeof window.Pilot !== 'undefined';
  const defaults = {limit:140, rate:0.60, expo:0.30, reverseRoll:false, reversePitch:false};
  let config = {...defaults}, savedConfig = {...defaults};
  const cleanConfig = x => ({limit:Math.max(110,Math.min(200,Number(x.limit)||140)), rate:Math.max(.1,Math.min(1,Number(x.rate)||.6)), expo:Math.max(0,Math.min(.8,Number(x.expo)||0)), reverseRoll:x.reverseRoll===true, reversePitch:x.reversePitch===true});
  try { config = cleanConfig(JSON.parse(localStorage.getItem('butterfly.pilot.settings.v1') || JSON.stringify(defaults))); savedConfig = {...config}; } catch (_) {}
  let state = {stage:'idle', ready:false, armed:false, ackCount:0, battery:null, telemetryAgeMs:null, rawStatus:'', leftTrim:0, rightTrim:0, stopReason:'', throttleLimit:config.limit};
  let actual = {...state}, demo = false, throttle = 0, amplitude = 100, roll = 100, pitch = 100;
  let lastFrame = '', flightStarted = 0, flightElapsed = 0, hold = null, holdStart = 0, holdRAF = 0;
  let throttlePointer = null, stickPointer = null, settingsDirty = false;
  let toastTimer, saveTimer, lastLogPaint = 0, lastInputSent = 0;
  let log = [], devices = new Map();
  try { const stored = JSON.parse(localStorage.getItem('butterfly.pilot.log.v1') || '[]'); if (Array.isArray(stored)) log = stored.filter(x=>x && typeof x.t==='string').slice(-6000); } catch (_) {}
  const signed = x => (x>0?'+':'')+x;
  function tell(text) { $('toast').textContent = text; $('toast').classList.add('visible'); clearTimeout(toastTimer); toastTimer = setTimeout(()=>$('toast').classList.remove('visible'),3500); }
  function invoke(method,...args) { if (!demo && native) { try { window.Pilot[method](...args); } catch (_) { tell('原生蓝牙接口未就绪，请重新打开应用。'); } } }
  function persistLog() { if(saveTimer)return; saveTimer = setTimeout(()=>{saveTimer=null;try{localStorage.setItem('butterfly.pilot.log.v1',JSON.stringify(log));}catch(_){try{localStorage.setItem('butterfly.pilot.log.v1',JSON.stringify(log.slice(-1000)));}catch(__){}}},750); }
  function record(type,note,frame='') {
    log.push({t:new Date().toISOString(),mode:demo?'demo':'device',type,note,frame,battery:state.battery});
    if(log.length>6000) log.splice(0,log.length-6000);
    persistLog(); $('record-count').textContent=log.length;
    if(!$('page-log').hidden && Date.now()-lastLogPaint>400) paintLog();
  }
  function cell(text,cls='') { const s=document.createElement('span');s.textContent=text;if(cls)s.className=cls;return s; }
  function paintLog() {
    lastLogPaint=Date.now();$('record-count').textContent=log.length;
    const frag=document.createDocumentFragment();
    log.slice(-100).reverse().forEach(r=>{const row=document.createElement('div');row.className='log-row';
      const f=r.frame||''; const th=f?Math.round(Number(f.slice(3,6))/2)+'%':'—'; const rp=f?signed(Number(f.slice(6,9))-100)+' / '+signed(Number(f.slice(9,12))-100):'—';
      row.append(cell(new Date(r.t).toLocaleTimeString('zh-CN',{hour12:false})),cell((r.mode==='demo'?'演示·':'')+r.type,'tag'),cell(th),cell(rp),cell(r.note||'—'));frag.append(row);
    });
    if(!log.length){const p=document.createElement('p');p.className='empty-record';p.textContent='等待第一条连接或操控记录。';frag.append(p);}
    $('records').replaceChildren(frag);
  }
  function clearInputs() { throttle=0;amplitude=100;roll=pitch=100;throttlePointer=stickPointer=null;cancelHold();paintInputs(); }
  function fitStick(){const wrap=document.querySelector('.joystick-wrap').getBoundingClientRect();const size=Math.max(54,Math.min(wrap.width*.83,wrap.height-24,230));$('joystick').style.width=size+'px';$('joystick').style.height=size+'px';}
  if(typeof ResizeObserver!=='undefined')new ResizeObserver(fitStick).observe(document.querySelector('.joystick-wrap'));window.addEventListener('resize',fitStick);
  function paintInputs() {
    const cap=config.limit/2;const frac=throttle/config.limit;
    $('throttle-value').textContent=Math.round(throttle/2);$('throttle-fill').style.height=(frac*100)+'%';$('throttle-thumb').style.bottom=(frac*100)+'%';
    $('throttle-track').setAttribute('aria-valuenow',Math.round(throttle/2));$('throttle-track').setAttribute('aria-valuemax',cap);
    $('limit-label').textContent=cap;const marks=document.querySelectorAll('.throttle-scale span');marks[1].style.top=(100-100/cap*50)+'%';marks[2].style.top=(100-100/cap*10)+'%';document.querySelector('.start-mark').style.top=(100-100/cap*50)+'%';
    $('amplitude').value=amplitude/2;$('amplitude-value').textContent=Math.round(amplitude/2);
    $('stick-thumb').style.left=(50+(roll-100)*.33)+'%';$('stick-thumb').style.top=(50-(pitch-100)*.33)+'%';
    $('roll-readout').textContent=signed(roll-100);$('pitch-readout').textContent=signed(pitch-100);
    $('butterfly').style.transform='rotate('+((roll-100)*.12)+'deg) scaleY('+(1-Math.abs(pitch-100)*.0015)+')';
    $('cap-readout').textContent=cap+'%';$('rate-value').textContent=Math.round(config.rate*100);
    $('amplitude').disabled=!state.armed;
  }
  function controls() { if(!demo)invoke('controls',throttle,amplitude,roll,pitch);lastInputSent=performance.now(); }
  function stop(reason='手动急停') {
    clearInputs();controls();
    if(demo){applyState({...state,armed:false,stopReason:reason});record('停止',reason);}
    else invoke('stop');
    tell(reason+'，油门已归零。');
  }
  function setSettingsInputs() { $('setting-cap').value=config.limit/2;$('setting-rate').value=config.rate*100;$('setting-expo').value=config.expo*100;$('reverse-roll').checked=config.reverseRoll;$('reverse-pitch').checked=config.reversePitch;settingsLabels(); }
  function settingsLabels(){for(const [id,suffix] of [['setting-cap','%'],['setting-rate','%'],['setting-expo','%']])$(id+'-value').textContent=$(id).value+suffix;}
  function applyState(next) {
    const prior=state;state={...state,...next};
    if((prior.armed&&!state.armed)||(prior.ready&&!state.ready)||(!prior.ready&&state.ready)) clearInputs();
    if(!prior.armed&&state.armed){flightStarted=Date.now();flightElapsed=0;selectTab('fly');record('解锁','油门归零后解锁');}
    if(prior.armed&&!state.armed){flightElapsed=Date.now()-flightStarted;flightStarted=0;}
    if(!prior.ready&&state.ready)record('连接',demo?'演示连接':(state.name||'Kang_Butterfly'));
    if(prior.ready&&!state.ready)record('断开','遥控已锁定');
    render();
  }
  function render() {
    document.body.classList.toggle('armed',state.armed);document.body.classList.toggle('demo',demo);
    $('demo-banner').hidden=!demo;$('demo-button').hidden=demo;$('demo-button').disabled=state.stage!=='idle';
    const pending=['scanning','connecting','subscribing'].includes(state.stage);
    document.querySelector('.connection').className='connection'+(state.ready?' connected':pending?' pending':'');
    $('link-label').textContent=demo?'演示模式':state.ready?'蓝牙已连接':({scanning:'扫描中',connecting:'连接中',subscribing:'核对协议'}[state.stage]||'未连接');
    $('connect-button-label').textContent=state.ready?'连接管理':'连接蝴蝶';
    const stale=state.telemetryAgeMs!==null&&state.telemetryAgeMs>5000;
    $('battery').replaceChildren(document.createTextNode(state.battery===null?'—':Math.round(state.battery)),Object.assign(document.createElement('small'),{textContent:'%'}));
    $('battery-note').textContent=demo?'演示数据':state.battery===null?'等待飞控回传':stale?'回传已超过 5 秒':'飞控原始回传';
    $('packets').textContent=state.ackCount||0;$('ack-note').textContent=demo?'模拟确认':state.ackAgeMs==null?'连接后发送':Math.round(state.ackAgeMs)+' ms 前确认';
    $('raw-status').textContent=state.rawStatus||'尚无飞控回传';
    $('left-trim').textContent=signed(state.leftTrim||0);$('right-trim').textContent=signed(state.rightTrim||0);
    $('arm-button').disabled=!state.ready;$('arm-label').textContent=state.armed?'停止并锁定':'长按解锁遥控';
    $('disconnect-button').hidden=!state.ready||demo;
    document.querySelectorAll('[data-trim]').forEach(b=>b.disabled=!state.ready||state.armed);
    document.querySelectorAll('#page-settings input,#save-settings,#export-log,#clear-log').forEach(el=>el.disabled=state.armed);
    let title='等待连接', hint='连接蝴蝶，让每次扑翼更从容。', kicker='READY WHEN YOU ARE', footer='先连接，再解锁；油门低于 10% 停止扑翼。';
    if(pending){title={scanning:'寻找蝴蝶',connecting:'建立连接',subscribing:'核对飞控协议'}[state.stage];hint='完成蓝牙连接后，遥控保持锁定。';}
    if(state.ready){title=state.armed?'遥控已解锁':'已连接 · 已锁定';kicker=state.armed?'PILOT IN CONTROL':'CONNECTED / LOCKED';hint=state.armed?'轻推油门；方向摇杆松手回中。':'油门归零，长按解锁后再开始操控。';footer=state.armed?'油门超过 50% 起扑；低于 10% 停扑。':'连接完成，当前持续发送零油门。';}
    if(demo){kicker='INTERFACE DEMO / NO AIRCRAFT';hint=state.armed?'当前仅模拟操控，没有向蝴蝶发送指令。':'长按解锁，体验离线演示。';footer='演示数据，不与真实蝴蝶通信。';}
    $('flight-state').textContent=title;$('state-hint').textContent=hint;$('state-kicker').textContent=kicker;$('footer-message').textContent=footer;
    paintInputs();
  }
  function selectTab(name){if(state.armed&&name!=='fly'){tell('请先收油并锁定遥控，再切换功能页。');return;}document.querySelectorAll('[data-tab]').forEach(b=>{const on=b.dataset.tab===name;b.classList.toggle('selected',on);b.setAttribute('aria-selected',on);});for(const n of ['fly','trim','log','settings'])$('page-'+n).hidden=n!==name;if(name==='log')paintLog();}
  function cancelHold(){clearTimeout(hold);hold=null;holdStart=0;cancelAnimationFrame(holdRAF);$('hold-progress').style.width='0';}
  function startHold(e){if(e)e.preventDefault();if(!state.ready)return;if(state.armed){stop('停止并锁定');return;}if(throttle!==0){tell('请先将油门收至零。');return;}cancelHold();holdStart=performance.now();
    const animate=()=>{if(!holdStart)return;$('hold-progress').style.width=Math.min(100,(performance.now()-holdStart)/7)+'%';holdRAF=requestAnimationFrame(animate);};animate();
    hold=setTimeout(()=>{cancelHold();controls();if(demo)applyState({...state,armed:true,stopReason:''});else invoke('arm');},700);
  }
  function updateThrottle(e){const rect=$('throttle-track').getBoundingClientRect();throttle=Math.round(Math.max(0,Math.min(1,(rect.bottom-e.clientY)/rect.height))*config.limit);paintInputs();controls();}
  $('throttle-track').addEventListener('pointerdown',e=>{if(!state.armed){tell('请先长按解锁遥控。');return;}if(throttlePointer!==null)return;e.preventDefault();throttlePointer=e.pointerId;e.currentTarget.setPointerCapture(e.pointerId);updateThrottle(e);});
  $('throttle-track').addEventListener('pointermove',e=>{if(e.pointerId===throttlePointer&&state.armed){e.preventDefault();updateThrottle(e);}});
  $('throttle-track').addEventListener('pointerup',e=>{if(e.pointerId===throttlePointer)throttlePointer=null;});
  $('throttle-track').addEventListener('pointercancel',e=>{if(e.pointerId===throttlePointer){throttlePointer=null;stop('触摸被系统中断');}});
  $('throttle-track').addEventListener('lostpointercapture',()=>{throttlePointer=null;});
  $('throttle-track').addEventListener('keydown',e=>{if(!state.armed)return;if(['ArrowUp','ArrowDown','Home','End'].includes(e.key)){e.preventDefault();throttle=e.key==='Home'?0:e.key==='End'?config.limit:Math.max(0,Math.min(config.limit,throttle+(e.key==='ArrowUp'?2:-2)));paintInputs();controls();}});
  function moveStick(e){const r=$('joystick').getBoundingClientRect();let x=(e.clientX-(r.left+r.width/2))/(r.width*.42), y=((r.top+r.height/2)-e.clientY)/(r.height*.42);const m=Math.hypot(x,y);if(m>1){x/=m;y/=m;}roll=100+Math.round(x*100);pitch=100+Math.round(y*100);paintInputs();controls();}
  function centerStick(){stickPointer=null;roll=pitch=100;paintInputs();controls();}
  $('joystick').addEventListener('pointerdown',e=>{if(!state.armed){tell('请先长按解锁遥控。');return;}if(stickPointer!==null)return;e.preventDefault();stickPointer=e.pointerId;e.currentTarget.setPointerCapture(e.pointerId);moveStick(e);});
  $('joystick').addEventListener('pointermove',e=>{if(e.pointerId===stickPointer&&state.armed){e.preventDefault();moveStick(e);}});
  for(const event of ['pointerup','pointercancel'])$('joystick').addEventListener(event,e=>{if(e.pointerId===stickPointer)centerStick();});
  $('joystick').addEventListener('lostpointercapture',()=>{if(stickPointer!==null)centerStick();});
  const keysDown=new Set();
  $('joystick').addEventListener('keydown',e=>{if(!state.armed||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;e.preventDefault();keysDown.add(e.key);roll=100+(keysDown.has('ArrowRight')?65:0)-(keysDown.has('ArrowLeft')?65:0);pitch=100+(keysDown.has('ArrowUp')?65:0)-(keysDown.has('ArrowDown')?65:0);paintInputs();controls();});
  $('joystick').addEventListener('keyup',e=>{if(keysDown.delete(e.key)){centerStick();keysDown.clear();}});
  $('joystick').addEventListener('blur',()=>{if(keysDown.size){keysDown.clear();centerStick();}});
  $('amplitude').addEventListener('input',()=>{if(!state.armed)return;amplitude=Number($('amplitude').value)*2;paintInputs();controls();});
  $('arm-button').addEventListener('pointerdown',e=>{e.currentTarget.setPointerCapture(e.pointerId);startHold(e);});
  for(const event of ['pointerup','pointercancel','lostpointercapture'])$('arm-button').addEventListener(event,cancelHold);
  $('arm-button').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.repeat)startHold(e);});$('arm-button').addEventListener('keyup',cancelHold);
  $('stop-button').addEventListener('pointerdown',e=>{e.preventDefault();stop();});$('stop-button').addEventListener('click',e=>{if(e.detail===0)stop();});
  document.addEventListener('keydown',e=>{if(e.code==='Space'||e.key==='Escape'){e.preventDefault();stop();if(!$('device-sheet').hidden)$('device-sheet').hidden=true;}});
  window.addEventListener('blur',()=>{cancelHold();keysDown.clear();if(state.armed)stop('界面失去焦点');});
  document.addEventListener('visibilitychange',()=>{if(document.hidden){cancelHold();if(state.armed)stop('应用转入后台');}});
  document.querySelectorAll('[data-tab]').forEach(b=>b.addEventListener('click',()=>selectTab(b.dataset.tab)));
  document.querySelectorAll('[data-trim]').forEach(b=>b.addEventListener('click',()=>{if(!state.ready||state.armed)return;const index=Number(b.dataset.trim);if(demo){const left=state.leftTrim+(index<2?(index===0?1:-1):0),right=state.rightTrim+(index>1?(index===2?1:-1):0);applyState({...state,leftTrim:left,rightTrim:right});record('微调','模拟'+(index<2?'左':'右')+'翼'+(index%2===0?'+1':'-1'));}else invoke('trim',index);}));
  for(const id of ['setting-cap','setting-rate','setting-expo'])$(id).addEventListener('input',()=>{settingsDirty=true;settingsLabels();});
  $('save-settings').addEventListener('click',()=>{if(state.armed)return;config=cleanConfig({limit:Number($('setting-cap').value)*2,rate:Number($('setting-rate').value)/100,expo:Number($('setting-expo').value)/100,reverseRoll:$('reverse-roll').checked,reversePitch:$('reverse-pitch').checked});settingsDirty=false;clearInputs();
    if(demo)tell('演示参数已应用，不改变真实遥控设置。');else{savedConfig={...config};try{localStorage.setItem('butterfly.pilot.settings.v1',JSON.stringify(config));}catch(_){tell('设置可用于本次操作，但未保存到本机。');}invoke('configure',JSON.stringify(config));if(!native)tell('设置已保存在此浏览器；连接蝴蝶请使用安卓安装包。');}
    record('设置',JSON.stringify(config));render();});
  function paintDevices(){const frag=document.createDocumentFragment();for(const d of [...devices.values()].sort((a,b)=>b.rssi-a.rssi)){const row=document.createElement('button');row.className='device-row';const label=document.createElement('span');const name=document.createElement('strong');name.textContent=d.name;const addr=document.createElement('small');addr.textContent=d.address;label.append(name,addr);row.append(label,cell(d.rssi+' dBm ↗'));row.addEventListener('click',()=>{invoke('connect',d.address);$('device-sheet').hidden=true;});frag.append(row);}if(!devices.size){const blank=document.createElement('div');blank.className='device-empty';blank.textContent='扫描中，请将手机靠近已供电的蝴蝶。';frag.append(blank);}$('device-list').replaceChildren(frag);}
  function scan(all){if(demo){tell('演示模式不扫描真实设备。');return;}if(!native){tell('真实蓝牙连接需安装安卓 APK；此页面可试用界面。');return;}devices.clear();paintDevices();invoke('scan',all);}
  $('connect-button').addEventListener('click',()=>{if(state.armed){tell('请先收油并锁定遥控，再管理蓝牙。');return;}if(demo){tell('请先退出演示，再连接真实蝴蝶。');return;}$('device-sheet').hidden=false;$('disconnect-button').hidden=!state.ready;$('scan-description').textContent=state.ready?'已连接 '+state.name+'。信号 '+(state.rssi==null?'未知':state.rssi+' dBm（扫描时）'):'请给蝴蝶供电，并关闭其他手机上的蓝牙连接。';$('scan-button').disabled=state.ready;$('scan-all').disabled=state.ready;if(!state.ready)scan(false);});
  $('close-sheet').addEventListener('click',()=>$('device-sheet').hidden=true);$('device-sheet').addEventListener('click',e=>{if(e.target===$('device-sheet'))$('device-sheet').hidden=true;});
  $('scan-button').addEventListener('click',()=>scan(false));$('scan-all').addEventListener('click',()=>scan(true));$('disconnect-button').addEventListener('click',()=>{clearInputs();invoke('disconnect');$('device-sheet').hidden=true;});
  $('demo-button').addEventListener('click',()=>{if(state.ready||state.stage!=='idle'){tell('请先断开真实设备，再试用演示。');return;}demo=true;clearInputs();applyState({stage:'ready',ready:true,armed:false,name:'演示蝴蝶',ackCount:0,battery:86,rawStatus:'86%,0.0,0.0,0.0',leftTrim:0,rightTrim:0,telemetryAgeMs:0,ackAgeMs:0});selectTab('fly');tell('已进入演示，没有连接真实蝴蝶。');});
  function exitDemo(){clearInputs();applyState({...state,ready:false,armed:false,stage:'idle',battery:null,rawStatus:'',ackCount:0});demo=false;config={...savedConfig};setSettingsInputs();state={...actual};render();invoke('ready');}
  $('exit-demo').addEventListener('click',exitDemo);
  $('clear-log').addEventListener('click',()=>{if(state.armed)return;log=[];persistLog();paintLog();tell('本机操控记录已清空。');});
  $('export-log').addEventListener('click',()=>{if(state.armed)return;const quote=v=>'"'+String(v==null?'':v).replace(/"/g,'""')+'"';const rows=[['timestamp','mode','type','throttle_raw','amplitude_raw','roll_raw','pitch_raw','battery_percent','frame_ascii','note']];for(const r of log){const f=r.frame||'';rows.push([r.t,r.mode,r.type,f?f.slice(3,6):'',f?f.slice(0,3):'',f?f.slice(6,9):'',f?f.slice(9,12):'',r.battery,f,r.note]);}const csv='\ufeff'+rows.map(r=>r.map(quote).join(',')).join('\r\n');const name='butterfly-'+Date.now()+'.csv';if(native)window.Pilot.saveFile(name,csv);else{const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),3000);} });
  function shaped(value,reverse){const x=(value-100)/100;return Math.max(0,Math.min(200,100+Math.round(((1-config.expo)*x+config.expo*x*x*x)*config.rate*(reverse?-100:100))));}
  const pad=n=>String(n).padStart(3,'0');
  window.onPilotEvent=event=>{
    if(!event||!event.data)return;const d=event.data;
    if(event.type==='snapshot'){actual={...actual,...d};if(!demo)applyState(d);return;}
    if(demo)return;
    if(event.type==='device'){devices.set(d.address,d);paintDevices();}
    else if(event.type==='ack'){lastFrame=d.frame;record('指令','蓝牙写入已确认',d.frame);}
    else if(event.type==='stopped'){clearInputs();applyState({...state,armed:false,stopReason:d.message});record('停止',d.message);}
    else if(event.type==='disconnected'){clearInputs();applyState({...state,armed:false,ready:false,stage:'idle',battery:null,rawStatus:'',telemetryAgeMs:null});tell(d.message);}
    else if(event.type==='error'||event.type==='notice'){record(event.type==='error'?'异常':'状态',d.message);tell(d.message);}
  };
  setInterval(()=>{controls();if(demo){const frame=state.armed?pad(amplitude)+pad(Math.min(throttle,config.limit))+pad(shaped(roll,config.reverseRoll))+pad(shaped(pitch,config.reversePitch))+'000000':'100000100100000000';state.ackCount++;record('指令','演示确认，无真实发送',frame);render();}const elapsed=flightStarted?Date.now()-flightStarted:flightElapsed;const sec=Math.floor(elapsed/1000);$('duration').textContent=String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0');},100);
  setSettingsInputs();paintLog();render();if(native){controls();invoke('configure',JSON.stringify(config));invoke('ready');}
})();
