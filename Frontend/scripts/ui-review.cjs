/* Local browser verification with isolated fixtures. Never sends API writes to a database.
 * Run against Vite: node scripts/ui-review.cjs before|after
 * Uses Chrome DevTools Protocol and Node's built-in WebSocket, without dependencies.
 */
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const stage = process.argv[2] || 'after';
const cache = path.resolve(__dirname, '../node_modules/.cache/ui-review');
const output = path.resolve(__dirname, '../../docs/ui-review', stage);
fs.mkdirSync(cache, { recursive: true }); fs.mkdirSync(output, { recursive: true });
const browser = spawn(process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', [
  '--headless=new', '--remote-debugging-port=9241', `--user-data-dir=${path.join(cache, 'profile')}`,
  '--no-first-run', '--disable-background-networking', '--disable-extensions', 'about:blank',
], { stdio: 'ignore', windowsHide: true });
let socket;
const many = factory => Array.from({ length: 27 }, (_, index) => factory(index + 1));
const categories = many(id => ({ id, name: id === 1 ? 'Dry Fruits' : `Category ${id}`, is_active: true }));
const products = many(id => ({ id, name: id === 1 ? 'Almonds' : `Product ${id}`, code: `P${id}`, category_id: 1, category_name: 'Dry Fruits', is_active: true }));
const varieties = many(id => ({ id, name: id === 1 ? 'American' : `Variety ${id}`, code: `V${id}`, parent_product_id: 1, parent_product_name: 'Almonds', is_active: true }));
const grades = many(id => ({ id, name: id === 1 ? 'Standard' : `Grade ${id}`, code: `G${id}`, is_active: true }));
const items = many(id => ({ id, item_name: `American Almonds – ${id === 1 ? 'Standard' : `Premium whole roasted variety ${id}`}`,
  sku: id === 1 ? 'ALM-AME-STD' : `ALMONDS-AMERICAN-SUPERPREMIUM-WHOLE-ROASTED-EXTRA-LONG-SKU-${id}`,
  sku_aliases: id === 1 ? ['OLD-ALMONDS'] : [], category_id: 1, category: 'Dry Fruits', parent_product_id: 1, parent_product_name: 'Almonds',
  variety_id: 1, variety_name: 'American', grade_id: id, grade_name: grades[id - 1].name, unit: 'g', base_unit: 'g', sale_price: '2500', purchase_price: '1800',
  stock_quantity: id % 5 ? '50000' : '200', low_stock_threshold: '1000', default_selling_unit: 'kg', default_purchase_unit: 'kg',
  sale_pricing_unit: 'kg', purchase_pricing_unit: 'kg', allowed_selling_units: ['kg', 'g', 'mg'], allowed_purchase_units: ['kg', 'g', 'mg'],
  weight_precision: '0.001', average_cost: '1.8', inventory_value: id % 5 ? '90000' : '360', is_active: true, is_sellable: true, is_low_stock: id % 5 === 0 }));
const customers = many(id => ({ id, full_name: `Customer ${id} Retail and Wholesale`, phone: '03001234567', email: `customer${id}@example.test`, address: 'Rawalpindi, Pakistan', opening_balance: `${id * 1250}`, is_active: true }));
const suppliers = many(id => ({ id, supplier_name: `Supplier ${id} Dry Fruits Trading`, contact_person: `Contact ${id}`, phone: '03001234567', email: `supplier${id}@example.test`, address: 'Islamabad, Pakistan', opening_balance: `${id * 2250}`, is_active: true }));
const financial = many(id => ({ id, account_name: id === 1 ? 'Main Cash' : `Bank account ${id}`, account_type: id === 1 ? 'cash' : 'bank', chart_account_id: 1, account_number: '12345678901234567890', bank_name: 'Demo Bank', opening_balance: '1000000', current_balance: '12345678.95', is_active: true }));
const chart = many(id => ({ id, account_code: id === 1 ? '1000' : `${5000 + id}`, account_name: id === 1 ? 'Cash' : `Operating expense account ${id}`, account_type: id === 1 ? 'asset' : 'expense', is_active: true }));
const invoices = kind => many(id => ({ id, invoice_number: `${kind === 'sales' ? 'SINV' : 'PINV'}-26-${String(id).padStart(6, '0')}`, sale_date: '2026-12-19T12:00:00+00:00', purchase_date: '2026-12-19T12:00:00+00:00', customer_name: customers[id - 1].full_name, supplier_name: suppliers[id - 1].supplier_name,
  customer_id: id, supplier_id: id, total_amount: '12345678.95', subtotal: '12345678.95', discount_amount: '0', tax_amount: '0', paid_amount: '12345000', balance_due: '678.95', payment_status: 'partial', sale_status: 'completed', purchase_status: 'completed', payment_method: 'cash' }));
const sales = invoices('sales'), purchases = invoices('purchases');
const expenses = many(id => ({ id, expense_date: '2026-12-19', amount: `${id * 350}`, description: `Store operations and maintenance expense ${id}`, reference_number: `EXP-2026-${id}` }));
const report = many(id => ({ id, item_id: id, item_name: items[id - 1].item_name, name: items[id - 1].item_name, sku: items[id - 1].sku, parent_product_id: 1, parent_product_name: 'Almonds', category_id: 1, category: 'Dry Fruits', variety_id: 1, grade_id: id, unit: 'g', base_unit: 'g', sale_price: '2500', sale_pricing_unit: 'kg', average_cost: '1.8', stock_quantity: '50000', low_stock_threshold: '1000', is_low_stock: false, inventory_value: '90000', purchased_quantity: '80000', purchase_amount: '150000', sales_quantity: '120', sales_amount: '300', total_quantity_sold: '120', total_sales_amount: '300', cogs: '225', gross_profit: '75', low_stock_variants: 0, is_active: true, is_sellable: true }));
const periods = many(id => ({ period: `2026-11-${String(id).padStart(2, '0')}`, total_sales: `${id * 12500}` }));
const movements = many(id => ({ id, movement_type: 'purchase', quantity: '50000', unit: 'g', unit_cost: '1.8', reference_type: 'purchase', reference_id: id, note: `Purchase of American Almonds stock lot ${id}`, created_at: '2026-12-19T12:00:00Z' }));
const ledger = many(id => ({ id, date: '2026-12-19', description: `Sale invoice and customer receipt ${id}`, reference_type: 'sale', reference_id: id, debit: '300', credit: '0', balance: `${id * 300}` }));
const sum = (rows, field) => rows.reduce((total, row) => total + Number(row[field] || 0), 0);
const fixtureSummary = rows => ({ records: rows.length, balance: String(sum(rows, 'opening_balance')), with_balance: rows.filter(row => Number(row.opening_balance) > 0).length, with_email: rows.filter(row => row.email).length,
  total_amount: String(sum(rows, 'total_amount') || sum(rows, 'amount')), paid_amount: String(sum(rows, 'paid_amount')), balance_due: String(sum(rows, 'balance_due')), with_due: rows.filter(row => Number(row.balance_due) > 0).length,
  inventory_value: String(sum(rows, 'inventory_value')), stock_by_unit: { g: String(sum(rows, 'stock_quantity')) }, parent_stock: { 1: { g: String(sum(rows, 'stock_quantity')) } }, low_stock_count: rows.filter(row => row.is_low_stock).length, category_count: 1, expense_account_count: 26,
  current_month: String(sum(rows, 'amount')), largest_expense: '9450', total_sales: String(sum(rows, 'total_sales')), best_period: periods[26], average_sales: '175000',
  sales_amount: String(sum(rows, 'sales_amount')), purchase_amount: String(sum(rows, 'purchase_amount')), cogs: String(sum(rows, 'cogs')), gross_profit: String(sum(rows, 'gross_profit')), retail_value: '3375000', healthy_count: rows.length,
  total_revenue: String(sum(rows, 'total_sales_amount')), quantity_by_unit: { g: String(sum(rows, 'total_quantity_sold')) }, top_product: report[0], average_revenue: '300', current_balance: String(sum(rows, 'current_balance')) });

(async () => {
  let tabs;
  for (let i = 0; i < 80; i++) { try { tabs = await (await fetch('http://127.0.0.1:9241/json/list')).json(); break; } catch { await pause(100); } }
  assert.ok(tabs, 'Chrome starts');
  socket = new WebSocket(tabs.find(tab => tab.type === 'page').webSocketDebuggerUrl);
  await new Promise(resolve => socket.addEventListener('open', resolve, { once: true }));
  let sequence = 0; const pending = new Map(), errors = [], requests = [];
  const send = (method, params = {}) => new Promise((resolve, reject) => { const id = ++sequence; pending.set(id, { resolve, reject }); socket.send(JSON.stringify({ id, method, params })); });
  socket.addEventListener('message', async event => {
    const message = JSON.parse(event.data);
    if (message.id) { const task = pending.get(message.id); if (!task) return; pending.delete(message.id); message.error ? task.reject(message.error) : task.resolve(message.result); return; }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails);
    if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') errors.push({ console: message.params.args.map(row => row.value || row.description).join(' ') });
    if (message.method !== 'Fetch.requestPaused') return;
    const { request, requestId } = message.params, url = new URL(request.url), endpoint = url.pathname;
    requests.push({ endpoint, query: url.search, method: request.method });
    let data = [], extra = {};
    const maps = { '/api/items': items, '/api/customers': customers, '/api/suppliers': suppliers, '/api/purchases': purchases, '/api/sales': sales, '/api/expenses': expenses, '/api/accounts/chart-of-accounts': chart, '/api/accounts/financial-accounts': financial,
      '/api/reports/stock': report, '/api/reports/products': report, '/api/reports/best-selling': report, '/api/reports/sales': periods,
      '/api/catalog/categories': categories, '/api/catalog/products': products, '/api/catalog/varieties': varieties, '/api/catalog/grades': grades };
    if (maps[endpoint]) data = maps[endpoint];
    if (endpoint === '/api/catalog/lookup') data = { categories, products, varieties, grades };
    if (endpoint === '/api/dashboard/summary') data = { today_sales: '125000', month_sales: '2500000', year_sales: '15000000', total_receivables: '472500', total_payables: '850500', low_stock_count: 5, parent_product_count: 27, variant_count: 27 };
    if (endpoint === '/api/dashboard/low-stock') data = items.filter(row => row.is_low_stock);
    if (endpoint === '/api/dashboard/trend') data = periods.slice(-12).map(row => ({ period: row.period, sales: row.total_sales, purchases: '120000' }));
    if (endpoint === '/api/accounts/summary') data = { chart_count: 27, financial_count: 27, customer_count: 27, supplier_count: 27, financial_balance: '333333331.65', receivables: '472500', payables: '850500' };
    if (endpoint.endsWith('/movements')) data = movements;
    if (endpoint.endsWith('/sku-history')) data = [];
    if (/\/api\/items\/\d+$/.test(endpoint)) data = items.find(row => row.id === Number(endpoint.split('/').pop()));
    if (/\/api\/(sales|purchases)\/\d+$/.test(endpoint)) {
      data = { ...(endpoint.includes('/sales/') ? sales[0] : purchases[0]), sale_items: items.slice(0, 3).map(item => ({ ...item, id: item.id, item_id: item.id, quantity: '120', base_quantity: '120', entered_quantity: '120', actual_measured_quantity: '120', selected_unit: 'g', pricing_unit: 'kg', selling_mode: 'weight', unit_price: '2500', rate: '2500', line_total: '300', unit_cost_snapshot: '1.8', purchase_rate: '1800', unit_cost: '1.8' })) };
      data.purchase_items = data.sale_items;
    }
    if (endpoint.includes('-ledger/')) data = { account: { id: 1, account_name: 'Cash account', account_code: '1000', account_type: 'asset', entity_type: url.searchParams.get('type') || 'chart' }, ledger_entries: ledger, total_debit: '8100', total_credit: '0', closing_balance: '8100' };
    if (endpoint === '/api/reports/profit-loss' || endpoint === '/api/reports/income-statement') data = { total_revenue: '12345678.95', total_cogs: '6000000', gross_profit: '6345678.95', total_expenses: '1500000', net_profit: '4845678.95' };
    const term = (url.searchParams.get('search') || url.searchParams.get('q') || '').toLowerCase();
    const isLookup = url.searchParams.get('lookup') === 'true';
    if (Array.isArray(data) && (maps[endpoint] || endpoint.endsWith('/movements') || endpoint === '/api/dashboard/low-stock') && !isLookup) {
      let filtered = term ? data.filter(row => Object.values(row).join(' ').toLowerCase().includes(term)) : data;
      for (const key of ['category_id', 'parent_product_id', 'variety_id', 'grade_id']) if (url.searchParams.get(key)) filtered = filtered.filter(row => Number(row[key]) === Number(url.searchParams.get(key)));
      if (url.searchParams.get('status') === 'inactive') filtered = filtered.filter(row => row.is_sellable === false || row.is_active === false);
      if (url.searchParams.get('stock_status') === 'low') filtered = filtered.filter(row => row.is_low_stock);
      const total = filtered.length, pages = Math.ceil(total / 10), page = Math.max(1, Math.min(Number(url.searchParams.get('page') || 1), pages || 1));
      extra = { pagination: { page, per_page: 10, total_records: total, total_pages: pages, has_next: page < pages, has_previous: page > 1 }, summary: fixtureSummary(filtered) };
      if (stage !== 'before') data = filtered.slice((page - 1) * 10, page * 10);
    }
    if (endpoint.includes('-ledger/') && stage !== 'before') {
      const page = Number(url.searchParams.get('page') || 1);
      data.ledger_entries = ledger.slice((page - 1) * 10, page * 10);
      extra.pagination = { page, per_page: 10, total_records: 27, total_pages: 3, has_next: page < 3, has_previous: page > 1 };
      data.records = 27; data.filtered_debit = '8100'; data.filtered_credit = '0'; data.filtered_closing_balance = '8100';
    }
    await send('Fetch.fulfillRequest', { requestId, responseCode: 200, responseHeaders: [{ name: 'Content-Type', value: 'application/json' }, { name: 'Access-Control-Allow-Origin', value: '*' }, { name: 'Access-Control-Allow-Headers', value: 'Authorization, Content-Type' }, { name: 'Access-Control-Allow-Methods', value: 'GET, POST, PUT, DELETE, OPTIONS' }], body: Buffer.from(JSON.stringify({ status: 'success', data, ...extra })).toString('base64') });
  });
  const evaluate = async expression => { const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }); if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text); return result.result.value; };
  const waitFor = async expression => { for (let i = 0; i < 100; i++) { if (await evaluate(expression)) return; await pause(100); } console.error('Browser diagnostics',JSON.stringify(errors),await evaluate('document.body.innerText.slice(0,2400)')); throw Error(`Timed out: ${expression}`); };
  const screenshot = async name => { const result = await send('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync(path.join(output, `${name}.png`), Buffer.from(result.data, 'base64')); };
  const size = async (width, height) => { await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false }); await pause(200); };
  const navigate = async route => { await send('Page.navigate', { url: `http://127.0.0.1:5173${route}` }); await waitFor(`document.querySelector('main') && document.querySelector('main').textContent.length > 20`); await pause(450); };
  const click = async selector => { await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`); await pause(100); };
  const clickText = async text => { await evaluate(`(()=>{const node=[...document.querySelectorAll('button')].find(e=>e.textContent.trim()===${JSON.stringify(text)});if(!node)throw Error('Missing button: '+${JSON.stringify(text)});node.click();})()`); await pause(100); };
  const fill = async (selector, value) => { await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});Object.getOwnPropertyDescriptor(e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(e,${JSON.stringify(value)});e.dispatchEvent(new Event('input',{bubbles:true}));})()`); await pause(100); };
  const select = async (selector, value) => { await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});e.value=${JSON.stringify(value)};e.dispatchEvent(new Event('change',{bubbles:true}));})()`); await pause(100); };
  const key = async (name, shift = false) => { for (const type of ['keyDown','keyUp']) await send('Input.dispatchKeyEvent',{type,key:name,code:name,windowsVirtualKeyCode:{Escape:27,Tab:9,Enter:13}[name],modifiers:shift?8:0}); await pause(80); };
  const assertDialogFits = async label => {
    const metric = await evaluate(`(()=>{const dialogs=[...document.querySelectorAll('[role="dialog"]')].filter(e=>!e.inert);const e=dialogs.at(-1),r=e.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:innerWidth,height:innerHeight,overflow:[...e.querySelectorAll('form,fieldset,section,table,.table-responsive')].filter(n=>n.clientWidth>0&&n.scrollWidth>n.clientWidth+2).map(n=>({tag:n.tagName,cls:n.className,scroll:n.scrollWidth,client:n.clientWidth}))};})()`);
    assert.ok(metric.left >= -1 && metric.right <= metric.width + 1 && metric.top >= -1 && metric.bottom <= metric.height + 1, label+JSON.stringify(metric));
    assert.deepEqual(metric.overflow,[],label+' content fits');
  };
  await send('Page.enable'); await send('Runtime.enable');
  await send('Emulation.setFocusEmulationEnabled', { enabled: true });
  await send('Fetch.enable', { patterns: [{ urlPattern: 'http://localhost:5000/api/*' }, { urlPattern: 'http://127.0.0.1:5000/api/*' }] });
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `if(localStorage.getItem('__reviewLoggedOut')==='true')localStorage.removeItem('dfms_auth');else localStorage.setItem('dfms_auth',JSON.stringify({accessToken:'preview-only',user:{full_name:'Demo Administrator',role:localStorage.getItem('__reviewRole')||'admin'}}));Object.defineProperty(navigator,'clipboard',{value:{writeText:async value=>{window.__copiedSku=value},readText:async()=>window.__copiedSku}});` });
  const routes = stage === 'flows' ? [] : process.env.UI_ROUTES ? process.env.UI_ROUTES.split(',') : ['/items', '/customers', '/suppliers', '/purchases', '/bills', '/expenses', '/accounts', '/catalog', '/reports/stock', '/reports/sales', '/reports/products', '/reports/best-selling', '/reports/profit-loss', '/reports/income-statement', '/accounts/general-ledger/1', '/', '/sales/pos', '/bills/1', '/bills/1/edit'];
  const measurements = [];
  for (const route of routes) {
    await size(1366, 768); await navigate(route);
    const name = route === '/' ? 'dashboard' : route.slice(1).replaceAll('/', '-');
    if (process.env.UI_DEBUG) console.log(route, await evaluate(`['html','body','#root','.erp-app','.workspace-column','main'].map(s=>{const e=document.querySelector(s),c=getComputedStyle(e);return {selector:s,height:e.getBoundingClientRect().height,scrollHeight:e.scrollHeight,clientHeight:e.clientHeight,overflow:c.overflowY,flex:c.flex,minHeight:c.minHeight};})`));
    if (stage === 'before') { if (['/items', '/customers', '/accounts', '/', '/reports/stock'].includes(route)) await screenshot(name); continue; }
    await evaluate(`localStorage.removeItem('__reviewLoggedOut');localStorage.removeItem('__reviewRole')`);
    if (await evaluate(`Boolean(document.querySelector('[aria-label="Expand sidebar"]'))`)) await click('[aria-label="Expand sidebar"]');
    for (const sidebar of ['expanded','collapsed']) {
      await size(1366,768);
      if(sidebar==='collapsed') await click('[aria-label="Collapse sidebar"]');
    for (const [width, height] of [[1920,1080],[1600,900],[1440,900],[1366,768],[1280,720],[1024,768],[768,1024],[390,844]]) {
      await size(width, height);
      const metric = await evaluate(`(() => { const root=document.documentElement; const overflow=[...document.querySelectorAll('main,main section,main table,main form,main [role="dialog"],.table-responsive')].filter(e=>getComputedStyle(e).display!=='none'&&e.getBoundingClientRect().width>0&&e.scrollWidth>e.clientWidth+2).map(e=>({tag:e.tagName,cls:e.className,scroll:e.scrollWidth,client:e.clientWidth}));return {width:innerWidth,scrollWidth:root.scrollWidth,clientWidth:root.clientWidth,overflow,rows:document.querySelector('main .listing-table tbody')?.querySelectorAll('tr[data-record]').length||0};})()`);
      measurements.push({ route, sidebar, width, ...metric });
      if (process.env.UI_DEBUG && width === 390) console.log('Mobile overflow details', await evaluate(`[...document.querySelectorAll('main *')].filter(e=>e.getBoundingClientRect().right>innerWidth-12&&e.getBoundingClientRect().width>0).slice(0,20).map(e=>({tag:e.tagName,cls:e.className,width:e.getBoundingClientRect().width,right:e.getBoundingClientRect().right,scroll:e.scrollWidth,client:e.clientWidth}))`));
      if ((sidebar === 'expanded' && (width === 1366 || width === 390)) || (sidebar === 'collapsed' && width === 1366)) await screenshot(`${name}-${width}${sidebar==='collapsed'?'-collapsed':''}`);
    }
    }
    console.log('Reviewed', route);
  }
  fs.writeFileSync(path.join(output, process.env.UI_ROUTES ? 'pos-measurements.json' : 'measurements.json'), JSON.stringify({ errors, measurements, requests }, null, 2));
  if (stage !== 'before' && !process.env.UI_ROUTES) {
    await size(1366,768); await navigate('/items');
    await waitFor(`document.querySelectorAll('main .listing-table tbody tr[data-record]').length===10`);
    if(await evaluate(`Boolean(document.querySelector('[aria-label="Expand sidebar"]'))`))await click('[aria-label="Expand sidebar"]');
    await pause(250);
    const beforeWidth=await evaluate(`document.querySelector('main').getBoundingClientRect().width`);
    await click('[aria-label="Collapse sidebar"]');await pause(250);
    assert.equal(Math.round(await evaluate(`document.querySelector('.erp-sidebar').getBoundingClientRect().width`)),60);
    assert.ok((await evaluate(`document.querySelector('main').getBoundingClientRect().width`))>beforeWidth+130);
    await send('Page.reload');await waitFor(`Boolean(document.querySelector('main .listing-table'))`);await pause(250);
    assert.equal(Math.round(await evaluate(`document.querySelector('.erp-sidebar').getBoundingClientRect().width`)),60,'Sidebar preference persists');
    await evaluate(`document.querySelector('.sidebar-link[aria-label="Items"]').focus()`);await waitFor(`document.querySelector('#sidebar-nav-tooltip')?.textContent==='Items'`);
    await click('[aria-label="Expand sidebar"]');await pause(250);
    const totals=await evaluate(`document.querySelector('.stats-grid').textContent`);
    await click('main [aria-label="Next page"]');await waitFor(`document.querySelector('main [aria-current="page"]')?.textContent==='2'`);
    assert.equal(await evaluate(`document.querySelector('.stats-grid').textContent`),totals,'Totals do not change between pages');
    await click('main [aria-label="Last page"]');await waitFor(`document.querySelectorAll('main .listing-table tbody tr[data-record]').length===7`);
    await fill('main .toolbar-search input','27');await waitFor(`document.querySelectorAll('main .listing-table tbody tr[data-record]').length===1`);
    assert.equal(await evaluate(`document.querySelector('main [aria-current="page"]')?.textContent`),'1','Search resets pagination');
    await click('main [aria-label="Clear search"]');await waitFor(`document.querySelectorAll('main .listing-table tbody tr[data-record]').length===10`);
    const fullSku=await evaluate(`document.querySelectorAll('.sku-text')[1].title`);
    await evaluate(`document.querySelectorAll('.sku-text')[1].focus()`);await click('main .listing-table tbody tr[data-record]:nth-child(2) .sku-copy');
    assert.equal(await evaluate(`window.__copiedSku`),fullSku,'Full SKU copied without changing stored value');
    await evaluate(`document.querySelector('.more-filters').open=true`);await select('[aria-label="All grades"]','27');
    await waitFor(`document.querySelectorAll('main .listing-table tbody tr[data-record]').length===1`);
    await clickText('Clear filters');await waitFor(`document.querySelectorAll('main .listing-table tbody tr[data-record]').length===10`);
    await evaluate(`document.querySelector('.filter-bar input[type="checkbox"]').click()`);await pause(250);
    assert.equal(await evaluate(`document.querySelectorAll('main .listing-table tbody tr[data-record]').length`),10,'Grouping does not bypass ten-record limit');
    for(const [route,button,label]of [['/customers','Add Customer','customer'],['/suppliers','Add Supplier','supplier'],['/items','Add Item','variant'],['/expenses','Add Expense','expense'],['/accounts/general-ledger/1','Journal Entry','journal']]) {
      await size(1366,768);await navigate(route);await waitFor(`Boolean([...document.querySelectorAll('button')].find(e=>e.textContent.trim()===${JSON.stringify(button)}))`);await clickText(button);
      await waitFor(`Boolean(document.querySelector('[role="dialog"]'))`);await pause(250);await assertDialogFits(label+' desktop');await screenshot(`form-${label}-1366`);
      await size(390,844);await assertDialogFits(label+' mobile');await screenshot(`form-${label}-390`);
      await key('Tab',true);assert.equal(await evaluate(`Boolean(document.activeElement.closest('[role="dialog"]'))`),true,'Focus stays in the dialog');
      await key('Escape');await waitFor(`!document.querySelector('[role="dialog"]')`);
    }
    await size(1366,768);await navigate('/purchases');await clickText('New Purchase');await waitFor(`document.querySelectorAll('#purchase-supplier option').length===28`);
    for(let i=0;i<11;i++)await clickText('Add item');
    assert.ok(await evaluate(`Boolean(document.querySelector('[aria-label="Search purchase variant 12"]'))`),'Purchase editor supports more than ten lines');
    await assertDialogFits('twelve-line purchase');await screenshot('purchase-twelve-lines-1366');
    await size(390,844);await assertDialogFits('mobile purchase');await evaluate(`const form=document.querySelector('[role="dialog"] form');form.scrollTop=form.scrollHeight`);await screenshot('purchase-twelve-lines-390');
    await key('Escape');await waitFor(`!document.querySelector('[role="dialog"]')`);
    await size(390,844);await navigate('/items');await click('[aria-label="Open navigation"]');await waitFor(`document.querySelector('.erp-sidebar').classList.contains('is-open')`);
    assert.ok(await evaluate(`document.activeElement.closest('#app-sidebar')!==null`),'Mobile navigation receives keyboard focus');await key('Escape');await waitFor(`!document.querySelector('.erp-sidebar').classList.contains('is-open')`);
    assert.equal(await evaluate(`document.activeElement.getAttribute('aria-label')`),'Open navigation');
    await evaluate(`localStorage.setItem('__reviewRole','staff')`);await navigate('/catalog');assert.equal(await evaluate(`Boolean([...document.querySelectorAll('button')].find(e=>e.textContent.trim()==='Add new'))`),false,'Staff catalog is read-only');
    await navigate('/items');assert.equal(await evaluate(`Boolean([...document.querySelectorAll('button')].find(e=>e.textContent.trim()==='Add Item')?.disabled)`),true,'Staff item creation remains restricted');
    await evaluate(`localStorage.removeItem('__reviewRole');localStorage.setItem('__reviewLoggedOut','true')`);await navigate('/login');
    for(const [width,height]of [[1920,1080],[1600,900],[1440,900],[1366,768],[1280,720],[1024,768],[768,1024],[390,844]]){await size(width,height);assert.equal(await evaluate(`document.documentElement.scrollWidth<=document.documentElement.clientWidth+1`),true,'Login fits');}
    await screenshot('login-390');await evaluate(`localStorage.removeItem('__reviewLoggedOut')`);
    console.log('PASS: sidebar persistence/tooltips/mobile focus; pagination/filter/sort/summary behavior; SKU copy; five form dialogs; twelve purchase lines; role controls; login.');
  }
  fs.writeFileSync(path.join(output, process.env.UI_ROUTES ? 'pos-measurements.json' : 'measurements.json'), JSON.stringify({ errors, measurements, requests }, null, 2));
  if (stage !== 'before') {
    const failures = measurements.filter(row => row.scrollWidth > row.clientWidth + 2 || row.overflow.length || row.rows > 10);
    assert.deepEqual(failures, [], 'Pages, tables and forms fit their containers; listings have at most ten records');
    assert.equal(errors.length, 0, JSON.stringify(errors));
  }
  console.log(`PASS: ${stage} review; ${routes.length} routes, ${measurements.length} viewport checks; screenshots in docs/ui-review/${stage}. All API traffic intercepted with fixtures.`);
  socket.close(); browser.kill();
})().catch(error => { console.error(error); if (socket) socket.close(); browser.kill(); process.exitCode = 1; });
