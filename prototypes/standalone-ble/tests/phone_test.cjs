const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');const http=require('node:http');
const P=require('../phone-web/protocol.js');
const {chromium}=require(process.env.PLAYWRIGHT_PATH||'D:/CodexData/cache/npm/_npx/31e32ef8478fbf80/node_modules/playwright');
const root=path.resolve(__dirname,'../phone-web');
const out=process.env.TEST_OUTPUT||'D:/CodexData/workspaces/butterfly-flight-controller/work/ble-v1-build';
const frame=P.packet(1,0x12345678,9,{throttle:1000,roll:-1000,pitch:1000,deadman:true});
assert.equal(Buffer.from(frame).toString('hex'),'b10101027856341209000000e80318fce8030000');
assert.throws(()=>P.telemetry(new Uint8Array(19)));
const server=http.createServer((req,res)=>{
  const f=path.join(root,req.url==='/'?'index.html':req.url);
  if(!f.startsWith(root+path.sep)){res.writeHead(404);res.end();return;}
  try{const type=f.endsWith('.js')?'text/javascript':f.endsWith('.css')?'text/css':'text/html';res.setHeader('Content-Type',type+'; charset=utf-8');res.end(fs.readFileSync(f));}catch{res.writeHead(404);res.end();}
});
(async()=>{
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  const browser=await chromium.launch({executablePath:process.env.EDGE_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
  try{
    const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.addInitScript(()=>{
      window.mock={frames:[],overlaps:0,inflight:0,enableOutputs:false,telemetryOn:true,state:0,nonce:0x12345678};
      const m=window.mock;
      m.notify=()=>{
        if(!m.connected||!m.telemetryOn)return;
        const b=new Uint8Array(20),v=new DataView(b.buffer);b[0]=0xb2;b[1]=1;b[2]=m.state;b[3]=m.enableOutputs?23:18;b[5]=255;
        v.setInt16(6,235,true);v.setInt16(8,-150,true);v.setUint16(10,9000,true);v.setUint16(12,9000,true);v.setUint32(16,m.nonce,true);
        window.onNativeTelemetry?.(Array.from(b,n=>n.toString(16).padStart(2,'0')).join(''));
      };
      window.NativeBLE={
        connect(){m.connected=true;window.onNativeConnected();m.notify();},
        disconnect(){m.connected=false;m.state=0;window.onNativeDisconnected();},
        write(hex){
          if(m.inflight++)m.overlaps++;
          const b=Uint8Array.from(hex.match(/../g),s=>parseInt(s,16)),v=new DataView(b.buffer);
          m.frames.push({op:b[2],seq:v.getUint32(8,true),throttle:v.getUint16(12,true),roll:v.getInt16(14,true),pitch:v.getInt16(16,true),flags:b[3]});
          if(b[2]===1&&m.state===3&&v.getUint16(12,true)===0)m.state=1;
          if(b[2]===2&&m.enableOutputs)m.state=2;
          if(b[2]===3)m.state=3;
          setTimeout(()=>{m.inflight--;window.onNativeWrite?.(true);m.notify();},25);
        }
      };
      setInterval(m.notify,100);
    });
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    await page.click('#connect');
    assert.match(await page.textContent('#message'),/诊断模式/);
    let pad=await page.locator('#throttlePad').boundingBox();
    const x=pad.x+pad.width/2,y=pad.y+pad.height-12;
    await page.mouse.move(x,y);await page.mouse.down();await page.waitForTimeout(1150);await page.mouse.up();
    assert.equal(await page.evaluate(()=>mock.frames.filter(f=>f.op===2).length),0,'default profile must not arm');
    await page.evaluate(()=>{mock.enableOutputs=true;mock.state=0;mock.notify();});
    await page.screenshot({path:path.join(out,'phone-preview.png'),fullPage:true});
    await page.mouse.move(x,y);await page.mouse.down();await page.waitForTimeout(1250);
    assert.equal(await page.evaluate(()=>mock.frames.filter(f=>f.op===2).length),1);
    await page.mouse.move(x,pad.y+25);await page.waitForTimeout(180);
    assert(await page.evaluate(()=>mock.frames.some(f=>f.op===1&&f.throttle>800)));
    await page.screenshot({path:path.join(out,'phone-running-simulated.png'),fullPage:true});
    await page.mouse.up();await page.waitForTimeout(180);
    assert.equal(await page.textContent('#power'),'0%');
    const afterRelease=await page.evaluate(()=>mock.frames.length);await page.waitForTimeout(450);
    assert.equal(await page.evaluate(()=>mock.frames.length),afterRelease,'released control sends no continuing heartbeat');
    assert.equal(await page.evaluate(()=>mock.frames.at(-1).op),3);
    await page.mouse.move(x,y);await page.mouse.down();await page.waitForTimeout(1250);
    await page.evaluate(()=>{mock.telemetryOn=false;});await page.waitForTimeout(650);
    assert.match(await page.textContent('#message'),/超时/);
    assert.equal(await page.evaluate(()=>mock.frames.at(-1).op),3);
    await page.mouse.up();
    await page.evaluate(()=>{mock.telemetryOn=true;mock.state=0;mock.notify();});
    // Pointer cancellation and lost focus must both stop an armed run.
    await page.mouse.move(x,y);await page.mouse.down();await page.waitForTimeout(1250);
    await page.locator('#throttlePad').dispatchEvent('pointercancel',{pointerId:1});await page.waitForTimeout(100);
    assert.equal(await page.evaluate(()=>mock.frames.at(-1).op),3);await page.mouse.up();
    await page.evaluate(()=>{mock.state=0;mock.notify();});
    await page.mouse.move(x,y);await page.mouse.down();await page.waitForTimeout(1250);
    await page.evaluate(()=>window.dispatchEvent(new Event('blur')));await page.waitForTimeout(120);
    assert.equal(await page.evaluate(()=>mock.frames.at(-1).op),3);await page.mouse.up();
    await page.evaluate(()=>{mock.state=0;mock.notify();});
    await page.mouse.move(x,y);await page.mouse.down();await page.waitForTimeout(1250);
    await page.evaluate(()=>window.dispatchEvent(new Event('pagehide')));await page.waitForTimeout(120);
    assert.equal(await page.evaluate(()=>mock.connected),false);await page.mouse.up();
    const frames=await page.evaluate(()=>mock.frames),overlaps=await page.evaluate(()=>mock.overlaps);
    for(let i=1;i<frames.length;i++)assert(frames[i].seq>frames[i-1].seq,'monotonic transmitted sequence');
    assert.equal(overlaps,0,'GATT operations must be serialized');assert.deepEqual(errors,[]);
    console.log('PASS: cross-language packet fixture, default output lock, deliberate arming, throttle, release/no background heartbeat, stale telemetry, pointer cancel, blur, pagehide, monotonic sequence, serialized GATT writes, mobile rendering');
  }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
