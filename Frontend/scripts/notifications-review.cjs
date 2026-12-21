/* Isolated visual/interaction checks. No login, API calls, or financial writes. */
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const root = path.resolve(__dirname, '..');
const fixture = path.join(root, 'notifications-review.html');
const cache = path.join(root, 'node_modules/.cache/notifications-review');
const output = path.resolve(root, '../docs/ui-review/notifications');
fs.mkdirSync(cache, { recursive: true });
fs.mkdirSync(output, { recursive: true });
fs.writeFileSync(fixture, `<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Notification review</title></head><body style="margin:0;background:#f4f6f9;font-family:Arial"><div style="padding:24px;color:#64748b">NutsFlow · Notification preview</div><div id="root"></div><script type="module">
import React from 'react';import {createRoot} from 'react-dom/client';
import '/src/index.css';import Notifications from '/src/components/common/Notifications.jsx';
import {notify,getNotifications} from '/src/utils/notifications.js';
createRoot(document.getElementById('root')).render(React.createElement(Notifications));
window.review={notify,getNotifications};</script></body></html>`);
const browser = spawn(process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', [
  '--headless=new', '--remote-debugging-port=9353', `--user-data-dir=${cache}`, '--no-first-run', '--disable-background-networking', 'about:blank',
], { stdio: 'ignore', windowsHide: true });
let socket;
(async () => {
  let tabs;
  for (let i=0;i<60;i++) {
    try { tabs=await (await fetch('http://127.0.0.1:9353/json/list')).json();break; } catch { await pause(100); }
  }
  assert.ok(tabs, 'Chrome started');
  socket=new WebSocket(tabs.find(tab=>tab.type==='page').webSocketDebuggerUrl);
  await new Promise(resolve=>socket.addEventListener('open',resolve,{once:true}));
  let sequence=0;
  const pending=new Map(),errors=[];
  const send=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});
  socket.addEventListener('message',event=>{
    const message=JSON.parse(event.data);
    if(message.id){const task=pending.get(message.id);pending.delete(message.id);if(task)message.error?task.reject(message.error):task.resolve(message.result);}
    if(message.method==='Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.text);
  });
  const evaluate=async expression=>{
    const result=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
    if(result.exceptionDetails)throw new Error(result.exceptionDetails.text);
    return result.result.value;
  };
  await send('Page.enable');await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:1280,height:800,deviceScaleFactor:1,mobile:false});
  await send('Page.navigate',{url:'http://localhost:5173/notifications-review.html'});
  let ready=false;
  for(let i=0;i<100;i++){if(await evaluate('Boolean(window.review)')){ready=true;break;}await pause(100);}
  assert.ok(ready,'Notification preview loaded');
  await evaluate(`review.notify.success('Payment recorded successfully.',{duration:0});review.notify.error('Insufficient account balance. Choose another Cash / Bank account.',{duration:0});review.notify.warning('Only 2 kg of this item remains in stock.',{duration:0});review.notify.info('Your invoice history is up to date.',{duration:0});`);
  await pause(800);
  assert.equal(await evaluate('review.getNotifications().length'),4);
  assert.equal(await evaluate('document.querySelectorAll("button[aria-label=\\"Dismiss notification\\"]").length'),4);
  let screenshot=await send('Page.captureScreenshot',{format:'png'});
  fs.writeFileSync(path.join(output,'desktop.png'),Buffer.from(screenshot.data,'base64'));
  await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await pause(400);
  assert.equal(await evaluate('window.innerWidth'),390,'Mobile viewport is device width');
  assert.equal(await evaluate('document.documentElement.scrollWidth <= window.innerWidth'),true,'Mobile notifications fit viewport');
  screenshot=await send('Page.captureScreenshot',{format:'png'});
  fs.writeFileSync(path.join(output,'mobile.png'),Buffer.from(screenshot.data,'base64'));
  await evaluate(`document.querySelectorAll('button[aria-label="Dismiss notification"]').forEach(button=>button.click())`);
  await pause(500);assert.equal(await evaluate('review.getNotifications().length'),0,'Dismiss works');
  await evaluate(`review.notify.success('Auto dismiss test',{duration:200})`);
  await pause(650);assert.equal(await evaluate('review.getNotifications().length'),0,'Auto dismiss works');
  await evaluate(`review.notify.info('Pause test',{duration:1000})`);
  await pause(150);
  const rect=await evaluate(`(()=>{const r=document.querySelector('section[aria-label="Notifications"] li').getBoundingClientRect();return {x:r.x+20,y:r.y+20}})()`);
  await send('Input.dispatchMouseEvent',{type:'mouseMoved',...rect});
  await pause(1200);assert.equal(await evaluate('review.getNotifications().length'),1,'Hover pauses timer');
  await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:0,y:700});
  await pause(1200);assert.equal(await evaluate('review.getNotifications().length'),0,'Timer resumes');
  assert.deepEqual(errors,[],'No browser runtime errors');
  console.log('PASS: desktop/mobile rendering, dismiss, auto-dismiss, hover pause/resume and runtime checks.');
})().catch(error=>{console.error(error);process.exitCode=1;}).finally(()=>{
  socket?.close();browser.kill();fs.unlinkSync(fixture);
});
