/* 型号查询站 · 询价清单 / RFQ
   =====================================================================
   干什么：
     ① 任何带 data-rfq-add 的按钮 → 把这一页的料号加进「询价清单」（存 localStorage）
     ② 右下角浮条显示已选 N 项 → 点开是结构化询价单（公司/国家/联系方式/数量/目的港）
     ③ 提交走三路：WhatsApp、邮件、以及「询盘地址=」配好的接口（都能用，不互斥）
     ④ 事件埋进 analytics.js：rfq_add / rfq_open / rfq_submit（channel=wa|mail|post）

   配置（sitegen.py 从 站点设置.txt 写进 <meta>）：
     <meta name="ymy-rfq"        content="formsubmit:xxx@yy.com | formspree:https://... | worker:https://... | 空">
     <meta name="ymy-rfq-wa"     content="8615915859048">
     <meta name="ymy-rfq-mail"   content="kefu@yy.com">

   没配接口时：清单和表单照常可用，只是不落库，只有 WhatsApp / 邮件两条路。
   ===================================================================== */
(function () {
  "use strict";
  if (typeof window === "undefined" || window.RFQ) return;

  var LS = "ymy_rfq_v1";
  var MAX_ITEMS = 60;
  var ENDPOINT = meta("ymy-rfq");
  var WA = (meta("ymy-rfq-wa") || "").replace(/[^0-9]/g, "");
  var MAIL = meta("ymy-rfq-mail") || "";
  var ZH = /^zh/i.test(document.documentElement.lang || document.documentElement.getAttribute("lang") || "");

  /* ------------------------------------------------------------ 文案（先 en，有中文就换） */
  var T = ZH ? {
    fab: "询价清单", fab_n: "询价清单（{n}）",
    title: "询价单", sub: "型号和数量填好，一次发给我们，我们一个工作日内报价。",
    item: "型号", qty: "数量", remove: "移除", empty: "清单是空的。回到型号页点「加入询价单」。",
    company: "公司 / 姓名", country: "国家", contact: "邮箱或 WhatsApp", port: "目的港（可不填）",
    note: "备注（车型 / 年款 / 特殊要求）", send_wa: "用 WhatsApp 发送", send_mail: "用邮件发送",
    send_post: "直接提交", sending: "正在提交…", ok: "收到！我们一个工作日内回你报价。",
    fail: "没提交成功，改用 WhatsApp 或邮件发给我们，别白填。",
    added: "已加入询价单", add: "加入询价单", added_btn: "清单里已有 ✓",
    need_contact: "留个邮箱或 WhatsApp，不然我们没法回你。",
    no_items: "先加一个型号进来。", close: "关闭", copy: "复制清单", copied: "已复制"
  } : {
    fab: "Inquiry list", fab_n: "Inquiry list ({n})",
    title: "Request a quotation", sub: "Add the parts and quantities, send once — we quote within one working day.",
    item: "Part", qty: "Qty", remove: "Remove", empty: "Your list is empty. Open a part page and press “Add to inquiry”.",
    company: "Company / name", country: "Country", contact: "Email or WhatsApp", port: "Destination port (optional)",
    note: "Notes (vehicle, year, requirements)", send_wa: "Send on WhatsApp", send_mail: "Send by email",
    send_post: "Submit now", sending: "Submitting…", ok: "Got it — we will come back with a quotation within one working day.",
    fail: "Submission failed. Please send it on WhatsApp or by email so it is not lost.",
    added: "Added to your inquiry list", add: "Add to inquiry", added_btn: "In your list ✓",
    need_contact: "Leave an email or WhatsApp so we can reply.",
    no_items: "Add at least one part first.", close: "Close", copy: "Copy list", copied: "Copied"
  };

  function meta(name) {
    var el = document.querySelector('meta[name="' + name + '"]');
    return el ? (el.getAttribute("content") || "").trim() : "";
  }
  function t(key, vars) {
    var s = T[key] == null ? key : T[key];
    for (var k in vars || {}) s = s.replace("{" + k + "}", vars[k]);
    return s;
  }
  function track(name, props) {
    try { if (window.YMY && window.YMY.track) window.YMY.track(name, props || {}); } catch (e) { }
  }

  /* ------------------------------------------------------------ 清单数据 */
  function load() {
    try {
      var v = JSON.parse(localStorage.getItem(LS) || "[]");
      return Array.isArray(v) ? v.filter(function (x) { return x && x.sku; }) : [];
    } catch (e) { return []; }
  }
  function save(list) {
    try { localStorage.setItem(LS, JSON.stringify(list.slice(0, MAX_ITEMS))); } catch (e) { }
  }
  var items = load();

  function addItem(data) {
    var sku = (data.sku || "").trim();
    if (!sku) return false;
    var hit = null;
    for (var i = 0; i < items.length; i++) if (items[i].sku === sku) hit = items[i];
    if (hit) { hit.qty = hit.qty || 1; save(items); return false; }
    if (items.length >= MAX_ITEMS) items.shift();
    items.push({
      sku: sku,
      oe: (data.oe || "").trim(),
      name: (data.name || "").trim().slice(0, 120),
      qty: parseInt(data.qty, 10) > 0 ? parseInt(data.qty, 10) : 0,
      url: data.url || ""
    });
    save(items);
    return true;
  }
  function removeItem(sku) {
    items = items.filter(function (x) { return x.sku !== sku; });
    save(items);
  }

  /* ------------------------------------------------------------ 文本拼装（WhatsApp / 邮件 / 复制都用它） */
  function payload() {
    var company = val("rfq-company"), country = val("rfq-country"),
      contact = val("rfq-contact"), port = val("rfq-port"), note = val("rfq-note");
    var lines = [];
    if (company) lines.push("Company / name: " + company);
    if (country) lines.push("Country: " + country);
    if (contact) lines.push("Email / WhatsApp: " + contact);
    if (port) lines.push("Destination port: " + port);
    var body = lines.concat(["", "Parts requested:"]).join("\n") + "\n" +
      items.map(function (x, i) {
        return (i + 1) + ". " + x.sku + (x.oe ? " (OE " + x.oe + ")" : "") +
          (x.qty ? " x " + x.qty + " pcs" : " x ____ pcs");
      }).join("\n");
    if (note) body += "\n\nNotes: " + note;
    return {
      company: company, country: country, contact: contact, port: port, note: note,
      items: items.map(function (x) { return { sku: x.sku, oe: x.oe, qty: x.qty }; }),
      text: body + "\n\nSent from " + location.pathname
    };
  }
  function val(id) {
    var el = document.getElementById(id);
    return el ? String(el.value || "").trim() : "";
  }

  /* ------------------------------------------------------------ 提交（按配置的接口） */
  function endpointSpec() {
    var raw = ENDPOINT;
    if (!raw) return null;
    var i = raw.indexOf(":");
    if (i < 0) return { kind: "post", url: raw };
    return { kind: raw.slice(0, i).toLowerCase(), rest: raw.slice(i + 1) };
  }
  function postURL() {
    var s = endpointSpec();
    if (!s) return "";
    if (s.kind === "formsubmit") return "https://formsubmit.co/ajax/" + encodeURIComponent(s.rest);
    if (s.kind === "formspree") return s.rest;
    if (s.kind === "worker" || s.kind === "custom" || s.kind === "post") return s.rest;
    return s.rest || "";
  }
  function submit(p) {
    var url = postURL();
    if (!url) return Promise.reject(new Error("no endpoint"));
    var body = {
      company: p.company, country: p.country, contact: p.contact, port: p.port,
      note: p.note, items: p.items, message: p.text,
      page: location.href, lang: document.documentElement.lang || "", ts: new Date().toISOString()
    };
    var ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    var timer = setTimeout(function () { if (ctrl) ctrl.abort(); }, 15000);
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(body),
      signal: ctrl ? ctrl.signal : undefined
    }).then(function (r) {
      clearTimeout(timer);
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r;
    }, function (e) { clearTimeout(timer); throw e; });
  }

  /* ------------------------------------------------------------ DOM */
  var root, fab, fabN, modal, listEl, formEl, statusEl, lastFocus;

  function build() {
    root = document.createElement("div");
    root.className = "rfq-root";
    root.innerHTML =
      '<button type="button" class="rfq-fab" hidden>' +
      '<span class="rfq-fab-i">&#128203;</span><span class="rfq-fab-n"></span></button>' +
      '<div class="rfq-scrim" hidden></div>' +
      '<div class="rfq-modal" role="dialog" aria-modal="true" aria-labelledby="rfq-h" hidden>' +
      '  <div class="rfq-head"><b id="rfq-h"></b><button type="button" class="rfq-x" aria-label="Close">&times;</button></div>' +
      '  <p class="rfq-sub"></p>' +
      '  <div class="rfq-list"></div>' +
      '  <form class="rfq-form" novalidate>' +
      '    <label><span></span><input id="rfq-company" type="text" autocomplete="organization"></label>' +
      '    <label><span></span><input id="rfq-country" type="text" autocomplete="country-name"></label>' +
      '    <label><span></span><input id="rfq-contact" type="text" autocomplete="email" inputmode="email"></label>' +
      '    <label><span></span><input id="rfq-port" type="text"></label>' +
      '    <label class="full"><span></span><textarea id="rfq-note" rows="3"></textarea></label>' +
      '  </form>' +
      '  <div class="rfq-status" role="status"></div>' +
      '  <div class="rfq-btns"></div>' +
      '</div>' +
      '<div class="rfq-toast" role="status"></div>';
    document.body.appendChild(root);

    fab = root.querySelector(".rfq-fab");
    fabN = root.querySelector(".rfq-fab-n");
    modal = root.querySelector(".rfq-modal");
    listEl = root.querySelector(".rfq-list");
    formEl = root.querySelector(".rfq-form");
    statusEl = root.querySelector(".rfq-status");
    scrim = root.querySelector(".rfq-scrim");

    fab.addEventListener("click", open);
    root.querySelector(".rfq-x").addEventListener("click", close);
    scrim.addEventListener("click", close);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !modal.hidden) close(); });
    formEl.addEventListener("submit", function (e) { e.preventDefault(); });
    paint();
  }

  var scrim;

  function labels() {
    var f = formEl.querySelectorAll("label span");
    var keys = ["company", "country", "contact", "port", "note"];
    for (var i = 0; i < f.length && i < keys.length; i++) f[i].textContent = t(keys[i]);
  }

  function paint() {
    if (!root) return;
    var n = items.length;
    fab.hidden = n === 0 || !modal.hidden;
    if (n) fabN.textContent = n;
    fab.title = t("fab_n", { n: n });
    /* 同页上的「加入」按钮：已加过的显示 ✓ */
    var btns = document.querySelectorAll("[data-rfq-add]");
    for (var i = 0; i < btns.length; i++) {
      var sku = btns[i].getAttribute("data-sku") || "";
      var on = false;
      for (var j = 0; j < items.length; j++) if (items[j].sku === sku) on = true;
      btns[i].setAttribute("data-on", on ? "1" : "0");
      btns[i].textContent = on ? t("added_btn") : t("add");
    }
  }

  function renderList() {
    listEl.textContent = "";
    if (!items.length) {
      var p = document.createElement("p");
      p.className = "rfq-empty";
      p.textContent = t("empty");
      listEl.appendChild(p);
      return;
    }
    items.forEach(function (it) {
      var row = document.createElement("div");
      row.className = "rfq-row";
      var a = document.createElement("a");
      a.className = "rfq-sku";
      a.textContent = it.sku + (it.oe ? " · OE " + it.oe : "");
      a.href = it.url || "#";
      if (!it.url) a.removeAttribute("href");
      var q = document.createElement("input");
      q.type = "number"; q.min = "0"; q.step = "1"; q.value = it.qty || "";
      q.className = "rfq-qty";
      q.setAttribute("aria-label", t("qty"));
      q.addEventListener("input", function () { it.qty = parseInt(q.value, 10) > 0 ? parseInt(q.value, 10) : 0; save(items); });
      var rm = document.createElement("button");
      rm.type = "button"; rm.className = "rfq-rm"; rm.textContent = "×";
      rm.title = t("remove"); rm.setAttribute("aria-label", t("remove"));
      rm.addEventListener("click", function () { removeItem(it.sku); renderList(); paint(); });
      row.appendChild(a); row.appendChild(q); row.appendChild(rm);
      listEl.appendChild(row);
    });
  }

  function renderButtons() {
    var box = root.querySelector(".rfq-btns");
    box.textContent = "";
    var wa = document.createElement("button");
    wa.type = "button"; wa.className = "btn-wa";
    wa.textContent = t("send_wa");
    wa.addEventListener("click", function () { send("wa"); });
    box.appendChild(wa);

    var mail = document.createElement("button");
    mail.type = "button"; mail.className = "btn-ghost";
    mail.textContent = t("send_mail");
    mail.addEventListener("click", function () { send("mail"); });
    box.appendChild(mail);

    if (postURL()) {
      var post = document.createElement("button");
      post.type = "button"; post.className = "btn-ghost rfq-postbtn";
      post.textContent = t("send_post");
      post.addEventListener("click", function () { send("post"); });
      box.appendChild(post);
    }
    var cp = document.createElement("button");
    cp.type = "button"; cp.className = "rfq-copy";
    cp.textContent = t("copy");
    cp.addEventListener("click", function () { send("copy"); });
    box.appendChild(cp);
  }

  function open() {
    if (!root) build();
    lastFocus = document.activeElement;
    root.querySelector("#rfq-h").textContent = t("title");
    root.querySelector(".rfq-sub").textContent = t("sub");
    labels();
    renderList();
    renderButtons();
    statusEl.textContent = "";
    statusEl.className = "rfq-status";
    modal.hidden = false;
    scrim.hidden = false;
    fab.hidden = true;
    document.body.classList.add("rfq-open");
    track("rfq_open", { items: items.length });
    var first = modal.querySelector("input,textarea,button");
    if (first) first.focus();
  }
  function close() {
    if (!modal || modal.hidden) return;
    modal.hidden = true;
    scrim.hidden = true;
    document.body.classList.remove("rfq-open");
    paint();
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  function send(channel) {
    var p = payload();
    if (!items.length) { flash("no_items"); return; }
    if (channel !== "copy" && !p.contact) { flash("need_contact"); return; }
    if (channel === "wa") {
      location.href = "https://wa.me/" + WA + "?text=" + encodeURIComponent(p.text);
      track("rfq_submit", { channel: "wa", items: items.length });
      return;
    }
    if (channel === "mail") {
      location.href = "mailto:" + MAIL + "?subject=" + encodeURIComponent("RFQ from " + (p.company || location.hostname)) +
        "&body=" + encodeURIComponent(p.text);
      track("rfq_submit", { channel: "mail", items: items.length });
      return;
    }
    if (channel === "copy") {
      var ok = false;
      try { if (navigator.clipboard) { navigator.clipboard.writeText(p.text); ok = true; } } catch (e) { }
      flash(ok ? "copied" : "fail");
      return;
    }
    /* post */
    statusEl.textContent = t("sending");
    statusEl.className = "rfq-status busy";
    submit(p).then(function () {
      statusEl.textContent = t("ok");
      statusEl.className = "rfq-status ok";
      track("rfq_submit", { channel: "post", items: items.length });
      items = []; save(items); renderList(); paint();
    }, function () {
      statusEl.textContent = t("fail");
      statusEl.className = "rfq-status bad";
      track("rfq_submit", { channel: "post_error", items: items.length });
    });
  }

  var toastTimer;
  function flash(key) {
    var el = root.querySelector(".rfq-toast");
    el.textContent = t(key);
    el.classList.add("on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove("on"); }, 2600);
  }

  /* ------------------------------------------------------------ 页面上的「加入」按钮 */
  document.addEventListener("click", function (e) {
    var b = e.target && e.target.closest ? e.target.closest("[data-rfq-add]") : null;
    if (!b) return;
    e.preventDefault();
    var fresh = addItem({
      sku: b.getAttribute("data-sku"),
      oe: b.getAttribute("data-oe"),
      name: b.getAttribute("data-name"),
      qty: b.getAttribute("data-qty"),
      url: b.getAttribute("data-url")
    });
    paint();
    track("rfq_add", { sku: b.getAttribute("data-sku") || "", fresh: fresh ? 1 : 0 });
    flash("added");
    if (fresh && !modal.hidden) renderList();
  });

  function boot() {
    if (!document.querySelector("[data-rfq-add]") && !items.length) return;
    build();
    paint();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();

  window.RFQ = {
    add: function (d) { var r = addItem(d); paint(); return r; },
    open: open, items: function () { return items.slice(); }, clear: function () { items = []; save(items); paint(); }
  };
})();
