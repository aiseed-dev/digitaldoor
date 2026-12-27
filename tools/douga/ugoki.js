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
  // 業務システムとの連携は、この四本では話さないので出さない
  L.biz.style.display = L.intercom.style.display = 'none'; D.bizNode.scale.set(0, 0, 0); D.linkBiz.visible = false;
  [...document.querySelectorAll('.lab')].find(e => e.textContent.startsWith('物理キー')).style.display = 'none';
  // 鍵の発行の印は左に置き、右を「扉の判断」の欄に空ける
  D.issuePos.set(-1.35, 2.0, .5); D.issueNode.position.copy(D.issuePos); D.linkIssue.geometry.setFromPoints([D.issuePos, D.ctrlPos]); D.linkIssue.computeLineDistances();
  D.phone.scale.setScalar(1.6);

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
