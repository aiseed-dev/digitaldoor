// サイトの立体図(html/3d/)を、台本の時刻に合わせて一コマずつ撮る。
//   node toru.mjs frames <動画の id> <作業の場所> [並べる数]      全部のコマ
//   (環境変数 TSUZUKI=1 を付けると、前に撮り終えたコマは飛ばす。途中で止まった時に使う)
//   node toru.mjs stills <動画の id> <作業の場所> 秒 秒 …         その秒の絵だけ
// 時刻は <作業の場所>/<id>.json(koe.py が作る)。頁の中身は html/ の物をそのまま送り、
// 撮るための時計(mae.js)、動き(ugoki.js)、見た目(satsuei.css)だけを足す。
import { spawn } from 'node:child_process'; import fs from 'node:fs'; import path from 'node:path'; import http from 'node:http';
const HERE = import.meta.dirname, HTML = path.resolve(HERE, '../../html'), FPS = 30;
const [, , what, id, work, ...rest] = process.argv, cues = JSON.parse(fs.readFileSync(path.join(work, id + '.json'), 'utf8'));
const out = path.join(work, id + (what === 'stills' ? '-stills' : '')); fs.mkdirSync(out, { recursive: true });
const NAMES = 'V,M,P,L,RING,o,tween,wait,camTo,setXray,setLink,setNet,setInsideK,setT,hudReset,setRing,setLed,glow,pulse,pathReaderCtrl,pathCtrlHinge,phone,tapPos,issuePos,ctrlPos,doorTo,boltTo,lockCase,issueNode,bizNode,linkIssue,linkBiz,bizPos,readerPos,world,hinge,ring,bolt,ctrlBox,ledMat,ringMat,box,line,icon,lab,col,hud';
const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };
const server = http.createServer((q, s) => {
  const u = decodeURIComponent(q.url.split('?')[0]); let body;
  const send = (t, b) => { s.writeHead(200, { 'content-type': t + '; charset=utf-8' }); s.end(b); };
  if (u === '/satsuei/cues.js') return send('text/javascript', 'window.CUES=' + JSON.stringify(cues));
  const f = u.startsWith('/satsuei/') ? path.join(HERE, path.basename(u)) : path.join(HTML, path.normalize(u).replace(/^\/3d\/$/, '/3d/index.html'));
  try { body = fs.readFileSync(f); } catch { s.writeHead(404); return s.end(); }
  if (u === '/3d/') body = body.toString().replace('<script src="/js/three', '<link rel="stylesheet" href="/satsuei/satsuei.css"><script src="/satsuei/mae.js"></script><script src="/js/three')
    .replace('</body>', '<script src="/satsuei/cues.js"></script><script src="/satsuei/ugoki.js"></script></body>');
  if (u === '/js/door3d.js') { // 中の道具を外に出す。撮らないコマは描かない
    const t = body.toString(), i = t.lastIndexOf('})();');
    body = t.slice(0, i) + `const _r=renderer.render.bind(renderer);renderer.render=(a,b)=>{if(window.DRAW)_r(a,b)};window.D={${NAMES},jump(p){bump('cam');Object.assign(o,{az:p.az,pol:p.pol,r:p.r,fov:p.fov});o.target.copy(p.target)}};` + t.slice(i);
    if (cues.id !== 'hiraku') body = body.replace(/if \(!reduce\) go\(tween\('morph', 900.*\n/, '');
  }
  send(types[path.extname(f)] || 'application/octet-stream', body);
}); await new Promise(r => server.listen(0, '127.0.0.1', r)); const url = `http://127.0.0.1:${server.address().port}/3d/`;
const N = Math.round(cues.total * FPS); let want = what === 'stills' ? rest.map(t => Math.round(t * FPS)) : Array.from({ length: N }, (_, i) => i);
const done = i => { try { const b = fs.readFileSync(path.join(out, `f${String(i).padStart(5, '0')}.jpg`)); return b.length > 2 && b.readUInt16BE(b.length - 2) === 0xffd9; } catch { return false; } };
if (process.env.TSUZUKI) want = want.filter(i => !done(i));
const n = what === 'stills' ? Math.min(4, want.length) : +rest[0] || 6;
async function worker(list) {
  if (!list.length) return; const set = new Set(list), last = Math.max(...list), ud = fs.mkdtempSync(path.join(work, 'chrome-'));
  const c = spawn('google-chrome', ['--headless=new', '--hide-scrollbars', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--window-size=1280,720', '--disable-component-update', '--disable-background-networking', '--no-first-run', '--remote-debugging-port=0', `--user-data-dir=${ud}`, 'about:blank'], { stdio: 'ignore' });
  try {
    let port; for (let i = 0; i < 200 && !port; i++) { await new Promise(r => setTimeout(r, 100)); try { port = fs.readFileSync(ud + '/DevToolsActivePort', 'utf8').split('\n')[0]; } catch { } }
    const pg = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x => x.type === 'page'), ws = new WebSocket(pg.webSocketDebuggerUrl); await new Promise(r => { ws.onopen = r; });
    let k = 0; const w = {}; ws.onmessage = e => { const m = JSON.parse(e.data); w[m.id]?.(m); };
    const cmd = (method, params = {}) => new Promise((r, j) => { w[++k] = m => { delete w[m.id]; m.error ? j(new Error(JSON.stringify(m.error))) : r(m.result); }; ws.send(JSON.stringify({ id: k, method, params })); });
    const ev = async x => { const r = await cmd('Runtime.evaluate', { expression: x, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails).slice(0, 700)); return r.result.value; };
    await cmd('Emulation.setDeviceMetricsOverride', { width: 1280, height: 720, deviceScaleFactor: 1, mobile: false });
    await cmd('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'light' }, { name: 'prefers-reduced-motion', value: 'no-preference' }] });
    await cmd('Page.navigate', { url }); for (let i = 0; i < 300 && !(await ev('window.READY===true').catch(() => false)); i++) await new Promise(r => setTimeout(r, 100));
    await new Promise(r => setTimeout(r, 300)); // 大きさが決まるのを待つ
    for (let i = 0; i <= last; i++) {
      await ev(`STEP(${i * 1000 / FPS},${set.has(i)})`); if (!set.has(i)) continue;
      const r = await cmd('Page.captureScreenshot', { format: 'jpeg', quality: 96 }); fs.writeFileSync(path.join(out, what === 'stills' ? `s${String(i).padStart(5, '0')}.jpg` : `f${String(i).padStart(5, '0')}.jpg`), Buffer.from(r.data, 'base64'));
    }
    const err = await ev('window.ERR||""'); if (err) throw new Error(err); ws.close();
  } finally { c.kill(); await new Promise(r => setTimeout(r, 300)); fs.rmSync(ud, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); }
}
const t0 = Date.now(); const rs = await Promise.allSettled(Array.from({ length: n }, (_, k) => worker(want.filter((_, i) => i % n === k)))); server.close();
for (const r of rs) if (r.reason) { console.error(r.reason); process.exitCode = 1; }
console.log(id, want.length, 'コマ', ((Date.now() - t0) / 1000).toFixed(1), '秒');
