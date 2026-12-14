/* Shared binary protocol: Android WebView, Android Chrome and iOS Bluefy. */
(function(root){
  'use strict';
  const SERVICE='6e400001-b5a3-f393-e0a9-e50e24dcca9e';
  const RX='6e400002-b5a3-f393-e0a9-e50e24dcca9e';
  const TX='6e400003-b5a3-f393-e0a9-e50e24dcca9e';
  const DBG='6e400004-b5a3-f393-e0a9-e50e24dcca9e';
  const faults=['正常','输出引脚尚未确认','请先静止校准 IMU','控制指令超时，已停机','已松开运行区','急停已执行',
    'IMU 数据中断，已停机','控制循环超时，已停机','倾角过大，已停机','接收队列溢出，已停机','校准失败：请放平并保持静止','蓝牙已断开','解锁被拒绝：检查零油门、姿态与运行手势'];
  function packet(op,nonce,seq,c={}){
    const b=new Uint8Array(20),v=new DataView(b.buffer);
    b[0]=0xb1;b[1]=1;b[2]=op;b[3]=(c.assist?1:0)|(c.deadman?2:0);
    v.setUint32(4,nonce>>>0,true);v.setUint32(8,seq>>>0,true);
    v.setUint16(12,Math.round(c.throttle||0),true);
    v.setInt16(14,Math.round(c.roll||0),true);v.setInt16(16,Math.round(c.pitch||0),true);
    return b;
  }
  function telemetry(value){
    const v=value instanceof DataView?value:new DataView(value.buffer,value.byteOffset||0,value.byteLength);
    if(v.byteLength!==20||v.getUint8(0)!==0xb2||v.getUint8(1)!==1)throw Error('无法识别的飞控数据');
    const f=v.getUint8(3),reason=v.getUint8(4);
    return {state:v.getUint8(2),outputs:!!(f&1),imuReady:!!(f&2),assistAllowed:!!(f&4),assistActive:!!(f&8),imuPresent:!!(f&16),
      fault:reason,reason:faults[reason]||'未知状态',roll:v.getInt16(6,true)/100,pitch:v.getInt16(8,true)/100,
      left:v.getUint16(10,true)/100,right:v.getUint16(12,true)/100,age:v.getUint16(14,true),nonce:v.getUint32(16,true)};
  }
  const diagnosis=['无明显异常','蓝牙/控制链路中断','IMU 数据异常','倾角过大','疑似左右升力不平衡','可能有效升力不足','振动过大，姿态数据可能失真','俯仰漂移','控制差动可能过大','原因未分类'];
  function debug(value){
    const v=value instanceof DataView?value:new DataView(value.buffer,value.byteOffset||0,value.byteLength);
    if(v.byteLength!==20||v.getUint8(0)!==0xb3||v.getUint8(1)!==2)throw Error('无法识别的调试数据');
    const part=v.getUint8(2),flags=v.getUint8(3),timestamp=v.getUint32(4,true);
    const d={part,flags,timestamp,time:Date.now()};
    if(part===0)Object.assign(d,{gx:v.getInt16(8,true)/10,gy:v.getInt16(10,true)/10,gz:v.getInt16(12,true)/10,ax:v.getInt16(14,true)/1000,ay:v.getInt16(16,true)/1000,az:v.getInt16(18,true)/1000});
    else if(part===1)Object.assign(d,{roll:v.getInt16(8,true)/100,pitch:v.getInt16(10,true)/100,left:v.getUint16(12,true)/100,right:v.getUint16(14,true)/100,throttle:v.getUint16(16,true),rollCommand:v.getInt16(18,true)});
    else if(part===2)Object.assign(d,{pitchCommand:v.getInt16(8,true),phase:v.getUint16(10,true)/10000,amplitude:v.getUint16(12,true)/100,mix:v.getInt16(14,true)/100,vibrationRms:v.getUint16(16,true)/1000,state:v.getUint8(18)&15,fault:v.getUint8(18)>>4});
    else throw Error('未知调试分片');
    return d;
  }
  const api={SERVICE,RX,TX,DBG,packet,telemetry,debug,diagnosis};
  if(typeof module!=='undefined')module.exports=api;else root.ButterflyProtocol=api;
})(typeof window!=='undefined'?window:globalThis);
