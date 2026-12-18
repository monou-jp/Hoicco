/* SPDX-FileCopyrightText: 2026 門王 (monou.jp)
 * SPDX-License-Identifier: AGPL-3.0-or-later */
/* QR打刻（玄関端末） */
(function () {
  "use strict";
  var root = document.querySelector("[data-kiosk]");
  if (!root) return;
  var token = root.getAttribute("data-token");
  var api = root.getAttribute("data-api");
  var video = root.querySelector("[data-video]");
  var result = root.querySelector("[data-result]");
  var log = root.querySelector("[data-log]");
  var camMsg = root.querySelector("[data-cam-msg]");
  var mode = "auto";
  var lastCode = "", lastAt = 0, busy = false;

  function clock() {
    var d = new Date();
    root.querySelector("[data-clock]").textContent =
      ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
  }
  clock(); setInterval(clock, 10000);

  root.querySelectorAll("[data-mode]").forEach(function (b) {
    b.addEventListener("click", function () {
      mode = b.getAttribute("data-mode");
      root.querySelectorAll("[data-mode]").forEach(function (x) { x.classList.toggle("is-on", x === b); });
    });
  });

  var audioCtx;
  function beep(ok) {
    try {
      audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
      var o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.frequency.value = ok ? 880 : 220; o.connect(g); g.connect(audioCtx.destination);
      g.gain.value = 0.15; o.start(); o.stop(audioCtx.currentTime + (ok ? 0.15 : 0.4));
    } catch (e) { /* 音が出なくても続行 */ }
  }

  function show(ok, big, small) {
    result.className = "kiosk-result " + (ok ? "ok" : "err");
    result.innerHTML = "";
    var b = document.createElement("div"); b.className = "big"; b.textContent = big;
    var s = document.createElement("div"); s.textContent = small || "";
    result.appendChild(b); result.appendChild(s);
    clearTimeout(show._t);
    show._t = setTimeout(function () { result.className = "kiosk-result"; }, 6000);
  }

  function send(payload) {
    if (busy) return;
    busy = true;
    payload.token = token; payload.mode = payload.mode || mode;
    fetch(api + "/scan", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (j.ok) {
          beep(true);
          show(true, j.name, j.label + (j.allergy ? "　アレルギー: " + j.allergy : ""));
          var li = document.createElement("li"); li.textContent = j.name + "　" + j.label;
          log.insertBefore(li, log.firstChild);
          while (log.children.length > 30) log.removeChild(log.lastChild);
        } else { beep(false); show(false, "読み取れません", j.error || ""); }
      })
      .catch(function () { beep(false); show(false, "通信エラー", "ネットワークを確認してください"); })
      .then(function () { busy = false; });
  }

  // カメラ
  var canvas = document.createElement("canvas");
  var ctx = canvas.getContext("2d", { willReadFrequently: true });
  var detector = ("BarcodeDetector" in window) ? new window.BarcodeDetector({ formats: ["qr_code"] }) : null;
  function handle(code) {
    if (!code || code.indexOf("HOICCO:") !== 0) return;
    var now = Date.now();
    if (code === lastCode && now - lastAt < 8000) return;  // 同じカードの連続読み取りを防ぐ
    lastCode = code; lastAt = now;
    send({ code: code });
  }
  function noCamera(msg) {
    camMsg.textContent = msg;
    video.hidden = true;
    var fr = root.querySelector(".frame"); if (fr) fr.hidden = true;
  }
  function scan() {
    if (video.readyState === video.HAVE_ENOUGH_DATA) {
      if (detector) {
        detector.detect(video).then(function (codes) { if (codes[0]) handle(codes[0].rawValue); }).catch(function () {});
      } else if (window.jsQR) {
        var w = 480, h = Math.round(video.videoHeight * 480 / video.videoWidth) || 360;
        canvas.width = w; canvas.height = h;
        ctx.drawImage(video, 0, 0, w, h);
        var img = ctx.getImageData(0, 0, w, h);
        var c = window.jsQR(img.data, w, h, { inversionAttempts: "dontInvert" });
        if (c) handle(c.data);
      }
    }
    setTimeout(scan, 250);
  }
  if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
    navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: false }).then(function (stream) {
      video.srcObject = stream; video.play(); scan();
    }).catch(function () {
      noCamera("カメラを使えません（HTTPSで開いているか、カメラの許可を確認してください）。「名前で選ぶ」で記録できます。");
    });
  } else {
    noCamera("この環境ではカメラを使えません（HTTPSが必要です）。「名前で選ぶ」で記録できます。");
  }

  // 名前で選ぶ
  var dlg = root.querySelector("[data-list-dialog]");
  var kidsBox = root.querySelector("[data-list-kids]");
  var all = [];
  function renderKids(cid) {
    kidsBox.innerHTML = "";
    all.filter(function (k) { return String(k.class_id) === String(cid); }).forEach(function (k) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "tag"; b.setAttribute("data-state", k.state);
      b.innerHTML = '<span class="tag-name"></span><span class="tag-state"></span>';
      b.querySelector(".tag-name").textContent = k.name;
      b.querySelector(".tag-state").textContent = k.state === "in" ? "在室中" : (k.state === "out" ? "帰宅済み" : "");
      b.addEventListener("click", function () { dlg.close(); send({ child_id: k.id }); });
      kidsBox.appendChild(b);
    });
  }
  root.querySelector("[data-open-list]").addEventListener("click", function () {
    fetch(api + "/children", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: token }) })
      .then(function (r) { return r.json(); }).then(function (j) {
        all = j.children || [];
        var first = root.querySelector("[data-list-classes] a");
        if (first) { root.querySelectorAll("[data-list-classes] a").forEach(function (a) { a.classList.remove("is-on"); }); first.classList.add("is-on"); renderKids(first.getAttribute("data-cid")); }
        dlg.showModal();
      });
  });
  root.querySelectorAll("[data-list-classes] a").forEach(function (a) {
    a.addEventListener("click", function (e) {
      e.preventDefault();
      root.querySelectorAll("[data-list-classes] a").forEach(function (x) { x.classList.toggle("is-on", x === a); });
      renderKids(a.getAttribute("data-cid"));
    });
  });
  dlg.querySelector("[data-close]").addEventListener("click", function () { dlg.close(); });
})();
