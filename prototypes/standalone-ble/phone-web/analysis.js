/* Deterministic review heuristics, not a trained diagnosis model. No causal
   confidence percentages, lift measurement, altitude or long-term IMU integration. */
(function(root){
  'use strict';
  const avg=a=>a.length?a.reduce((s,x)=>s+x,0)/a.length:0;
  const rms=a=>Math.sqrt(avg(a.map(x=>x*x)));
  const sd=a=>{const m=avg(a);return rms(a.map(x=>x-m));};
  const force=d=>{
    const r=d.roll*Math.PI/180,p=d.pitch*Math.PI/180;
    return -Math.sin(p)*d.ax+Math.sin(r)*Math.cos(p)*d.ay+Math.cos(r)*Math.cos(p)*d.az;
  };
  function enrich(d){return {...d,rollRate:d.gx,pitchRate:d.gy,accelNorm:Math.hypot(d.ax,d.ay,d.az),verticalSpecific:force(d)};}
  class Assembler {
    reset(){this.parts=new Map();this.last=null;this.incomplete=0;}
    constructor(){this.reset();}
    push(d,session){
      const key=d.timestamp;
      if(this.last!==null){const delta=(key-this.last)>>>0;if(!delta||delta>=0x80000000)return null;}
      if(!this.parts.has(key)){this.parts.set(key,{session,flags:d.flags,pieces:new Map()});}
      const set=this.parts.get(key);
      if(set.session!==session||set.flags!==d.flags){this.parts.delete(key);this.incomplete++;return null;}
      set.pieces.set(d.part,d);
      while(this.parts.size>4){this.parts.delete(this.parts.keys().next().value);this.incomplete++;}
      if(set.pieces.size!==3)return null;
      const row=Object.assign({},...set.pieces.values(),{session,timestamp:key});
      this.parts.delete(key);this.last=key;
      for(const k of this.parts.keys())if(((key-k)>>>0)<0x80000000){this.parts.delete(k);this.incomplete++;}
      return enrich(row);
    }
  }
  // A window must be contiguous, in one session and one marked context. Stale
  // BLE data and uncalibrated/near-rail IMU data cannot support flight guesses.
  function windowRows(log){
    let end=log.length-1;while(end>=0 && !(log[end].state===2 && log[end].throttle>=250))end--;
    if(end<0)return [];
    const tail=log[end],rows=[tail];
    for(let i=end-1;i>=0;i--){
      const d=log[i],next=rows[rows.length-1];
      if(d.session!==tail.session||d.trial!==tail.trial||d.context!==tail.context||d.state!==2||d.throttle<250)break;
      const delta=(next.timestamp-d.timestamp)>>>0;
      if(delta<50||delta>250||((tail.timestamp-d.timestamp)>>>0)>4000)break;
      rows.push(d);
    }
    return rows.reverse();
  }
  function analyze(log){
    const findings=[],add=(level,title,text,evidence)=>findings.push({level,title,text,evidence});
    const latestTrial=log.at(-1)?.trial;
    log=log.filter(d=>d.trial===latestTrial);
    const samples=log.filter(d=>d.kind!=='event');
    const active=windowRows(samples),last=log.at(-1);
    if(!last)return {title:'等待调试数据',quality:'尚无记录',findings:[]};
    // Stop event is retained even if followed by idle records or a reconnection.
    const event=log.findLast(d=>d.state===3 && ![4,5].includes(d.fault));
    if(event){const map={3:'控制指令超时',6:'IMU 数据异常',7:'控制循环超时',8:'倾角过大',9:'接收队列溢出',11:'蓝牙连接断开'};
      add('已记录的保护事件',map[event.fault]||'飞控保护停机','这是飞控报告或手机观察到的停机事件。蓝牙断线不代表已收到飞控停机确认；更早的机械或气动问题仍需结合下列窗口复核。',`时间 ${event.timestamp==null?'手机 '+new Date(event.time||0).toISOString():(event.timestamp/1000).toFixed(2)+' s'}；原因码 ${event.fault}`);
    }
    const duration=active.length>1?((active.at(-1).timestamp-active[0].timestamp)>>>0)/1000:0;
    const quality=`有效扑翼窗口 ${duration.toFixed(1)} s / ${active.length} 点`;
    if(duration<1.5 || active.length<15){
      add('数据条件','有效记录不足','需同一试验环境中连续至少 1.5 秒、15 点的校准后扑翼数据。不会用手持静止记录推断升力。',quality);
      return {title:'记录不足，暂不归因',quality,findings};
    }
    const bad=active.filter(d=>!(d.flags&1)||!(d.flags&16)||(d.flags&8)||
      !['gx','gy','gz','ax','ay','az','roll','pitch'].every(k=>Number.isFinite(d[k])));
    if(bad.length){
      add('先检查数据','IMU 无效、采样不足或接近量程边界','本窗口停止气动归因。检查传感器连接、固定方式、量程与校准；碰撞尖峰也可能触发此条件。',`${bad.length}/${active.length} 点标记异常`);
      return {title:'数据质量不足',quality,findings};
    }
    const start=active[0],end=active.at(-1),n=active.length;
    const angleR=avg(active.map(d=>d.roll)),angleP=avg(active.map(d=>d.pitch));
    const rateR=avg(active.map(d=>d.gx)),rateP=avg(active.map(d=>d.gy));
    const absMix=avg(active.map(d=>Math.abs(d.mix)));
    const neutral=active.every(d=>Math.abs(d.rollCommand)<=100&&Math.abs(d.pitchCommand)<=100);
    const steady=sd(active.map(d=>d.throttle))<80;
    const fluct=avg(active.map(d=>d.vibrationRms)),vert=avg(active.map(d=>d.verticalSpecific));
    const diffRoll=end.roll-start.roll,diffPitch=end.pitch-start.pitch;
    if(fluct>0.18){
      add('运动特征','比力波动较大','可能来自扑翼本身、机械碰擦、结构松动或 IMU 固定不牢。该指标包含真实运动，不等同于高频振动；暂不对左右升力归因。',`100 ms 内去均值模长 RMS 平均 ${fluct.toFixed(3)} g（启发阈值 0.18 g）`);
    } else {
      // Reject deliberate steering and large throttle transients. Neither the
      // angle nor a zero-mean flapping-rate RMS alone implies unequal lift.
      const drift=neutral && steady && absMix<1.5 && Math.abs(diffRoll)>12 &&
        Math.abs(rateR)>3 && Math.sign(diffRoll)===Math.sign(rateR);
      if(drift){
        add('候选原因，需验证','持续侧翻：检查左右升力或机构不对称',
          '在方向指令归中、力度基本稳定时，横滚持续向同一侧发展。可能是左右翼升力差、舵机中位/幅度不同、连杆阻力或重心偏移。单个 IMU 无法区分这些原因，也不能确定哪片翼升力小。',
          `横滚 ${start.roll.toFixed(1)}° → ${end.roll.toFixed(1)}°；平均 gx ${rateR.toFixed(1)}°/s；平均 |差动| ${absMix.toFixed(2)}°；环境 ${end.context}`);
        if(end.context!=='flight')add('试验限制','台架或未标注环境受外力影响','夹具、手持与系留力也能产生同样的侧翻特征。先松开连杆逐侧核查实际翼尖轨迹，用视频或测力台复核。','本次未标记为自由飞行');
      }
      if(neutral&&steady&&Math.abs(diffPitch)>12&&Math.abs(rateP)>3&&Math.sign(diffPitch)===Math.sign(rateP))
        add('候选原因，需验证','持续抬头或低头','检查前后重心、翼面迎角、俯仰中位与机械刚度。IMU 不能单独区分重心错误和气动力矩。',`俯仰变化 ${diffPitch.toFixed(1)}°；平均 gy ${rateP.toFixed(1)}°/s`);
      // 1 g at rest AND steady flight: never diagnose insufficient lift at 1 g.
      if(end.context==='flight'&&steady&&avg(active.map(d=>d.throttle))>650&&
        active.every(d=>Math.abs(d.roll)<20&&Math.abs(d.pitch)<20)&&vert<0.8)
        add('候选原因，需验证','高力度时垂向比力偏低',
          '释放后、近水平时的记录与向下加速相容，可能有效支撑不足；也可能存在姿态估计误差。检查翼面、幅频、重量及供电，并用视频确认实际运动。无法得到真实升力或高度。',
          `平均世界竖直比力 ${vert.toFixed(2)} g，平均力度 ${avg(active.map(d=>d.throttle)).toFixed(0)}/1000；1 g 不触发该提示`);
      if(absMix>4.5&&Math.abs(angleR)>20)
        add('控制现象','持续较大的差动指令','这不证明舵机实际堵转或到限位。核对辅助方向、舵机实际行程及电源，再决定是否调整参数。',`平均 |差动| ${absMix.toFixed(2)}°；平均横滚 ${angleR.toFixed(1)}°`);
    }
    const rr=sd(active.map(d=>d.gx)),pr=sd(active.map(d=>d.gy));
    let crosses=0;
    for(let i=1;i<n;i++)if(active[i-1].gx<-3&&active[i].gx>3 || active[i-1].gx>3&&active[i].gx<-3)crosses++;
    if(crosses>=3&&rr>15&&Math.abs(rateR)<3)
      add('运动特征','横滚来回摆动','可能是扑翼周期反扭矩、结构摆动或控制振荡。此现象本身不证明两翼平均升力不等；先看慢动作视频和相位记录。',`横滚角速度标准差 ${rr.toFixed(1)}°/s；正负切换 ${crosses} 次`);
    const gaps=active.slice(1).filter((d,i)=>((d.timestamp-active[i].timestamp)>>>0)>160).length;
    if(gaps)add('记录完整性','存在调试数据缺口','分片丢失时整组舍弃，不插值补造。部分故障可能落在未记录区间。',`${gaps} 处间隔超过 160 ms`);
    if(!findings.length)add('本窗口','未命中已设规则','不代表飞行成功。升力不足、电压下降、翼片变形等仍可能发生，不能仅凭六轴 IMU 排除。',`平均比力 ${vert.toFixed(2)} g；gx/gy 标准差 ${rr.toFixed(1)}/${pr.toFixed(1)}°/s；平均俯仰 ${angleP.toFixed(1)}°`);
    return {title:findings[0].title,quality,findings};
  }
  const columns=['kind','trial','time','session','timestamp','context','flags','state','fault','throttle','rollCommand','pitchCommand','roll','pitch','gx','gy','gz','ax','ay','az','verticalSpecific','left','right','phase','amplitude','mix','vibrationRms','receivedGapMs'];
  function csv(log){const quote=v=>'"'+String(v??'').replaceAll('"','""')+'"';return '\uFEFF'+columns.join(',')+'\r\n'+log.map(d=>columns.map(k=>quote(d[k])).join(',')).join('\r\n')+'\r\n';}
  function plot(log){
    const rows=windowRows(log.filter(d=>d.kind!=='event'));
    if(rows.length<2)return '<text x="20" y="70" fill="#6f7b70" font-size="13">等待连续扑翼记录</text>';
    const span=((rows.at(-1).timestamp-rows[0].timestamp)>>>0)||1;
    const limit=Math.max(10,...rows.map(d=>Math.max(Math.abs(d.roll),Math.abs(d.pitch))));
    const path=key=>rows.map((d,i)=>`${i?'L':'M'}${(40+((d.timestamp-rows[0].timestamp)>>>0)/span*480).toFixed(1)},${(70-d[key]/limit*45).toFixed(1)}`).join(' ');
    return `<path d="M40,70H520" stroke="#ccd1c3"/><text x="2" y="26" font-size="11" fill="#6f7b70">${limit.toFixed(0)}°</text><text x="4" y="116" font-size="11" fill="#6f7b70">-${limit.toFixed(0)}°</text><path d="${path('roll')}" fill="none" stroke="#b14636" stroke-width="2"/><path d="${path('pitch')}" fill="none" stroke="#2e5d46" stroke-width="2"/><text x="40" y="135" fill="#b14636" font-size="12">横滚</text><text x="90" y="135" fill="#2e5d46" font-size="12">俯仰</text><text x="440" y="135" fill="#6f7b70" font-size="12">${(span/1000).toFixed(1)} s</text>`;
  }
  const api={Assembler,enrich,analyze,windowRows,csv,plot};
  if(typeof module!=='undefined')module.exports=api;else root.ButterflyAnalysis=api;
})(typeof window!=='undefined'?window:globalThis);
