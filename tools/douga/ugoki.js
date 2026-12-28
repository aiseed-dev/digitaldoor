// 撮る時だけ、立体図の頁の最後に読む。台本(CUES)の文の時刻に合わせて、扉を動かす。
// D は door3d.js の中の道具(toru.mjs が、送り出す時だけ外に出す)。
(() => {
  const D = window.D, C = window.CUES, { V, M, P, L, RING } = D;
  const el = (id, html) => { const e = document.createElement('div'); e.id = id; e.innerHTML = html || ''; document.body.append(e); return e; };
  const jimaku = el('jimaku'), fuda = el('fuda'), maku = el('maku', '<b></b><span>door.aiseed.dev</span><small></small>');
  document.querySelector('#stage').append(fuda); fuda.hidden = true; maku.style.opacity = 0;
  maku.children[0].textContent = C.title; maku.children[2].textContent = '声 ' + C.voice;
  const until = s => D.tween('movie', s * 1000 - performance.now(), () => {}, k => k, true);
  const at = (i, d = 0) => until(C.cues[i].start + d);           // i 番目の文の初めから d 秒
  const go = p => { p.catch(e => { throw e; }); };
  const say = (t, s) => { fuda.hidden = !t; fuda.textContent = t || ''; fuda.dataset.s = s || ''; };
  const hud = k => document.querySelector(`#hud li[data-k="${k}"]`);
  const mark = async (k, ok = true) => { hud(k).dataset.s = 'run'; await D.wait(380); hud(k).dataset.s = ok ? 'ok' : 'ng'; };
  const blink = async (m, n = 2) => { for (let i = 0; i < n; i++) { await D.glow(m, 1, 320); await D.glow(m, .3, 320); } };
  const view = (p, ms = 1200) => go(D.camTo({ ...P.front, ...p }, ms));
  const NEAR = { ...P.xray, az: -.5, pol: 1.45, target: V(-.02, 1.27, -.1), r: 3.75 };   // 扉の上のコントローラまで入る視点
  const start = V(-1.0, 1.0, 1.0);
  const phoneIn = async (ms = 1300) => {
    D.phone.position.copy(start); D.phone.rotation.set(-.25, .35, 0); D.phone.visible = true;
    await D.tween('scene', ms, k => { D.phone.position.lerpVectors(start, D.tapPos, k); D.phone.rotation.set(-.25 - .3 * k, .35 - .35 * k, 0); });
  };
  const phoneOut = (ms = 900) => D.tween('scene', ms, k => { D.phone.position.lerpVectors(D.tapPos, start, k); }).then(() => { D.phone.visible = false; });
  const toCtrl = async () => { D.setRing('run'); go(D.glow(M.reader, .5)); await D.pulse(D.pathReaderCtrl, 800); D.setLed('run'); go(D.glow(M.ctrl, .7)); };
  const toLock = async () => { await D.pulse(D.pathCtrlHinge.concat([D.lockCase.getWorldPosition(V(0, 0, 0))]), 800, RING.ok); go(D.glow(M.lock, .9)); await D.boltTo(false, 450); };
  const allow = () => { D.setRing('ok'); D.setLed('ok'); };
  const close = async () => { await D.doorTo(0, 1500); await D.boltTo(true, 450); D.setRing('idle'); D.setLed('idle'); for (const m of [M.lock, M.ctrl, M.reader]) go(D.glow(m, 0, 500)); };
  const solid = () => { D.setT(1); };
  const xrayNow = () => { D.setXray(true, 1); D.jump(NEAR); };
  // 業務システムとの連携は出さない(matter では、二つ目のアプリの印に使う)
  L.biz.style.display = L.intercom.style.display = 'none'; D.bizNode.scale.set(0, 0, 0); D.linkBiz.visible = false;
  [...document.querySelectorAll('.lab')].find(e => e.textContent.startsWith('物理キー')).style.display = 'none';
  // 鍵の発行の印は左に置き、右を「扉の判断」の欄に空ける
  D.issuePos.set(-1.35, 2.0, .5); D.issueNode.position.copy(D.issuePos); D.linkIssue.geometry.setFromPoints([D.issuePos, D.ctrlPos]); D.linkIssue.computeLineDistances();
  D.phone.scale.setScalar(1.6);

  // 右上の表。行は [文, 印]。印は ok、ng、off(消した物)
  const hyou = el('hyou'); document.querySelector('#stage').append(hyou); hyou.hidden = true;
  const table = (title, rows) => { hyou.hidden = !title; hyou.innerHTML = ''; const b = document.createElement('b'); b.textContent = title || ''; hyou.append(b); for (const [s, k] of rows || []) { const d = document.createElement('div'); d.textContent = s; d.dataset.s = k || ''; hyou.append(d); } };
  const nameOf = (l, text) => { l.lastChild.textContent = text; };
  const hide = (...ls) => { for (const l of ls) l.style.display = 'none'; };
  const noIssue = () => { hide(L.issue); D.issueNode.scale.set(0, 0, 0); D.linkIssue.visible = false; };
  const relink = (l, a, b) => { l.geometry.setFromPoints([a, b]); l.computeLineDistances(); };
  const badge = (color, draw) => D.icon(g => { g.fillStyle = color; g.fill(); g.strokeStyle = g.fillStyle = '#fff'; draw(g); });   // 色を変えた印
  const screen = c => { D.phone.children[1].material.color.copy(D.col(c)); };
  const shake = () => { const x = D.phone.position.x; return D.tween('scene', 500, k => { D.phone.position.x = x + Math.sin(k * Math.PI * 5) * .014 * (1 - k); }, k => k); };
  const deny = async text => { D.setRing('ng'); D.setLed('ng'); say(text, 'ng'); await shake(); };
  const calm = () => { D.setRing('idle'); D.setLed('idle'); for (const m of [M.lock, M.ctrl, M.reader]) go(D.glow(m, 0, 400)); };
  const checks = async (...ks) => { for (const k of ks) await mark(k); };
  const ALL = ['issuer', 'sig', 'scope', 'rev', 'time'];
  const slide = (o, to, ms) => { const a = o.position.clone(); return D.tween('scene', ms, k => { o.position.lerpVectors(a, to, k); }); };
  const cover = async (fn) => {   // 場面を切り替える間だけ、画面を覆う
    await D.tween('fade', 250, k => { maku.style.opacity = k; [...maku.children].forEach(c => { c.hidden = true; }); }, k => k);
    fn(); await D.tween('fade', 300, k => { maku.style.opacity = 1 - k; }, k => k);
  };
  const tube = (pts, color = '#3d8fe0') => {   // 太い線。grow で端から伸ばす
    const path = new THREE.CurvePath(); for (let i = 1; i < pts.length; i++) path.add(new THREE.LineCurve3(pts[i - 1], pts[i]));
    const g = new THREE.TubeGeometry(path, 160, .011, 10), m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: D.col(color), depthTest: false, transparent: true }));
    m.renderOrder = 6; const n = g.index.count; g.setDrawRange(0, 0); D.world.add(m);
    return ms => D.tween('scene', ms, k => { g.setDrawRange(0, Math.floor(n * k / 60) * 60); });
  };

  const play = {
    async hiraku() {
      await at(1); D.setXray(true, 900); view(NEAR, 1400); L.ctrl.style.display = L.lock.style.display = L.issue.style.display = 'none'; D.issueNode.scale.set(0, 0, 0); D.linkIssue.visible = false;
      await blink(M.reader, 3);
      await at(2); L.ctrl.style.display = ''; go(D.glow(M.reader, 0)); await blink(M.ctrl, 3);
      await at(3); L.lock.style.display = ''; go(D.glow(M.ctrl, 0)); go(D.glow(M.lock, 1)); await D.wait(700); await D.boltTo(false, 600); await D.wait(300); await D.boltTo(true, 600); go(D.glow(M.lock, 0));
      await at(4); await phoneIn(1700); await toCtrl();
      await at(5); D.hudReset(true, '扉の判断');
      await at(6); await mark('issuer'); await at(6, 1.7); await mark('sig');
      await at(7); await mark('scope'); await at(7, 1.5); await mark('rev'); await at(7, 3.4); await mark('time');
      await at(8); allow(); await toLock(); say('解錠', 'ok');
      await at(9, -.4); D.hudReset(false); go(phoneOut()); D.setXray(false, 800); view(P.front, 1000); await D.wait(500); await D.doorTo(88, 1500);
      await at(10); await close(); say('施錠  記録しました');
      await at(11); say(''); view({ az: -.2, r: 3.9 }, 2600);
    },
    async kireta() {
      solid(); xrayNow(); D.setLink(1); await at(0, .5); D.setNet(false); say('ネットワーク 切れています', 'warn');
      await at(1); go(D.pulse([D.issuePos, D.issuePos.clone().lerp(D.ctrlPos, .4)], 1200, RING.ng));
      await at(2); await blink(M.ctrl, 3);
      await at(3); D.hudReset(true, '扉だけで確かめる'); document.querySelector('#net').hidden = true; await phoneIn(1300); await toCtrl(); for (const k of ['issuer', 'sig', 'scope', 'rev', 'time']) await mark(k);
      await at(4); allow(); say('解錠', 'ok'); await toLock(); go(phoneOut()); await D.doorTo(88, 1200);
      await at(5); D.hudReset(false); go(close()); say('記録は、扉の中に'); await blink(M.ctrl, 2);
      await at(6); say('ネットワーク 切れています', 'warn'); D.setRing('idle'); await D.pulse([D.issuePos, D.issuePos.clone().lerp(D.ctrlPos, .4)], 1200, RING.ng);
      await at(7); say('この時に効くのは、期限'); D.hudReset(true, '扉の判断'); document.querySelector('#net').hidden = true; for (const k of ['issuer', 'sig', 'scope', 'rev']) hud(k).hidden = true; await mark('time', false);
      await at(8); say('短い期限の鍵を、つながった時に出し直す');
    },
    async tometa() {
      solid(); xrayNow(); D.setLink(1); D.phone.position.copy(start); D.phone.rotation.set(-.2, .35, 0); D.phone.visible = true; say('退去した人の鍵');
      await at(1); say('管理者が、鍵を止める', 'ng');
      await at(2); await D.pulse([D.issuePos, D.ctrlPos], 1300, RING.ng); D.setLed('ok'); await blink(M.ctrl, 1); say('失効の一覧に載った', 'ng');
      await at(3); say(''); D.setLed('idle'); D.hudReset(true, '扉の判断'); await phoneIn(1000); await toCtrl(); await mark('issuer'); await mark('sig'); await mark('scope');
      await at(4, .3); await mark('rev', false); D.setRing('ng'); D.setLed('ng');
      await at(5); say('開きません', 'ng'); const x = D.phone.position.x; await D.tween('scene', 500, k => { D.phone.position.x = x + Math.sin(k * Math.PI * 5) * .014 * (1 - k); }, k => k);
      await D.wait(900); await phoneOut(1100);
      await at(6); D.hudReset(false); say('一人の鍵を、全部まとめて止める'); D.setRing('idle'); D.setLed('idle'); go(D.glow(M.ctrl, 0)); go(D.glow(M.reader, 0)); D.setXray(false, 900); view(P.front, 1400);
    },
    async kasai() {
      solid(); xrayNow(); L.issue.style.display = 'none'; D.issueNode.scale.set(0, 0, 0); D.linkIssue.visible = false; document.querySelector('#alarm').hidden = false; say('火災の信号', 'warn');
      await at(0, .6); await D.pulse([V(1.5, 2.42, -.2), V(.6, 2.42, -.2), D.ctrlPos], 1100, RING.warn); D.setLed('warn'); go(D.glow(M.ctrl, .8));
      await at(1); await blink(M.ctrl, 2);
      await at(2); say('錠は閉じたまま', 'warn'); go(D.glow(M.lock, .9));
      await at(3, -.3); await D.tween('fade', 250, k => { maku.style.opacity = k; maku.style.visibility = 'visible'; [...maku.children].forEach(c => { c.hidden = true; }); }, k => k);
      D.setXray(false, 1); D.jump(P.inside); D.setInsideK(1); go(D.glow(M.lock, 0, 1)); say('玄関の中から'); await D.tween('fade', 300, k => { maku.style.opacity = 1 - k; }, k => k);
      L.lock.style.display = L.ctrl.style.display = 'none'; await at(3, 1.6); view({ ...P.inside, target: V(-.3, 1.2, -.1), r: 1.7 }, 1300);
      await at(4, .2); await D.boltTo(false, 1000); await D.wait(400); view(P.inside, 1500); await D.doorTo(78, 1500);
      await at(5); await D.doorTo(0, 1700); say('扉は閉まっている', 'warn');
      await at(6); view({ ...P.inside, r: 2.3 }, 2500);
    },
    async koukan() {
      solid(); noIssue(); hide(L.reader, L.ctrl, L.lock); await at(0, .8); view({ az: -.3, r: 4.0 }, 2500);
      await at(1); D.setXray(true, 700); view(NEAR, 1300); L.reader.style.display = L.lock.style.display = ''; go(blink(M.reader, 3)); await blink(M.lock, 3);
      await at(2); go(D.glow(M.reader, 0)); go(D.glow(M.lock, 0)); L.ctrl.style.display = ''; hide(L.reader);
      const parts = D.world.children.filter(o => o.material === M.reader || o === D.ring), home = parts.map(o => o.position.clone()), off = V(-.55, .1, .75);
      const move = (out, ms) => Promise.all(parts.map((o, i) => slide(o, out ? home[i].clone().add(off) : home[i], ms)));
      const CLOSE = { ...P.front, az: -.5, pol: 1.42, r: 2.3, target: V(-.42, 1.15, .1) };
      await at(3, -.2); say('今のリーダー'); hide(L.lock); view(CLOSE, 900); await D.wait(500); await move(true, 1100); parts.forEach(o => { o.visible = false; }); await D.wait(250);
      M.reader.color.copy(D.col('#2f3b47')); parts.forEach(o => { o.visible = true; }); say('新しいリーダー', 'ok'); await move(false, 1200); D.setRing('ok'); await blink(M.reader, 1); D.setRing('idle'); go(D.glow(M.reader, 0));
      await at(4); say('今の電子錠'); L.lock.style.display = ''; await D.boltTo(false, 300); await D.doorTo(62, 900);
      const L0 = D.lockCase.position.clone(), B0 = D.bolt.position.clone(), gone = V(-.5, 0, 0);
      await Promise.all([slide(D.lockCase, L0.clone().add(gone), 900), slide(D.bolt, B0.clone().add(gone), 900)]); D.lockCase.visible = D.bolt.visible = false; await D.wait(200);
      M.lock.color.copy(D.col('#c98a3a')); D.lockCase.visible = D.bolt.visible = true; say('新しい電子錠', 'ok'); await Promise.all([slide(D.lockCase, L0, 900), slide(D.bolt, B0, 900)]);
      await D.doorTo(0, 900); await D.boltTo(true, 300);
      await at(5, -.3); say(''); view(NEAR, 1000); await blink(M.ctrl, 3);
      await at(6); L.reader.style.display = ''; say('つなぎ方を決めておく'); go(D.pulse(D.pathReaderCtrl, 1200)); await D.wait(1300); await D.pulse(D.pathCtrlHinge, 1200);
    },
    async nise() {
      solid(); xrayNow(); noIssue(); screen('#e2574c'); D.phone.position.copy(start); D.phone.rotation.set(-.2, .35, 0); D.phone.visible = true; say('作った偽の鍵', 'ng');
      await at(0, 1.4); await phoneIn(1200); await toCtrl(); D.hudReset(true, '扉の判断');
      await at(1, .4); await mark('issuer', false); say('知らない発行者', 'ng');
      await at(2); await deny('開きません'); await D.wait(700); await phoneOut(800);
      await at(3); calm(); D.hudReset(false); screen('#e0a030'); say('期限を書き換えた鍵', 'warn'); await phoneIn(1300); await toCtrl(); D.hudReset(true, '扉の判断');
      await at(4); await mark('issuer'); await mark('sig', false); say('署名が合わない', 'ng');
      await at(5); await deny('開きません'); await D.wait(600); await phoneOut(800);
      await at(6); D.hudReset(false); calm(); say(''); table('扉の記録', [['認証  拒否  知らない発行者', 'ng'], ['認証  拒否  署名が合わない', 'ng']]); await blink(M.ctrl, 2);
      await at(7); table(''); L.issue.style.display = ''; D.linkIssue.visible = true; D.issueNode.scale.set(.24, .24, 1); go(D.glow(M.ctrl, 0)); say('鍵を作れるのは、発行者の鍵を持つ人だけ');
    },
    async router() {
      solid(); xrayNow(); D.setLink(1); D.issueNode.scale.set(0, 0, 0); nameOf(L.issue, 'ルーター');
      const wave = g => { for (const r of [16, 32, 48]) { g.beginPath(); g.arc(64, 92, r, Math.PI * 1.25, Math.PI * 1.75); g.stroke(); } g.beginPath(); g.arc(64, 92, 5, 0, 7); g.fill(); };
      const ok = badge('#1c5fa6', wave), bad = badge('#b3392f', wave); ok.position.copy(D.issuePos); bad.position.copy(D.issuePos); bad.visible = false;
      await at(0, .9); ok.visible = false; bad.visible = true; nameOf(L.issue, 'ルーター(乗っ取られた)'); for (let i = 0; i < 3; i++) { await D.tween('scene', 220, k => { bad.scale.set(.24 + .06 * k, .24 + .06 * k, 1); }); await D.tween('scene', 220, k => { bad.scale.set(.3 - .06 * k, .3 - .06 * k, 1); }); }
      await at(1); say('「開けろ」という命令', 'ng'); for (let i = 0; i < 2; i++) await D.pulse([D.issuePos, D.ctrlPos], 1000, RING.ng);
      await at(2); D.setLed('run'); say('相手を確かめる'); await blink(M.ctrl, 3);
      await at(3); D.setLed('ng'); say('命令を断りました', 'ng'); go(D.pulse([D.ctrlPos, D.ctrlPos.clone().lerp(D.issuePos, .5)], 700, RING.ng)); await D.glow(M.lock, .8, 500); await D.wait(900); go(D.glow(M.lock, 0));
      await at(4, -.2); calm(); say('住人の鍵'); D.hudReset(true, '扉の判断'); document.querySelector('#net').hidden = true; await phoneIn(1100); await toCtrl(); await checks(...ALL);
      await at(5); allow(); say('解錠', 'ok'); await toLock(); go(phoneOut()); await D.doorTo(80, 1100); D.hudReset(false); go(close());
      await at(6); say('扉は、自分で決めている');
    },
    async yoyaku() {
      solid(); xrayNow(); D.setLink(1); D.phone.position.copy(start); D.phone.rotation.set(-.2, .35, 0); D.phone.visible = true; nameOf(L.issue, '鍵の発行(宿の人の手元)');
      const clock = (s, k) => say('扉の時計  ' + s, k), only = () => { D.hudReset(true, '扉の判断'); document.querySelector('#net').hidden = true; for (const k of ['issuer', 'sig', 'scope', 'rev']) hud(k).hidden = true; };
      await at(0, .5); await D.pulse([D.issuePos, start], 1300); screen('#9fe0bd');
      await at(1); table('予約の鍵', [['始まり  10 日 15:00'], ['終わり  12 日 10:00']]);
      await at(3); table(''); clock('10 日 14:00'); only(); await phoneIn(1000); await toCtrl(); await mark('time', false);
      await at(4); D.setRing('ng'); D.setLed('ng'); clock('10 日 14:00', 'ng'); await shake(); await D.wait(500); await phoneOut(700);
      await at(5); calm(); clock('10 日 15:00'); only(); await phoneIn(900); await toCtrl(); await mark('time'); allow(); clock('10 日 15:00', 'ok'); await toLock(); go(phoneOut(700)); await D.doorTo(80, 1000); await close();
      await at(6); clock('12 日 10:01'); only(); await phoneIn(900); await toCtrl(); await mark('time', false); D.setRing('ng'); D.setLed('ng'); clock('12 日 10:01', 'ng'); await shake(); await phoneOut(700);
      await at(7); D.hudReset(false); calm(); D.setNet(false); say('ネットワークが切れていても、期限は効く', 'warn'); await blink(M.ctrl, 2);
      await at(8); D.setNet(true); say(''); go(D.glow(M.ctrl, 0)); D.setXray(false, 900); view(P.front, 1500);
    },
    async koujou() {
      solid(); noIssue(); D.jump({ ...P.front, az: -.5, r: 4.4 }); hide(L.reader, L.lock, L.ctrl);
      // 工場の場面は、扉と枠と機器だけを残す
      const keep = new Set([M.frame, M.leaf, M.metal, M.lock, M.bolt, M.reader, D.ringMat]), away = D.world.children.filter(o => o.isMesh && !(keep.has(o.material) && Math.abs(o.position.x) < .7 && Math.abs(o.position.y - 1.372) > .01));
      away.forEach(o => { o.visible = false; }); say('工場');
      const pub = ['更新を確かめる鍵'], cert = ['機器の証明書'];
      await at(0, .6); table('扉の中', [['扉を開ける鍵  無し', 'ok']]);
      await at(1); table('扉の中', [pub, cert, ['扉を開ける鍵  無し', 'ok']]); view({ ...P.front, az: -.2, r: 4.1 }, 3200);
      await at(2, -.3); await cover(() => { away.forEach(o => { o.visible = true; }); xrayNow(); L.ctrl.style.display = ''; say('据付の日'); table('扉の中', [pub, cert, ['試しの鍵', 'ng']]); });
      await phoneIn(900); await toCtrl(); allow(); await toLock(); await phoneOut(600);
      await at(3); await D.boltTo(true, 400); calm(); table('扉の中', [pub, cert, ['試しの鍵', 'off']]); say('試しの鍵を消しました', 'ok');
      await at(4); D.setLink(1); D.linkIssue.visible = true; D.issueNode.scale.set(.24, .24, 1); L.issue.style.display = ''; nameOf(L.issue, '持ち主'); await D.pulse([D.issuePos, D.ctrlPos], 1100, RING.ok); table('扉の中', [pub, cert, ['持ち主の公開鍵', 'ok']]); say('引き渡し'); await blink(M.ctrl, 1);
      await at(5); say('持ち主が出した鍵'); screen('#9fe0bd'); D.phone.position.copy(start); D.phone.visible = true; await D.pulse([D.issuePos, start], 700, RING.ok); await phoneIn(900); await toCtrl(); allow(); await toLock(); say('解錠', 'ok'); go(phoneOut(700)); await D.doorTo(80, 1000);
      await at(6); say(''); table(''); go(close()); D.setXray(false, 900); view(P.front, 1600);
    },
    async sekkei() {
      solid(); noIssue(); D.jump({ ...P.front }); hide(L.reader, L.lock, L.ctrl); await at(0, .8);
      const far = { ...NEAR, r: 4.0, target: V(.08, 1.32, -.1) }; D.setXray(true, 900); view(far, 1500); L.reader.style.display = L.lock.style.display = L.ctrl.style.display = ''; await D.wait(1000); go(blink(M.reader, 2)); go(blink(M.ctrl, 2)); await blink(M.lock, 2);
      const outlet = V(.8, 1.45, -.5), con = D.box(.02, .12, .075, M.intercom, .84, 1.45, -.5); con.material = new THREE.MeshBasicMaterial({ color: D.col('#ffffff'), depthTest: false, transparent: true }); con.renderOrder = 6; con.visible = false;
      const power = tube([outlet, V(.8, 2.3, -.5), V(.8, 2.3, -.2), V(.05, 2.3, -.2), V(.05, 2.2, -.2)], '#e08a1e'), sig = tube(D.pathReaderCtrl), hin = tube(D.pathCtrlHinge.concat([V(-.3, 1.05, -.045), V(-.7, 1.05, -.045)]));
      await at(1); for (const m of [M.reader, M.ctrl, M.lock]) go(D.glow(m, 0)); say('線の通り道');
      await at(2); con.visible = true; D.lab('コンセント', () => outlet.clone(), 'b', () => 1); say('電源の線', 'warn'); await D.wait(300); await power(2200);
      await at(3); say('リーダーの線'); await sig(2600);
      await at(4); say('電子錠の線'); await hin(2600);
      await at(5); say('後から引き直せる', 'ok'); for (let i = 0; i < 2; i++) await D.pulse(D.pathReaderCtrl, 1100, RING.ok);
      await at(6); await D.wait(200); go(blink(M.reader, 2)); await blink(M.lock, 2);
    },
    async namae() {
      solid(); xrayNow(); D.setLink(1); nameOf(L.issue, '鍵を出した人の手元'); say('住人');
      await at(0, .3); await phoneIn(1300); await toCtrl();
      await at(1); say('鍵が運ぶ物'); table('鍵の中', [['番号  7F3A'], ['署名'], ['名前  無し', 'ok']]);
      await at(2); table(''); say(''); D.hudReset(true, '扉の判断'); document.querySelector('#net').hidden = true; await checks('issuer', 'sig', 'scope', 'rev', 'time'); allow(); say('解錠', 'ok'); await toLock(); go(phoneOut(700)); await D.doorTo(80, 1000);
      await at(3); D.hudReset(false); say(''); go(close()); table('扉の記録', [['18:02  7F3A  解錠']]); await D.wait(1500); table('扉の記録', [['18:02  7F3A  解錠'], ['18:03  自動  施錠']]);
      await at(4); say('手元の台帳  7F3A = 住人'); await D.pulse([D.ctrlPos, D.issuePos], 1100); for (let i = 0; i < 2; i++) { await D.tween('scene', 260, k => { D.issueNode.scale.set(.24 + .08 * k, .24 + .08 * k, 1); }); await D.tween('scene', 260, k => { D.issueNode.scale.set(.32 - .08 * k, .32 - .08 * k, 1); }); }
      await at(5); say(''); table('扉を作った会社', [['住む人の名簿  無し', 'ok']]);
      await at(6); D.setXray(false, 900); D.setLink(0); view({ az: -.2, r: 4 }, 2600);
    },
    async genba() {
      const IN = { ...P.inside, target: V(0, 1.36, -.2), r: 2.75, pol: 1.52 };
      solid(); noIssue(); D.jump(IN); D.setInsideK(1); D.setLed('ng'); go(D.glow(M.ctrl, 0)); say('コントローラが動かない', 'ng');
      await at(0, .4); for (let i = 0; i < 3; i++) { D.setLed('ng'); await D.wait(350); D.setLed('idle'); await D.wait(350); } D.setLed('ng');
      await at(1); hide(L.ctrl); say('つまみは、いつでも手で回る', 'ok'); await D.boltTo(false, 900); await D.wait(300); await D.doorTo(70, 1200); await D.wait(500); await D.doorTo(0, 1200); await D.boltTo(true, 400);
      const parts = D.world.children.filter(o => o === D.ctrlBox || o.material === D.ledMat), home = parts.map(o => o.position.clone()), off = V(-.3, -.2, -.3);
      const move = (out, ms) => Promise.all(parts.map((o, i) => slide(o, out ? home[i].clone().add(off) : home[i], ms)));
      const NEARC = { ...IN, target: V(0, 1.9, -.2), r: 1.5 };
      await at(2, -.2); L.ctrl.style.display = ''; hide(L.lock); view(NEARC, 1200); say('線を抜く', 'warn'); await D.wait(1300); D.setLed('idle'); hide(L.ctrl); say('切り離しました', 'warn'); await move(true, 1200); parts.forEach(o => { o.visible = false; });
      await at(3); M.ctrl.color.copy(D.col('#cfe3d6')); parts.forEach(o => { o.visible = true; }); say('予備のコントローラ', 'ok'); await move(false, 1500); L.ctrl.style.display = ''; D.setLed('ok'); await blink(M.ctrl, 1); go(D.glow(M.ctrl, 0));
      await at(4, -.2); L.lock.style.display = ''; say('動きを確かめる'); view(IN, 900); await D.wait(1300); D.setLed('run'); go(D.glow(M.ctrl, .6)); await D.wait(500); D.setLed('ok'); await D.pulse(D.pathCtrlHinge.concat([D.lockCase.getWorldPosition(V(0, 0, 0))]), 800, RING.ok); go(D.glow(M.lock, .9)); await D.boltTo(false, 500); say('解錠', 'ok');
      await at(5); say('記録も続いている', 'ok'); await D.boltTo(true, 400); go(D.glow(M.lock, 0)); await blink(M.ctrl, 1); go(D.glow(M.ctrl, 0));
      await at(6); D.setLed('idle'); say(''); view(P.inside, 2600);
    },
    async aliro() {
      const PH = V(-.98, 1.2, .42), CLOSE = { ...P.front, az: -.42, pol: 1.45, r: 2.15, target: V(-.62, 1.2, .1) }; solid(); noIssue(); D.jump({ ...P.front }); hide(L.lock, L.ctrl);
      const steps = ['1  リーダーが身元を示す', '2  本物かを確かめる', '3  毎回違う問いを出す', '4  署名で答える'], upTo = n => table('Aliro のやり取り', steps.slice(0, n).map((s, i) => [s, i === n - 1 ? 'ok' : '']));
      const toPhone = () => D.pulse([D.readerPos, PH], 900), toReader = () => D.pulse([PH, D.readerPos], 900, RING.ok);
      const labs = [D.lab('リーダー', () => D.readerPos.clone(), '', () => 1), D.lab('スマートフォン', () => D.phone.position.clone().add(V(0, -.13, 0)), 'b', () => 1)]; labs[1].style.display = 'none';
      await at(0); view(CLOSE, 1300); D.phone.scale.setScalar(1.5); D.phone.position.copy(start); D.phone.visible = true; D.phone.rotation.set(-.2, .3, 0); await slide(D.phone, PH, 1300); labs[1].style.display = '';
      await at(1); D.setRing('run'); upTo(1); await toPhone(); go(D.glow(M.reader, .6));
      await at(2); upTo(2); go(D.glow(M.reader, 0)); for (let i = 0; i < 2; i++) { screen('#ffffff'); await D.wait(300); screen('#9cc8f5'); await D.wait(300); } screen('#9fe0bd');
      await at(3); upTo(3); await toPhone(); await D.wait(300); await toPhone();
      await at(4); upTo(4); await toReader(); D.setRing('ok');
      await at(5); say('写した答えは、次の問いに合わない', 'warn');
      await at(6); say('ここまでが Aliro');
      await at(7); table(''); say('ここからは、扉のコントローラ'); labs.forEach(l => { l.style.display = 'none'; }); D.phone.visible = false; D.setXray(true, 700); L.ctrl.style.display = ''; view(NEAR, 1200); await D.pulse(D.pathReaderCtrl, 1000); D.setLed('run'); await blink(M.ctrl, 2);
    },
    async matter() {
      solid(); D.setLink(1); D.bizPos.set(1.2, 1.95, .5); D.bizNode.position.copy(D.bizPos); D.issueNode.scale.set(0, 0, 0); D.bizNode.scale.set(0, 0, 0); hide(L.reader, L.ctrl);
      const home = g => { g.beginPath(); g.moveTo(28, 66); g.lineTo(64, 34); g.lineTo(100, 66); g.moveTo(40, 60); g.lineTo(40, 96); g.lineTo(88, 96); g.lineTo(88, 60); g.stroke(); };
      const a = badge('#1c5fa6', home), b = badge('#2d7a52', home), g = badge('#8d98a5', home), lock = D.lockCase.getWorldPosition(V(0, 0, 0)); a.position.copy(D.issuePos); g.position.copy(D.issuePos); g.visible = false; b.position.copy(D.bizPos);
      nameOf(L.issue, '一つ目の家のアプリ'); nameOf(L.biz, '二つ目の家のアプリ'); L.biz.style.display = ''; relink(D.linkIssue, D.issuePos, lock); relink(D.linkBiz, D.bizPos, lock); D.linkBiz.visible = true;
      const V2 = { ...NEAR, az: -.3, r: 4.0, target: V(-.05, 1.3, 0) }; D.setXray(true, 1); D.jump(V2);
      const send = async (from, open, color) => { await D.pulse([from, lock], 1100, color); go(D.glow(M.lock, .9)); await D.boltTo(!open, 600); say(open ? '解錠' : '施錠', open ? 'ok' : ''); await D.wait(500); go(D.glow(M.lock, 0)); };
      await at(0, .6); await blink(M.lock, 2); go(D.glow(M.lock, 0));
      await at(1); await send(D.issuePos, true, RING.run);
      await at(2); await send(D.bizPos, false, RING.ok);
      await at(3); say('管理者が二人いる');
      await at(4); say('一つ目の登録を外した', 'warn'); a.visible = false; g.visible = true; D.linkIssue.visible = false; L.issue.classList.add('off');
      await at(5); await send(D.bizPos, true, RING.ok);
      await at(6); say('登録した先の一覧を見る'); go(D.boltTo(true, 500)); await blink(M.lock, 2);
    },
  };
  // 一コマごとに、字幕と終わりの画面
  const caption = () => {
    const t = performance.now() / 1000, c = C.cues.find(c => t >= c.start - .1 && t < c.end);
    jimaku.textContent = c ? c.text : ''; const k = Math.min(1, Math.max(0, (t - C.end) / .5));
    if (k > 0) { [...maku.children].forEach(c => { c.hidden = false; }); maku.style.opacity = k; }
    requestAnimationFrame(caption);
  };
  requestAnimationFrame(caption);
  play[C.id]().catch(e => { window.ERR = String(e && e.stack || e); });
  window.READY = true;
})();
