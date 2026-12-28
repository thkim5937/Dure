"use strict";
(function () {
  var token = null; // memory only: never stored anywhere
  var cfg = null;
  var phoneE164 = "";
  var busy = false;
  var $ = function (id) { return document.getElementById(id); };

  function say(text, isErr) {
    var m = $("msg");
    m.textContent = text;
    m.className = text ? (isErr ? "err" : "ok") : "";
  }

  function setBusy(b) {
    busy = b;
    var buttons = document.querySelectorAll("button");
    for (var i = 0; i < buttons.length; i++) buttons[i].disabled = b;
  }

  function show(loggedIn) {
    $("login").hidden = loggedIn;
    $("main").hidden = !loggedIn;
  }

  function toLogin(text) {
    token = null;
    $("code").value = "";
    $("rows").textContent = "";
    $("table").hidden = true;
    $("empty").hidden = true;
    $("step-code").hidden = true;
    show(false);
    say(text, true);
  }

  // Free hosting can take ~60s to wake up, so allow a long timeout.
  function req(url, opts) {
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, 90000);
    opts.signal = ctl.signal;
    return fetch(url, opts).finally(function () { clearTimeout(timer); });
  }

  function errorText(status) {
    if (status === 403) return "관리자 계정이 아닙니다.";
    if (status === 409) return "이미 처리되었거나 처리할 수 없는 상태입니다. 목록을 새로고침했습니다.";
    if (status === 422) return "입력값이 올바르지 않습니다.";
    if (status === 429) return "요청이 너무 많습니다. 잠시 후 다시 시도하세요.";
    return "오류가 발생했습니다. (" + status + ")";
  }

  function authCall(path, body) {
    return req(cfg.supabase_url.replace(/\/+$/, "") + "/auth/v1/" + path, {
      method: "POST",
      headers: { "Content-Type": "application/json", apikey: cfg.publishable_key },
      body: JSON.stringify(body)
    });
  }

  function apiCall(path, method, body) {
    var opts = { method: method, headers: { Authorization: "Bearer " + token } };
    if (body) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    return req("/v1/admin/business-verifications" + path, opts);
  }

  // Runs fn with buttons disabled. Handles network failure and the 401 -> login path.
  function run(fn) {
    if (busy) return Promise.resolve();
    setBusy(true);
    say("서버에 요청 중입니다. 서버가 깨어나는 중이면 최대 1분 정도 걸릴 수 있습니다.", false);
    return fn().catch(function (e) {
      if (e && e.expected) return;
      say("네트워크 오류입니다. 연결을 확인하고 다시 시도하세요.", true);
    }).finally(function () { setBusy(false); });
  }

  function fail(text) {
    say(text, true);
    var e = new Error("handled");
    e.expected = true;
    throw e;
  }

  function sendCode() {
    var digits = $("phone").value.replace(/\D/g, "");
    if (!digits) { say("전화번호를 입력하세요.", true); return; }
    phoneE164 = "+" + digits;
    run(function () {
      return authCall("otp", { phone: phoneE164, create_user: false }).then(function (r) {
        if (!r.ok) fail(r.status === 429 ? errorText(429) : "인증번호를 보내지 못했습니다. 전화번호를 확인하세요.");
        $("step-code").hidden = false;
        say("인증번호를 보냈습니다. 문자로 받은 번호를 입력하세요.", false);
      });
    });
  }

  function verify() {
    var code = $("code").value.trim();
    if (!code) { say("인증번호를 입력하세요.", true); return; }
    run(function () {
      return authCall("verify", { phone: phoneE164, token: code, type: "sms" }).then(function (r) {
        if (!r.ok) fail(r.status === 429 ? errorText(429) : "인증번호가 올바르지 않거나 만료되었습니다.");
        return r.json();
      }).then(function (j) {
        token = j.access_token;
        $("code").value = "";
        show(true);
        return load();
      });
    });
  }

  function load() {
    return apiCall("", "GET").then(function (r) {
      if (r.status === 401) { toLogin("로그인이 만료되었습니다. 다시 로그인하세요."); throw Object.assign(new Error("401"), { expected: true }); }
      if (r.status === 403) { toLogin(errorText(403)); throw Object.assign(new Error("403"), { expected: true }); }
      if (!r.ok) fail(errorText(r.status));
      return r.json();
    }).then(function (j) {
      render(j.data || []);
      say("", false);
    });
  }

  function cell(tr, text) {
    var td = document.createElement("td");
    td.textContent = text;
    tr.appendChild(td);
    return td;
  }

  function render(items) {
    var rows = $("rows");
    rows.textContent = "";
    $("empty").hidden = items.length > 0;
    $("table").hidden = items.length === 0;
    items.forEach(function (it) {
      var tr = document.createElement("tr");
      cell(tr, String(it.business_id));
      cell(tr, it.business_name);
      cell(tr, it.business_number);
      cell(tr, it.representative_name);
      cell(tr, new Date(it.applied_at).toLocaleString("ko-KR"));
      cell(tr, String(it.attempt_count));
      var act = cell(tr, "");
      var ok = document.createElement("button");
      ok.type = "button";
      ok.textContent = "승인";
      ok.addEventListener("click", function () { decide(it, "approve", null); });
      var reason = document.createElement("input");
      reason.type = "text";
      reason.maxLength = 500;
      reason.placeholder = "반려 사유 (1~500자)";
      reason.setAttribute("aria-label", "반려 사유");
      var no = document.createElement("button");
      no.type = "button";
      no.textContent = "반려";
      no.addEventListener("click", function () {
        var text = reason.value.trim();
        if (text.length < 1 || text.length > 500) { say("반려 사유는 1~500자로 입력하세요.", true); return; }
        decide(it, "reject", text);
      });
      act.appendChild(ok);
      act.appendChild(document.createElement("br"));
      act.appendChild(reason);
      act.appendChild(no);
      rows.appendChild(tr);
    });
  }

  function decide(it, action, reason) {
    var label = action === "approve" ? "승인" : "반려";
    if (!window.confirm("'" + it.business_name + "' 신청을 " + label + "하시겠습니까?")) return;
    run(function () {
      return apiCall("/" + encodeURIComponent(it.business_id) + "/" + action, "POST",
        reason === null ? null : { reason: reason }).then(function (r) {
        if (r.status === 401) { toLogin("로그인이 만료되었습니다. 다시 로그인하세요."); throw Object.assign(new Error("401"), { expected: true }); }
        if (r.status === 403) { toLogin(errorText(403)); throw Object.assign(new Error("403"), { expected: true }); }
        if (r.ok) return load().then(function () { say(label + "했습니다.", false); });
        if (r.status === 409) return load().then(function () { fail(errorText(409)); });
        fail(errorText(r.status));
      });
    });
  }

  function logout() {
    toLogin("");
    say("로그아웃했습니다.", false);
  }

  $("send-code").addEventListener("click", sendCode);
  $("verify").addEventListener("click", verify);
  $("refresh").addEventListener("click", function () { run(load); });
  $("logout").addEventListener("click", logout);

  req("/admin/config.json", {}).then(function (r) {
    if (!r.ok) throw new Error("config");
    return r.json();
  }).then(function (c) {
    cfg = c;
  }).catch(function () {
    setBusy(true);
    say("관리자 페이지 설정이 되어 있지 않습니다. 서버 설정(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY)을 확인하세요.", true);
  });
})();
