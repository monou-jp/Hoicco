/* SPDX-FileCopyrightText: 2026 門王 (monou.jp)
 * SPDX-License-Identifier: AGPL-3.0-or-later */
/* Hoicco 画面の小さな動き（フレームワークなし・JSが無くても基本操作はできる） */
(function () {
  "use strict";
  function meta(name) { var m = document.querySelector('meta[name="' + name + '"]'); return m ? m.getAttribute("content") : ""; }
  var H = { root: meta("hoicco-root"), csrf: meta("csrf-token") };
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function on(ev, sel, fn) {
    document.addEventListener(ev, function (e) {
      var t = e.target.closest ? e.target.closest(sel) : null;
      if (t) fn.call(t, e, t);
    });
  }
  function post(url, body) {
    return fetch(url, {
      method: "POST", body: body, credentials: "same-origin",
      headers: { "X-Requested-With": "fetch", "X-CSRF-Token": H.csrf || "" }
    });
  }

  // ナビ（スマホ幅）
  on("click", "[data-toggle-nav]", function () { document.body.classList.toggle("nav-open"); });
  document.addEventListener("click", function (e) {
    if (document.body.classList.contains("nav-open") && !e.target.closest(".rail") && !e.target.closest("[data-toggle-nav]")) {
      document.body.classList.remove("nav-open");
    }
  });

  // 選んだら送信
  on("change", "[data-autosubmit]", function (e, el) { el.form && el.form.submit(); });
  on("change", "[data-nav-date]", function (e, el) {
    var u = el.getAttribute("data-nav-date");
    location.href = u + (u.indexOf("?") < 0 ? "?" : "&") + "date=" + encodeURIComponent(el.value);
  });
  on("change", "[data-nav-select]", function (e, el) {
    location.href = el.getAttribute("data-nav-select") + "?class=" + encodeURIComponent(el.value);
  });
  on("focus", "[data-select-all]", function (e, el) { el.select(); });
  on("click", "[data-select-all]", function (e, el) { el.select(); });

  // 確認ダイアログ
  document.addEventListener("submit", function (e) {
    var f = e.target;
    var msg = f.getAttribute && f.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) { e.preventDefault(); e.stopImmediatePropagation(); }
  }, true);
  on("click", "[data-confirm-click]", function (e, el) {
    if (!window.confirm(el.getAttribute("data-confirm-click"))) e.preventDefault();
  });
  on("click", "[data-print]", function () { window.print(); });
  on("click", "dialog [data-close]", function (e, el) { el.closest("dialog").close(); });

  // 対象（全体／クラス）チェックの連動
  on("change", "[data-targets] input", function (e, el) {
    var box = el.closest("[data-targets]");
    var all = $("[data-all]", box);
    if (el === all && all.checked) $$('input[name="classes"]', box).forEach(function (c) { c.checked = false; });
    if (el !== all && el.checked) all.checked = false;
  });

  // ---------------------------------------------------------------- 出欠ボード
  var sheet = $("#mark-sheet");
  if (sheet) {
    var sheetForm = $("[data-mark-form]", sheet);
    on("click", "[data-tile]", function (e, tile) {
      sheetForm.child_id.value = tile.getAttribute("data-tile");
      $("[data-sheet-name]", sheet).textContent = tile.getAttribute("data-name");
      sheetForm.person.value = "";
      sheetForm.note.value = tile.getAttribute("data-note") || "";
      var dl = $("#mark-persons");
      dl.innerHTML = "";
      (tile.getAttribute("data-persons") || "").split("|").forEach(function (p) {
        if (!p) return;
        var o = document.createElement("option"); o.value = p; dl.appendChild(o);
      });
      var st = tile.getAttribute("data-state");
      $$("button[name=action]", sheet).forEach(function (b) {
        b.hidden = (b.value === "in" && st === "in") || (b.value === "out" && st !== "in") || (b.value === "reset" && st === "none");
      });
      sheet.showModal();
    });
    sheetForm.addEventListener("submit", function (e) {
      var btn = e.submitter;
      if (!btn || !window.fetch) return;
      e.preventDefault();
      var fd = new FormData(sheetForm);
      fd.append("action", btn.value);
      var id = sheetForm.child_id.value;
      var tile = $('[data-tile="' + id + '"]');
      tile && tile.classList.add("is-busy");
      sheet.close();
      post(sheetForm.getAttribute("action"), fd).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.text();
      }).then(function (html) {
        var tmp = document.createElement("div");
        tmp.innerHTML = html.trim();
        var n = tmp.firstElementChild;
        if (tile && n) { tile.replaceWith(n); n.classList.add("flash-change"); }
      }).catch(function () {
        tile && tile.classList.remove("is-busy");
        alert("記録できませんでした。通信状態を確認して、もう一度お試しください。");
      });
    });
  }

  // ---------------------------------------------------------------- 午睡チェック
  var napGrid = $("[data-nap-grid]");
  if (napGrid) {
    document.addEventListener("submit", function (e) {
      var f = e.target;
      if (!f.matches("[data-nap-form]") || !window.fetch) return;
      e.preventDefault();
      var fd = new FormData(f);
      if (e.submitter && e.submitter.name) fd.append(e.submitter.name, e.submitter.value);
      var card = f.closest("[data-nap-card]");
      card.style.opacity = ".6";
      post(f.getAttribute("action"), fd).then(function (r) { return r.text(); }).then(function (html) {
        var tmp = document.createElement("div"); tmp.innerHTML = html.trim();
        if (tmp.firstElementChild) card.replaceWith(tmp.firstElementChild);
        tickNap();
      }).catch(function () { card.style.opacity = ""; alert("記録できませんでした。"); });
    });
    var tickNap = function () {
      var nowMs = Date.now();
      $$("[data-nap-card][data-last]", napGrid).forEach(function (c) {
        var last = new Date(c.getAttribute("data-last")).getTime();
        var iv = parseInt(c.getAttribute("data-interval"), 10) * 60000;
        var left = last + iv - nowMs;
        c.classList.toggle("due", left <= 60000 && left > -60000);
        c.classList.toggle("over", left <= -60000);
        var t = $("[data-due-text]", c);
        if (t) {
          var m = Math.round(Math.abs(left) / 60000);
          t.textContent = left > 0 ? "・次まで" + Math.max(m, 0) + "分" : "・" + m + "分超過";
        }
      });
    };
    tickNap();
    setInterval(tickNap, 15000);
  }

  // ---------------------------------------------------------------- 欠席連絡フォーム
  var abs = $("[data-absence-form]");
  if (abs) {
    var sync = function () {
      var kind = (abs.querySelector("input[name=kind]:checked") || {}).value;
      var reason = (abs.querySelector("input[name=reason]:checked") || {}).value;
      $$("[data-show-kind]", abs).forEach(function (el) {
        el.hidden = el.getAttribute("data-show-kind").split(" ").indexOf(kind) < 0;
      });
      $$("[data-show-reason]", abs).forEach(function (el) {
        el.hidden = el.getAttribute("data-show-reason").split(" ").indexOf(reason) < 0;
      });
      var tl = $("[data-time-label]", abs);
      if (tl) tl.textContent = kind === "late" ? "登園予定の時刻" : "お迎えの時刻";
      var time = abs.querySelector("input[name=time]");
      if (time) time.required = kind === "late" || kind === "early";
    };
    abs.addEventListener("change", sync);
    sync();
  }

  // メッセージ：匿名の切り替え
  var tf = $("[data-thread-form]");
  if (tf) {
    tf.addEventListener("change", function () {
      var dir = $("[data-director]", tf);
      var wrap = $("[data-anon-wrap]", tf);
      if (dir && wrap) wrap.hidden = !dir.checked;
    });
  }

  // ---------------------------------------------------------------- 写真
  var viewer = $("#viewer");
  on("click", "[data-view]", function (e, b) {
    if (!viewer) return;
    $("[data-viewer-img]", viewer).src = b.getAttribute("data-view");
    $("[data-viewer-no]", viewer).textContent = "No." + b.getAttribute("data-no");
    var dl = $("[data-viewer-dl]", viewer);
    var href = b.getAttribute("data-download");
    dl.hidden = !href; if (href) dl.href = href;
    viewer.showModal();
  });
  if (viewer) viewer.addEventListener("click", function (e) { if (e.target === viewer) viewer.close(); });

  var orderForm = $("[data-order-form]");
  if (orderForm) {
    var sum = function () {
      var t = 0;
      $$("input[data-price]", orderForm).forEach(function (i) { t += (parseInt(i.value, 10) || 0) * parseInt(i.getAttribute("data-price"), 10); });
      $("[data-order-total]", orderForm).textContent = t.toLocaleString() + "円";
    };
    orderForm.addEventListener("input", sum); sum();
  }

  var up = $("[data-uploader]");
  if (up && window.fetch && window.FormData) {
    var input = $("[data-upload-input]", up);
    var bar = $("[data-upload-progress]", up);
    var status = $("[data-upload-status]", up);
    var csrf = $("input[name=_csrf]", up).value;
    var send = function (files) {
      files = Array.prototype.filter.call(files, function (f) { return /^image\//.test(f.type); });
      if (!files.length) return;
      var i = 0, ok = 0, errs = [];
      bar.hidden = false;
      var next = function () {
        if (i >= files.length) {
          status.textContent = ok + "枚追加しました。" + (errs.length ? " うまくいかなかった写真: " + errs.join("、") : "");
          setTimeout(function () { location.reload(); }, errs.length ? 2500 : 600);
          return;
        }
        var fd = new FormData();
        fd.append("_csrf", csrf);
        fd.append("photos", files[i]);
        status.textContent = (i + 1) + " / " + files.length + " 枚目を送信中…";
        post(up.getAttribute("data-action"), fd).then(function (r) { return r.json(); }).then(function (j) {
          if (j.added) ok += j.added; else errs.push(files[i].name + (j.error ? "（" + j.error + "）" : ""));
          if (j.errors && j.errors.length) errs.push.apply(errs, j.errors);
        }).catch(function () { errs.push(files[i].name); }).then(function () {
          i++; bar.firstElementChild.style.width = Math.round(i * 100 / files.length) + "%"; next();
        });
      };
      next();
    };
    input.addEventListener("change", function () { send(input.files); });
    ["dragover", "dragenter"].forEach(function (ev) { up.addEventListener(ev, function (e) { e.preventDefault(); up.style.borderColor = "var(--primary)"; }); });
    up.addEventListener("dragleave", function () { up.style.borderColor = ""; });
    up.addEventListener("drop", function (e) { e.preventDefault(); up.style.borderColor = ""; send(e.dataTransfer.files); });
  }

  // ---------------------------------------------------------------- QRコード表示
  function drawQR() {
    if (!window.qrcode) return;
    if (window.qrcode.stringToBytesFuncs && window.qrcode.stringToBytesFuncs["UTF-8"]) {
      window.qrcode.stringToBytes = window.qrcode.stringToBytesFuncs["UTF-8"];
    }
    $$("[data-qr]").forEach(function (el) {
      if (el.firstChild) return;
      var q = window.qrcode(0, "M");
      q.addData(el.getAttribute("data-qr"));
      q.make();
      el.innerHTML = q.createSvgTag({ cellSize: 4, margin: 2, scalable: true });
    });
  }
  window.addEventListener("load", drawQR);
})();
