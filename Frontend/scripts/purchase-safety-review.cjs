/* Fixture-only Chrome checks. Every API request is intercepted; no application database writes. */
const {spawn}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const output=path.resolve(__dirname,'../../docs/ui-review/purchase-safety');
const profile=path.resolve(__dirname,'../node_modules/.cache/purchase-safety');
fs.mkdirSync(output,{recursive:true});fs.mkdirSync(profile,{recursive:true});
const browser=spawn(process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',[
  '--headless=new','--remote-debugging-port=9242',`--user-data-dir=${profile}`,'--no-first-run','--disable-background-networking','about:blank'
],{stdio:'ignore',windowsHide:true});
let socket;
const item={id:1,item_name:'Almonds',sku:'ALM-001',unit:'g',base_unit:'g',stock_quantity:'20000',average_cost:'0.7',
  purchase_price:'700',latest_purchase_price:'700',sale_price:'900',default_purchase_unit:'kg',default_selling_unit:'kg',
  purchase_pricing_unit:'kg',sale_pricing_unit:'kg',allowed_purchase_units:['kg','g','mg'],allowed_selling_units:['kg','g','mg'],
  weight_precision:'0.001',is_active:true,is_sellable:true};
const supplier={id:1,supplier_name:'Test Supplier',is_active:true};
const cash={id:1,account_name:'Cash',account_type:'cash',chart_account_id:1,current_balance:'990000',is_active:true};
let purchase={id:1,revision:1,invoice_number:'PINV-SAFE-001',purchase_date:'2026-12-20T12:00:00Z',supplier_id:1,supplier,
  payment_account_id:1,payment_account:cash,payment_method:'cash',purchase_status:'completed',payment_status:'partial',
  subtotal:'14000',total_amount:'14000',paid_amount:'10000',balance_due:'4000',discount_amount:'0',tax_amount:'0',notes:'Original notes',
  purchase_items:[{id:1,item_id:1,item_name:'Almonds',sku:'ALM-001',quantity:'20',entered_quantity:'20',actual_measured_quantity:'20',
    base_quantity:'20000',base_unit:'g',selected_unit:'kg',pricing_unit:'kg',unit_cost:'700',base_unit_cost:'0.7',line_total:'14000'}]};
const history=[{id:1,action:'created',created_at:'2026-12-20T12:00:00Z',performed_by:'Test Admin',new_values:structuredClone(purchase),journal_id:1,movement_ids:[1],price_change_ids:[1]}];

(async()=>{
  let tabs;
  for(let index=0;index<100;index++){try{tabs=await(await fetch('http://127.0.0.1:9242/json')).json();break;}catch{await pause(100);}}
  socket=new WebSocket(tabs.find(tab=>tab.type==='page').webSocketDebuggerUrl);
  await new Promise(resolve=>socket.addEventListener('open',resolve,{once:true}));
  const pending=new Map(),errors=[],requests=[];let sequence=0;
  const send=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});
  socket.addEventListener('message',async event=>{
    const message=JSON.parse(event.data);
    if(message.id){const task=pending.get(message.id);if(!task)return;pending.delete(message.id);message.error?task.reject(message.error):task.resolve(message.result);return;}
    if(message.method==='Runtime.exceptionThrown')errors.push(message.params.exceptionDetails);
    if(message.method!=='Fetch.requestPaused')return;
    const {request,requestId}=message.params,url=new URL(request.url),endpoint=url.pathname;
    const body=request.postData?JSON.parse(request.postData):null;
    requests.push({endpoint,method:request.method,body});
    if(endpoint==='/api/purchases/1'&&request.method==='PUT'){
      assert.equal(body.expected_revision,1);assert.ok(body.reason);
      const old=structuredClone(purchase),quantity=Number(body.purchase_items[0].quantity),total=String(quantity*700);
      purchase={...purchase,revision:2,total_amount:total,subtotal:total,balance_due:String(Number(total)-10000),
        purchase_items:[{...purchase.purchase_items[0],quantity:String(quantity),entered_quantity:String(quantity),actual_measured_quantity:String(quantity),base_quantity:String(quantity*1000),line_total:total}]};
      history.push({id:2,action:'corrected',created_at:'2026-12-20T13:00:00Z',performed_by:'Test Admin',old_values:old,new_values:structuredClone(purchase),journal_id:3,reversal_id:2,original_journal_id:1,movement_ids:[2,3],price_change_ids:[2,3]});
    }
    if(endpoint==='/api/purchases/1/cancel'&&request.method==='POST'){
      assert.equal(body.expected_revision,2);assert.equal(body.payment_correction_confirmed,true);
      const old=structuredClone(purchase);purchase={...purchase,revision:3,purchase_status:'cancelled',cancellation_reason:body.reason};
      history.push({id:3,action:'cancelled',created_at:'2026-12-20T14:00:00Z',performed_by:'Test Admin',old_values:old,new_values:structuredClone(purchase),reversal_id:4,original_journal_id:3,movement_ids:[4],price_change_ids:[4]});
    }
    let data=[],extra={};
    if(endpoint==='/api/purchases'){
      data=[{...purchase,supplier_name:supplier.supplier_name}];
      extra={pagination:{page:1,per_page:10,total_records:1,total_pages:1,has_next:false,has_previous:false},summary:{records:1,total_amount:purchase.purchase_status==='cancelled'?'0':purchase.total_amount}};
    }
    if(endpoint==='/api/purchases/1'||endpoint==='/api/purchases/1/cancel')data=purchase;
    if(endpoint==='/api/purchases/1/history'){data=[...history].reverse();extra.pagination={page:1,per_page:10,total_records:history.length,total_pages:1,has_next:false,has_previous:false};}
    if(endpoint==='/api/items')data=[item];
    if(endpoint==='/api/suppliers')data=[supplier];
    if(endpoint==='/api/accounts/financial-accounts')data=[cash];
    if(endpoint==='/api/accounts/chart-of-accounts')data=[{id:1,account_code:'1000',account_name:'Cash',account_type:'asset',is_active:true}];
    if(endpoint==='/api/catalog/lookup')data={categories:[],products:[],varieties:[],grades:[]};
    if(endpoint==='/api/purchases/preview')data=[{row_index:0,item_id:1,unit:'kg',average_cost:'700',gross_profit:'200',profit_status:'profit'}];
    await send('Fetch.fulfillRequest',{requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'application/json'},{name:'Access-Control-Allow-Origin',value:'*'},{name:'Access-Control-Allow-Headers',value:'Authorization, Content-Type'},{name:'Access-Control-Allow-Methods',value:'GET, POST, PUT, DELETE, OPTIONS'}],body:Buffer.from(JSON.stringify({status:'success',data,...extra})).toString('base64')});
  });
  const evaluate=async expression=>{const result=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(result.exceptionDetails)throw Error(result.exceptionDetails.exception?.description||result.exceptionDetails.text);return result.result.value;};
  const waitFor=async expression=>{for(let i=0;i<100;i++){if(await evaluate(`Boolean(${expression})`))return;await pause(100);}throw Error('Timed out: '+expression+' '+await evaluate('document.body.innerText.slice(-1800)'));};
  const click=async selector=>{await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);await pause(120);};
  const clickText=async (text,scope='document')=>{await evaluate(`(()=>{const button=[...${scope}.querySelectorAll('button')].find(node=>node.textContent.trim()===${JSON.stringify(text)});if(!button)throw Error('Missing button ${text}');button.click();})()`);await pause(120);};
  const fill=async(selector,value)=>{await evaluate(`(()=>{const input=document.querySelector(${JSON.stringify(selector)});Object.getOwnPropertyDescriptor(input.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(input,${JSON.stringify(value)});input.dispatchEvent(new Event('input',{bubbles:true}));})()`);await pause(120);};
  const size=async(width,height)=>{await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});await pause(150);};
  const screenshot=async name=>{const result=await send('Page.captureScreenshot',{format:'png'});fs.writeFileSync(path.join(output,`${name}.png`),Buffer.from(result.data,'base64'));};
  const fits=async()=>{assert.equal(await evaluate(`(()=>{const node=[...document.querySelectorAll('[role="dialog"]')].filter(node=>!node.inert).at(-1),r=node.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&r.top>=-1&&r.bottom<=innerHeight+1&&document.documentElement.scrollWidth<=innerWidth+1;})()`),true);};
  await send('Page.enable');await send('Runtime.enable');
  await send('Emulation.setFocusEmulationEnabled',{enabled:true});
  await send('Fetch.enable',{patterns:[{urlPattern:'http://localhost:5000/api/*'},{urlPattern:'http://127.0.0.1:5000/api/*'}]});
  await send('Page.addScriptToEvaluateOnNewDocument',{source:`localStorage.setItem('dfms_auth',JSON.stringify({accessToken:'fixtures-only',user:{full_name:'Test Admin',role:'admin'}}));window.print=()=>{top.__purchasePrinted=document.body.textContent};`});
  await size(1366,768);await send('Page.navigate',{url:'http://127.0.0.1:5173/purchases'});
  await waitFor(`document.querySelector('main')?.textContent.includes('PINV-SAFE-001')`);
  await clickText('New Purchase');await waitFor(`document.querySelector('[aria-label="Search purchase variant 1"]')`);
  await evaluate(`document.querySelector('[aria-label="Search purchase variant 1"]').blur();document.querySelector('[aria-label="Search purchase variant 1"]').focus()`);await waitFor(`document.querySelector('[role="option"]')`);await click('[role="option"]');
  await fill('#purchase-qty-0','10');await waitFor(`document.body.textContent.includes('Average Cost After Purchase: Rs 700/kg')`);
  await fits();await screenshot('create-1366');await size(390,844);await fits();await screenshot('create-390');
  await click('[aria-label="Close purchase form"]');
  await size(1366,768);await click('[aria-label="Row actions"]');await clickText('Update');await waitFor(`document.querySelector('#purchase-correction-reason')`);
  assert.equal(await evaluate(`document.querySelector('#purchase-qty-0').value`),'20');
  await fill('#purchase-qty-0','15');await fill('#purchase-correction-reason','Correcting incorrectly entered quantity');
  await fits();await screenshot('edit-1366');await size(390,844);await fits();await screenshot('edit-390');
  await clickText('Update Purchase',`document.querySelector('form')`);await waitFor(`!document.querySelector('[role="dialog"]')`);
  await size(1366,768);await click('[aria-label="Row actions"]');await clickText('View History');await waitFor(`document.querySelector('[role="dialog"]')?.textContent.includes('corrected')`);
  await fits();await screenshot('history-1366');await size(390,844);await fits();await screenshot('history-390');
  await click('[aria-label="Close purchase details"]');await click('[aria-label="Row actions"]');await clickText('Cancel Purchase');await waitFor(`document.querySelector('[role="dialog"] textarea')`);
  await fill('[role="dialog"] textarea','Incorrect purchase; supplier settlement resolved');
  assert.equal(await evaluate(`document.querySelector('[role="dialog"] form').checkValidity()`),false);
  await click('[role="dialog"] input[type="checkbox"]');await fits();await screenshot('cancel-390');
  await click('[role="dialog"] button[type="submit"]');await waitFor(`!document.querySelector('[role="dialog"]')&&document.body.textContent.includes('Cancelled')`);
  await click('[aria-label="Row actions"]');await clickText('Print Invoice');await waitFor(`window.__purchasePrinted?.includes('CANCELLED')`);
  assert.equal(requests.some(row=>row.method==='DELETE'),false);assert.equal(requests.filter(row=>row.endpoint==='/api/purchases'&&row.method==='POST').length,0);
  assert.equal(errors.length,0,JSON.stringify(errors));
  console.log('PASS: Existing purchase form/preview fit desktop/mobile; revision-aware edit preserves invoice; history and settlement-confirmed cancellation work; cancelled invoice prints; no Delete/Undo or real database writes.');
  socket.close();browser.kill();
})().catch(error=>{console.error(error);socket?.close();browser.kill();process.exitCode=1;});
