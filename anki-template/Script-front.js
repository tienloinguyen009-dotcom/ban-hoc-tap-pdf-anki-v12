/* BAN HỌC TẬP — Future Learning Theme · JavaScript dùng chung (mặt trước + mặt sau) · v7: luyện dịch Việt→Anh, Thesaurus Check
   ES5, bọc IIFE, chỉ dùng var → chạy an toàn trên Anki Desktop, AnkiDroid, AnkiMobile.
   KHÔNG đụng vào âm thanh: nút audio mặc định của Anki giữ nguyên. */
(function () {
  "use strict";
  var W = window, D = document;

  /* Gỡ trình nghe phím của lần chạy trước (Anki chạy lại script khi lật thẻ) */
  if (W.__bhtOff) { try { W.__bhtOff(); } catch (e0) {} }

  function $(id) { return D.getElementById(id); }
  function txt(id) { var e = $(id); return e ? String(e.textContent || "").replace(/\s+/g, " ").trim() : ""; }
  function esc(s) { return String(s).replace(/[.*+?^$|()\[\]\\]/g, "\\$&").replace(/[{}]/g, "\\$&"); }
  function html(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function hasCls(el, c) { return (" " + el.className + " ").indexOf(" " + c + " ") >= 0; }
  function addCls(el, c) { if (el && !hasCls(el, c)) el.className = (el.className ? el.className + " " : "") + c; }
  function delCls(el, c) { if (el) el.className = (" " + el.className + " ").replace(" " + c + " ", " ").replace(/^\s+|\s+$/g, ""); }
  function toggleCls(el, c, on) { if (on) addCls(el, c); else delCls(el, c); }

  /* ---- Lưu trữ an toàn (có thể bị chặn trên một số WebView) ---- */
  function lget(k) { try { return W.localStorage.getItem(k); } catch (e) { return null; } }
  function lset(k, v) { try { W.localStorage.setItem(k, v); } catch (e) {} }
  W.__bhtMem = W.__bhtMem || {};
  function sget(k) { try { var v = W.sessionStorage.getItem(k); if (v !== null) return v; } catch (e) {} return W.__bhtMem[k] || null; }
  function sset(k, v) { W.__bhtMem[k] = v; try { W.sessionStorage.setItem(k, v); } catch (e) {} }

  /* ---- Chữ cái Unicode (có dự phòng cho WebView cũ) ---- */
  var LET = "A-Za-z\\u00C0-\\u024F\\u1E00-\\u1EFF", FLAG = "i";
  try { new RegExp("\\p{L}", "u"); LET = "\\p{L}\\p{M}"; FLAG = "iu"; } catch (e1) {}
  var RL = new RegExp("[" + LET + "]", FLAG === "iu" ? "u" : "");
  var CJK = /[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]/;

  function findIn(text, src, loose) {
    var re = new RegExp(src, "g" + FLAG), m;
    while ((m = re.exec(text))) {
      if (!m[0].length) { re.lastIndex++; continue; }
      var i = m.index, e = i + m[0].length;
      if (loose) return [i, e];
      var before = i > 0 ? text.charAt(i - 1) : "", after = e < text.length ? text.charAt(e) : "";
      if ((i === 0 || !RL.test(before)) && (e >= text.length || !RL.test(after))) return [i, e];
    }
    return null;
  }
  function wrapRange(node, i, e) {
    var mid = node.splitText(i); mid.splitText(e - i);
    var sp = D.createElement("span"); sp.className = "hl";
    mid.parentNode.replaceChild(sp, mid); sp.appendChild(mid);
  }
  /* Tô nổi lần xuất hiện đầu tiên khớp một trong các mẫu; bỏ qua nếu đã có .hl (do máy chủ tô sẵn) */
  function hilite(root, pats, loose) {
    if (!root || root.querySelector(".hl")) return false;
    var walker = D.createTreeWalker(root, 4, null, false), nodes = [], n, p, k, r;
    while ((n = walker.nextNode())) nodes.push(n);
    for (p = 0; p < pats.length; p++) {
      for (k = 0; k < nodes.length; k++) {
        r = findIn(nodes[k].data, pats[p], loose);
        if (r) { wrapRange(nodes[k], r[0], r[1]); return true; }
      }
    }
    return false;
  }

  /* ---- Mẫu tìm từ mục tiêu (nhận cả dạng chia: mitigate → mitigated, bite → bit …) ---- */
  var HOLD = { sb: 1, sth: 1, someone: 1, something: 1, somebody: 1, "one's": 1, oneself: 1 };
  var WORD = new RegExp("^[" + LET + "]+$", FLAG === "iu" ? "u" : "");
  function stem(w) { return w.slice(0, w.length >= 5 ? -2 : -1); }
  function termPats(term) {
    term = String(term).replace(/^to\s+/i, "").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "");
    if (!term) return [];
    if (CJK.test(term)) return [esc(term)];
    var words = term.split(" "), parts = [], i, w, longest = "";
    for (i = 0; i < words.length; i++) {
      w = words[i];
      if (HOLD[w.toLowerCase()]) { parts.push("\\S+"); continue; }
      if (WORD.test(w) && w.length >= 4) { parts.push(esc(stem(w)) + "[" + LET + "]*"); if (w.length > longest.length) longest = w; }
      else parts.push(esc(w));
    }
    var out = [parts.join("\\s+")];
    if (words.length > 1 && longest.length >= 4) out.push(esc(stem(longest)) + "[" + LET + "]*");
    return out;
  }
  /* ---- Mẫu tìm nghĩa tiếng Việt trong câu dịch ---- */
  function viPats(vi) {
    var raw = String(vi).split(/[,;\/()]|\s+hoặc\s+/i), list = [], i, j, ws, p;
    for (i = 0; i < raw.length; i++) {
      p = raw[i].replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "");
      if (p.length < 2) continue;
      list.push(p);
      ws = p.split(" ");
      if (ws.length > 2) list.push(ws.slice(1).join(" "));
    }
    list.sort(function (a, b) { return b.length - a.length; });
    var extra = [];
    for (i = 0; i < list.length; i++) { ws = list[i].split(" "); for (j = 0; j < ws.length; j++) if (ws[j].length >= 4) extra.push(ws[j]); }
    extra.sort(function (a, b) { return b.length - a.length; });
    var all = list.concat(extra), seen = {}, out = [], k;
    for (i = 0; i < all.length; i++) { k = all[i].toLowerCase(); if (!seen[k]) { seen[k] = 1; out.push(esc(all[i]).replace(/ /g, "\\s+")); } }
    return out;
  }

  /* ---- So khớp chính tả ---- */
  function nfc(s) { return s.normalize ? s.normalize("NFC") : s; }
  function noMarks(s) { return s.normalize ? s.normalize("NFD").replace(/[\u0300-\u036f]/g, "") : s; }
  function canon(s) { return nfc(String(s)).toLowerCase().replace(/^\s*to\s+/, "").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, ""); }
  function diffHtml(typed, target) {
    var a = typed.split(""), b = target.split(""), n = a.length, m = b.length, d = [], i, j;
    if (n > 80 || m > 80) return html(typed);
    for (i = 0; i <= n; i++) { d[i] = []; for (j = 0; j <= m; j++) d[i][j] = i === 0 ? j : j === 0 ? i : 0; }
    for (i = 1; i <= n; i++) for (j = 1; j <= m; j++)
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    var ops = []; i = n; j = m;
    while (i > 0 || j > 0) {
      if (i > 0 && j > 0 && d[i][j] === d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)) { ops.push(a[i - 1] === b[j - 1] ? ["ok", a[i - 1]] : ["bad", a[i - 1]]); i--; j--; }
      else if (i > 0 && d[i][j] === d[i - 1][j] + 1) { ops.push(["bad", a[i - 1]]); i--; }
      else { ops.push(["miss", "_"]); j--; }
    }
    ops.reverse();
    var out = "";
    for (i = 0; i < ops.length; i++) out += "<span class=\"bht-c-" + ops[i][0] + "\">" + html(ops[i][1] === " " ? "\u00a0" : ops[i][1]) + "</span>";
    return out;
  }
  function check(typed, term) {
    var a = canon(typed), b = canon(term);
    if (!a) return "";
    if (a === b) return "ok";
    if (noMarks(a) === noMarks(b)) return "near";
    return "bad";
  }

  /* ---- Gợi ý chữ / nghĩa ---- */
  function maskWord(term, lvl) {
    var parts = String(term).replace(/^\s*to\s+/i, "").split(/(\s+)/), out = [], i, j, w, L, s, c, pos;
    for (i = 0; i < parts.length; i++) {
      w = parts[i];
      if (/^\s+$/.test(w) || w === "") { out.push("\u00a0\u00a0"); continue; }
      L = 0; for (j = 0; j < w.length; j++) if (RL.test(w.charAt(j))) L++;
      s = []; pos = 0;
      for (j = 0; j < w.length; j++) {
        c = w.charAt(j);
        if (!RL.test(c)) { s.push(c); continue; }
        s.push((pos === 0 || (lvl >= 2 && pos === L - 1) || (lvl >= 3 && pos < Math.ceil(L / 2))) ? c : "_"); pos++;
      }
      out.push(s.join(" "));
    }
    return out.join("");
  }
  function maskMean(vi, lvl) {
    if (lvl >= 3) return vi;
    var ws = String(vi).split(" "), out = [], i;
    for (i = 0; i < ws.length; i++) out.push(ws[i].slice(0, lvl) + (ws[i].length > lvl ? "…" : ""));
    return out.join(" ");
  }

  /* ============================== MẶT TRƯỚC ============================== */
  function initFront() {
    var panel = $("bht-ppanel"), tog = $("bht-ptoggle"), wrap = $("bht-front");
    if (!panel || !tog || !wrap) return;
    var term = txt("bht-d-term"), vi = txt("bht-d-vi"), input = $("bht-input"), fb = $("bht-feedback"), mask = $("bht-mask"), prompt = $("bht-prompt");
    var lvL = 0, lvM = 0, hidden = false;
    sset("bht.typed", "");  /* thẻ mới → xóa kết quả gõ của thẻ trước */

    function render() {
      mask.innerHTML = lvL ? html(maskWord(term, lvL)) : "";
      prompt.innerHTML = lvM ? "Nghĩa: <b>" + html(maskMean(vi, lvM)) + "</b>" : "";
      toggleCls(wrap, "bht-word-hidden", hidden);
      var hb = $("bht-hide"); if (hb) hb.innerHTML = hidden ? "👁 Hiện từ" : "🙈 Ẩn từ";
    }
    function setOpen(on) {
      panel.hidden = !on; tog.setAttribute("aria-expanded", on ? "true" : "false");
      toggleCls(tog, "on", on); lset("bht.p", on ? "1" : "0");
      hidden = on;                      /* mở luyện tập → ẩn từ để tự nhớ lại; bấm "Hiện từ" nếu cần */
      render();
      if (on) { try { input.focus(); } catch (e) {} }
    }
    function doCheck() {
      var r = check(input.value, term);
      if (!r) return;
      sset("bht.typed", JSON.stringify({ typed: input.value, res: r, term: term }));
      var h = r === "ok" ? "<div class=\"bht-fb ok\">✓ Chính xác!</div>"
        : r === "near" ? "<div class=\"bht-fb near\">≈ Gần đúng — chú ý dấu/chữ hoa: <b>" + html(term) + "</b></div>"
        : "<div class=\"bht-fb bad\">✗ " + diffHtml(canon(input.value), canon(term)) + "<br>Đáp án: <b>" + html(term) + "</b></div>";
      fb.innerHTML = h; hidden = false; render();
      try { input.blur(); } catch (e) {}   /* để phím Space/Enter lật thẻ như bình thường */
    }
    tog.addEventListener("click", function () { setOpen(panel.hidden); });
    $("bht-hint-letter").addEventListener("click", function () { lvL = lvL >= 3 ? 0 : lvL + 1; render(); });
    $("bht-hint-mean").addEventListener("click", function () { lvM = lvM >= 3 ? 0 : lvM + 1; render(); });
    $("bht-hide").addEventListener("click", function () { hidden = !hidden; render(); });
    function stop(e) { e.stopPropagation(); }
    input.addEventListener("keydown", function (e) { e.stopPropagation(); if (e.key === "Enter" || e.keyCode === 13) { e.preventDefault(); doCheck(); } });
    input.addEventListener("keyup", stop); input.addEventListener("keypress", stop);
    if (lget("bht.p") === "1") setOpen(true); else render();

    W.__bhtFront = {
      toggle: function () { setOpen(panel.hidden); },
      hintLetter: function () { if (panel.hidden) setOpen(true); lvL = lvL >= 3 ? 0 : lvL + 1; render(); },
      hintMean: function () { if (panel.hidden) setOpen(true); lvM = lvM >= 3 ? 0 : lvM + 1; render(); }
    };
  }

  /* ============================== MẶT SAU ============================== */
  function parseScale(shade) {
    /* "nhẹ → mạnh: dislike < loathe < detest — ghi chú" → { order:[...], note:"..." , reversed:bool } */
    var s = String(shade), note = "", head = "", body = s, i = s.indexOf(":");
    if (i >= 0 && i < 40) { head = s.slice(0, i); body = s.slice(i + 1); }
    var m = body.split(/\s[—–-]{1,2}\s/); body = m[0]; note = m.slice(1).join(" — ");
    var rev = /^\s*mạnh/i.test(head), order = body.split(/\s*[<>≺≻→]\s*/), out = [], k;
    if (body.indexOf(">") >= 0 && body.indexOf("<") < 0) rev = !rev;
    for (k = 0; k < order.length; k++) { var t = order[k].replace(/^["'“‘\s]+|["'”’\s]+$/g, "").toLowerCase(); if (t) out.push(t); }
    if (rev) out.reverse();
    return { order: out, note: note };
  }
  function posIn(order, word) {
    var w = canon(word), k;
    for (k = 0; k < order.length; k++) if (order[k] === w) return k;
    for (k = 0; k < order.length; k++) if (order[k].indexOf(w) >= 0 || w.indexOf(order[k]) >= 0) return k;
    return -1;
  }

  function initBack() {
    var root = $("bht-back"); if (!root) return;
    var term = txt("bht-d-term"), vi = txt("bht-d-vi"), KEY = "bht:" + term.toLowerCase(), i, k;
    addCls(root, "bht-js"); addCls(D.body, "bht-is-back");
    var wrap = $("bht-front"); if (wrap) delCls(wrap, "bht-word-hidden");

    /* -- Tab 3 "Tự kiểm tra / Ghi chú" chỉ có ở chế độ "Thẻ từ vựng đặc biệt" (trường "Luyện tập" có dữ liệu); chế độ tối giản thì gỡ hẳn -- */
    var hasT3 = !!readPractice();
    if (!hasT3) {
      var rm = root.querySelectorAll('.bht-tab[data-pane="3"], .bht-pane[data-pane="3"]');
      for (i = 0; i < rm.length; i++) if (rm[i].parentNode) rm[i].parentNode.removeChild(rm[i]);
    }

    /* -- Tabs -- */
    var tabs = root.querySelectorAll(".bht-tab"), panes = root.querySelectorAll(".bht-pane"), cur = "1";
    function setTab(id) {
      if (id !== "all") { var okp = false; for (i = 0; i < panes.length; i++) if (panes[i].getAttribute("data-pane") === id) okp = true; if (!okp) return; }
      cur = id; var all = id === "all";
      toggleCls(root, "bht-all", all);
      for (i = 0; i < tabs.length; i++) {
        var t = tabs[i], p = t.getAttribute("data-pane");
        toggleCls(t, "on", p === id); t.setAttribute("aria-selected", p === id ? "true" : "false");
        if (p === "all") t.innerHTML = all ? "Xem theo tab" : "Xem tất cả";
      }
      for (i = 0; i < panes.length; i++) toggleCls(panes[i], "on", all || panes[i].getAttribute("data-pane") === id);
    }
    for (i = 0; i < tabs.length; i++) (function (t) {
      t.addEventListener("click", function () { var p = t.getAttribute("data-pane"); setTab(p === "all" ? (cur === "all" ? "1" : "all") : p); });
    })(tabs[i]);
    setTab("1");

    /* -- Tô nổi từ mục tiêu trong EX 01 / EX 02 và nghĩa trong câu dịch -- */
    var ex = root.querySelectorAll(".example-text"), mean = root.querySelectorAll(".example-meaning"), cjk = CJK.test(term);
    var tp = termPats(term), vp = viPats(vi);
    for (i = 0; i < ex.length; i++) hilite(ex[i], tp, cjk);
    for (i = 0; i < mean.length; i++) hilite(mean[i], vp, false);

    /* -- Thesaurus: chip bấm được → giải nghĩa ngắn + so sánh sắc thái -- */
    var shadeEl = root.querySelector(".thes-list.shade"), scale = shadeEl ? parseScale(txt0(shadeEl)) : { order: [], note: "" };
    function txt0(el) { return String(el.textContent || "").replace(/\s+/g, " ").trim(); }
    if (shadeEl && term) hilite(shadeEl, tp, cjk);
    var detail = D.createElement("div"); detail.className = "bht-thes-detail"; detail.hidden = true;
    var thes = root.querySelector(".thes-section"); if (thes) thes.appendChild(detail);
    var chips = root.querySelectorAll(".thes-list .chip"), activeChip = null;
    function relOf(chip) {
      var p = chip.parentNode;
      while (p && p !== root) { if (hasCls(p, "thes-row")) { var lb = p.querySelector(".label"); return lb ? txt0(lb) : ""; } p = p.parentNode; }
      return "";
    }
    function showChip(chip) {
      if (activeChip === chip) { detail.hidden = true; delCls(chip, "on"); activeChip = null; return; }
      if (activeChip) delCls(activeChip, "on");
      activeChip = chip; addCls(chip, "on");
      var small = chip.querySelector("small"), gloss = small ? txt0(small).replace(/^\(|\)$/g, "") : "";
      var w = txt0(chip).replace(small ? txt0(small) : "", "").replace(/\s+$/, ""), rel = relOf(chip);
      var h = "<div class=\"bht-td-head\"><b>" + html(w) + "</b> <span class=\"bht-td-rel\">" + (rel === "≠" ? "≠ trái nghĩa với" : "≈ đồng nghĩa với") + " <i>" + html(term) + "</i></span></div>";
      if (gloss) h += "<div class=\"bht-td-gloss\">" + html(gloss) + "</div>";
      var a = posIn(scale.order, term), b = posIn(scale.order, w);
      if (a >= 0 && b >= 0 && a !== b) h += "<div class=\"bht-td-cmp\">So với <i>" + html(term) + "</i>: <b>" + html(w) + "</b> " + (b > a ? "<span class=\"up\">mạnh hơn ▲</span>" : "<span class=\"down\">nhẹ hơn ▼</span>") + " trên thang sắc thái.</div>";
      else if (a >= 0 && b >= 0) h += "<div class=\"bht-td-cmp\">Cùng mức sắc thái với <i>" + html(term) + "</i>.</div>";
      else if (rel !== "≠") h += "<div class=\"bht-td-cmp muted\">Chưa có mốc so sánh cho từ này trong thang sắc thái.</div>";
      if (scale.note) h += "<div class=\"bht-td-note\">" + html(scale.note) + "</div>";
      detail.innerHTML = h; detail.hidden = false;
    }
    for (k = 0; k < chips.length; k++) (function (c) {
      c.setAttribute("role", "button"); c.setAttribute("tabindex", "0");
      c.addEventListener("click", function () { showChip(c); });
      c.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); showChip(c); } });
    })(chips[k]);

    /* -- Tự kiểm tra / ghi chú (lưu trên thiết bị này) -- */
    var typedBox = $("bht-typed"), badgeHost = D.querySelector("#bht-front .main-content"), saved = null;
    try { saved = JSON.parse(sget("bht.typed") || "null"); } catch (e) { saved = null; }
    if (saved && saved.res) {
      var ok = saved.res === "ok", near = saved.res === "near";
      var msg = ok ? "✓ Bạn gõ đúng" : near ? "≈ Bạn gõ gần đúng" : "✗ Bạn gõ: " + html(saved.typed);
      if (typedBox) typedBox.innerHTML = "<div class=\"bht-fb " + (ok ? "ok" : near ? "near" : "bad") + "\">" + msg + "</div>";
      if (badgeHost) { var bd = D.createElement("div"); bd.className = "bht-typed-badge " + (ok ? "ok" : near ? "near" : "bad"); bd.innerHTML = msg; badgeHost.appendChild(bd); }
    } else if (typedBox) typedBox.innerHTML = "<div class=\"bht-muted\">Chưa gõ thử ở mặt trước (bật “✍️ Luyện chủ động” để thử).</div>";
    var boxes = root.querySelectorAll(".bht-checks input"), st = {};
    try { st = JSON.parse(lget(KEY + ":chk") || "{}") || {}; } catch (e) { st = {}; }
    for (i = 0; i < boxes.length; i++) (function (bx) {
      var key = bx.getAttribute("data-k"); bx.checked = !!st[key];
      bx.addEventListener("change", function () { st[key] = bx.checked; lset(KEY + ":chk", JSON.stringify(st)); });
    })(boxes[i]);
    var note = $("bht-note"), tm = null;
    if (note) {
      note.value = lget(KEY + ":note") || "";
      note.addEventListener("keydown", function (e) { e.stopPropagation(); }); note.addEventListener("keyup", function (e) { e.stopPropagation(); });
      note.addEventListener("input", function () { if (tm) W.clearTimeout(tm); tm = W.setTimeout(function () { lset(KEY + ":note", note.value); }, 400); });
    }
    /* -- Luyện dịch Việt→Anh, Thesaurus Check, quiz sắc thái (lỗi ở đây không được làm vỡ phần còn lại của thẻ) -- */
    try { initPractice(root, term, vi, KEY); } catch (eP) {}
    W.__bhtBack = { setTab: setTab, current: function () { return cur; } };
  }

  /* ============================== LUYỆN DỊCH VIỆT → ANH + THESAURUS CHECK (Tab 3, bảng ở Tab 2) ==============================
     Chấm điểm 100% offline bằng JavaScript thuần: so câu người học với câu mẫu + các biến thể chấp nhận được do AI sinh sẵn trong trường "Luyện tập".
     Điểm = 30% khớp từ mục tiêu (đúng dạng chia/số nhiều) + 45% bao phủ ý nghĩa + 25% tương đồng cấu trúc/cụm từ. */
  var LGN = { en: "Anh", fr: "Pháp", de: "Đức", it: "Ý", ja: "Nhật", zh: "Trung" };
  var LGF = { en: "tiếng Anh", fr: "tiếng Pháp", de: "tiếng Đức", it: "tiếng Ý", ja: "tiếng Nhật", zh: "tiếng Trung" };
  var LVN = { 1: "Cơ bản", 2: "Thực tế", 3: "Học thuật" };
  var REGN = { formal: "Trang trọng", neutral: "Trung tính", informal: "Thân mật" };
  var STOP = {}, PREP = {}, i0;
  var STOPS = "a an the of to in on at for and or is are was were be been it its this that these those with by as from i we you he she they my our your his her their me us them do does did has have had will would can could should not so but if".split(" ");
  var PREPS = "in on at of to for with from by about into over under through against between among during within without upon onto toward towards across after before".split(" ");
  for (i0 = 0; i0 < STOPS.length; i0++) STOP[STOPS[i0]] = 1;
  for (i0 = 0; i0 < PREPS.length; i0++) PREP[PREPS[i0]] = 1;
  var SUFX = /^(s|es|ed|d|e|ing|ion|ions|ation|ly|er|ers|ment|al|ied|ies|y|ive|ity|ness|able|ant|ent)$/;

  function readPractice() {
    var el = $("bht-d-pr"), raw = el ? String(el.textContent || "").replace(/\u00a0/g, " ").replace(/^\s+|\s+$/g, "") : "", p;
    if (!raw || raw.charAt(0) !== "{") return null;
    try { p = JSON.parse(raw); } catch (e) { return null; }
    return p && typeof p === "object" ? p : null;
  }
  function tokenize(str, cjk) {
    var s = nfc(String(str)).replace(/[\u2018\u2019\u02bc`\u00b4]/g, "'"), out = [], m;
    var re = cjk ? /[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]|[A-Za-z0-9\u00C0-\u024F]+/g : /[A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF]+(?:'[A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF]+)*/g;
    while ((m = re.exec(s))) out.push({ raw: m[0], k: m[0].toLowerCase(), s: m.index, e: m.index + m[0].length });
    return { src: s, t: out };
  }
  function lev(a, b) {   /* Damerau–Levenshtein rút gọn (có hoán vị 2 chữ liền kề: recieve → receive) */
    var n = a.length, m = b.length, d = [], i, j, c;
    if (Math.abs(n - m) > 3) return 9;
    for (i = 0; i <= n; i++) d.push([i]);
    for (j = 1; j <= m; j++) d[0][j] = j;
    for (i = 1; i <= n; i++) for (j = 1; j <= m; j++) {
      c = a.charAt(i - 1) === b.charAt(j - 1) ? 0 : 1;
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c);
      if (i > 1 && j > 1 && a.charAt(i - 1) === b.charAt(j - 2) && a.charAt(i - 2) === b.charAt(j - 1)) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
    }
    return d[n][m];
  }
  /* Quan hệ giữa từ người học (a) và từ mẫu (b): exact · accent (chỉ khác dấu) · form (cùng gốc, khác dạng chia/hậu tố) · typo (sai chính tả) · "" */
  function relate(a, b) {
    if (a === b) return "exact";
    var na = noMarks(a), nb = noMarks(b), la = na.length, lb = nb.length, p = 0, sa, sb, rest, mx;
    if (na === nb) return "accent";
    if (la < 3 || lb < 3) return "";
    while (p < la && p < lb && na.charAt(p) === nb.charAt(p)) p++;
    sa = na.slice(p); sb = nb.slice(p);
    if (sa === "" && sb === "e" && la >= 5) return "typo";   /* mitigat → mitigate: thiếu chữ cuối */
    if (p >= 3 && (sa === "" || sb === "")) { rest = sa || sb; if (rest.length <= 4 && SUFX.test(rest)) return "form"; }
    if (p >= 4 && sa.length <= 4 && sb.length <= 4 && (sa === "" || SUFX.test(sa)) && (sb === "" || SUFX.test(sb))) return "form";
    mx = Math.max(la, lb);
    if (mx >= 5 && lev(na, nb) <= (mx >= 8 ? 2 : 1)) return "typo";
    return "";
  }
  function credit(rel) { return rel === "exact" ? 1 : rel === "accent" ? 0.85 : rel === "form" ? 0.6 : rel === "typo" ? 0.5 : 0; }
  function userCredit(U, key) {
    var best = { c: 0, rel: "none", i: -1 }, i, r, c;
    for (i = 0; i < U.t.length; i++) { r = relate(U.t[i].k, key); c = credit(r); if (c > best.c) best = { c: c, rel: r, i: i }; }
    return best;
  }
  function markTarget(rt, tw) {   /* đánh dấu các từ của câu mẫu là từ mục tiêu (cửa sổ khớp nhất) */
    var n = tw.length, flags = [], i, j, best = -1, bi = -1, sc, r;
    for (i = 0; i < rt.length; i++) flags.push(false);
    if (!n) return flags;
    for (i = 0; i + n <= rt.length; i++) {
      sc = 0; for (j = 0; j < n; j++) { r = relate(rt[i + j].k, tw[j]); sc += r === "exact" ? 1 : r ? 0.6 : 0; }
      if (sc > best) { best = sc; bi = i; }
    }
    if (bi >= 0 && best >= 0.6 * n - 0.0001) for (j = 0; j < n; j++) flags[bi + j] = true;
    return flags;
  }
  function dice(u, r) {
    var mu = {}, c = 0, i, k, nu = Math.max(0, u.length - 1), nr = Math.max(0, r.length - 1);
    if (!nu || !nr) return 0;
    for (i = 0; i < nu; i++) { k = u[i].k + " " + u[i + 1].k; mu[k] = (mu[k] || 0) + 1; }
    for (i = 0; i < nr; i++) { k = r[i].k + " " + r[i + 1].k; if (mu[k] > 0) { mu[k]--; c++; } }
    return 2 * c / (nu + nr);
  }
  function keysOf(arr) { var o = [], i; for (i = 0; i < arr.length; i++) o.push(arr[i].k); return o; }

  /* Đối chiếu một câu mẫu (R) với câu người học (U) */
  function evalCand(U, Rr, twKeys, en) {
    var u = U.t, r = Rr.t, nU = u.length, nR = r.length, i, j, k, x, y, w, cr, L = [], pairs = [], a, b, rl;
    var ust = [], rst = [], rrel = [], urel = [], uref = [], swaps = [], fswaps = [];
    for (i = 0; i < nU; i++) { ust.push(""); urel.push(""); uref.push(-1); }
    for (j = 0; j < nR; j++) { rst.push(""); rrel.push(""); }
    for (i = 0; i <= nU; i++) { L.push([]); for (j = 0; j <= nR; j++) L[i].push(0); }
    for (i = 1; i <= nU; i++) for (j = 1; j <= nR; j++) L[i][j] = u[i - 1].k === r[j - 1].k ? L[i - 1][j - 1] + 1 : Math.max(L[i - 1][j], L[i][j - 1]);
    a = nU; b = nR;
    while (a > 0 && b > 0) {
      if (u[a - 1].k === r[b - 1].k) { pairs.push([a - 1, b - 1]); a--; b--; }
      else if (L[a - 1][b] >= L[a][b - 1]) a--; else b--;
    }
    pairs.reverse();
    for (k = 0; k < pairs.length; k++) { ust[pairs[k][0]] = "ok"; rst[pairs[k][1]] = "ok"; }
    /* từ đúng nhưng khác vị trí */
    for (j = 0; j < nR; j++) if (!rst[j]) for (i = 0; i < nU; i++) if (!ust[i] && u[i].k === r[j].k) { ust[i] = "ok"; rst[j] = "ok"; break; }
    /* trong từng khoảng giữa hai mốc khớp: gần đúng (chính tả/dạng từ) rồi thay thế 1–1 */
    var anchors = pairs.concat([[nU, nR]]), pu = -1, pv = -1, gu, gr, ru, rr;
    for (k = 0; k < anchors.length; k++) {
      gu = []; gr = [];
      for (i = pu + 1; i < anchors[k][0]; i++) if (!ust[i]) gu.push(i);
      for (j = pv + 1; j < anchors[k][1]; j++) if (!rst[j]) gr.push(j);
      for (x = 0; x < gu.length; x++) for (y = 0; y < gr.length; y++) {
        if (ust[gu[x]] || rst[gr[y]]) continue;
        rl = relate(u[gu[x]].k, r[gr[y]].k);
        if (rl && rl !== "exact") { ust[gu[x]] = "near"; rst[gr[y]] = "near"; urel[gu[x]] = rl; rrel[gr[y]] = rl; uref[gu[x]] = gr[y]; break; }
      }
      ru = []; rr = [];
      for (x = 0; x < gu.length; x++) if (!ust[gu[x]]) ru.push(gu[x]);
      for (y = 0; y < gr.length; y++) if (!rst[gr[y]]) rr.push(gr[y]);
      if (ru.length && ru.length === rr.length && ru.length <= 3) for (x = 0; x < ru.length; x++) swaps.push({ u: ru[x], r: rr[x] });
      pu = anchors[k][0]; pv = anchors[k][1];
    }
    /* từ mục tiêu: tìm ở BẤT KỲ vị trí nào của câu người học (không phụ thuộc thứ tự) */
    var tf = markTarget(r, twKeys), tk = [], tinfo = [], tc = 0, tws = 0, bi;
    for (j = 0; j < nR; j++) if (tf[j]) tk.push(j);
    if (tk.length) {
      for (x = 0; x < tk.length; x++) {
        j = tk[x]; bi = userCredit(U, r[j].k); w = (en && STOP[r[j].k]) ? 0.35 : 1;
        tc += bi.c * w; tws += w; tinfo.push({ ref: r[j].raw, j: j, u: bi.i >= 0 ? u[bi.i].raw : "", rel: bi.rel, c: bi.c });
        if (bi.c > 0 && rst[j] !== "ok") {
          rst[j] = bi.rel === "exact" ? "ok" : "near"; rrel[j] = bi.rel;
          if (ust[bi.i] !== "ok") { ust[bi.i] = bi.rel === "exact" ? "ok" : "near"; urel[bi.i] = bi.rel; uref[bi.i] = j; }
        }
      }
    } else {
      for (x = 0; x < twKeys.length; x++) {
        bi = userCredit(U, twKeys[x]); w = (en && STOP[twKeys[x]]) ? 0.35 : 1;
        tc += bi.c * w; tws += w; tinfo.push({ ref: twKeys[x], j: -1, u: bi.i >= 0 ? u[bi.i].raw : "", rel: bi.rel, c: bi.c });
      }
    }
    var T = tws ? tc / tws : null;
    for (x = 0; x < swaps.length; x++) if (!ust[swaps[x].u] && !rst[swaps[x].r]) { ust[swaps[x].u] = "bad"; rst[swaps[x].r] = "swap"; fswaps.push(swaps[x]); }
    /* điểm bao phủ ý nghĩa */
    var wsum = 0, wget = 0;
    for (j = 0; j < nR; j++) {
      w = tf[j] ? 2 : (en && STOP[r[j].k]) ? 0.35 : 1;
      cr = rst[j] === "ok" ? 1 : rst[j] === "near" ? (rrel[j] === "accent" ? 0.9 : rrel[j] === "typo" ? 0.8 : 0.6) : 0;
      wsum += w; wget += w * cr;
    }
    var C = wsum ? wget / wsum : 0, ratio = pairs.length / Math.max(1, Math.max(nU, nR)), S = 0.6 * ratio + 0.4 * dice(u, r);
    if (nU > 1.7 * nR) S *= 0.85;
    S = Math.max(0, Math.min(1, S)); C = Math.max(0, Math.min(1, C));
    var score = T === null ? 0.65 * C + 0.35 * S : 0.3 * T + 0.45 * C + 0.25 * S;
    var near = [], missing = [], extra = [];
    for (i = 0; i < nU; i++) { if (ust[i] === "near") near.push({ i: i, j: uref[i], rel: urel[i] }); else if (!ust[i]) { ust[i] = "bad"; extra.push(i); } }
    for (j = 0; j < nR; j++) if (!rst[j]) { rst[j] = "miss"; missing.push(j); }
    return { score: Math.round(100 * Math.max(0, Math.min(1, score))), T: T, C: C, S: S, u: u, r: r, ust: ust, rst: rst, swaps: fswaps, near: near, missing: missing, extra: extra, tinfo: tinfo, tf: tf };
  }
  function scoreTranslation(ans, it, term, cjk, en) {
    var U = tokenize(ans, cjk);
    if (!U.t.length) return null;
    var twKeys = keysOf(tokenize(it.tw || String(term).replace(/^\s*to\s+/i, ""), cjk).t), cands = [it.en].concat(it.alts || []), best = null, k, res;
    for (k = 0; k < cands.length; k++) {
      res = evalCand(U, tokenize(cands[k], cjk), twKeys, en); res.ci = k; res.R = cands[k];
      if (!best || res.score > best.score) best = res;
    }
    best.U = U;
    return best;
  }

  /* ---- Hiển thị phản hồi 4 phần ---- */
  function grade(p) { return p >= 85 ? ["Xuất sắc", "g4"] : p >= 65 ? ["Khá tốt", "g3"] : p >= 40 ? ["Cần chỉnh thêm", "g2"] : ["Chưa đạt", "g1"]; }
  function qt(s) { return "<b>«" + html(s) + "»</b>"; }
  function pct(v) { return v === null || v === undefined ? "—" : Math.round(v * 100) + "%"; }
  function bar(label, v) {
    var n = v === null || v === undefined ? 0 : Math.round(v * 100);
    return "<div class='bht-bar'><span>" + label + "</span><i><u style='width:" + n + "%'></u></i><em>" + pct(v) + "</em></div>";
  }
  function paintUser(U, st) {
    var out = "", pos = 0, i, t;
    for (i = 0; i < U.t.length; i++) {
      t = U.t[i]; out += html(U.src.slice(pos, t.s));
      out += "<span class='" + (st[i] === "ok" ? "ok" : st[i] === "near" ? "near" : "bad") + "'>" + html(t.raw) + "</span>"; pos = t.e;
    }
    return out + html(U.src.slice(pos));
  }
  function refHtml(en, tw) {
    var i = tw ? String(en).toLowerCase().indexOf(String(tw).toLowerCase()) : -1;
    if (i < 0) return html(en);
    return html(en.slice(0, i)) + "<b class='hl'>" + html(en.slice(i, i + tw.length)) + "</b>" + html(en.slice(i + tw.length));
  }
  function sec(cls, title, body) { return "<div class='bht-fbs " + cls + "'><div class='bht-fbs-t'>" + title + "</div>" + body + "</div>"; }
  function ul(arr) { var o = "<ul>", i; for (i = 0; i < arr.length; i++) o += "<li>" + arr[i] + "</li>"; return o + "</ul>"; }
  function relMsg(u, r, rel) {
    if (rel === "form") return "Đúng từ nhưng khác dạng: bạn viết " + qt(u) + ", câu mẫu dùng " + qt(r) + " — kiểm tra thì / số nhiều / từ loại.";
    if (rel === "accent") return "Thiếu hoặc sai dấu: " + qt(u) + " → " + qt(r) + ".";
    return "Sai chính tả: " + qt(u) + " → " + qt(r) + ".";
  }
  function refPartsHtml(res, it, fixes) {
    var h = "<p class='bht-ref'>" + refHtml(it.en, it.tw) + "</p>", i;
    if (it.note) h += "<p class='bht-why'>💡 <b>Vì sao:</b> " + html(it.note) + "</p>";
    if (fixes && fixes.length) h += "<div class='bht-fix-t'>Gợi ý sửa từng phần</div>" + ul(fixes);
    if (it.alts && it.alts.length) {
      h += "<div class='bht-alts'><div class='bht-fix-t'>Biến thể cũng được chấp nhận</div>";
      for (i = 0; i < it.alts.length; i++) h += "<div class='bht-alt'>" + refHtml(it.alts[i], it.tw) + (res && res.ci === i + 1 ? " <em>← gần câu của bạn nhất</em>" : "") + "</div>";
      h += "</div>";
    }
    return h;
  }
  function renderFb(res, it, en) {
    var g = grade(res.score), u = res.u, r = res.r, i, j, x, okN = 0, cN = 0, good = [], bad = [], fix = [], skip = {}, t, ctx, miss, missS, extra, prev;
    for (j = 0; j < r.length; j++) { if (!(en && STOP[r[j].k])) { cN++; if (res.rst[j] === "ok") okN++; } }
    /* 2. Phần đúng */
    var tAll = res.tinfo.length > 0, tOk = tAll;
    for (x = 0; x < res.tinfo.length; x++) if (res.tinfo[x].c < 1) tOk = false;
    if (tAll && tOk) good.push("Bạn đã dùng đúng từ vựng mục tiêu " + qt(it.tw || res.tinfo[0].ref) + ".");
    else if (tAll) { var part = 0; for (x = 0; x < res.tinfo.length; x++) if (res.tinfo[x].c === 1) part++; if (part) good.push("Đã đúng " + part + "/" + res.tinfo.length + " thành phần của cụm mục tiêu " + qt(it.tw || res.tinfo[0].ref) + "."); }
    good.push("Khớp " + okN + "/" + cN + " từ khoá của câu mẫu" + (res.ci > 0 ? " (so với biến thể chấp nhận được #" + res.ci + ")" : "") + ".");
    /* 3 + 4. Thiếu / sai lệch và cách sửa */
    for (x = 0; x < res.tinfo.length; x++) {
      t = res.tinfo[x]; if (t.j >= 0) skip[t.j] = 1;
      if (t.c >= 1) continue;
      if (en && STOP[String(t.ref).toLowerCase()] && res.tinfo.length > 1) continue;
      if (t.rel === "none") { bad.push("Chưa dùng từ vựng mục tiêu " + qt(t.ref) + "."); fix.push("Dùng " + qt(t.ref) + " để diễn đạt ý chính của câu."); }
      else { bad.push(relMsg(t.u, t.ref, t.rel)); fix.push("Đổi " + qt(t.u) + " → " + qt(t.ref) + "."); }
    }
    for (x = 0; x < res.near.length; x++) {
      if (skip[res.near[x].j]) continue;
      bad.push(relMsg(u[res.near[x].i].raw, r[res.near[x].j].raw, res.near[x].rel)); fix.push("Sửa " + qt(u[res.near[x].i].raw) + " → " + qt(r[res.near[x].j].raw) + ".");
    }
    for (x = 0; x < res.swaps.length; x++) {
      if (skip[res.swaps[x].r]) continue;
      var su = u[res.swaps[x].u].raw, sr = r[res.swaps[x].r].raw, sj = res.swaps[x].r;
      ctx = []; for (j = Math.max(0, sj - 2); j <= Math.min(r.length - 1, sj + 1); j++) ctx.push(r[j].raw);
      if (en && PREP[u[res.swaps[x].u].k] && PREP[r[sj].k]) { bad.push("Sai giới từ: bạn dùng " + qt(su) + ", câu mẫu dùng " + qt(sr) + " (collocation: " + qt(ctx.join(" ")) + ")."); fix.push("Đổi giới từ " + qt(su) + " → " + qt(sr) + "."); }
      else { bad.push("Lệch từ vựng / sắc thái: bạn dùng " + qt(su) + ", câu mẫu dùng " + qt(sr) + "."); fix.push("Thay " + qt(su) + " bằng " + qt(sr) + " cho đúng ngữ cảnh."); }
    }
    miss = []; missS = [];
    for (x = 0; x < res.missing.length; x++) {
      j = res.missing[x]; if (skip[j]) continue;
      if (en && STOP[r[j].k]) missS.push(r[j].raw); else miss.push(r[j].raw);
      prev = ""; for (i = j - 1; i >= 0; i--) if (res.rst[i] === "ok") { prev = r[i].raw; break; }
      if (!(en && STOP[r[j].k]) && fix.length < 8) fix.push("Thêm " + qt(r[j].raw) + (prev ? " (sau " + qt(prev) + ")" : " (đầu câu)") + ".");
    }
    if (miss.length) { var mm = []; for (x = 0; x < miss.length; x++) mm.push(qt(miss[x])); bad.push("Thiếu từ / ý: " + mm.join(", ") + "."); }
    if (missS.length) { var ms = []; for (x = 0; x < missS.length; x++) ms.push(qt(missS[x])); bad.push("Thiếu từ nối / mạo từ / giới từ: " + ms.join(", ") + "."); }
    extra = []; for (x = 0; x < res.extra.length; x++) extra.push(qt(u[res.extra[x]].raw));
    if (extra.length) { bad.push("Từ dư hoặc lệch nghĩa: " + extra.join(", ") + "."); fix.push("Bỏ hoặc cân nhắc lại " + extra.join(", ") + "."); }
    if (!bad.length) bad.push("Không phát hiện lỗi đáng kể. 👏");
    if (!fix.length) fix.push("Không cần sửa — câu của bạn đã đạt yêu cầu.");
    var head = "<div class='bht-score " + g[1] + "'><div class='bht-ring'>" + res.score + "%</div><div class='bht-score-t'><b>" + g[0] + "</b>" +
      "<div class='bht-bars'>" + bar("Từ mục tiêu", res.T) + bar("Bao phủ ý nghĩa", res.C) + bar("Cấu trúc / cụm từ", res.S) + "</div></div></div>";
    return head + sec("ok", "✓ Phần viết đúng / đạt yêu cầu", "<div class='bht-user'>" + paintUser(res.U, res.ust) + "</div>" + ul(good)) +
      sec("bad", "⚠ Còn thiếu hoặc sai lệch", ul(bad)) + sec("ref", "★ Câu mẫu chuẩn &amp; gợi ý sửa", refPartsHtml(res, it, fix.slice(0, 8)));
  }

  /* ---- Bảng đối chiếu Thesaurus (dùng ở Tab 2 và Tab 3) ---- */
  function regBadge(reg) { return "<span class='bht-reg " + (REGN[reg] ? reg : "neutral") + "'>" + (REGN[reg] || REGN.neutral) + "</span>"; }
  function thTable(pr, term, vi) {
    var th = pr.th || [], tg = pr.tg || {}, h, i, x;
    if (!th.length) return "";
    h = "<div class='bht-tbl-wrap'><table class='bht-tbl'><thead><tr><th>Từ</th><th>Quan hệ</th><th>Sắc thái nghĩa</th><th>Văn phong</th><th>Kết hợp từ</th></tr></thead><tbody>";
    h += "<tr class='bht-t0'><td data-l='Từ'><b>" + html(term) + "</b></td><td data-l='Quan hệ'><span class='bht-rel'>★ Từ mục tiêu</span></td><td data-l='Sắc thái nghĩa'>" + (vi ? html(vi) : "—") + "</td><td data-l='Văn phong'>" + regBadge(tg.reg) + "</td><td data-l='Kết hợp từ'>" + (tg.co ? html(tg.co) : "—") + "</td></tr>";
    for (i = 0; i < th.length; i++) {
      x = th[i];
      h += "<tr><td data-l='Từ'><b>" + html(x.w) + "</b>" + (x.vi ? "<small>" + html(x.vi) + "</small>" : "") + "</td><td data-l='Quan hệ'><span class='bht-rel " + (x.rel === "ant" ? "ant" : "syn") + "'>" + (x.rel === "ant" ? "≠ Trái nghĩa" : "≈ Gần nghĩa") + "</span></td><td data-l='Sắc thái nghĩa'>" + (x.nu ? html(x.nu) : "—") + "</td><td data-l='Văn phong'>" + regBadge(x.reg) + "</td><td data-l='Kết hợp từ'>" + (x.co ? html(x.co) : "—") + "</td></tr>";
    }
    return h + "</tbody></table></div>";
  }

  function stopSpace(el) {   /* nút/chip trong thẻ: Space/Enter khi đang thao tác không được lật/chấm thẻ của Anki */
    el.addEventListener("keydown", function (e) { if (e.key === " " || e.key === "Enter" || e.keyCode === 32 || e.keyCode === 13) e.stopPropagation(); });
  }

  function initPractice(root, term, vi, KEY) {
    var host = $("bht-tr"), thc = $("bht-thc"), th2 = $("bht-th2"), pr = readPractice(), i, k;
    if (!host && !thc && !th2) return;
    if (!pr || (!(pr.tr && pr.tr.length) && !(pr.th && pr.th.length) && !(pr.qz && pr.qz.length))) {
      if (host) host.innerHTML = "<div class='bht-empty'>📝 Thẻ này chưa có dữ liệu <b>luyện dịch</b> và <b>Thesaurus Check</b>. AI chưa trả đủ dữ liệu luyện tập cho thẻ này (có thể do bị cắt cụt). Hãy phân tích lại đoạn này ở chế độ Thẻ từ vựng đặc biệt.</div>";
      return;
    }
    var lang = pr.l || "en", cjk = lang === "ja" || lang === "zh" || CJK.test(term), en = lang === "en";

    /* ---- Bảng Thesaurus ở Tab 2 ---- */
    var tbl = thTable(pr, term, vi);
    if (th2 && tbl) th2.innerHTML = "<div class='thes-title'>ĐỐI CHIẾU SẮC THÁI &amp; VĂN PHONG</div>" + tbl;

    /* ---- A + B: Luyện dịch ---- */
    var all = pr.tr || [], items = [], seenEx = {}, exs = root.querySelectorAll(".example-text"), key;
    for (i = 0; i < exs.length; i++) seenEx[keysOf(tokenize(exs[i].textContent || "", cjk).t).join(" ")] = 1;
    for (i = 0; i < all.length; i++) {
      if (!all[i] || !all[i].vi || !all[i].en) continue;
      key = keysOf(tokenize(all[i].en, cjk).t).join(" ");
      if (seenEx[key]) continue;                /* không lặp lại 2 câu mẫu ở Tab 1 */
      all[i].id = i; items.push(all[i]);
    }
    if (host && items.length) {
      var lv = 0, list = [], pos = 0, cur = null, best = {}, cnt = { 1: 0, 2: 0, 3: 0 };
      try { best = JSON.parse(lget(KEY + ":tr") || "{}") || {}; } catch (e2) { best = {}; }
      for (i = 0; i < items.length; i++) cnt[items[i].lv] = (cnt[items[i].lv] || 0) + 1;
      var lvBtns = "<button type='button' class='bht-lv on' data-lv='0'>Tất cả (" + items.length + ")</button>";
      for (k = 1; k <= 3; k++) if (cnt[k]) lvBtns += "<button type='button' class='bht-lv' data-lv='" + k + "'>" + LVN[k] + " (" + cnt[k] + ")</button>";
      host.innerHTML = "<div class='bht-sec-title'>✍️ LUYỆN DỊCH VIỆT → " + (LGN[lang] || "Anh").toUpperCase() + " <span class='bht-prog' id='bht-tr-prog'></span></div>" +
        "<div class='bht-lvs'>" + lvBtns + "</div>" +
        "<div class='bht-tr-q'><div class='bht-tr-meta'><span class='bht-lvbadge' id='bht-tr-badge'></span><span class='bht-tr-n' id='bht-tr-n'></span></div><div class='bht-tr-vi' id='bht-tr-vi'></div></div>" +
        "<textarea class='bht-ta' id='bht-tr-in' rows='2' autocomplete='off' autocapitalize='off' autocorrect='off' spellcheck='false' placeholder='Gõ câu dịch sang " + (LGF[lang] || "tiếng Anh") + "… (Enter để kiểm tra, Shift+Enter xuống dòng)'></textarea>" +
        "<div class='bht-tr-btns'><button type='button' class='bht-pbtn bht-go' id='bht-tr-check'>✔ Kiểm tra bản dịch</button><button type='button' class='bht-pbtn' id='bht-tr-show'>👁 Xem đáp án</button><button type='button' class='bht-pbtn' id='bht-tr-next'>Câu tiếp theo →</button></div>" +
        "<div class='bht-tr-fb' id='bht-tr-fb' aria-live='polite'></div>";
      var ta = $("bht-tr-in"), fb = $("bht-tr-fb"), viEl = $("bht-tr-vi"), badge = $("bht-tr-badge"), nEl = $("bht-tr-n"), prog = $("bht-tr-prog");
      var stopK = function (e) { e.stopPropagation(); };
      var progress = function () {
        var d = 0, mx = 0, id;
        for (i = 0; i < items.length; i++) { id = items[i].id; if (best[id] !== undefined) { d++; if (best[id] > mx) mx = best[id]; } }
        if (prog) prog.innerHTML = d ? "· đã luyện " + d + "/" + items.length + " · cao nhất " + mx + "%" : "";
      };
      var rebuild = function () { list = []; for (i = 0; i < items.length; i++) if (!lv || items[i].lv === lv) list.push(items[i]); if (pos >= list.length) pos = 0; };
      var show = function () {
        cur = list[pos]; if (!cur) return;
        viEl.innerHTML = html(cur.vi); badge.innerHTML = LVN[cur.lv] || "Thực tế"; badge.className = "bht-lvbadge lv" + cur.lv;
        nEl.innerHTML = "Câu " + (pos + 1) + "/" + list.length + (best[cur.id] !== undefined ? " · điểm tốt nhất " + best[cur.id] + "%" : "");
        ta.value = ""; fb.innerHTML = ""; progress();
      };
      var setLv = function (n) {
        lv = n; pos = 0; rebuild();
        var bs = host.querySelectorAll(".bht-lv"); for (i = 0; i < bs.length; i++) toggleCls(bs[i], "on", +bs[i].getAttribute("data-lv") === n);
        show();
      };
      var doCheck = function () {
        try {
          if (!cur) return;
          var res = scoreTranslation(ta.value, cur, term, cjk, en);
          if (!res) { fb.innerHTML = "<div class='bht-fb near'>Hãy gõ câu dịch của bạn trước rồi bấm “Kiểm tra bản dịch”.</div>"; return; }
          if (best[cur.id] === undefined || res.score > best[cur.id]) { best[cur.id] = res.score; lset(KEY + ":tr", JSON.stringify(best)); }
          fb.innerHTML = renderFb(res, cur, en); nEl.innerHTML = "Câu " + (pos + 1) + "/" + list.length + " · điểm tốt nhất " + best[cur.id] + "%"; progress();
        } catch (e3) { fb.innerHTML = "<div class='bht-fb bad'>Không chấm được câu này. Hãy bấm “Xem đáp án” để đối chiếu.</div>"; }
      };
      ta.addEventListener("keydown", function (e) {
        e.stopPropagation();
        if ((e.key === "Enter" || e.keyCode === 13) && !e.shiftKey && !e.isComposing) { e.preventDefault(); doCheck(); }
      });
      ta.addEventListener("keyup", stopK); ta.addEventListener("keypress", stopK);
      $("bht-tr-check").addEventListener("click", doCheck);
      $("bht-tr-show").addEventListener("click", function () { if (cur) fb.innerHTML = sec("ref", "★ Câu mẫu chuẩn", refPartsHtml(null, cur, null)); });
      $("bht-tr-next").addEventListener("click", function () { pos = (pos + 1) % Math.max(1, list.length); show(); try { ta.focus(); } catch (e4) {} });
      var lbs = host.querySelectorAll(".bht-lv");
      for (i = 0; i < lbs.length; i++) (function (b) { b.addEventListener("click", function () { setLv(+b.getAttribute("data-lv")); }); })(lbs[i]);
      stopSpace(host); rebuild(); show();
    } else if (host) {
      host.innerHTML = "<div class='bht-empty'>Thẻ này chưa có câu luyện dịch riêng (các câu AI sinh trùng với EX 01 / EX 02).</div>";
    }

    /* ---- C: Thesaurus Check + Mini Nuance Quiz ---- */
    var qz = pr.qz || [];
    if (thc && (tbl || qz.length)) {
      var hh = "<div class='bht-sec-title'>🔍 KIỂM TRA THESAURUS &amp; SẮC THÁI</div>" + tbl;
      if (qz.length) {
        hh += "<div class='bht-sub'>MINI NUANCE QUIZ · chọn từ hợp nhất với văn phong &amp; ngữ cảnh</div>";
        for (i = 0; i < qz.length; i++) {
          hh += "<div class='bht-qz' data-i='" + i + "'><div class='bht-qz-q'>Câu " + (i + 1) + ". " + html(qz[i].q).replace("____", "<span class='bht-blank'>____</span>") + "</div><div class='bht-qz-opts'>";
          for (k = 0; k < qz[i].opts.length; k++) hh += "<button type='button' class='bht-opt' data-o='" + k + "'>" + html(qz[i].opts[k]) + "</button>";
          hh += "</div><div class='bht-qz-fb' aria-live='polite'></div></div>";
        }
        hh += "<div class='bht-qz-sum' id='bht-qz-sum'></div>";
      }
      thc.innerHTML = hh;
      var qs = thc.querySelectorAll(".bht-qz"), done = {}, right = 0, total = 0;
      var sum = function () {
        var s = $("bht-qz-sum"); if (!s) return;
        if (total < qz.length) { s.innerHTML = ""; return; }
        s.innerHTML = "Kết quả: <b>" + right + "/" + qz.length + "</b> · " + (right === qz.length ? "Bạn nắm chắc sắc thái của từ này! 🎯" : "Đọc lại bảng đối chiếu rồi thử lại nhé.") + " <button type='button' class='bht-pbtn' id='bht-qz-redo'>↺ Làm lại</button>";
        $("bht-qz-redo").addEventListener("click", function () {
          done = {}; right = 0; total = 0;
          for (i = 0; i < qs.length; i++) {
            var os = qs[i].querySelectorAll(".bht-opt"), bl = qs[i].querySelector(".bht-blank");
            for (k = 0; k < os.length; k++) { os[k].className = "bht-opt"; os[k].disabled = false; }
            qs[i].querySelector(".bht-qz-fb").innerHTML = ""; if (bl) { bl.innerHTML = "____"; bl.className = "bht-blank"; }
          }
          sum();
        });
      };
      for (i = 0; i < qs.length; i++) (function (box, idx) {
        var os = box.querySelectorAll(".bht-opt"), q = qz[idx];
        for (var m = 0; m < os.length; m++) (function (btn) {
          btn.addEventListener("click", function () {
            if (done[idx]) return; done[idx] = true; total++;
            var o = +btn.getAttribute("data-o"), ok = o === q.a, n, bl = box.querySelector(".bht-blank");
            for (n = 0; n < os.length; n++) { os[n].disabled = true; if (n === q.a) addCls(os[n], "ok"); }
            if (!ok) addCls(btn, "bad"); else right++;
            if (bl) { bl.innerHTML = html(q.opts[q.a]); addCls(bl, "filled"); }
            box.querySelector(".bht-qz-fb").innerHTML = "<div class='bht-fb " + (ok ? "ok" : "bad") + "'>" + (ok ? "✓ Đúng!" : "✗ Chưa đúng — đáp án đúng là " + qt(q.opts[q.a]) + ".") + (q.why ? " " + html(q.why) : "") + "</div>";
            sum();
          });
        })(os[m]);
      })(qs[i], i);
      stopSpace(thc);
    }
  }

  /* ============================== PHÍM TẮT (Alt + …) ============================== */
  function onKey(e) {
    if (!e.altKey || e.ctrlKey || e.metaKey) return;
    var c = e.code || "", ok = true;
    if ($("bht-back")) {
      if (c === "Digit1") W.__bhtBack && W.__bhtBack.setTab("1");
      else if (c === "Digit2") W.__bhtBack && W.__bhtBack.setTab("2");
      else if (c === "Digit3") W.__bhtBack && W.__bhtBack.setTab("3");
      else if (c === "Digit0") W.__bhtBack && W.__bhtBack.setTab(W.__bhtBack.current() === "all" ? "1" : "all");
      else ok = false;
    } else {
      if (c === "KeyG") W.__bhtFront && W.__bhtFront.toggle();
      else if (c === "KeyH") W.__bhtFront && W.__bhtFront.hintLetter();
      else if (c === "KeyN") W.__bhtFront && W.__bhtFront.hintMean();
      else ok = false;
    }
    if (ok) { e.preventDefault(); e.stopPropagation(); }
  }
  D.addEventListener("keydown", onKey, true);
  W.__bhtOff = function () { D.removeEventListener("keydown", onKey, true); };

  W.__bht = { initBack: initBack };
  /* Mặt trước: khởi tạo sau khi DOM có mặt (script nằm trong FrontSide nên mặt sau cũng chạy đoạn này → bỏ qua nếu thấy #bht-back) */
  W.setTimeout(function () { if (!$("bht-back")) initFront(); }, 0);
})();
