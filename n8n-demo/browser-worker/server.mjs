import http from 'node:http';

const HOST = '127.0.0.1';
const PORT = Number(process.env.YT_BROWSER_WORKER_PORT || 9278);
const CDP = 'http://127.0.0.1:9227';
const MAX_BODY = 4096;

function reply(res, status, value) {
  const body = JSON.stringify(value);
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
  res.end(body);
}

async function getJson(path, init) {
  const response = await fetch(`${CDP}${path}`, { ...init, signal: AbortSignal.timeout(5000) });
  const text = await response.text();
  if (!response.ok) throw new Error(`Cent CDP returned HTTP ${response.status}: ${text.slice(0, 300)}`);
  return text ? JSON.parse(text) : {};
}

async function withCdp(target, fn) {
  if (!target?.webSocketDebuggerUrl?.startsWith('ws://127.0.0.1:9227/')) {
    throw new Error('Target does not belong to the configured local Cent CDP endpoint');
  }
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  const pending = new Map();
  let nextId = 0;
  let closed = false;

  const opened = new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('Timed out opening Cent CDP websocket')), 5000);
    ws.addEventListener('open', () => { clearTimeout(timeout); resolve(); }, { once: true });
    ws.addEventListener('error', () => { clearTimeout(timeout); reject(new Error('Cent CDP websocket failed')); }, { once: true });
  });
  ws.addEventListener('message', event => {
    let message;
    try { message = JSON.parse(String(event.data)); } catch { return; }
    if (!message.id || !pending.has(message.id)) return;
    const request = pending.get(message.id);
    pending.delete(message.id);
    clearTimeout(request.timer);
    if (message.error) request.reject(new Error(message.error.message || 'CDP command failed'));
    else request.resolve(message.result || {});
  });
  ws.addEventListener('close', () => {
    closed = true;
    for (const request of pending.values()) {
      clearTimeout(request.timer);
      request.reject(new Error('Cent CDP websocket closed'));
    }
    pending.clear();
  });

  const send = async (method, params = {}) => {
    if (closed) throw new Error('Cent CDP websocket is closed');
    const id = ++nextId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error(`Timed out waiting for ${method}`));
      }, 7000);
      pending.set(id, { resolve, reject, timer });
      ws.send(JSON.stringify({ id, method, params }));
    });
  };

  try {
    await opened;
    return await fn(send);
  } finally {
    try { ws.close(); } catch {}
  }
}

const INSPECT_VISIBLE_PAGE = `(() => {
  const text = (document.body?.innerText || '').slice(0, 3000);
  const buttons = [...document.querySelectorAll('button,[role="button"]')]
    .map(x => (x.innerText || x.getAttribute('aria-label') || '').trim())
    .filter(Boolean).slice(0, 40);
  const inputs = [...document.querySelectorAll('input,textarea,[contenteditable="true"]')]
    .map(x => ({ tag: x.tagName.toLowerCase(), type: x.getAttribute('type') || '',
      id: x.id || '', name: x.getAttribute('name') || '',
      placeholder: x.getAttribute('placeholder') || '',
      ariaLabel: x.getAttribute('aria-label') || '',
      role: x.getAttribute('role') || '',
      context: (x.closest('ytcp-text-input')?.innerText || x.parentElement?.parentElement?.innerText || '').trim().slice(0, 180) })).slice(0, 20);
  const links = [...document.querySelectorAll('a[href]')]
    .map(x => ({ text: (x.innerText || x.textContent || '').trim().slice(0, 120), href: x.href }))
    .filter(x => x.text).slice(0, 50);
  return { url: location.href, title: document.title, readyState: document.readyState,
    hasAvatarButton: !!document.querySelector('#avatar-btn'),
    hasSignInButton: buttons.some(x => /sign in|đăng nhập/i.test(x)),
    buttons, inputs, links, visibleText: text };
})()`;

async function inspect(target) {
  return withCdp(target, async send => {
    const result = await send('Runtime.evaluate', {
      expression: INSPECT_VISIBLE_PAGE,
      returnByValue: true,
      awaitPromise: true
    });
    if (result.exceptionDetails) throw new Error('Unable to inspect visible YouTube page');
    return result.result?.value || {};
  });
}

async function readPageTabs() {
  const tabs = await getJson('/json/list');
  return tabs.filter(tab => tab.type === 'page' && /(^|\.)youtube\.com$/i.test(new URL(tab.url).hostname))
    .map(({ id, title, url, webSocketDebuggerUrl }) => ({ id, title, url, webSocketDebuggerUrl }));
}

async function parseBody(req) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > MAX_BODY) throw new Error('Request body is too large');
    chunks.push(chunk);
  }
  if (!size) return {};
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

const server = http.createServer(async (req, res) => {
  try {
    const url = new URL(req.url, `http://${HOST}:${PORT}`);
    if (req.method === 'GET' && url.pathname === '/health') {
      const version = await getJson('/json/version');
      return reply(res, 200, { ok: true, browser: version.Browser, protocol: version['Protocol-Version'] });
    }
    if (req.method === 'GET' && url.pathname === '/tabs') {
      const tabs = await readPageTabs();
      return reply(res, 200, { tabs: tabs.map(({ id, title, url }) => ({ id, title, url })) });
    }
    if (req.method === 'POST' && url.pathname === '/studio/open') {
      await parseBody(req);
      const target = await getJson('/json/new?https://studio.youtube.com/', { method: 'PUT' });
      return reply(res, 200, { opened: true, title: target.title || '', url: target.url || '' });
    }
    if (req.method === 'POST' && url.pathname === '/channel/setup-page') {
      await parseBody(req);
      const target = await getJson('/json/new?https://www.youtube.com/channel_switcher', { method: 'PUT' });
      return reply(res, 200, { opened: true, title: target.title || '', url: target.url || '' });
    }
    if (req.method === 'POST' && url.pathname === '/channel/open-create-form') {
      await parseBody(req);
      const tabs = await readPageTabs();
      const target = tabs.find(tab => tab.url.includes('youtube.com/account')) ||
        tabs.find(tab => tab.url.includes('youtube.com/channel_switcher')) ||
        tabs.find(tab => tab.url.includes('youtube.com'));
      if (!target) return reply(res, 404, { ok: false, error: 'No YouTube tab is open in Cent' });
      const before = await inspect(target);
      if (before.hasSignInButton || !before.hasAvatarButton) {
        return reply(res, 409, { ok: false, state: 'sign_in_required', page: before });
      }
      const clickResult = await withCdp(target, async send => {
        const result = await send('Runtime.evaluate', {
          expression: `(() => { const els=[...document.querySelectorAll('a,button,[role="button"]')]; const el=els.find(x => (x.innerText || x.textContent || '').trim() === 'Tạo kênh'); if(!el) return {clicked:false, candidates:els.map(x => (x.innerText || x.textContent || '').trim()).filter(Boolean).slice(0,80)}; el.click(); return {clicked:true, tag:el.tagName, href:el.href || ''}; })()`,
          returnByValue: true,
          awaitPromise: true
        });
        if (result.exceptionDetails) throw new Error('The channel creation control could not be inspected');
        return result.result?.value || { clicked: false };
      });
      await new Promise(resolve => setTimeout(resolve, 1800));
      const refreshed = await readPageTabs();
      const current = refreshed.find(tab => tab.id === target.id) || refreshed.find(tab => tab.url.includes('youtube.com'));
      return reply(res, 200, { click: clickResult, page: current ? await inspect(current) : null });
    }
    if (req.method === 'GET' && url.pathname === '/page/status') {
      const tabs = await readPageTabs();
      const target = tabs.find(tab => tab.url.includes('studio.youtube.com')) || tabs.find(tab => tab.url.includes('youtube.com'));
      if (!target) return reply(res, 404, { ok: false, error: 'No YouTube tab is open in Cent' });
      return reply(res, 200, { page: await inspect(target) });
    }
    return reply(res, 404, { error: 'Route not allowed' });
  } catch (error) {
    return reply(res, 502, { ok: false, error: String(error?.message || error) });
  }
});

server.listen(PORT, HOST, () => {
  console.log(`YouTube browser worker listening on http://${HOST}:${PORT}`);
});

server.on('error', error => {
  console.error(error.message);
  process.exitCode = 1;
});
