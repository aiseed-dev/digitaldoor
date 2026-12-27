// 撮る時だけ、立体図の頁の一番初めに読む。時計と乱数を、撮る側が決める(何度撮っても同じ絵になる)。
(() => {
  let now = 0, waiting = [], seed = 7;
  performance.now = () => now;
  Math.random = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
  window.requestAnimationFrame = f => waiting.push(f);
  const ch = new MessageChannel(); let done; ch.port1.onmessage = () => done();
  const turn = () => new Promise(r => { done = r; ch.port2.postMessage(0); });
  window.STEP = async (ms, draw) => { now = ms; window.DRAW = draw; const w = waiting; waiting = []; for (const f of w) f(ms); await turn(); };
})();
