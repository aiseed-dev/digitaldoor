/* デジタルドア — トップの頁の扉。「鍵をかざす」の四つの場面を見せる。文と判断の順は立体図(door3d.js)と同じ。 */
(() => {
  'use strict';
  const scene = document.getElementById('scene');
  const checks = [...document.querySelectorAll('#checks li')];
  const [word, note] = document.getElementById('result').children;
  const buttons = [...document.querySelectorAll('.keys button')];
  // marks: 発行者、署名、この扉の鍵か、失効の一覧、期限。y は合格、n は不合格、- は見ない
  const SCENES = {
    home: { marks: 'yyyyy', door: 'open', led: 'ok', word: '解錠', note: '扉が自分で確かめて、錠を開けました。扉は、住人が手で開けます' },
    offline: { marks: 'yyyyy', door: 'open', led: 'ok', net: 'off', word: '解錠', note: 'ネットワークなしで、扉だけで確かめました。扉は、住人が手で開けます' },
    revoked: { marks: 'yyyn-', door: 'shut', led: 'ng', word: '拒否', note: '署名が正しくても、止めた鍵では開きません' },
    fire: { marks: '-----', door: 'shut', led: 'warn', phone: 'off', word: '閉じたまま', note: '中からは、つまみを回せばいつでも開きます。信号は記録に残します' },
  };
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const wait = ms => new Promise(done => setTimeout(done, still ? 0 : ms));
  const say = (w, n) => { word.textContent = w; note.textContent = n; };
  let turn = 0;

  async function play(name) {
    const s = SCENES[name], mine = ++turn, d = scene.dataset;
    buttons.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.scene === name)));
    d.door = 'shut'; d.phone = 'off'; d.led = ''; d.net = s.net || 'on';
    checks.forEach(li => { li.className = ''; });
    say('', '');
    await wait(700);
    if (mine !== turn) return;
    d.phone = s.phone || 'on';
    await wait(500);
    for (const [i, mark] of [...s.marks].entries()) {
      if (mark === '-') continue;
      if (mine !== turn) return;
      checks[i].className = mark;
      await wait(230);
    }
    if (mine !== turn) return;
    d.led = s.led; say(s.word, s.note);
    await wait(1100); // 錠が開いてから、人が扉を開けるまで
    if (mine === turn) d.door = s.door;
  }
  buttons.forEach(b => b.addEventListener('click', () => play(b.dataset.scene)));
})();
