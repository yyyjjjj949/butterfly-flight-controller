const assert=require('node:assert/strict');
const P=require('../phone-web/protocol.js');
const A=require('../phone-web/analysis.js');
function part(n){const b=new Uint8Array(20),v=new DataView(b.buffer);b[0]=0xb3;b[1]=2;b[2]=n;b[3]=17;v.setUint32(4,1000,true);return v;}
let v=part(0);v.setInt16(8,12,true);v.setInt16(10,-3,true);v.setInt16(12,2,true);v.setInt16(14,0,true);v.setInt16(16,0,true);v.setInt16(18,1000,true);let p0=P.debug(v);assert.equal(p0.gx,1.2);
v=part(1);v.setInt16(8,1250,true);v.setInt16(10,-200,true);v.setUint16(12,9000,true);v.setUint16(14,9000,true);v.setUint16(16,800,true);let p1=P.debug(v);assert.equal(p1.throttle,800);
v=part(2);v.setInt16(14,-35,true);v.setUint16(16,90,true);v.setUint16(18,2,true);let p2=P.debug(v);assert.equal(p2.mix,-.35);assert.equal(p2.state,2);
const asm=new A.Assembler();const row=asm.push(p0,7);assert.equal(row,null);assert.equal(asm.push(p1,7),null);const full=asm.push(p2,7);assert.equal(full.state,2);assert.equal(full.rollRate,1.2);
function rows(extra={}){return Array.from({length:20},(_,i)=>({kind:'sample',trial:1,session:7,timestamp:i*200,context:'flight',flags:17,state:2,fault:0,throttle:800,rollCommand:0,pitchCommand:0,roll:i+2,pitch:0,gx:8,gy:0,gz:0,ax:0,ay:0,az:1,verticalSpecific:1,left:90,right:90,phase:0,amplitude:10,mix:0,vibrationRms:.03,...extra}));}
let result=A.analyze(rows());assert.match(result.findings[0].title,/侧翻|升力/);
result=A.analyze(rows({context:'flight',roll:0,gx:0,verticalSpecific:.6}));assert.match(result.findings.map(x=>x.title+' '+x.text).join(' '),/升力|垂向比力/);
result=A.analyze(rows({roll:0,gx:0,vibrationRms:.25}));assert.match(result.findings.map(x=>x.title).join(' '),/波动|振动/);
const event=rows();event.push({kind:'event',trial:1,session:7,timestamp:null,context:'flight',state:3,fault:8});result=A.analyze(event);assert.match(result.findings[0].title,/倾角/);
assert.match(A.csv(rows()),/verticalSpecific/);
// Counterexamples: level flight at 1 g and hovering do not prove inadequate lift.
const stable=rows({roll:0,gx:0,verticalSpecific:1});
assert(!A.analyze(stable).findings.some(f=>/垂向比力偏低/.test(f.title)));
assert(!A.analyze(rows({context:'bench',roll:0,gx:0,verticalSpecific:.6})).findings.some(f=>/垂向比力偏低/.test(f.title)));
assert(!A.analyze(rows({rollCommand:900})).findings.some(f=>/侧翻/.test(f.title)),'steering is not asymmetric lift');
assert(!A.analyze(rows({roll:18,gx:0})).findings.some(f=>/侧翻/.test(f.title)),'constant tilt is not a drift');
const clipped=rows({flags:25});assert.equal(A.analyze(clipped).title,'数据质量不足');
const gap=rows();gap[19].timestamp+=500;assert.equal(A.analyze(gap).title,'记录不足，暂不归因');
const short=rows().slice(0,5);assert.equal(A.analyze(short).title,'记录不足，暂不归因');
asm.reset();assert.equal(asm.push(p0,7),null);assert.equal(asm.push(p1,8),null);assert.equal(asm.push(p2,8),null,'never combine sessions');
asm.reset();asm.push(p0,7);asm.push(p1,7);assert(asm.push(p2,7));assert.equal(asm.push(p0,7),null,'reject duplicate timestamp');
const wrapped=[p0,p1,p2].map(x=>({...x,timestamp:0xfffffff0}));asm.reset();wrapped.forEach(x=>asm.push(x,7));let done;[p0,p1,p2].map(x=>({...x,timestamp:10})).forEach(x=>{done=asm.push(x,7)||done;});assert(done);
assert.equal(A.csv([{kind:'event',timestamp:null}]).split('\r\n').length,3);
console.log('PASS: DBG v2 packet parsing/assembly, session separation, lift-imbalance window, low-force flight clue, vibration clue, failsafe event and CSV export');
