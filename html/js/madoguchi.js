/* デジタルドア — お問い合わせと照会(/contact/)の頁のスクリプト。
 *
 * 仕様は docs/窓口仕様書.md(4 章と 5 章)。外の SDK もライブラリも読まず、
 * 窓口のサーバーの API を fetch で呼ぶ。
 *
 * - 基の URL は main の data-madoguchi から読む。ここに URL を書かない。
 * - サインインは同じタブで窓口のサーバーの /login/ へ行き、提供者の頁を通って、
 *   この頁に ?code= か ?error= で戻る(4.2 から 4.7)。
 * - 控え(サインインを始めたタブの印)と札は sessionStorage だけに置く。控えはサーバーへ
 *   ハッシュだけを送り、札に替える時に控えそのものを送って、同じタブである事を確かめる。
 * - サーバーから来た文字は textContent で入れる(12 章)。
 *
 * 前半は DOM に頼らない純粋な関数で、node からも読める(tests/sitebuild/test_madoguchi_js.py)。
 */
(function () {
  "use strict";

  var TOKEN_KEY = "madoguchi.token";
  var HIKAE_KEY = "madoguchi.hikae";
  var SHEET_FORMAT = "digitalkey-shoukai/1";
  var LIMITS = { subject: 200, body: 5000 };
  var PROVIDER_LABELS = { google: "Google", apple: "Apple" };

  var TEXT = {
    network: "窓口につながりません。しばらくしてから、もう一度試してください",
    badSend: "送れませんでした。種類、件名、本文を確かめてください",
    signInAgain: "サインインし直してください",
    restart: "サインインをやり直してください。もう一度ボタンを押してください",
    tooMany: "続けて送りすぎました。しばらく待ってから、もう一度試してください",
    tooLong: "長すぎて送れませんでした",
    noControl: "サインインの控えがありません。もう一度ボタンを押してください",
    cancelled: "サインインが取り消されたか、うまくいきませんでした。もう一度ボタンを押してください",
    signInFailed: "サインインできませんでした。もう一度ボタンを押してください",
    preparing: "今はサインインを用意している所です。",
    sent: "送りました。返事は、サインインに使ったメールアドレスに送ります(返事が要る時)",
    empty: "件名と本文を書いてください",
    noItems: "まだ送った物はありません",
    confirmDelete: "この問い合わせを消します。元に戻せません",
    notLinked: "まだ結ばれていません",
    unreadable: "このコピーの形は読めません",
    noEnd: "期限なし"
  };

  // ---------------------------------------------------------------------
  // 純粋な関数(DOM に頼らない)
  // ---------------------------------------------------------------------

  /** 戻り先: 今の origin と、path の末尾の index.html を除いた物(4.2)。 */
  function returnURLFrom(origin, pathname) {
    return origin + String(pathname).replace(/index\.html$/, "");
  }

  /** 基の URL(data-madoguchi の値)の末尾の / を除く。 */
  function baseFrom(value) {
    return String(value || "").replace(/\/+$/, "");
  }

  /** バイトの列を小文字の 16 進にする。 */
  function toHex(bytes) {
    var out = "";
    for (var i = 0; i < bytes.length; i++) out += (bytes[i] < 16 ? "0" : "") + bytes[i].toString(16);
    return out;
  }

  /** サーバーの /login/ の URL(4.2 の 3)。 */
  function loginURL(base, name, returnURL, bind) {
    return base + "/login/" + encodeURIComponent(name) + "?next=" + encodeURIComponent(returnURL) +
      "&bind=" + encodeURIComponent(bind);
  }

  /**
   * 頁の URL から、サーバーからの戻りを読む(4.7 の 1)。code と error のどちらも無ければ isReturn は偽。
   * cleanURL は code と error を除いた URL。
   */
  function readReturn(href) {
    var u = new URL(href);
    var code = u.searchParams.get("code");
    var error = u.searchParams.get("error");
    u.searchParams.delete("code");
    u.searchParams.delete("error");
    var q = u.searchParams.toString();
    return {
      isReturn: code !== null || error !== null,
      code: code,
      error: error,
      cleanURL: u.origin + u.pathname + (q ? "?" + q : "") + u.hash
    };
  }

  /**
   * 戻りと控えを照らし合わせる(4.7 の 4)。error を先に見る。
   * 通れば {ok: true, body}(/api/session に送る本文)、通らなければ {ok: false, message}。
   */
  function checkReturn(ret, verifier) {
    if (ret.error === "cancel") return { ok: false, message: TEXT.cancelled };
    if (ret.error) return { ok: false, message: TEXT.signInFailed };
    if (typeof verifier !== "string" || !verifier) return { ok: false, message: TEXT.noControl };
    if (!ret.code) return { ok: false, message: TEXT.signInFailed };
    return { ok: true, body: { code: ret.code, verifier: verifier } };
  }

  /** /api/config の応答から、ボタンにする提供者の列 [{name, label}] を作る(5.3)。知らない名前は除く。 */
  function providerButtons(config) {
    var ps = config && Array.isArray(config.providers) ? config.providers : [];
    var out = [];
    for (var i = 0; i < ps.length; i++) {
      if (!Object.prototype.hasOwnProperty.call(PROVIDER_LABELS, ps[i])) continue;
      out.push({ name: ps[i], label: PROVIDER_LABELS[ps[i]] + " でサインイン" });
    }
    return out;
  }

  /** /api/config の limits(無い・読めない値は頁の既定)。 */
  function limitsFrom(config) {
    var l = config && config.limits;
    function pick(k) {
      var v = l && l[k];
      return typeof v === "number" && v > 0 && Math.floor(v) === v ? v : LIMITS[k];
    }
    return { subject: pick("subject"), body: pick("body") };
  }

  /** /api/config の kinds(文字の列でなければ null)。 */
  function kindsFrom(config) {
    var k = config && config.kinds;
    if (!Array.isArray(k) || !k.length) return null;
    for (var i = 0; i < k.length; i++) {
      if (typeof k[i] !== "string" || !k[i]) return null;
    }
    return k.slice();
  }

  /** 失敗の応答を頁の文にする(4.9)。status 0 はネットワークの失敗。 */
  function errorMessage(status, op) {
    if (status === 0) return TEXT.network;
    if (status === 422 && op === "send") return TEXT.badSend;
    if (status === 401) return TEXT.signInAgain;
    if (status === 413) return TEXT.tooLong;
    if (status === 429) return TEXT.tooMany;
    return "うまくいきませんでした(" + status + ")";
  }

  /** 422 の応答の detail(日本語の文の列)。列でなければ空。 */
  function detailLines(data) {
    var d = data && data.detail;
    if (!Array.isArray(d)) return [];
    return d.filter(function (x) { return typeof x === "string" && x; });
  }

  function str(v) {
    return v === null || v === undefined ? "" : String(v);
  }

  /** 上の帯の文(5.4)。 */
  function whoText(me) {
    me = me || {};
    if (me.email) return str(me.email) + " でサインインしています";
    var p = PROVIDER_LABELS[me.provider] || str(me.provider);
    return p + " でサインインしています(メールアドレスは受け取っていません)";
  }

  function pad2(n) {
    return (n < 10 ? "0" : "") + n;
  }

  /** サーバーの日時(UTC の "YYYY-MM-DDTHH:MM:SSZ")を、地方時の "YYYY-MM-DD HH:MM" にする。 */
  function formatCreated(s) {
    if (typeof s !== "string" || !s) return "";
    var d = new Date(s);
    if (isNaN(d.getTime())) return s;
    return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate()) +
      " " + pad2(d.getHours()) + ":" + pad2(d.getMinutes());
  }

  /** 問い合わせの一覧の応答を、表示する文字の列にする(5.4)。 */
  function toiawaseRows(items) {
    if (!Array.isArray(items)) return [];
    return items.map(function (it) {
      it = it || {};
      return {
        id: str(it.id),
        created: formatCreated(it.created),
        kind: str(it.kind),
        subject: str(it.subject),
        status: str(it.status),
        reply: it.reply ? "返事が要る" : "返事は要らない",
        body: str(it.body)
      };
    });
  }

  /**
   * 消す操作の並び(頁の中の二段の確かめ)。確かめの前は「消す」だけ、確かめの間は
   * 注意の文と「やめる」「本当に消す」。「消す」のあった所に「やめる」が来るので、
   * 二度押しでは消えない。{note, buttons: [{action, label}]}。
   */
  function deleteControls(confirming) {
    if (!confirming) return { note: "", buttons: [{ action: "ask", label: "消す" }] };
    return {
      note: TEXT.confirmDelete,
      buttons: [{ action: "cancel", label: "やめる" }, { action: "do", label: "本当に消す" }]
    };
  }

  /** 送る本文を作る。件名か本文が空なら null。扱い(status)はサーバーが入れる(4.8)。 */
  function toiawaseBody(kind, subject, body, reply) {
    if (!String(subject).trim() || !String(body).trim()) return null;
    return { kind: kind, subject: subject, body: body, reply: !!reply };
  }

  /**
   * /api/shoukai の copy から、表示の形を作る(5.5)。
   * {state: "none"}、{state: "unreadable"}、{state: "ok", madeAt, issuer, perms, keys} のどれか。
   * perms と keys は、表の一行ずつの文字の列。
   */
  function sheetView(copy) {
    if (!copy || typeof copy !== "object") return { state: "none" };
    var sheet = copy.sheet;
    if (!sheet || typeof sheet !== "object" || sheet["形式"] !== SHEET_FORMAT) {
      return { state: "unreadable" };
    }
    var perms = Array.isArray(sheet["権限"]) ? sheet["権限"] : [];
    var keys = Array.isArray(sheet["鍵"]) ? sheet["鍵"] : [];
    return {
      state: "ok",
      madeAt: str(copy.made_at),
      issuer: str(copy.issuer),
      perms: perms.map(function (p) {
        p = p || {};
        return [str(p["番号"]), str(p["対象の種類"]), str(p["対象"]), str(p["開始"]),
          str(p["終了"]) || TEXT.noEnd, str(p["状態"])];
      }),
      keys: keys.map(function (k) {
        k = k || {};
        var doors = Array.isArray(k["扉"]) ? k["扉"].map(str).filter(Boolean) : [];
        var where = doors.length ? doors.join("、") : str(k["機器"]);
        return [str(k["経路"]), where, str(k["識別"]), str(k["状態"]), str(k["効くまで"]), str(k["権限"])];
      })
    };
  }

  var pure = {
    TEXT: TEXT,
    returnURLFrom: returnURLFrom,
    baseFrom: baseFrom,
    toHex: toHex,
    loginURL: loginURL,
    readReturn: readReturn,
    checkReturn: checkReturn,
    providerButtons: providerButtons,
    limitsFrom: limitsFrom,
    kindsFrom: kindsFrom,
    errorMessage: errorMessage,
    detailLines: detailLines,
    whoText: whoText,
    formatCreated: formatCreated,
    toiawaseRows: toiawaseRows,
    deleteControls: deleteControls,
    toiawaseBody: toiawaseBody,
    sheetView: sheetView
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = pure;
    return;
  }

  // ---------------------------------------------------------------------
  // 頁(DOM)
  // ---------------------------------------------------------------------

  function supported() {
    try {
      if (typeof window.fetch !== "function") return false;
      if (typeof window.Promise !== "function") return false;
      if (typeof window.URL !== "function") return false;
      if (typeof window.TextEncoder !== "function") return false;
      if (!window.history || typeof window.history.replaceState !== "function") return false;
      if (!window.crypto || !window.crypto.subtle || typeof window.crypto.getRandomValues !== "function") return false;
      if (!window.sessionStorage) return false;
      window.sessionStorage.getItem(TOKEN_KEY);
      return true;
    } catch (e) {
      return false;
    }
  }

  var main = document.querySelector("main[data-madoguchi]");
  if (!main || !supported()) return;

  var B = baseFrom(main.getAttribute("data-madoguchi"));
  var store = window.sessionStorage;
  var config = null; // /api/config の応答

  function $(id) {
    return document.getElementById(id);
  }

  var el = {
    nojs: $("madoguchi-nojs"),
    signin: $("madoguchi-signin"),
    signinStatus: $("madoguchi-signin-status"),
    providers: $("madoguchi-providers"),
    preparing: $("madoguchi-preparing"),
    preparingText: $("madoguchi-preparing-text"),
    app: $("madoguchi-app"),
    who: $("madoguchi-who"),
    signout: $("madoguchi-signout"),
    status: $("madoguchi-status"),
    form: $("madoguchi-form"),
    kind: $("madoguchi-kind"),
    subject: $("madoguchi-subject"),
    body: $("madoguchi-body"),
    reply: $("madoguchi-reply"),
    send: $("madoguchi-send"),
    list: $("madoguchi-list"),
    number: $("madoguchi-number"),
    sheet: $("madoguchi-sheet")
  };

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function make(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }

  function say(node, text) {
    node.textContent = text || "";
  }

  // --- 札と控え ---

  function getItem(key) {
    try {
      return store.getItem(key);
    } catch (e) {
      return null;
    }
  }

  function setItem(key, value) {
    try {
      store.setItem(key, value);
      return true;
    } catch (e) {
      return false;
    }
  }

  function dropItem(key) {
    try {
      store.removeItem(key);
    } catch (e) { /* 何もしない */ }
  }

  // --- API ---

  /** 窓口のサーバーを呼ぶ。{status, data}。ネットワークの失敗は status 0。 */
  function api(method, path, body, withToken) {
    var headers = {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (withToken) {
      var t = getItem(TOKEN_KEY);
      if (t) headers["Authorization"] = "Bearer " + t;
    }
    var init = { method: method, headers: headers, credentials: "omit", cache: "no-store", redirect: "error" };
    if (body !== undefined) init.body = JSON.stringify(body);
    return fetch(B + path, init).then(function (res) {
      return res.text().then(function (txt) {
        var data = null;
        try {
          data = txt ? JSON.parse(txt) : null;
        } catch (e) {
          data = null;
        }
        return { status: res.status, data: data };
      });
    }, function () {
      return { status: 0, data: null };
    });
  }

  function loadConfig() {
    if (config) return Promise.resolve({ status: 200, data: config });
    return api("GET", "/api/config").then(function (r) {
      if (r.status === 200 && r.data) {
        config = r.data;
        applyConfig(config);
      }
      return r;
    });
  }

  /** 入力の欄の maxlength と種類を、サーバーの決まりに合わせる(4.1)。 */
  function applyConfig(c) {
    var l = limitsFrom(c);
    el.subject.maxLength = l.subject;
    el.body.maxLength = l.body;
    var kinds = kindsFrom(c);
    if (!kinds) return;
    var now = [];
    for (var i = 0; i < el.kind.options.length; i++) now.push(el.kind.options[i].value);
    if (now.join("\n") === kinds.join("\n")) return;
    clear(el.kind);
    kinds.forEach(function (k) {
      var o = make("option", k);
      o.value = k;
      el.kind.appendChild(o);
    });
    el.kind.value = kinds[0];
  }

  // --- 画面の切り替え ---

  function showSignin(message) {
    el.app.hidden = true;
    el.signin.hidden = false;
    say(el.signinStatus, message);
    clear(el.providers);
    el.preparing.hidden = true;
    loadConfig().then(function (r) {
      if (r.status !== 200 || !r.data) {
        if (!el.signinStatus.textContent) say(el.signinStatus, errorMessage(r.status));
        return;
      }
      var list = providerButtons(r.data);
      if (!list.length) {
        say(el.preparingText, TEXT.preparing);
        el.preparing.hidden = false;
        return;
      }
      clear(el.providers);
      list.forEach(function (p) {
        var b = make("button", p.label, "madoguchi-button");
        b.type = "button";
        b.setAttribute("data-provider", p.name);
        b.addEventListener("click", function () { signIn(p.name); });
        el.providers.appendChild(b);
      });
    });
  }

  function needSignInAgain() {
    dropItem(TOKEN_KEY);
    showSignin(TEXT.signInAgain);
  }

  function setProviderButtons(disabled) {
    var bs = el.providers.querySelectorAll("button");
    for (var i = 0; i < bs.length; i++) bs[i].disabled = disabled;
  }

  // --- 4.2 行く ---

  function signIn(name) {
    setProviderButtons(true);
    say(el.signinStatus, "");
    var bytes = new Uint8Array(32);
    window.crypto.getRandomValues(bytes);
    var verifier = toHex(bytes);
    if (!setItem(HIKAE_KEY, verifier)) {
      setProviderButtons(false);
      say(el.signinStatus, TEXT.signInFailed);
      return;
    }
    window.crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)).then(function (h) {
      var back = returnURLFrom(location.origin, location.pathname);
      location.assign(loginURL(B, name, back, toHex(new Uint8Array(h))));
    }, function () {
      dropItem(HIKAE_KEY);
      setProviderButtons(false);
      say(el.signinStatus, TEXT.signInFailed);
    });
  }

  // --- 4.7 戻ってきた時 ---

  /** 札を受けた時は {token: true}、戻りでない時と受けられなかった時は {token: false, message}。 */
  function handleReturn() {
    var ret = readReturn(location.href);
    if (!ret.isReturn) return Promise.resolve({ token: false, message: "" });
    // 札に替える前に、アドレス欄と履歴から code と error を消す
    history.replaceState(null, "", ret.cleanURL);
    var verifier = getItem(HIKAE_KEY);
    dropItem(HIKAE_KEY);
    var check = checkReturn(ret, verifier);
    if (!check.ok) return Promise.resolve({ token: false, message: check.message });
    return api("POST", "/api/session", check.body).then(function (r) {
      if (r.status === 200 && r.data && typeof r.data.token === "string" && r.data.token) {
        setItem(TOKEN_KEY, r.data.token);
        return { token: true, message: "" };
      }
      if (r.status === 400) return { token: false, message: TEXT.restart };
      return { token: false, message: errorMessage(r.status) };
    });
  }

  // --- サインインの後 ---

  function enter(message) {
    return api("GET", "/api/me", undefined, true).then(function (r) {
      if (r.status === 200 && r.data && r.data.number) {
        showApp(r.data);
        return;
      }
      if (r.status === 401) {
        dropItem(TOKEN_KEY);
        showSignin(message || "");
        return;
      }
      showSignin(message || errorMessage(r.status));
    });
  }

  function showApp(me) {
    el.signin.hidden = true;
    el.app.hidden = false;
    say(el.who, whoText(me));
    say(el.number, str(me.number));
    say(el.status, "");
    loadConfig();
    loadList();
    loadSheet();
  }

  function loadList() {
    return api("GET", "/api/toiawase", undefined, true).then(function (r) {
      if (r.status === 401) return needSignInAgain();
      pendingDelete = null;
      clear(el.list);
      if (r.status !== 200 || !Array.isArray(r.data)) {
        el.list.appendChild(make("p", errorMessage(r.status), "note"));
        return;
      }
      var rows = toiawaseRows(r.data);
      if (!rows.length) {
        el.list.appendChild(make("p", TEXT.noItems, "note"));
        return;
      }
      var ul = make("ul", null, "madoguchi-items");
      rows.forEach(function (row) {
        var li = make("li", null, "madoguchi-item");
        var head = make("p", null, "madoguchi-item-head");
        head.appendChild(make("span", row.created, "madoguchi-when"));
        head.appendChild(make("span", row.kind, "madoguchi-tag"));
        head.appendChild(make("span", row.status, "madoguchi-tag"));
        head.appendChild(make("span", row.reply, "madoguchi-reply-note"));
        li.appendChild(head);
        li.appendChild(make("p", row.subject, "madoguchi-subject"));
        var det = make("details");
        det.appendChild(make("summary", "本文"));
        det.appendChild(make("p", row.body, "madoguchi-body-text"));
        li.appendChild(det);
        var actions = make("div", null, "madoguchi-actions");
        li.appendChild(actions);
        renderDelete(actions, row.id, false);
        ul.appendChild(li);
      });
      el.list.appendChild(ul);
    });
  }

  // 確かめの間の行(一度に一つ)。ほかの操作をした時は、cancelPendingDelete で元に戻す
  var pendingDelete = null;

  function cancelPendingDelete() {
    if (!pendingDelete) return;
    var p = pendingDelete;
    pendingDelete = null;
    if (p.node.isConnected) renderDelete(p.node, p.id, false);
  }

  /** 一件の「消す」の並びを描く。confirming が真なら「やめる」「本当に消す」で、焦点は「やめる」。 */
  function renderDelete(node, id, confirming) {
    clear(node);
    var c = deleteControls(confirming);
    if (c.note) node.appendChild(make("span", c.note, "madoguchi-confirm-note"));
    c.buttons.forEach(function (b) {
      var btn = make("button", b.label, "madoguchi-button madoguchi-delete" +
        (b.action === "do" ? " madoguchi-delete-do" : ""));
      btn.type = "button";
      btn.setAttribute("data-action", b.action);
      btn.addEventListener("click", function () {
        if (b.action === "ask") {
          cancelPendingDelete();
          pendingDelete = { node: node, id: id };
          renderDelete(node, id, true);
          var first = node.querySelector('button[data-action="cancel"]');
          if (first) first.focus();
        } else if (b.action === "cancel") {
          pendingDelete = null;
          renderDelete(node, id, false);
          var again = node.querySelector('button[data-action="ask"]');
          if (again) again.focus();
        } else {
          pendingDelete = null;
          removeItem(id, node);
        }
      });
      node.appendChild(btn);
    });
  }

  function removeItem(id, node) {
    var bs = node.querySelectorAll("button");
    for (var i = 0; i < bs.length; i++) bs[i].disabled = true;
    api("DELETE", "/api/toiawase/" + encodeURIComponent(id), undefined, true).then(function (r) {
      if (r.status === 401) return needSignInAgain();
      if (r.status === 200 || r.status === 404) return loadList();
      renderDelete(node, id, false);
      say(el.status, errorMessage(r.status));
    });
  }

  function table(headers, rows) {
    var wrap = make("div", null, "table-wrap");
    var t = make("table", null, "madoguchi-table");
    var thead = make("thead");
    var tr = make("tr");
    headers.forEach(function (h) { tr.appendChild(make("th", h)); });
    thead.appendChild(tr);
    t.appendChild(thead);
    var tbody = make("tbody");
    rows.forEach(function (row) {
      var r = make("tr");
      row.forEach(function (v) { r.appendChild(make("td", v)); });
      tbody.appendChild(r);
    });
    t.appendChild(tbody);
    wrap.appendChild(t);
    return wrap;
  }

  function loadSheet() {
    return api("GET", "/api/shoukai", undefined, true).then(function (r) {
      if (r.status === 401) return needSignInAgain();
      clear(el.sheet);
      if (r.status !== 200 || !r.data) {
        el.sheet.appendChild(make("p", errorMessage(r.status), "note"));
        return;
      }
      var v = sheetView(r.data.copy);
      if (v.state === "none") {
        el.sheet.appendChild(make("p", TEXT.notLinked));
        return;
      }
      if (v.state === "unreadable") {
        el.sheet.appendChild(make("p", TEXT.unreadable));
        return;
      }
      el.sheet.appendChild(make("p", "コピーを作った時刻: " + v.madeAt));
      el.sheet.appendChild(make("p", "発行者の識別: " + v.issuer));
      el.sheet.appendChild(make("h3", "権限"));
      if (v.perms.length) {
        el.sheet.appendChild(table(["番号", "対象の種類", "対象", "開始", "終了", "状態"], v.perms));
      } else {
        el.sheet.appendChild(make("p", "権限はありません", "note"));
      }
      el.sheet.appendChild(make("h3", "鍵"));
      if (v.keys.length) {
        el.sheet.appendChild(table(["経路", "扉か機器", "識別", "状態", "効くまで", "権限の番号"], v.keys));
      } else {
        el.sheet.appendChild(make("p", "鍵はありません", "note"));
      }
      el.sheet.appendChild(make("p",
        "これは台帳のコピーです。正は鍵の管理者の台帳で、扉はコピーを見ずに自分で確かめます。" +
        "コピーを置き直す間隔は鍵の管理者が決めます。自分の権限が使われた記録は、まだ見られません。", "note"));
    });
  }

  function onSubmit(ev) {
    ev.preventDefault();
    cancelPendingDelete();
    var body = toiawaseBody(el.kind.value, el.subject.value, el.body.value, el.reply.checked);
    if (!body) {
      say(el.status, TEXT.empty);
      return;
    }
    el.send.disabled = true;
    say(el.status, "");
    api("POST", "/api/toiawase", body, true).then(function (r) {
      el.send.disabled = false;
      if (r.status === 401) return needSignInAgain();
      if (r.status === 200) {
        say(el.status, TEXT.sent);
        el.subject.value = "";
        el.body.value = "";
        el.kind.selectedIndex = 0;
        el.reply.checked = true;
        loadList();
        return;
      }
      var lines = r.status === 422 ? detailLines(r.data) : [];
      say(el.status, [errorMessage(r.status, "send")].concat(lines).join("。"));
    });
  }

  function signOut() {
    pendingDelete = null;
    el.signout.disabled = true;
    api("POST", "/api/logout", undefined, true).then(function () {
      el.signout.disabled = false;
      dropItem(TOKEN_KEY);
      showSignin("");
    });
  }

  // --- 始まり ---

  el.nojs.hidden = true;
  el.form.addEventListener("submit", onSubmit);
  el.signout.addEventListener("click", signOut);

  handleReturn().then(function (ret) {
    if (ret.token || getItem(TOKEN_KEY)) {
      enter(ret.message);
      return;
    }
    showSignin(ret.message);
  });
})();
