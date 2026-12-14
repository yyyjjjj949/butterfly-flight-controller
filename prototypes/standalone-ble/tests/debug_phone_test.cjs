const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const {chromium}=require(process.env.PLAYWRIGHT_PATH||'D:/CodexData/cache/npm/_npx/31e32ef8478fbf80/node_modules/playwright');
const root=path.resolve(__dirname,'../phone-web'),out=process.env.TEST_OUTPUT||'D:/CodexData/workspaces/butterfly-flight-controller/work/ble-v1-build';
const server=http.createServer((req,res)=>{const f=path.join(root,req.url==='/'?'index.html':req.url);try{res.setHeader('Content-Type',f.endsWith('.js')?'text/javascript':f.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(f));}catch{res.writeHead(404);res.end();}});
(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const browser=await chromium.launch({executablePath:process.env.EDGE_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{window.saved=[];window.NativeBLE={saveFile:(name,text,mime)=>window.saved.push({name,text,mime}),write:()=>{},disconnect:()=>{}};});
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.selectOption('#testContext','flight');
  await page.evaluate(()=>{
   window.onNativeConnected();
   const hex=b=>Array.from(b,n=>n.toString(16).padStart(2,'0')).join('');
   window.sendStatus=(state,fault=0)=>{const b=new Uint8Array(20),v=new DataView(b.buffer);b[0]=0xb2;b[1]=1;b[2]=state;b[3]=23;b[4]=fault;v.setUint32(16,77,true);window.onNativeTelemetry(hex(b));};
   sendStatus(2);
   for(let i=0;i<40;i++)for(let part=0;part<3;part++){
    const b=new Uint8Array(20),v=new DataView(b.buffer);b[0]=0xb3;b[1]=2;b[2]=part;b[3]=19;v.setUint32(4,1000+i*100,true);
    if(part===0){v.setInt16(8,80,true);v.setInt16(18,1000,true);}
    if(part===1){v.setInt16(8,i*80,true);v.setUint16(12,9500,true);v.setUint16(14,8500,true);v.setUint16(16,800,true);}
    if(part===2){v.setUint16(12,1800,true);v.setUint16(16,30,true);v.setUint16(18,2,true);}
    onNativeDebug(hex(b));
   }
   sendStatus(3,8);
  });
  await page.click('#reviewDebug');assert.match(await page.textContent('#diagFindings'),/侧翻/);assert.match(await page.textContent('#diagFindings'),/倾角过大/);
  assert(await page.locator('#debugPlot path').count()>1);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.locator('.diagnostics').screenshot({path:path.join(out,'debug-analysis-simulated.png')});
  await page.click('#exportDebug');let saved=await page.evaluate(()=>window.saved);assert.equal(saved.length,1);assert.match(saved[0].text,/gx,gy,gz,ax,ay,az/);assert.match(saved[0].text,/,left,right,phase,amplitude,mix,/);
  await page.evaluate(()=>onNativeDisconnected());await page.click('#exportJson');saved=await page.evaluate(()=>window.saved);const log=JSON.parse(saved[1].text);assert.equal(log.rows.filter(d=>d.kind==='sample').length,40,'one record per three fragments');
  await page.reload();await page.click('#reviewDebug');assert.match(await page.textContent('#diagFindings'),/侧翻/,'retained across page reload');
  await page.click('#exportDebug');assert.match(await page.evaluate(()=>window.saved[0].text),/"800"/);
  await page.click('#clearDebug');assert.match(await page.textContent('#logCount'),/0/);assert.equal(JSON.parse(await page.evaluate(()=>localStorage.getItem('butterfly-debug-v2'))).rows.length,0);
  assert.deepEqual(errors,[]);console.log('PASS: real DBG parsing to UI, 40 coherent snapshots, failure review, plot, mobile width, native export bridge, disconnect retention, reload recovery, explicit clear');
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
