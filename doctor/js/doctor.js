/* =========================================================
   胃安 · 医生工作台
   候诊（服务端推来的真实订单）/ 病历摘要 / 音视频面诊
   ---------------------------------------------------------
   与用户端走同一台「问诊服务」：
     · 已支付订单落在服务端，医生端一上线就收到，不再依赖
       全局唯一的 peer id，因此不会出现「值班台被占用」；
     · 多个医生窗口可以同时值班，谁先接诊谁锁单；
     · 患者端把诊室号和病例一起推过来，接诊时医生反向呼叫。
   ========================================================= */
(function () {
  'use strict';

  var LIVE = window.WA_LIVE || null;

  /* 问诊服务 / 用户端地址：分开部署时由 clinic.js 指定，默认同源 */
  function apiUrl(path) {
    return (LIVE && LIVE.apiUrl) ? LIVE.apiUrl(path) : path;
  }
  function patientHome() {
    var c = window.WA_CLINIC || {};
    return c.patientUrl || '/';
  }

  var ICON = {
    list: '<svg viewBox="0 0 24 24" class="icon"><path d="M4 6.5h16M4 12h16M4 17.5h10" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    user: '<svg viewBox="0 0 24 24" class="icon"><circle cx="12" cy="7.6" r="3.7" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M4.8 21v-2.4a6.1 6.1 0 0 1 6.1-6.1h2.2a6.1 6.1 0 0 1 6.1 6.1V21" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
    back: '<svg viewBox="0 0 24 24" class="icon" style="width:16px;height:16px"><path d="M19.5 12h-14M11 5.5 5.5 12 11 18.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    mic: '<svg viewBox="0 0 24 24" class="icon"><rect x="9" y="3" width="6" height="11" rx="3" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M5.8 11.5a6.2 6.2 0 0 0 12.4 0M12 17.7V21M9 21h6" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
    micOff: '<svg viewBox="0 0 24 24" class="icon"><path d="M4 4l16 16" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><rect x="9" y="3" width="6" height="11" rx="3" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M5.8 11.5a6.2 6.2 0 0 0 9.1 5.4M12 17.7V21M9 21h6" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
    cam: '<svg viewBox="0 0 24 24" class="icon"><rect x="3" y="6" width="13" height="12" rx="2.5" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="m16 11 5-3v8l-5-3z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
    camOff: '<svg viewBox="0 0 24 24" class="icon"><path d="M4 4l16 16" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><rect x="3" y="6" width="13" height="12" rx="2.5" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="m16 11 5-3v8l-5-3z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
    swap: '<svg viewBox="0 0 24 24" class="icon"><path d="M4 8.5h15M15.5 5 19 8.5 15.5 12M20 15.5H5M8.5 12 5 15.5 8.5 19" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    phone: '<svg viewBox="0 0 24 24" class="icon"><path d="M8.1 3.4 10 7.2c.3.6.1 1.3-.4 1.7l-1.3 1c1 2.1 2.7 3.8 4.8 4.8l1-1.3c.4-.5 1.1-.7 1.7-.4l3.8 1.9c.6.3 1 1 .8 1.7l-.5 1.7c-.2.8-1 1.3-1.8 1.2C10.7 19.5 4.5 13.3 3.5 5c-.1-.8.5-1.5 1.2-1.7l1.7-.5c.7-.2 1.4.1 1.7.6Z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
    retry: '<svg viewBox="0 0 24 24" class="icon"><path d="M20 11a8 8 0 1 0-2.3 6.4M20 4.5V11h-6.4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>'
  };

  var TIERS = [
    { id: 'standard', name: '普通门诊', doctor: '主治医师', price: 99, minutes: 15 },
    { id: 'expert', name: '专家门诊', doctor: '副主任医师', price: 199, minutes: 20 },
    { id: 'senior', name: '知名专家', doctor: '主任医师', price: 399, minutes: 20 }
  ];

  var S = {
    tab: 'queue',
    view: 'list',
    caseId: '',
    orders: [],
    stats: { waiting: 0, doneToday: 0, paidToday: 0 },
    net: 'connecting',
    link: null,
    call: null,
    callPhase: 'idle',
    room: '',
    seconds: 0,
    timer: null,
    retryTimer: null,
    doctorName: '值班台',
    phoneUrl: '',
    httpsBase: '',
    queuePrimed: false,
    secure: (typeof window.isSecureContext === 'boolean') ? window.isSecureContext : true,
    publicIp: '',
    hasTurn: false,
    caseCount: 0,
    httpsPort: 8443
  };

  var el = function (id) { return document.getElementById(id); };
  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  };

  /* ---------- 数据 ---------- */
  function waitText(ts) {
    var m = Math.max(1, Math.round((Date.now() - (ts || Date.now())) / 60000));
    return m + ' 分钟前提交';
  }

  function activeOrders() {
    return S.orders.filter(function (o) { return o.status === 'waiting' || o.status === 'accepted' || o.status === 'live'; });
  }

  function findOrder(id) {
    return S.orders.filter(function (o) { return o.id === id || o.room === id; })[0];
  }

  function loadDemoCases() {
    var seeded = (window.DW_CASES || []).map(function (c) {
      var copy = JSON.parse(JSON.stringify(c));
      copy.demo = true;
      copy.id = 'demo-' + copy.room;
      copy.price = copy.price || (copy.consult && copy.consult.price) || 99;
      copy.doctor = copy.doctor || { name: '李静', title: '副主任医师', dept: '消化内科' };
      copy.slot = copy.slot || { label: '演示病例', start: '' };
      copy.status = 'waiting';
      return copy;
    });
    S.orders = seeded.concat(S.orders.filter(function (o) { return !o.demo; }));
    render();
  }

  /* ---------- 视图 ---------- */
  /* 一句话摘要：优先用分诊摘要，没有就用主诉 */
  function brief(t, c) {
    var summary = String((t && t.summary) || '');
    if (summary.replace(/[。、；;,\s]/g, '')) return summary;
    var chief = (c && c.intake && c.intake.chief) || '';
    if (chief && chief !== '—') return '主诉：' + chief;
    return '患者已支付，等待接诊';
  }

  function statusPill(o) {
    if (o.status === 'live') return '<span class="pill live">通话中</span>';
    if (o.status === 'accepted') return '<span class="pill ok">已接诊</span>';
    return '<span class="pill wait">待接诊</span>';
  }

  function queueRow(o) {
    var c = o.case || o;
    var t = c.triage || {};
    var p = c.patient || {};
    var slot = (o.slot && o.slot.label) || '尽快安排';
    var doc = (o.doctor && o.doctor.name) || '';
    return '<button class="case" data-open="' + esc(o.id || ('live-' + o.room)) + '">' +
      '<div class="case-top"><span class="case-name">' + esc(p.name || '患者') + '</span>' +
        '<span class="case-meta">' + esc(p.sex || '') + (p.age ? ' · ' + esc(p.age) + ' 岁' : '') + '</span>' +
        '<span class="spacer"></span>' + statusPill(o) + '</div>' +
      '<p class="case-chief">' + esc(brief(t, c)) + '</p>' +
      '<div class="case-foot"><span class="case-tier">' + esc(slot) + (doc ? ' · 约 ' + esc(doc) : '') +
        ' · <b>¥' + (o.price || 0) + '</b></span>' +
        '<span class="spacer"></span><span class="case-room">诊室 ' + esc(o.room || '—') + '</span></div>' +
      (o.demo ? '<span class="demo-tag">演示病例</span>' : '') +
    '</button>';
  }

  function queueHTML() {
    var waiting = activeOrders().filter(function (o) { return o.status === 'waiting'; });
    var busy = activeOrders().filter(function (o) { return o.status !== 'waiting'; });
    var rows = waiting.map(queueRow).join('');
    var busyRows = busy.map(queueRow).join('');
    var netText = S.net === 'online' ? '在线' : (S.net === 'connecting' ? '连接中' : '未连接');
    return '<div class="dw-head"><h1>候诊</h1><span>' + netText + ' · 实时同步</span></div>' +
      '<div class="dw-stats">' +
        '<div class="dw-stat"><b>' + (S.stats.waiting || waiting.length) + '</b><span>待接诊</span></div>' +
        '<div class="dw-stat"><b>' + (S.stats.doneToday || 0) + '</b><span>今日已接</span></div>' +
        '<div class="dw-stat"><b>¥' + (S.stats.paidToday || 0) + '</b><span>今日已收款</span></div>' +
      '</div>' +
      (S.net !== 'online' ? '<div class="hint warn">' + '<b>还没连上问诊服务。</b>请确认「启动问诊服务.bat」的窗口还开着，页面会自动重连；也可以到「我的 → 连接自检」里手动重连。</div>' : '') +
      (!S.secure && S.httpsBase ? '<div class="hint warn"><b>当前是 http 地址，浏览器不给摄像头权限。</b>用 <a href="' + esc(S.httpsBase + 'doctor/') + '">' + esc(S.httpsBase + 'doctor/') + '</a> 打开本页才能视频面诊。</div>' : '') +
      (waiting.length ? rows : '<div class="empty">暂无新的问诊请求<br><span style="font-size:11px;opacity:.7">患者端支付成功后，这条预约会自动出现在这里</span><br>' +
        '<button class="btn btn-sm" data-load-demo="1" style="margin-top:12px">载入演示病例</button></div>') +
      (busy.length ? '<div class="dw-sub">进行中</div>' + busyRows : '');
  }

  function meHTML() {
    var total = TIERS.map(function (t) {
      return '<div class="tier"><span class="tier-ico">' + t.name.slice(0, 1) + '</span>' +
        '<div class="tier-main"><strong>' + t.name + '</strong><small>' + t.doctor + ' · ' + t.minutes + ' 分钟视频面诊</small></div>' +
        '<span class="tier-price">¥' + t.price + '<span> / 次</span></span></div>';
    }).join('');
    var netMap = { online: '已连接', connecting: '连接中…', offline: '未连接' };
    return '<div class="dw-head"><h1>我的</h1><span>' + esc(S.doctorName) + ' · 消化内科</span></div>' +
      '<div class="hint">视频面诊按次计费，费用在患者下单时支付。接诊后不再收其他费用。</div>' +
      '<div class="card"><h2>接入诊室</h2>' +
        '<p class="note">患者出示 6 位诊室号时，在这里输入即可进入同一个诊室。也可以在候诊列表里直接点「开始面诊」。</p>' +
        '<div style="display:flex;gap:8px;margin-top:10px">' +
          '<input id="room-input" inputmode="numeric" maxlength="6" placeholder="6 位诊室号" ' +
            'style="flex:1;border:1px solid var(--line-strong);border-radius:12px;padding:9px 12px;background:var(--paper-2);font:inherit;letter-spacing:.2em">' +
          '<button class="btn btn-primary" data-join-room="1">接入</button>' +
        '</div>' +
      '</div>' +
      '<div class="card"><h2>手机 / 平板接入</h2>' +
        '<p class="note">让患者（或你自己用平板）连同一个 Wi-Fi，用手机浏览器打开下面这个地址。必须是 https，否则手机浏览器不给摄像头权限。</p>' +
        '<div class="url-box"><code id="phone-url">' + esc(S.phoneUrl || '正在获取…') + '</code>' +
          '<button class="btn btn-sm" data-copy-url="1">复制</button></div>' +
        '<p class="note" style="margin-top:8px">第一次打开会提示“证书不受信任”，点“高级 → 继续访问”；电脑上继续用 http://127.0.0.1:8080/doctor/ 就行，两端连的是同一个服务，会互相看到。</p>' +
      '</div>' +
      '<div class="card"><h2>连接自检</h2>' +
        '<div class="qa">' +
          '<div><span>问诊服务</span><strong>' + (netMap[S.net] || S.net) + ' · ' + esc(location.host) + '</strong></div>' +
          '<div><span>待接诊</span><strong>' + (S.stats.waiting || 0) + ' 人</strong></div>' +
          '<div><span>订单存储</span><strong>服务端存储（刷新不丢）</strong></div>' +
          '<div><span>跨网络</span><strong>' + (S.hasTurn ? '已配置 TURN · 可跨网络' : '仅 STUN · 同一 Wi-Fi 稳定') + '</strong></div>' +
          (S.publicIp ? '<div><span>公网映射</span><strong>' + esc(S.publicIp) + ' · 路由器转发 ' + S.httpsPort + ' 端口即可跨网络</strong></div>' : '') +
        '</div>' +
        '<div style="display:flex;gap:8px;margin-top:12px;flex-wrap:wrap">' +
          '<button class="btn btn-sm" data-reconnect="1">重新连接</button>' +
          '<button class="btn btn-sm" data-test-ice="1">测试网络</button>' +
          '<button class="btn btn-sm" data-reset-demo="1">清空演示订单</button>' +
          '<a class="btn btn-sm" href="' + esc(patientHome()) + '" target="_blank" rel="noopener">打开用户端</a>' +
        '</div>' +
        '<p class="note" style="margin-top:10px">手机 / 平板要开摄像头，请用 <b>https://</b> 地址打开本页（第一次点“高级 → 继续访问”）。</p>' +
      '</div>' +
      '<div class="card"><h2>面诊档位</h2>' + total + '</div>';
  }

  function caseHTML() {
    var o = findOrder(S.caseId);
    if (!o) return '<div class="empty">预约不存在</div>';
    var c = o.case || o;
    var t = c.triage || {};
    var p = c.patient || {};
    var i = c.intake || {};
    var u = t.urgency || 'green';
    var slot = (o.slot && o.slot.label) || '尽快安排';
    return '<button class="dw-back" data-back="1">' + ICON.back + ' 返回候诊</button>' +
      '<div class="card">' +
        '<h2>预约</h2>' +
        '<dl class="kv">' +
          '<dt>诊室号</dt><dd><strong class="room-big">' + esc(o.room || '') + '</strong> ' + statusPill(o) + '</dd>' +
          '<dt>预约时间</dt><dd>' + esc(slot) + '</dd>' +
          '<dt>患者指定</dt><dd>' + esc((o.doctor && o.doctor.name) || '') + ' · ' + esc((o.doctor && o.doctor.title) || '') + '</dd>' +
          '<dt>费用</dt><dd><strong>¥' + (o.price || 0) + '</strong> · 已支付</dd>' +
          '<dt>提交</dt><dd>' + esc(waitText(o.createdAt)) + '</dd>' +
        '</dl>' +
        '<div style="margin-top:12px">' +
          '<button class="btn btn-primary btn-block" data-call="' + esc(o.id || ('live-' + o.room)) + '">' +
            (o.status === 'waiting' ? '接诊并开始面诊' : '进入诊室') + '</button>' +
        '</div>' +
        '<p class="note" style="margin-top:8px">' +
          (o.patientOnline
            ? '患者正在诊室里等着，接诊后会自动接通，不需要患者再点任何东西。'
            : '患者当前不在诊室（可能关掉了页面）。订单还在，患者重新打开诊室页会自动回到同一个房间。') +
        '</p>' +
      '</div>' +
      '<div class="card"><h2>患者</h2><dl class="kv">' +
        '<dt>姓名</dt><dd><strong>' + esc(p.name || '—') + '</strong> · ' + esc(p.sex || '—') + ' · ' + esc(p.age || '—') + ' 岁</dd>' +
        '<dt>血型</dt><dd>' + esc(p.blood || '—') + '</dd>' +
        '<dt>过敏</dt><dd>' + esc(c.allergies || '—') + '</dd>' +
        '<dt>电话</dt><dd>' + esc(p.phone || '—') + '</dd>' +
        '<dt>所在地</dt><dd>' + esc(p.city || '—') + '</dd>' +
      '</dl></div>' +
      '<div class="card"><h2>本次分诊结果</h2>' +
        '<div class="triage ' + esc(u) + '"><div><b>' + esc(t.label || '—') + '</b>' +
          '<p>' + esc(t.timing || '') + ' · 优先科室 ' + esc(t.dept || '') + '</p>' +
          '<p style="margin-top:4px">方向：' + esc(t.direction || '') + ' · ' + esc(t.match || '') + '</p>' +
          '<div class="chips">' + (t.reasons || []).map(function (r) { return '<span>' + esc(r) + '</span>'; }).join('') + '</div>' +
        '</div></div>' +
        (String(t.summary || '').replace(/[。、；;,\s]/g, '') ? '<p class="note" style="margin-top:9px">' + esc(t.summary) + '</p>' : '') +
      '</div>' +
      '<div class="card"><h2>问卷汇总</h2><div class="qa">' +
        '<div><span>主要感觉</span><strong>' + esc(i.chief || '—') + '</strong></div>' +
        '<div><span>部位</span><strong>' + esc(i.location || '—') + '</strong></div>' +
        '<div><span>时长</span><strong>' + esc(i.duration || '—') + '</strong></div>' +
        '<div><span>程度</span><strong>' + esc(i.severity || '—') + ' · ' + esc(i.meal || '') + '</strong></div>' +
        '<div><span>夜间</span><strong>' + esc(i.night || '—') + '</strong></div>' +
        '<div><span>大便</span><strong>' + esc(i.stool || '—') + '</strong></div>' +
        '<div><span>饮食</span><strong>' + esc(i.diet || '—') + '</strong></div>' +
        '<div><span>情绪</span><strong>' + esc(i.mood || '—') + '</strong></div>' +
        '<div><span>睡眠</span><strong>' + esc(i.sleep || '—') + '</strong></div>' +
        '<div><span>舌象</span><strong>' + esc(i.tongue || '—') + '</strong></div>' +
      '</div></div>' +
      '<div class="card"><h2>用药与既往</h2><div class="qa">' +
        '<div><span>用药</span><strong>' + esc((c.meds || []).join('；') || '无') + '</strong></div>' +
        '<div><span>检查</span><strong>' + esc((c.history || []).map(function (h) { return (h.date || '') + ' ' + (h.title || ''); }).join('；') || '无') + '</strong></div>' +
        '<div><span>照片</span><strong>' + (c.photos ? c.photos + ' 张（舌象 / 报告）' : '未上传') + '</strong></div>' +
      '</div></div>';
  }

  /* ---------- 通话 ---------- */
  function callUI(room, name) {
    return '<div class="call-top"><strong style="font-size:14px">视频面诊</strong>' +
        '<span class="call-net" id="call-net"></span><span class="spacer"></span><span class="call-timer" id="call-timer">00:00</span></div>' +
      '<div class="call-stage">' +
        '<div class="call-remote" id="call-remote">' +
          '<div class="call-placeholder" id="call-ph">' +
            '<strong id="call-title">正在进入诊室</strong>' +
            '<p id="call-sub">' + '患者：' + esc(name || '') + '，等待画面接通…' + '</p>' +
            '<div class="call-room">' + esc(room) + '</div>' +
            '<p class="call-tip" id="call-tip">' + '患者端会自动应答；如果 10 秒还没画面，点下面的“重新连接”。' + '</p>' +
            '<button class="btn btn-ghost btn-sm call-retry" id="call-retry" data-call-retry="1">' + ICON.retry + '重新连接</button>' +
          '</div>' +
        '</div>' +
        '<div class="call-local"><video id="local-video" autoplay playsinline muted></video></div>' +
      '</div>' +
      '<div class="call-bar">' +
        '<button class="call-btn" id="btn-mic" type="button" aria-label="静音">' + ICON.mic + '<small>静音</small></button>' +
        '<button class="call-btn" id="btn-cam" type="button" aria-label="关摄像头">' + ICON.cam + '<small>关摄像头</small></button>' +
        '<button class="call-btn" id="btn-swap" type="button" aria-label="切换">' + ICON.swap + '<small>切换</small></button>' +
        '<button class="call-btn hangup" id="btn-hang" type="button" aria-label="挂断">' + ICON.phone + '<small>挂断</small></button>' +
      '</div>';
  }

  function setCallText(title, sub) {
    var t = el('call-title');
    var s = el('call-sub');
    if (t && title) t.textContent = title;
    if (s && sub) s.textContent = sub;
  }

  function startCall(order, room) {
    if (!LIVE) { alert('问诊组件未加载'); return; }
    room = String(room || (order && order.room) || '').replace(/\D/g, '').slice(0, 6);
    if (room.length !== 6) { alert('诊室号需要 6 位数字'); return; }

    S.room = room;
    S.callPhase = 'ringing';
    S.seconds = 0;
    var overlay = el('call');
    overlay.classList.add('is-on');
    overlay.innerHTML = callUI(room, (order && order.case && order.case.patient && order.case.patient.name) || '患者');

    var patientName = (order && order.case && order.case.patient && order.case.patient.name) || '患者';

    S.call = new LIVE.Call({
      role: 'doctor',
      room: room,
      send: function (d) { if (S.link) S.link.signal(room, d); },
      onLocal: function (stream) {
        var v = el('local-video');
        if (v) { v.srcObject = stream; v.play().catch(function () { }); }
      },
      onRemote: function (stream) {
        var box = el('call-remote');
        if (!box) return;
        var ph = el('call-ph');
        if (ph) ph.remove();
        var v = el('remote-video');
        if (!v) {
          v = document.createElement('video');
          v.id = 'remote-video';
          v.autoplay = true;
          v.playsInline = true;
          box.appendChild(v);
        }
        v.srcObject = stream;
        v.play().catch(function () { });
      },
      onState: onCallState,
      onError: function (e) { console.warn('[call]', e); }
    });

    S.currentOrderId = order ? order.id : '';
    if (S.call) S.call.prepare();

    if (S.link) {
      if (order && !order.demo && order.status === 'waiting') {
        /* 记录成患者指定的那位医生，面诊记录才对得上 */
        var acceptName = (order.doctor && order.doctor.name) || S.doctorName;
        S.link.send({ t: 'accept', room: room, name: acceptName });
        order.status = 'accepted';
      }
      S.link.enter(room);
    }

    /* 患者已经在诊室里：直接开始发 offer */
    if (order && order.patientOnline) S.call.arm();

    wireCall(order);
    startRetry();
  }

  /* 直连 / 中继：跨网络排障时一眼看出走没走 TURN */
  function paintNetBadge() {
    var elx = el('call-net');
    if (!elx || !S.call) return;
    S.call.stats().then(function (s) {
      if (!s || !s.pair) return;
      var relay = s.pair.local.type === 'relay' || s.pair.remote.type === 'relay';
      elx.textContent = relay ? '中继' : '直连';
      elx.classList.toggle('is-relay', relay);
      elx.title = relay ? '视频经过 TURN 中继服务器' : '两端点对点直连';
    }).catch(function () { });
  }

  function onCallState(st) {
    if (st === 'connected') {
      S.callPhase = 'connected';
      var ph = el('call-ph');
      if (ph) ph.remove();
      var retry = el('call-retry');
      if (retry) retry.style.display = 'none';
      if (!S.timer) {
        S.timer = setInterval(function () {
          S.seconds++;
          var t = el('call-timer');
          if (t) t.textContent = pad(Math.floor(S.seconds / 60)) + ':' + pad(S.seconds % 60);
        }, 1000);
      }
      if (S.link) S.link.send({ t: 'live', room: S.room });
      toast('患者已接通');
      stopRetry();
      setTimeout(paintNetBadge, 1500);
      setTimeout(paintNetBadge, 6000);
      return;
    }
    if (st === 'failed') {
      S.callPhase = 'failed';
      setCallText('画面还没接通', '点“重新连接”再试；仍然不行就让患者用同一诊室号重新进入。');
      var r = el('call-retry');
      if (r) r.style.display = '';
      return;
    }
    if (st === 'no-media') {
      setCallText('本机没有摄像头 / 麦克风', '可以继续接诊：患者能看到你共享的音频，或你先用语音问诊。');
      return;
    }
    if (st === 'offering' || st === 'reconnecting') {
      setCallText('正在接通患者', '正在建立点对点视频，请稍候…');
    }
  }

  function pad(n) { return n < 10 ? '0' + n : String(n); }

  function startRetry() {
    stopRetry();
    S.retryTimer = setInterval(function () {
      if (!S.call || S.callPhase === 'connected') return;
      S.call.retryOffer();
      if (S.callPhase === 'ringing') setCallText('正在等待患者进入诊室', '如果患者已支付但没进来，把诊室号报给患者，让他重新打开诊室页。');
    }, 7000);
  }

  function stopRetry() {
    if (S.retryTimer) { clearInterval(S.retryTimer); S.retryTimer = null; }
  }

  function wireCall(order) {
    var state = { micOn: true, camOn: true };
    el('btn-mic').onclick = function () {
      state.micOn = !state.micOn;
      if (S.call) S.call.setMic(state.micOn);
      this.classList.toggle('is-off', !state.micOn);
      this.innerHTML = (state.micOn ? ICON.mic : ICON.micOff) + '<small>' + (state.micOn ? '静音' : '已静音') + '</small>';
    };
    el('btn-cam').onclick = function () {
      state.camOn = !state.camOn;
      if (S.call) S.call.setCam(state.camOn);
      this.classList.toggle('is-off', !state.camOn);
      this.innerHTML = (state.camOn ? ICON.cam : ICON.camOff) + '<small>' + (state.camOn ? '关摄像头' : '已关闭') + '</small>';
    };
    el('btn-swap').onclick = function () { if (S.call) S.call.switchCamera(); };
    el('btn-hang').onclick = function () { endCall(true); };
    el('call-retry').onclick = function () {
      if (!S.call) return;
      S.call.retries = 0;
      S.call.retryOffer();
      setCallText('正在重新连接', '再等几秒；仍然不行就让患者重新进入诊室。');
    };
    window.__callOrder = order || null;
  }

  function endCall(notify) {
    stopRetry();
    if (S.timer) { clearInterval(S.timer); S.timer = null; }
    if (notify && S.link && S.room) S.link.send({ t: 'end', room: S.room });
    if (S.call) { S.call.close(); S.call = null; }
    S.callPhase = 'ended';
    var overlay = el('call');
    if (overlay) { overlay.classList.remove('is-on'); overlay.innerHTML = ''; }
    var o = findOrder(S.currentOrderId) || findOrder(S.caseId);
    if (o && o.status !== 'done') { o.status = 'done'; o.endedAt = Date.now(); }
    S.view = 'list';
    S.room = '';
    render();
    toast('本次面诊已结束');
  }

  /* ---------- 服务连接 ---------- */
  function connect() {
    if (!LIVE) {
      var badge = el('doc-status') || document.querySelector('.dw-doc');
      if (badge) badge.innerHTML = '<span class="dot" style="background:#b23a28"></span>组件未加载';
      return;
    }
    S.link = new LIVE.Link({
      role: 'doctor',
      name: S.doctorName,
      onMessage: onMessage,
      onState: function (st) {
        S.net = st === 'open' ? 'online' : (st === 'connecting' ? 'connecting' : 'offline');
        paintStatus();
        if (S.tab === 'queue' || S.tab === 'me') renderSoon();
      }
    });
  }

  function paintStatus() {
    var badge = el('doc-status') || document.querySelector('.dw-doc');
    if (!badge) return;
    if (location.protocol === 'file:') {
      badge.innerHTML = '<span class="dot off"></span>请用 http://127.0.0.1:8080/doctor/ 打开';
      return;
    }
    if (S.net === 'online') {
      var n = S.stats.waiting || 0;
      badge.innerHTML = '<span class="dot"></span>' + (n ? '在线 · ' + n + ' 人候诊' : '在线 · 等待请求');
    } else if (S.net === 'connecting') {
      badge.innerHTML = '<span class="dot warn"></span>连接中…';
    } else {
      badge.innerHTML = '<span class="dot off"></span>未连接 · 自动重连';
    }
  }

  var renderTimer = null;
  function renderSoon() {
    if (renderTimer) return;
    renderTimer = setTimeout(function () {
      renderTimer = null;
      /* 正在输入诊室号时别把输入框刷掉 */
      var a = document.activeElement;
      if (a && a.tagName === 'INPUT') { renderSoon(); return; }
      render();
    }, 120);
  }

  function onMessage(m) {
    if (!m) return;
    switch (m.t) {
      case 'queue': {
        /* 保留本地演示条目，避免被服务端快照冲掉 */
        var demos = S.orders.filter(function (o) { return o.demo; });
        var before = S.orders.filter(function (o) { return !o.demo && o.status === 'waiting'; }).map(function (o) { return o.room; });
        S.orders = demos.concat(m.orders || []);
        S.stats = m.stats || S.stats;
        var fresh = S.orders.filter(function (o) {
          return !o.demo && o.status === 'waiting' && before.indexOf(o.room) < 0;
        });
        /* 第一次快照不响铃，之后有新患者才提醒 */
        if (S.queuePrimed && fresh.length) alertNew(fresh[0]);
        S.queuePrimed = true;
        paintStatus();
        renderSoon();
        return;
      }
      case 'accepted': {
        var o = findOrder(m.order.room);
        if (o) { o.status = 'accepted'; o.acceptedBy = m.order.acceptedBy; }
        renderSoon();
        return;
      }
      case 'order': {
        var exist = findOrder(m.order.room);
        if (exist) {
          Object.keys(m.order).forEach(function (k) { exist[k] = m.order[k]; });
        } else {
          S.orders.unshift(m.order);
        }
        renderSoon();
        return;
      }
      case 'room': {
        if (S.call && m.peers && m.peers.indexOf('patient') >= 0) S.call.arm();
        return;
      }
      case 'peer': {
        if (!S.call) return;
        if (m.event === 'join' && m.role === 'patient') {
          S.call.arm();
          setCallText('患者已进入诊室', '正在建立点对点视频…');
        } else if (m.event === 'left' && m.role === 'patient') {
          if (S.callPhase === 'connected') {
            setCallText('患者已离开', '诊室保留，患者重新进入后会自动重连。');
          } else {
            setCallText('等待患者进入诊室', '患者已离开，诊室仍然保留。');
          }
        }
        return;
      }
      case 'patient-back': {
        /* 患者从底部「在线医生」入口重新进了诊室 */
        toast((m.name || '患者') + ' 重新进入诊室 ' + m.room);
        if (S.call && S.room === m.room) {
          setCallText('患者已回到诊室', '正在重新接通…');
          S.call.retryOffer();
        } else {
          chime();
        }
        renderSoon();
        return;
      }
      case 'signal': {
        if (!S.call) return;
        S.call.signal(m.data);
        return;
      }
      case 'error': {
        if (m.code === 'taken') {
          toast('这一单已经被 ' + (m.by || '其他医生') + ' 接走了');
          S.orders = S.orders.map(function (x) {
            if (x.room === m.room) x.status = 'accepted';
            return x;
          });
          render();
        } else if (m.code === 'closed') {
          toast('这条预约已经结束');
        }
        return;
      }
      default: return;
    }
  }

  /* 新请求：一声提示音 + 标题闪动，医生不在这个标签页也能注意到 */
  var actx = null;
  function chime() {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      if (!actx) actx = new AC();
      if (actx.state === 'suspended') actx.resume().catch(function () { });
      [0, 190].forEach(function (delay, i) {
        setTimeout(function () {
          try {
            var o = actx.createOscillator(), g = actx.createGain();
            o.type = 'sine';
            o.frequency.value = i ? 880 : 660;
            g.gain.setValueAtTime(0.0001, actx.currentTime);
            g.gain.exponentialRampToValueAtTime(0.12, actx.currentTime + 0.02);
            g.gain.exponentialRampToValueAtTime(0.0001, actx.currentTime + 0.22);
            o.connect(g); g.connect(actx.destination);
            o.start(); o.stop(actx.currentTime + 0.24);
          } catch (e) { /* ignore */ }
        }, delay);
      });
    } catch (e) { /* 浏览器不让响就不响 */ }
  }

  var titleTimer = null;
  function stopFlash() {
    if (!titleTimer) return;
    clearInterval(titleTimer);
    titleTimer = null;
    document.title = '胃安 · 医生工作台';
  }
  function flashTitle() {
    if (titleTimer || !document.hidden) return;
    var on = false;
    titleTimer = setInterval(function () {
      on = !on;
      document.title = on ? '● 新问诊请求' : '胃安 · 医生工作台';
    }, 900);
    setTimeout(stopFlash, 20000);
  }
  document.addEventListener('visibilitychange', function () { if (!document.hidden) stopFlash(); });

  function alertNew(order) {
    chime();
    flashTitle();
    var p = (order.case && order.case.patient && order.case.patient.name) || '患者';
    toast('新问诊请求：' + p + ' · ¥' + (order.price || 0));
  }

  function toast(msg) {
    var t = document.createElement('div');
    t.className = 'dw-toast';
    t.textContent = msg;
    document.body.appendChild(t);
    requestAnimationFrame(function () { t.classList.add('is-on'); });
    setTimeout(function () {
      t.classList.remove('is-on');
      setTimeout(function () { t.remove(); }, 240);
    }, 2400);
  }

  /* ---------- 渲染 ---------- */
  function render() {
    var main = el('main');
    if (!main) return;
    if (S.view === 'case') main.innerHTML = caseHTML();
    else main.innerHTML = S.tab === 'queue' ? queueHTML() : meHTML();
    paintStatus();
    document.querySelectorAll('.dw-tab').forEach(function (b) {
      b.classList.toggle('is-on', b.getAttribute('data-tab') === S.tab);
    });
  }

  /* ---------- 事件 ---------- */
  document.addEventListener('click', function (e) {
    var t = e.target;
    if (!t || !t.closest) return;

    var openBtn = t.closest('[data-open]');
    if (openBtn) {
      S.caseId = openBtn.getAttribute('data-open');
      S.view = 'case';
      render();
      window.scrollTo(0, 0);
      return;
    }
    if (t.closest('[data-back]')) {
      S.view = 'list';
      render();
      window.scrollTo(0, 0);
      return;
    }
    var callBtn = t.closest('[data-call]');
    if (callBtn) {
      var o = findOrder(callBtn.getAttribute('data-call'));
      if (o) startCall(o, o.room);
      return;
    }
    var joinBtn = t.closest('[data-join-room]');
    if (joinBtn) {
      var input = el('room-input');
      var room = ((input && input.value) || '').replace(/\D/g, '').slice(0, 6);
      if (room.length !== 6) { alert('请输入 6 位诊室号'); return; }
      var target = findOrder(room);
      startCall(target || null, room);
      return;
    }
    if (t.closest('[data-load-demo]')) { loadDemoCases(); return; }
    if (t.closest('[data-test-ice]')) {
      if (!LIVE || !LIVE.probeIce) { toast('通话组件未加载'); return; }
      toast('正在测试 STUN / TURN…');
      LIVE.probeIce().then(function (r) {
        var lines = [];
        lines.push('本机直连候选（host）：' + r.host + ' 个');
        lines.push('STUN 公网候选（srflx）：' + r.srflx + ' 个' + (r.srflx ? ' · 可以打洞' : ' · STUN 不通'));
        if (r.turnConfigured) {
          lines.push('TURN 中继候选（relay）：' + r.relay + ' 个' + (r.relay ? ' · 可以跨网络' : ' · TURN 不可用，检查端口和账号'));
        } else {
          lines.push('TURN：未配置 · 只能同一 Wi-Fi，或做端口转发');
        }
        if (r.error) lines.push('错误：' + r.error);
        alert(lines.join('\n'));
      }).catch(function () { toast('测试失败'); });
      return;
    }
    if (t.closest('[data-reconnect]')) {
      if (S.link) { S.link.close(); S.link = null; }
      connect();
      toast('正在重新连接问诊服务…');
      return;
    }
    if (t.closest('[data-copy-url]')) {
      var url = S.phoneUrl || '';
      if (url && navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url).then(function () { toast('手机地址已复制'); }).catch(function () { });
      } else if (url) {
        toast(url);
      }
      return;
    }
    if (t.closest('[data-reset-demo]')) {
      if (!confirm('清空所有未完成的预约？（演示用）')) return;
      fetch(apiUrl('/api/reset'), { method: 'POST' }).then(function () { toast('已清空未完成订单'); }).catch(function () { toast('清空失败'); });
      return;
    }
    var tab = t.closest('[data-tab]');
    if (tab) {
      S.tab = tab.getAttribute('data-tab');
      S.view = 'list';
      render();
    }
  });

  function loadNetInfo() {
    fetch(apiUrl('/api/health')).then(function (r) { return r.json(); }).then(function (info) {
      var host = location.hostname;
      /* httpsPort 为 0 表示后端只开了 http（比如 Python 后端没放证书时） */
      var httpsOn = !!(info && info.httpsPort);
      var port = httpsOn ? info.httpsPort : ((info && info.httpPort) || 8080);
      var scheme = httpsOn ? 'https:' : 'http:';
      /* 公网部署（云服务器 / 域名）时，直接用当前域名，不要再拼内网 IP */
      var isPrivate = host === 'localhost' || /^127\./.test(host) || /^10\./.test(host) ||
        /^192\.168\./.test(host) || /^172\.(1[6-9]|2\d|3[01])\./.test(host);
      if (!isPrivate) {
        S.httpsBase = location.protocol === 'https:' ? (location.origin + '/') : (scheme + '//' + host + ':' + port + '/');
      } else {
        var ip = (info && info.ips && info.ips[0]) || host;
        S.httpsBase = scheme + '//' + ip + ':' + port + '/';
      }
      S.httpsPort = port;
      S.publicIp = (info && info.publicIp) || '';
      fetch(apiUrl('/api/case-stats')).then(function (r) { return r.json(); }).then(function (c) {
        if (c && typeof c.total === 'number') { S.caseCount = c.total; render(); }
      }).catch(function () { });
      S.hasTurn = !!(info && info.turn);
      /* 分开部署时，患者要打开的是用户端的网址，不是医生端自己 */
      var clinic = window.WA_CLINIC || {};
      S.phoneUrl = clinic.patientUrl || S.httpsBase;
      render();
    }).catch(function () { });
  }

  /* ---------- 启动 ---------- */
  connect();
  loadNetInfo();
  render();
  window.__dw = S;

  (function autoJoin() {
    var m = String(location.search).match(/[?&]room=(\d{6})/);
    if (m) setTimeout(function () { startCall(findOrder(m[1]) || null, m[1]); }, 400);
  })();
})();
