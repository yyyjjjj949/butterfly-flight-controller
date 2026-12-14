async (page) => {
 const check=(v,l)=>{if(!v)throw Error(l);checks.push(l)},checks=[];
 const test=await page.context().newPage();await test.addInitScript(()=>{
   window.nativeCalls=[];window.Pilot={};for(const name of ['ready','scan','connect','disconnect','controls','arm','stop','trim','configure','saveFile'])window.Pilot[name]=(...args)=>window.nativeCalls.push({name,args,time:performance.now()});
 });await test.goto('http://127.0.0.1:8769/?native-test');await test.waitForTimeout(320);
 const heartbeat=await test.evaluate(()=>window.nativeCalls.filter(x=>x.name==='controls'));
 check(heartbeat.length>=3,'native heartbeat supplied at rest');check(heartbeat.every(x=>x.args.join(',')==='0,100,100,100'),'initial native channels neutral');
 await test.evaluate(()=>window.onPilotEvent({type:'snapshot',data:{stage:'ready',ready:true,armed:false,name:'TEST TRANSPORT',ackCount:1,battery:78,telemetryAgeMs:0,rawStatus:'78%,0.0,0.0,0.0',leftTrim:0,rightTrim:0}}));
 check((await test.locator('#battery').innerText()).startsWith('78'),'actual telemetry event shown');check(!await test.locator('#demo-button').isEnabled(),'demo blocked while real connection active');
 const a=await test.locator('#arm-button').boundingBox();await test.mouse.move(a.x+30,a.y+20);await test.mouse.down();await test.waitForTimeout(760);await test.mouse.up();
 check(await test.evaluate(()=>window.nativeCalls.some(x=>x.name==='arm')),'long hold requests native arm');check((await test.locator('#arm-label').innerText()).includes('长按'),'UI awaits native arm confirmation');
 await test.evaluate(()=>window.onPilotEvent({type:'snapshot',data:{stage:'ready',ready:true,armed:true}}));
 const th=await test.locator('#throttle-track').boundingBox();await test.mouse.click(th.x+th.width/2,th.y+th.height*.15);await test.waitForTimeout(180);
 check(await test.evaluate(()=>window.nativeCalls.some(x=>x.name==='controls'&&x.args[0]>100)),'raw throttle bridged to native');
 await test.evaluate(()=>window.onPilotEvent({type:'ack',data:{frame:'100120100100000000',ack:2}}));
 await test.evaluate(()=>window.onPilotEvent({type:'stopped',data:{message:'界面心跳超时，已停止'}}));await test.waitForTimeout(120);
 check((await test.locator('#throttle-value').innerText())==='0','native watchdog event clears UI');check((await test.locator('#arm-label').innerText()).includes('长按'),'native watchdog locks UI');
 const calls=await test.evaluate(()=>window.nativeCalls.filter(x=>x.name==='controls'));check(calls.slice(-1)[0].args[0]===0,'no stale throttle after stop');
 await test.locator('[data-tab="trim"]').click();await test.locator('[data-trim="2"]').click();check(await test.evaluate(()=>window.nativeCalls.filter(x=>x.name==='trim').length)===1,'trim crosses bridge once');check((await test.locator('#right-trim').innerText())==='0','trim counter waits for confirmed board snapshot');
 await test.locator('[data-tab="log"]').click();check((await test.locator('#records').innerText()).includes('蓝牙写入已确认'),'only native ACK marks instruction confirmed');
 await test.locator('#export-log').click();const saved=await test.evaluate(()=>window.nativeCalls.filter(x=>x.name==='saveFile'));check(saved.length===1&&saved[0].args[1].includes('100120100100000000'),'native save receives actual acknowledged frame');
 await test.evaluate(()=>window.onPilotEvent({type:'disconnected',data:{message:'测试断开'}}));check(await test.locator('#arm-button').isDisabled(),'native disconnect disables arm');
 await test.close();return {passed:checks.length,checks};
}