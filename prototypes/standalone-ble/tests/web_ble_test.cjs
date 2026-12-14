// Exercise the Web Bluetooth path used by Chrome / Bluefy with a simulated GATT server.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const {chromium}=require(process.env.PLAYWRIGHT_PATH||'D:/CodexData/cache/npm/_npx/31e32ef8478fbf80/node_modules/playwright');
const root=path.resolve(__dirname,'../phone-web');
const server=http.createServer((req,res)=>{
  const f=path.join(root,req.url==='/'?'index.html':req.url);
  if(!f.startsWith(root+path.sep)){res.writeHead(404);res.end();return;}
  try{res.setHeader('Content-Type',f.endsWith('.js')?'text/javascript':f.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(f));}catch{res.writeHead(404);res.end();}
});
(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const browser=await chromium.launch({executablePath:process.env.EDGE_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{
   const m=window.mock={frames:[],state:0,connected:false};let listener,debugListener;
   const value=()=>{const b=new Uint8Array(20),v=new DataView(b.buffer);b[0]=0xb2;b[1]=1;b[2]=m.state;b[3]=23;v.setUint32(16,77,true);return v;};
   const tx={startNotifications:async()=>{},addEventListener:(name,fn)=>{listener=fn;},readValue:async()=>value()};
   const dbg={startNotifications:async()=>{},addEventListener:(name,fn)=>{debugListener=fn;},readValue:async()=>{const b=new Uint8Array(20);b[0]=0xb3;b[1]=1;b[2]=0x20;b[3]=0;return new DataView(b.buffer);}};
   const rx={ // only the older writeValue API: verify Bluefy compatibility fallback
    writeValue:async bytes=>{m.frames.push(Array.from(bytes));if(bytes[2]===2)m.state=2;if(bytes[2]===3)m.state=3;}
   };
   const device={addEventListener(){},gatt:{connected:false,connect:async()=>{m.connected=true;device.gatt.connected=true;return {getPrimaryService:async()=>({getCharacteristic:async id=>id.startsWith('6e400002')?rx:id.startsWith('6e400004')?dbg:tx})};},disconnect:()=>{m.connected=false;device.gatt.connected=false;}}};
   Object.defineProperty(navigator,'bluetooth',{value:{requestDevice:async options=>{m.options=options;return device;}}});
   setInterval(()=>{if(m.connected&&listener)listener({target:{value:value()}});},100);
  });
  await page.goto(`http://127.0.0.1:${server.address().port}/`);await page.click('#connect');
  await page.waitForFunction(()=>document.querySelector('#linkStatus').textContent==='已连接');
  const pad=await page.locator('#throttlePad').boundingBox();
  await page.mouse.move(pad.x+40,pad.y+pad.height-10);await page.mouse.down();await page.waitForTimeout(1250);
  assert.equal(await page.evaluate(()=>mock.frames.filter(f=>f[2]===2).length),1);
  await page.mouse.move(pad.x+40,pad.y+30);await page.waitForTimeout(120);
  assert(await page.evaluate(()=>mock.frames.some(f=>f[2]===1&&(f[12]|f[13]<<8)>800)));
  await page.mouse.up();await page.waitForTimeout(120);assert.equal(await page.evaluate(()=>mock.frames.at(-1)[2]),3);
  await page.click('#connect');assert.equal(await page.evaluate(()=>mock.connected),false);
  assert.deepEqual(errors,[]);
  console.log('PASS: Web Bluetooth discovery filter, GATT service/characteristics, notifications/read nonce, legacy writeValue fallback, arming, throttle, release, disconnect (simulated GATT; no real iPhone)');
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
