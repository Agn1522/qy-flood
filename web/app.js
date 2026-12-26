/* 青河流域洪水预报系统 · 工作台前端（无构建、无外部依赖） */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const LEVEL_CLASS = { '正常': 'normal', '超警戒': 'warn', '超保证': 'guar' };
  const ISSUE_CLASS = { pending: 'warn', issued: 'info', published: 'normal' };
  const ISSUE_LABEL = { pending: '待签发', issued: '已签发', published: '已发布' };
  const QC_SOURCE = { ingest: '入库即时', scheduled: '定时巡检', manual: '手动巡检' };
  const COLORS = ['#0b6e8a', '#0f8b74', '#b97200', '#7b4fa0', '#a4432f'];
  const PARAMS = [
    ['K', '蒸发折算系数', '-'], ['WUM', '上层张力水', 'mm'], ['WLM', '下层张力水', 'mm'],
    ['WDM', '深层张力水', 'mm'], ['C', '深层蒸发系数', '-'], ['B', '蓄水容量指数', '-'],
    ['IM', '不透水面积', '-'], ['SM', '自由水容量', 'mm'], ['EX', '自由水曲线指数', '-'],
    ['KI', '壤中流出流', '-'], ['KG', '地下径流出流', '-'], ['CS', '地表消退', '-'],
    ['CI', '壤中流消退', '-'], ['CG', '地下径流消退', '-'], ['KE', '马斯京根传播', 'h'],
    ['X', '马斯京根权重', '-'],
  ];

  const state = {
    info: null, datasets: [], schemes: [], runs: [], alerts: [], qcAlerts: [],
    selectedRun: null, compare: new Set(), view: 'overview', runDetail: null,
  };

  /* ---------------- 基础工具 ---------------- */
  async function api(path, options = {}) {
    const config = { ...options, headers: { ...(options.headers || {}) } };
    if (config.body && !(config.body instanceof FormData)) {
      config.headers['Content-Type'] = 'application/json';
    }
    const res = await fetch(path, config);
    if (!res.ok) {
      let msg = `${res.status} ${res.statusText}`;
      try {
        const data = await res.json();
        if (typeof data.detail === 'string') msg = data.detail;
        else if (data.detail) msg = JSON.stringify(data.detail);
      } catch (_) { /* ignore */ }
      throw new Error(msg);
    }
    if (res.status === 204) return null;
    return res.json();
  }

  function esc(value) {
    if (value === null || value === undefined) return '';
    return String(value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function fmt(v, digits = 1) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
    return Number(v).toFixed(digits);
  }

  function shortTime(value) {
    if (!value) return '—';
    return String(value).slice(0, 16).replace('T', ' ');
  }

  function levelBadge(level) {
    if (!level) return '<span class="badge gray">—</span>';
    return `<span class="badge ${LEVEL_CLASS[level] || 'gray'}">${esc(level)}</span>`;
  }

  function issueBadge(status) {
    const s = status || 'pending';
    return `<span class="badge ${ISSUE_CLASS[s] || 'gray'}">${ISSUE_LABEL[s] || esc(s)}</span>`;
  }

  let toastTimer = null;
  function toast(message, isError = false) {
    const el = $('#toast');
    el.textContent = message;
    el.className = `toast${isError ? ' err' : ''}`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), 4200);
  }

  function setView(view) {
    state.view = view;
    $$('.nav-item').forEach((btn) => btn.classList.toggle('active', btn.dataset.view === view));
    $$('.view').forEach((section) => section.classList.toggle('hidden', section.id !== `view-${view}`));
  }

  /* ---------------- 数据加载与渲染 ---------------- */
  async function loadAll(preserve = true) {
    const [info, datasets, schemes, runs, alerts, qcAlerts] = await Promise.all([
      api('/api/system/info'),
      api('/api/datasets'),
      api('/api/schemes'),
      api('/api/forecasts?limit=80'),
      api('/api/alerts?limit=80'),
      api('/api/qc-alerts?limit=80'),
    ]);
    state.info = info;
    state.datasets = datasets.items;
    state.schemes = schemes.items;
    state.runs = runs.items;
    state.alerts = alerts.items;
    state.qcAlerts = qcAlerts.items;
    const valid = new Set(state.runs.map((r) => r.id));
    [...state.compare].forEach((id) => { if (!valid.has(id)) state.compare.delete(id); });

    renderTop();
    renderOverview();
    renderDatasets();
    renderSchemes();
    renderRuns();
    renderAlerts();
    renderQcAlerts();
    populateForms(preserve);
  }

  function renderTop() {
    const info = state.info || {};
    const counts = info.counts || {};
    const sch = info.active_scheme;
    const sched = info.scheduler || {};
    const dotClass = sched.running ? 'dot' : 'dot off';
    $('#topMeta').innerHTML = [
      `<span class="meta-chip"><span class="dot"></span>方案 <b>${esc(sch ? sch.name + ' v' + sch.version : '未激活')}</b></span>`,
      `<span class="meta-chip"><span class="${dotClass}"></span>定时起报 <b>${esc(sched.cron || '—')}</b></span>`,
      `<span class="meta-chip">预报 <b>${counts.runs || 0}</b> · 待签发 <b>${counts.runs_pending_issue || 0}</b> · 预警 <b>${counts.unacked_alerts || 0}</b> · 质控告警 <b>${counts.unacked_qc_alerts || 0}</b></span>`,
    ].join('');
    const pill = $('#schedulerPill');
    if (pill) {
      pill.textContent = sched.enabled ? (sched.running ? '定时起报运行中' : '定时起报已启用') : '定时起报已关闭';
      pill.className = `pill ${sched.enabled ? 'on' : 'off'}`;
    }
  }

  function renderOverview() {
    const info = state.info || {};
    const counts = info.counts || {};
    const active = info.active_scheme;
    $('#statGrid').innerHTML = [
      `<div class="stat"><div class="label">数据集</div><div class="value">${counts.datasets || 0}</div><div class="sub">已入库并完成质控</div></div>`,
      `<div class="stat teal"><div class="label">预报运行</div><div class="value">${counts.runs || 0}</div><div class="sub">含单场与集合预报</div></div>`,
      `<div class="stat warn"><div class="label">未确认预警</div><div class="value">${counts.unacked_alerts || 0}</div><div class="sub">共 ${counts.alerts || 0} 条预警 · 质控告警 ${counts.unacked_qc_alerts || 0} 条待确认</div></div>`,
      `<div class="stat"><div class="label">当前方案</div><div class="value" style="font-size:20px;margin-top:10px">${esc(active ? active.name : '未激活')}</div><div class="sub">${active ? '版本 v' + active.version : '请先在方案页激活'}</div></div>`,
    ].join('');

    const sched = info.scheduler || {};
    const th = info.thresholds || {};
    $('#systemPanel').innerHTML = [
      ['服务版本', `${esc(info.app)} v${esc(info.version)}`],
      ['参数方案', active ? `${esc(active.name)} v${active.version}（${esc(active.source)}）` : '—'],
      ['定时起报', `${esc(sched.cron || '—')} · ${sched.running ? '运行中' : (sched.enabled ? '已启用' : '已关闭')}`],
      ['下次执行', esc(sched.next_run_time || '—')],
      ['警戒 / 保证', `${th.warn_q} / ${th.guar_q} m³/s`],
      ['对应水位', `${th.warn_z} / ${th.guar_z} m`],
    ].map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('');

    const recent = state.runs.slice(0, 8);
    const tbody = $('#recentRuns tbody');
    tbody.innerHTML = recent.length ? recent.map((r) => `
      <tr>
        <td>#${r.id}</td><td>${esc(r.dataset_code)}</td>
        <td class="num">${fmt(r.peak)}</td><td>${levelBadge(r.level)}</td>
        <td class="num">${fmt(r.DC, 3)}</td><td>${shortTime(r.created_at)}</td>
      </tr>`).join('') : '<tr class="empty-row"><td colspan="6">暂无预报，去「起报与结果」一键起报</td></tr>';

    $('#featureGrid').innerHTML = [
      ['M1', '数据入库与质控', '缺测 / 负值 / 越界 / 乱序，修补留痕'],
      ['M2', '预报流水线', '一键起报 + APScheduler 每日定时'],
      ['M3', '结果管理', '预报列表、过程线、对比、叠加实测'],
      ['M4', '方案管理', '参数集版本化、方案增删与切换'],
      ['M5', '全流程留痕', '输入快照、版本、审计轨迹与回放校验'],
      ['O1', '实时校正', '同化窗口内用实测流量更新状态'],
      ['O2', '预警推送', '超警判别、概率预警、控制台/Webhook'],
      ['O3', '集合预报', '15 情景并行、P10–P90 区间、超警概率'],
      ['O4', 'Web 工作台', '本页面：数据、方案、预报、预警一体化'],
      ['UC1', '制作洪水预报', '选方案 → 载入雨情 → 计算 → 查看过程线'],
      ['UC2', '签发预报产品', '复核 → 签发 → 生成产品 → 发布并留痕'],
      ['UC3', '历史场次复盘', '回放重算、多场对比、导出误差分析 CSV'],
      ['UC4', '管理模型与参数', '参数集版本化、绑定方案、切换与回滚'],
      ['UC5', '数据质量巡检', '定时质控、缺测异常告警值班群、确认闭环'],
    ].map(([tag, title, desc]) => `
      <div class="feature"><span class="tick">✓</span><div><b>${tag} · ${title}</b><small>${desc}</small></div></div>`).join('');
  }

  function renderDatasets() {
    const tbody = $('#datasetTable tbody');
    tbody.innerHTML = state.datasets.length ? state.datasets.map((d) => {
      const qc = d.qc_summary || {};
      const issues = qc.issues_total || 0;
      return `<tr>
        <td><b>${esc(d.code)}</b></td>
        <td>${esc(d.name)}</td>
        <td class="num">${d.n_steps}</td>
        <td>${issues ? `<span class="badge warn">${issues} 处</span>` : '<span class="badge normal">通过</span>'}</td>
        <td class="num">${qc.flagged_steps || 0}</td>
        <td class="num">${fmt(d.peak_obs)}</td>
        <td>${shortTime(d.created_at)}</td>
        <td><div class="inline-actions">
          <button class="btn ghost small" data-act="qc" data-id="${d.id}">质控明细</button>
          <button class="btn danger small" data-act="dataset-delete" data-id="${d.id}">删除</button>
        </div></td>
      </tr>`;
    }).join('') : '<tr class="empty-row"><td colspan="8">暂无数据集</td></tr>';
  }

  function renderSchemes() {
    const tbody = $('#schemeTable tbody');
    tbody.innerHTML = state.schemes.length ? state.schemes.map((s) => {
      const p = s.params || {};
      return `<tr class="${s.is_active ? 'selected' : ''}">
        <td><b>${esc(s.name)}</b></td>
        <td class="num">v${s.version}</td>
        <td>${s.is_active ? '<span class="badge normal">当前方案</span>' : '<span class="badge gray">历史/备用</span>'}</td>
        <td>${esc(s.source)}</td>
        <td class="num">K=${fmt(p.K, 2)} · B=${fmt(p.B, 2)} · CS=${fmt(p.CS, 2)} · CG=${fmt(p.CG, 2)}</td>
        <td>${shortTime(s.created_at)}</td>
        <td><div class="inline-actions">
          <button class="btn ghost small" data-act="scheme-params" data-id="${s.id}">参数</button>
          <button class="btn ghost small" data-act="scheme-edit" data-id="${s.id}">改参数</button>
          ${s.is_active ? '' : `<button class="btn small" data-act="scheme-activate" data-id="${s.id}">激活</button>`}
          <button class="btn danger small" data-act="scheme-delete" data-id="${s.id}">删除</button>
        </div></td>
      </tr>`;
    }).join('') : '<tr class="empty-row"><td colspan="7">暂无方案</td></tr>';
  }

  function renderRuns() {
    const tbody = $('#runTable tbody');
    tbody.innerHTML = state.runs.length ? state.runs.map((r) => {
      const checked = state.compare.has(r.id) ? 'checked' : '';
      const status = r.issue_status || 'pending';
      const issueBtn = status === 'pending'
        ? `<button class="btn small" data-act="issue" data-id="${r.id}">签发</button>`
        : (status === 'issued'
          ? `<button class="btn small" data-act="publish" data-id="${r.id}">发布</button>
             <button class="btn ghost small" data-act="product" data-id="${r.id}">产品</button>`
          : `<button class="btn ghost small" data-act="product" data-id="${r.id}">产品</button>`);
      return `<tr class="${state.selectedRun === r.id ? 'selected' : ''}">
        <td><input type="checkbox" data-act="toggle-compare" data-id="${r.id}" ${checked}></td>
        <td>#${r.id}</td>
        <td>${esc(r.dataset_code)}</td>
        <td>${esc(r.scheme_name)} <span class="muted">v${r.scheme_version}</span></td>
        <td>${r.kind === 'ensemble' ? '<span class="badge info">集合</span>' : '<span class="badge gray">单场</span>'}</td>
        <td>${r.mode === 'scheduled' ? '定时' : '手动'}</td>
        <td>${issueBadge(status)}</td>
        <td class="num">${fmt(r.peak)}</td>
        <td>${levelBadge(r.level)}</td>
        <td class="num">${fmt(r.DC, 3)}</td>
        <td>${r.correction_enabled ? `同化 ${r.correction_window} 段` : '—'}</td>
        <td>${shortTime(r.created_at)}</td>
        <td><div class="inline-actions">
          <button class="btn ghost small" data-act="open-run" data-id="${r.id}">过程线</button>
          <button class="btn ghost small" data-act="replay" data-id="${r.id}">回放</button>
          ${issueBtn}
        </div></td>
      </tr>`;
    }).join('') : '<tr class="empty-row"><td colspan="13">暂无预报</td></tr>';

    const compareBtn = $('[data-act="compare"]');
    if (compareBtn) compareBtn.textContent = `对比所选${state.compare.size ? `（${state.compare.size}）` : ''}`;
  }

  function renderAlerts() {
    const tbody = $('#alertTable tbody');
    tbody.innerHTML = state.alerts.length ? state.alerts.map((a) => `
      <tr>
        <td>${levelBadge(a.level)}</td>
        <td>${esc(a.dataset_code)}</td>
        <td class="num">${a.p_guar !== null && a.p_guar !== undefined ? `${fmt(a.peak)} / 超保 ${Math.round(a.p_guar * 100)}%` : fmt(a.peak)}</td>
        <td class="wrap">${esc(a.message)}</td>
        <td>${esc(a.channel)} · ${esc(a.delivery)}<br><span class="muted">${a.published ? '已发布' : '待签发发布'}</span></td>
        <td>${shortTime(a.created_at)}</td>
        <td>${a.acked ? `<span class="badge normal">已确认</span>` : '<span class="badge warn">待确认</span>'}</td>
        <td>${a.acked ? `<span class="muted">${esc(a.ack_by || '')}</span>` :
          `<button class="btn small" data-act="alert-ack" data-id="${a.id}">确认</button>`}</td>
      </tr>`).join('') : '<tr class="empty-row"><td colspan="8">暂无预警</td></tr>';
  }

  function renderQcAlerts() {
    const tbody = $('#qcAlertTable tbody');
    if (!tbody) return;
    tbody.innerHTML = state.qcAlerts.length ? state.qcAlerts.map((a) => `
      <tr>
        <td><b>${esc(a.dataset_code)}</b></td>
        <td class="num"><span class="badge warn">${a.issues_total} 处</span></td>
        <td class="wrap">${esc(a.message)}</td>
        <td>${esc(QC_SOURCE[a.source] || a.source)}</td>
        <td>${esc(a.channel)} · ${esc(a.delivery)}</td>
        <td>${shortTime(a.created_at)}</td>
        <td>${a.acked ? `<span class="badge normal">已确认</span>` : '<span class="badge warn">待确认</span>'}</td>
        <td>${a.acked ? `<span class="muted">${esc(a.ack_by || '')}</span>` :
          `<button class="btn small" data-act="qc-ack" data-id="${a.id}">确认</button>`}</td>
      </tr>`).join('') : '<tr class="empty-row"><td colspan="8">暂无数据质量告警</td></tr>';
  }

  function populateForms(preserve) {
    const dsSel = $('#fDataset');
    const schSel = $('#fScheme');
    const oldDs = preserve ? dsSel.value : '';
    const oldSch = preserve ? schSel.value : '';
    dsSel.innerHTML = state.datasets.map((d) =>
      `<option value="${d.id}">${esc(d.code)} · ${esc(d.name)}</option>`).join('');
    schSel.innerHTML = '<option value="">使用当前激活方案</option>' + state.schemes.map((s) =>
      `<option value="${s.id}">${esc(s.name)} v${s.version}${s.is_active ? '（当前）' : ''}</option>`).join('');
    if (oldDs && [...dsSel.options].some((o) => o.value === oldDs)) dsSel.value = oldDs;
    if (oldSch && [...schSel.options].some((o) => o.value === oldSch)) schSel.value = oldSch;
  }

  /* ---------------- 图表 ---------------- */
  function niceMax(value) {
    if (value <= 100) return 100;
    const step = value > 1200 ? 200 : 100;
    return Math.ceil(value / step) * step;
  }

  function chartSVG(seriesList, observed, thresholds, showBand) {
    const W = 980, H = 430, L = 64, R = 22, T = 18, B = 40;
    const plotTop = 100, plotBottom = H - B;
    const steps = (seriesList[0] && seriesList[0].steps) || [];
    const n = steps.length;
    if (!n) return '<div class="empty">暂无过程线数据</div>';

    const xs = (i) => (n <= 1 ? L : L + (i * (W - L - R)) / (n - 1));
    const pool = [];
    const push = (v) => { if (v !== null && v !== undefined && Number.isFinite(Number(v))) pool.push(Number(v)); };
    steps.forEach((s) => { push(s.q_obs); push(s.q_lower); push(s.q_upper); push(s.q_corr); });
    seriesList.forEach((se) => se.steps.forEach((s) => push(s.q_corr)));
    push(thresholds.warn_q); push(thresholds.guar_q);
    const yMax = niceMax(Math.max(...pool, 100));
    const y = (v) => plotBottom - (Number(v) / yMax) * (plotBottom - plotTop);

    const maxP = Math.max(1, ...steps.map((s) => Number(s.p) || 0));
    const rainTop = T + 8, rainBottom = plotTop - 14;

    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="洪水预报过程线">`;
    svg += `<rect x="${L}" y="${plotTop}" width="${W - L - R}" height="${plotBottom - plotTop}" fill="#fbfdfe" stroke="#e6eef1"/>`;

    // 雨量柱
    svg += `<text x="${L}" y="${rainTop + 4}" font-size="10" fill="#8aa0ab">面雨量 P (mm)</text>`;
    steps.forEach((s, i) => {
      const p = Number(s.p) || 0;
      if (p <= 0) return;
      const h = Math.max(1, (p / maxP) * (rainBottom - rainTop - 14));
      const bw = Math.max(2, ((W - L - R) / n) * 0.55);
      svg += `<rect x="${xs(i) - bw / 2}" y="${rainBottom - h}" width="${bw}" height="${h}" fill="#9fc3d3" opacity="0.75"><title>${esc(s.time)}&#10;P=${p} mm</title></rect>`;
    });

    // 网格与 y 轴
    for (let k = 0; k <= 5; k += 1) {
      const val = (yMax * k) / 5;
      const yy = y(val);
      svg += `<line x1="${L}" y1="${yy}" x2="${W - R}" y2="${yy}" stroke="#e8eff2" stroke-width="1"/>`;
      svg += `<text x="${L - 9}" y="${yy + 4}" font-size="10.5" fill="#7b8f9a" text-anchor="end">${Math.round(val)}</text>`;
    }
    svg += `<text x="12" y="${plotTop - 26}" font-size="10" fill="#8aa0ab">Q (m³/s)</text>`;

    // 阈值线
    const thLines = [[thresholds.warn_q, '#b97200', '警戒'], [thresholds.guar_q, '#b3261e', '保证']];
    thLines.forEach(([q, color, label]) => {
      if (!q) return;
      const yy = y(q);
      svg += `<line x1="${L}" y1="${yy}" x2="${W - R}" y2="${yy}" stroke="${color}" stroke-width="1.2" stroke-dasharray="6 5" opacity="0.8"/>`;
      svg += `<text x="${W - R - 4}" y="${yy - 5}" font-size="10.5" fill="${color}" text-anchor="end">${label} ${q}</text>`;
    });

    // 集合区间
    if (showBand) {
      const bandSteps = steps.filter((s) => s.q_lower !== null && s.q_lower !== undefined);
      if (bandSteps.length) {
        const up = bandSteps.map((s) => `${xs(s.step)},${y(s.q_upper)}`);
        const low = bandSteps.slice().reverse().map((s) => `${xs(s.step)},${y(s.q_lower)}`);
        svg += `<polygon points="${up.concat(low).join(' ')}" fill="rgba(15,139,116,0.16)" stroke="rgba(15,139,116,0.35)" stroke-width="1"/>`;
      }
    }

    // x 轴标签
    const tickIdx = new Set([0, n - 1]);
    for (let i = 5; i < n - 1; i += 5) tickIdx.add(i);
    [...tickIdx].sort((a, b) => a - b).forEach((i) => {
      const t = String(steps[i].time || '').slice(5, 16).replace('T', ' ');
      svg += `<line x1="${xs(i)}" y1="${plotBottom}" x2="${xs(i)}" y2="${plotBottom + 5}" stroke="#c9d8de"/>`;
      svg += `<text x="${xs(i)}" y="${plotBottom + 19}" font-size="9.5" fill="#7b8f9a" text-anchor="middle">${esc(t)}</text>`;
    });

    // 实测
    const obsPoints = steps.map((s, i) => (s.q_obs === null || s.q_obs === undefined ? null : `${xs(i)},${y(s.q_obs)}`)).filter(Boolean);
    if (obsPoints.length) {
      svg += `<polyline points="${obsPoints.join(' ')}" fill="none" stroke="#4d5d67" stroke-width="1.5" opacity="0.85"/>`;
      steps.forEach((s, i) => {
        if (s.q_obs === null || s.q_obs === undefined) return;
        svg += `<circle cx="${xs(i)}" cy="${y(s.q_obs)}" r="9" fill="transparent"><title>${esc(s.time)}&#10;实测 ${fmt(s.q_obs)} m³/s</title></circle>`;
      });
    }

    // 预报线
    seriesList.forEach((se) => {
      const pts = se.steps.map((s, i) => `${xs(i)},${y(s.q_corr)}`);
      svg += `<polyline points="${pts.join(' ')}" fill="none" stroke="${se.color}" stroke-width="2.2" ${se.dash ? 'stroke-dasharray="7 5"' : ''}/>`;
      se.steps.forEach((s, i) => {
        svg += `<circle cx="${xs(i)}" cy="${y(s.q_corr)}" r="4.5" fill="transparent"><title>${esc(s.time)}&#10;${esc(se.label)} ${fmt(s.q_corr)} m³/s</title></circle>`;
      });
    });

    svg += '</svg>';
    return svg;
  }

  function legendHTML(items) {
    return items.map((it) => {
      const cls = it.type === 'obs' ? 'obs' : it.type === 'dash' ? 'dash' : it.type === 'band' ? 'band' : '';
      let style = '';
      if (it.type === 'line' || it.type === 'dash') style = `background:${it.color || 'var(--accent)'}`;
      if (it.type === 'obs') style = 'background:#4d5d67';
      return `<span class="item"><span class="swatch ${cls}" style="${style}"></span>${esc(it.label)}</span>`;
    }).join('');
  }

  async function showRun(id) {
    try {
      const run = await api(`/api/forecasts/${id}`);
      state.selectedRun = id;
      state.runDetail = run;
      renderRuns();
      renderChartForRun(run);
      renderRunDetail(run);
      $('#chartCard').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } catch (err) {
      toast(err.message, true);
    }
  }

  function renderChartForRun(run) {
    const steps = run.steps || [];
    const th = (state.info && state.info.thresholds) || { warn_q: 500, guar_q: 900 };
    const hasBand = steps.some((s) => s.q_lower !== null && s.q_lower !== undefined);
    const isEns = run.kind === 'ensemble';
    $('#chartTitle').textContent = `#${run.id} ${run.dataset_code} · ${run.scheme_name} v${run.scheme_version}${isEns ? ' · 集合中位过程' : ''}`;
    $('#chartLegend').innerHTML = legendHTML([
      { type: 'obs', label: '实测流量' },
      { type: 'line', label: run.correction_enabled ? '校正后预报' : (isEns ? '集合中位' : '预报流量') },
      ...(hasBand ? [{ type: 'band', label: 'P10–P90 区间' }] : []),
    ]);
    $('#chartHost').innerHTML = chartSVG(
      [{ label: isEns ? '集合中位' : '预报流量', color: COLORS[0], steps }],
      steps, th, hasBand,
    );
  }

  function renderRunDetail(run) {
    const m = run.metrics || {};
    const corr = m.correction || {};
    const isEns = run.kind === 'ensemble';
    const issueStatus = run.issue_status || 'pending';
    const rows = [
      ['数据集', esc(run.dataset_code)],
      ['参数方案', `${esc(run.scheme_name)} v${run.scheme_version}`],
      ['运行方式', run.mode === 'scheduled' ? '定时起报' : '手动起报'],
      ['操作人', esc(run.operator)],
      ['创建时间', shortTime(run.created_at)],
      ['计算耗时', `${run.duration_ms} ms`],
      ['签发状态', `${issueBadge(issueStatus)}${run.issued_by ? ` <span class="muted">${esc(run.issued_by)} · ${shortTime(run.issued_at)}</span>` : ''}`],
      ['产品编号', run.product_no ? `<span class="code" style="display:inline-block;padding:2px 6px">${esc(run.product_no)}</span>` : '—'],
      ...(run.published_at ? [['发布留痕', `${esc(run.published_by)} · ${shortTime(run.published_at)}`]] : []),
      ['输入指纹', `<span class="code" style="display:inline-block;padding:2px 6px">${esc((run.input_hash || '').slice(0, 16))}…</span>`],
    ];
    const acc = [
      ['确定性系数 DC', fmt(m.DC, 3)],
      ['RMSE', `${fmt(m.RMSE, 2)} m³/s`],
      ['预报洪峰', `${fmt(m.peak)} m³/s`],
      ['峰现时间', esc(m.peak_time || '—')],
      ['预报水位', `${fmt(m.Z, 2)} m`],
      ['预警等级', levelBadge(m.level)],
    ];
    const issueBtns = [
      `<button class="btn ghost small" data-act="replay" data-id="${run.id}">回放校验</button>`,
      `<a class="btn ghost small" href="/api/forecasts/${run.id}/error-analysis?format=csv">导出误差分析</a>`,
      issueStatus === 'pending' ? `<button class="btn small" data-act="issue" data-id="${run.id}">签发</button>` : '',
      issueStatus === 'issued' ? `<button class="btn small" data-act="publish" data-id="${run.id}">发布</button>` : '',
      issueStatus !== 'pending' ? `<button class="btn ghost small" data-act="product" data-id="${run.id}">查看产品</button>` : '',
    ].filter(Boolean).join(' ');
    let html = '<div class="detail-grid">';
    html += `<div class="card"><div class="card-head"><h3>运行信息</h3>
      <div class="inline-actions">${issueBtns}</div></div>
      ${rows.map(([k, v]) => `<div class="metric-row"><span>${k}</span><b>${v}</b></div>`).join('')}</div>`;
    html += `<div class="card"><div class="card-head"><h3>精度与等级</h3>${levelBadge(m.level)}</div>
      ${acc.map(([k, v]) => `<div class="metric-row"><span>${k}</span><b>${v}</b></div>`).join('')}</div>`;

    if (isEns) {
      html += `<div class="card"><div class="card-head"><h3>集合统计</h3><span class="muted">${m.members || 0} 个情景</span></div>
        <div class="effect-bar">
          <div class="effect"><div class="k">中位洪峰</div><div class="v">${fmt(m.peak_median)}</div></div>
          <div class="effect"><div class="k">超警概率</div><div class="v">${Math.round((m.p_warn || 0) * 100)}%</div></div>
          <div class="effect"><div class="k">超保概率</div><div class="v">${Math.round((m.p_guar || 0) * 100)}%</div></div>
        </div>
        <div class="metric-row" style="margin-top:10px"><span>洪峰 P10–P90</span><b>${fmt(m.peak_p10)} – ${fmt(m.peak_p90)}</b></div>
        <div class="metric-row"><span>区间范围</span><b>${fmt(m.peak_min)} – ${fmt(m.peak_max)}</b></div>
      </div>`;
      html += '</div>';
      const sc = m.scenario_peaks || [];
      if (sc.length) {
        html += `<div class="card"><div class="card-head"><h3>情景洪峰</h3><span class="muted">降雨缩放 × 时移</span></div>
          <div class="table-wrap compact"><table><thead><tr>
          <th>情景</th><th>缩放</th><th>时移(段)</th><th>洪峰(m³/s)</th><th>等级</th>
          </tr></thead><tbody>${sc.map((x) => `<tr><td>${esc(x.code)}</td><td>${x.scale}</td><td>${x.shift}</td>
          <td class="num">${fmt(x.peak)}</td><td>${levelBadge(x.level)}</td></tr>`).join('')}</tbody></table></div></div>`;
      }
    } else if (corr.enabled) {
      const effect = corr.effect || {};
      const delta = effect.delta || {};
      html += `<div class="card"><div class="card-head"><h3>实时校正</h3><span class="badge info">同化 ${corr.window} 段</span></div>
        <div class="effect-bar">
          <div class="effect"><div class="k">状态更新系数</div><div class="v">${fmt(corr.factor, 3)}</div></div>
          <div class="effect"><div class="k">DC 增益</div><div class="v">${delta.DC_gain === undefined ? '—' : (delta.DC_gain >= 0 ? '+' : '') + fmt(delta.DC_gain, 4)}</div></div>
          <div class="effect"><div class="k">RMSE 降幅</div><div class="v">${fmt(delta.RMSE_reduction_pct, 1)}%</div></div>
        </div>
        <div class="metric-row" style="margin-top:10px"><span>校正前 DC</span><b>${fmt((effect.without_correction || {}).DC, 3)}</b></div>
        <div class="metric-row"><span>校正后 DC</span><b>${fmt((effect.with_correction || {}).DC, 3)}</b></div>
        <div class="metric-row"><span>作用时段</span><b>第 0–${corr.window - 1} 段，起报时固化</b></div>
      </div>`;
    } else {
      html += `<div class="card"><div class="card-head"><h3>实时校正</h3></div>
        <div class="empty" style="padding:28px 8px">未启用实时校正<br><span class="muted">起报时勾选「启用实时校正」可同化实测流量</span></div></div>`;
    }
    html += '</div>';
    $('#runDetail').innerHTML = html;
  }

  async function compareSelected() {
    if (!state.compare.size) {
      toast('请先在预报列表中勾选要对比的预报', true);
      return;
    }
    try {
      const ids = [...state.compare].join(',');
      const data = await api(`/api/forecasts/compare?ids=${ids}`);
      const steps = data.observed.map((o, i) => ({
        ...o,
        q_corr: data.runs[0].steps[i] ? data.runs[0].steps[i].q_corr : null,
      }));
      const series = data.runs.map((r, i) => ({
        label: r.label, color: COLORS[i % COLORS.length], steps: r.steps, dash: r.kind === 'ensemble',
      }));
      $('#chartTitle').textContent = `预报对比 · ${data.dataset.code}（${data.runs.length} 场）`;
      $('#chartLegend').innerHTML = legendHTML([
        { type: 'obs', label: '实测流量' },
        ...data.runs.map((r, i) => ({ type: 'line', label: r.label, color: COLORS[i % COLORS.length] })),
      ]);
      $('#chartHost').innerHTML = chartSVG(series, data.observed, data.thresholds, false);
      $('#runDetail').innerHTML = `<div class="card"><div class="card-head"><h3>对比结果</h3></div>
        <div class="table-wrap"><table><thead><tr><th>预报</th><th>类型</th><th>洪峰</th><th>等级</th><th>DC</th><th>校正</th></tr></thead>
        <tbody>${data.runs.map((r) => `<tr><td>${esc(r.label)}</td>
        <td>${r.kind === 'ensemble' ? '集合' : '单场'}</td><td class="num">${fmt(r.peak)}</td>
        <td>${levelBadge(r.level)}</td><td class="num">${fmt(r.DC, 3)}</td>
        <td>${r.correction_enabled ? '已启用' : '—'}</td></tr>`).join('')}</tbody></table></div></div>`;
      $('#chartCard').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } catch (err) {
      toast(err.message, true);
    }
  }

  /* ---------------- 弹窗 ---------------- */
  function openModal(title, html) {
    $('#modalTitle').textContent = title;
    $('#modalBody').innerHTML = html;
    $('#modal').classList.remove('hidden');
  }

  function closeModal() {
    $('#modal').classList.add('hidden');
    $('#modalBody').innerHTML = '';
  }

  async function openQc(id) {
    try {
      const data = await api(`/api/datasets/${id}?flagged_only=true`);
      const qc = data.qc_summary || {};
      const byType = qc.by_type || {};
      const items = data.observations || [];
      const html = `
        <div class="effect-bar">
          <div class="effect"><div class="k">总问题数</div><div class="v">${qc.issues_total || 0}</div></div>
          <div class="effect"><div class="k">缺测</div><div class="v">${byType['缺测'] || 0}</div></div>
          <div class="effect"><div class="k">负值</div><div class="v">${byType['负值'] || 0}</div></div>
          <div class="effect"><div class="k">越界 / 乱序</div><div class="v">${(byType['越界'] || 0)} / ${(byType['乱序'] || 0)}</div></div>
        </div>
        <h4>可疑时段与处置</h4>
        ${items.length ? `<div class="table-wrap"><table><thead><tr>
          <th>时段</th><th>时间</th><th>列</th><th>问题</th><th>原值</th><th>处置</th>
          </tr></thead><tbody>${items.flatMap((o) => (o.flags || []).map((f) => `<tr>
            <td>${o.step}</td><td>${esc(o.time)}</td><td>${esc(f.column)}</td>
            <td><span class="badge ${f.issue === '越界' ? 'warn' : 'gray'}">${esc(f.issue)}</span></td>
            <td class="num">${f.value === null ? '—' : esc(f.value)}</td><td>${esc(f.action)}</td>
          </tr>`)).join('')}</tbody></table></div>` : '<div class="verify ok"><span class="big">✓</span><div>全部时段通过缺测、负值、越界与乱序检查。</div></div>'}
        <h4>入库信息</h4>
        <div class="kv-list">
          <dt>数据集</dt><dd>${esc(data.code)} · ${esc(data.name)}</dd>
          <dt>时段数</dt><dd>${data.n_steps}</dd>
          <dt>时间范围</dt><dd>${esc((qc.time_range || []).join(' ~ '))}</dd>
          <dt>面雨量合计</dt><dd>${fmt(qc.p_total)} mm</dd>
          <dt>实测洪峰</dt><dd>${fmt(qc.peak_obs)} m³/s</dd>
          <dt>初始状态</dt><dd>${esc(JSON.stringify(data.initial_state))}</dd>
        </div>`;
      openModal(`质控明细 · ${data.code}`, html);
    } catch (err) {
      toast(err.message, true);
    }
  }

  function openSchemeParams(scheme) {
    const p = scheme.params || {};
    const html = `<div class="kv-list" style="margin-bottom:14px">
        <dt>方案</dt><dd>${esc(scheme.name)} v${scheme.version}</dd>
        <dt>来源</dt><dd>${esc(scheme.source)}</dd>
        <dt>状态</dt><dd>${scheme.is_active ? '当前方案' : '历史/备用'}</dd>
        <dt>备注</dt><dd>${esc(scheme.notes || '—')}</dd>
      </div>
      <div class="param-grid">${PARAMS.map(([k, label, unit]) => `
        <div class="param-chip">${k} · ${label}<b>${fmt(p[k], 4)} ${unit === '-' ? '' : unit}</b></div>`).join('')}</div>`;
    openModal('方案参数', html);
  }

  function openSchemeForm(scheme) {
    const isEdit = Boolean(scheme);
    const base = (scheme && scheme.params) || ((state.info && state.info.active_scheme) || {}).params || {};
    const html = `<form id="schemeForm">
      <div class="forecast-form" style="align-items:flex-end">
        <label class="grow">方案名称<input type="text" name="name" required value="${esc(isEdit ? scheme.name : '')}" ${isEdit ? 'disabled' : ''} placeholder="例如：汛前复核方案"></label>
        ${isEdit ? '' : '<label class="checkline" style="padding-bottom:10px"><input type="checkbox" name="activate"> 创建后立即激活</label>'}
        <label class="grow">备注<input type="text" name="notes" value="${esc(isEdit ? scheme.notes : '')}" placeholder="可选"></label>
      </div>
      <h4>模型参数（16 个）</h4>
      <div class="param-grid">${PARAMS.map(([k, label, unit]) => `
        <label class="param-chip">${k} · ${label}${unit === '-' ? '' : `（${unit}）`}
          <input type="number" step="any" name="${k}" required value="${base[k] !== undefined ? base[k] : ''}" style="width:100%;margin-top:4px">
        </label>`).join('')}</div>
      <div class="form-actions" style="margin-top:18px;justify-content:flex-end">
        <button type="button" class="btn ghost" data-act="modal-close">取消</button>
        <button type="submit" class="btn">${isEdit ? '保存为新版本' : '创建方案'}</button>
      </div>
    </form>`;
    openModal(isEdit ? '修改方案（生成新版本）' : '新建方案', html);
    const form = $('#schemeForm');
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const params = {};
      PARAMS.forEach(([k]) => { params[k] = parseFloat(form.elements[k].value); });
      if (Object.values(params).some((v) => !Number.isFinite(v))) {
        toast('请填写全部 16 个参数', true);
        return;
      }
      try {
        if (isEdit) {
          await api(`/api/schemes/${scheme.id}`, {
            method: 'PUT',
            body: JSON.stringify({ params, notes: form.elements.notes.value }),
          });
          toast('已生成新版本');
        } else {
          await api('/api/schemes', {
            method: 'POST',
            body: JSON.stringify({
              name: form.elements.name.value.trim(),
              params,
              notes: form.elements.notes.value,
              activate: form.elements.activate.checked,
            }),
          });
          toast('方案已创建');
        }
        closeModal();
        await loadAll();
      } catch (err) {
        toast(err.message, true);
      }
    });
  }

  async function openReplay(id) {
    try {
      const data = await api(`/api/forecasts/${id}/replay`);
      const v = data.verification;
      const snap = data.snapshot || {};
      const html = `
        <div class="verify ${v.verified ? 'ok' : 'fail'}">
          <span class="big">${v.verified ? '✓' : '!'}</span>
          <div><b>${v.verified ? '回放校验通过' : '回放校验未通过'}</b><br>
          输入指纹 ${v.hash_match ? '一致' : '不一致'}；洪峰 ${v.peak_match ? '一致' : '不一致'}
          （记录 ${v.recorded_peak} / 重算 ${v.recomputed_peak} m³/s）</div>
        </div>
        <h4>输入快照</h4>
        <div class="kv-list">
          <dt>数据集</dt><dd>${esc(snap.dataset ? snap.dataset.code : '—')} · ${esc(snap.dataset ? snap.dataset.name : '')}</dd>
          <dt>参数方案</dt><dd>${esc(snap.param_set ? snap.param_set.name : '—')} v${snap.param_set ? snap.param_set.version : '—'}</dd>
          <dt>引擎</dt><dd>${esc(snap.engine ? snap.engine.model : '—')} · Δt ${snap.engine ? snap.engine.dt_hours : '—'} h</dd>
          <dt>校正设置</dt><dd>${v.correction_enabled ? `启用，同化 ${v.correction_window} 段` : '未启用'}</dd>
          <dt>序列长度</dt><dd>${(snap.series || []).length} 段</dd>
          <dt>输入指纹</dt><dd><span class="code">${esc(v.series_hash)}</span></dd>
        </div>
        <h4>参数版本快照</h4>
        <div class="param-grid">${PARAMS.map(([k]) => `<div class="param-chip">${k}<b>${fmt(snap.param_set && snap.param_set.params ? snap.param_set.params[k] : null, 4)}</b></div>`).join('')}</div>
        ${v.member_peaks ? `<h4>集合成员洪峰</h4><div class="code">${v.member_peaks.map((p) => fmt(p)).join(' · ')}</div>` : ''}
        <h4>操作留痕</h4>
        <ul class="audit-list">${(data.audit_logs || []).map((a) => `
          <li><span class="audit-time">${esc(a.ts)}</span><b>${esc(a.action)}</b>
          <span class="muted">${esc(a.object_type)} #${esc(a.object_id)} · ${esc(a.actor)}</span></li>`).join('')}</ul>`;
      openModal(`回放校验 · 预报 #${id}`, html);
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function openProduct(id) {
    try {
      const p = await api(`/api/forecasts/${id}/product`);
      const r = p.result || {};
      const alerts = p.alerts || [];
      const steps = (p.steps || []).slice(0, 8);
      const html = `
        <div class="verify ok"><span class="big">✓</span>
          <div><b>预报产品 ${esc(p.product_no)}</b><br>
          状态：${esc(p.status_label)} · 签发人 ${esc(p.issued_by)} · 签发时间 ${esc(p.issued_at)}
          ${p.published_at ? `· 发布人 ${esc(p.published_by)} · 发布时间 ${esc(p.published_at)}` : '· 尚未发布'}</div></div>
        <h4>产品要素（结果 + 签发人 + 时间）</h4>
        <div class="kv-list">
          <dt>产品编号</dt><dd><span class="code">${esc(p.product_no)}</span></dd>
          <dt>数据集</dt><dd>${esc(p.dataset.code)} · ${esc(p.dataset.name)}</dd>
          <dt>参数方案</dt><dd>${esc(p.scheme.name)} v${p.scheme.version}</dd>
          <dt>起报方式</dt><dd>${p.kind === 'ensemble' ? '集合预报' : '单场预报'} · ${p.mode === 'scheduled' ? '定时起报' : '手动起报'}</dd>
          <dt>预报洪峰</dt><dd>${fmt(r.peak)} m³/s（${esc(r.peak_time || '—')}）</dd>
          <dt>等级 / 水位</dt><dd>${esc(r.level || '—')} · ${fmt(r.Z, 2)} m</dd>
          <dt>DC / RMSE</dt><dd>${fmt(r.DC, 3)} / ${fmt(r.RMSE, 2)} m³/s</dd>
          <dt>签发备注</dt><dd>${esc(p.issue_note || '—')}</dd>
          <dt>输入指纹</dt><dd><span class="code">${esc(p.input_hash)}</span></dd>
        </div>
        <h4>关联预警</h4>
        ${alerts.length ? `<div class="table-wrap"><table><thead><tr>
          <th>等级</th><th>洪峰</th><th>消息</th><th>通道</th><th>发布状态</th></tr></thead><tbody>
          ${alerts.map((a) => `<tr><td>${levelBadge(a.level)}</td><td class="num">${fmt(a.peak)}</td>
            <td class="wrap">${esc(a.message)}</td><td>${esc(a.channel)} · ${esc(a.delivery)}</td>
            <td>${a.published ? '<span class="badge normal">已发布</span>' : '<span class="badge warn">待发布</span>'}</td></tr>`).join('')}
          </tbody></table></div>` : '<div class="muted">本次预报洪峰未超警戒，无关联预警。</div>'}
        <h4>过程线（前 8 段）</h4>
        <div class="table-wrap"><table><thead><tr>
          <th>时段</th><th>时间</th><th>面雨量(mm)</th><th>实测(m³/s)</th><th>预报(m³/s)</th>
          </tr></thead><tbody>${steps.map((s) => `<tr><td>${s.step}</td><td>${esc(s.time)}</td>
            <td class="num">${fmt(s.p, 2)}</td><td class="num">${fmt(s.q_obs)}</td><td class="num">${fmt(s.q_corr)}</td></tr>`).join('')}
          </tbody></table></div>`;
      openModal(`预报产品 · 预报 #${id}`, html);
    } catch (err) {
      toast(err.message, true);
    }
  }

  /* ---------------- 动作 ---------------- */
  async function submitForecast(event) {
    event.preventDefault();
    const body = {
      dataset_id: Number($('#fDataset').value),
      scheme_id: $('#fScheme').value ? Number($('#fScheme').value) : null,
      correction_enabled: $('#fCorrection').checked,
      correction_window: Number($('#fWindow').value || 0),
      note: $('#fNote').value,
      operator: 'web',
    };
    try {
      const run = await api('/api/forecasts', { method: 'POST', body: JSON.stringify(body) });
      toast(`起报完成 #${run.id} · 洪峰 ${fmt(run.peak)} m³/s · ${run.level}`);
      await loadAll();
      await showRun(run.id);
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function submitEnsemble() {
    const body = {
      dataset_id: Number($('#fDataset').value),
      scheme_id: $('#fScheme').value ? Number($('#fScheme').value) : null,
      correction_enabled: $('#fCorrection').checked,
      correction_window: Number($('#fWindow').value || 0),
      note: $('#fNote').value || 'Web 集合预报',
      operator: 'web',
    };
    try {
      const run = await api('/api/forecasts/ensemble', { method: 'POST', body: JSON.stringify(body) });
      toast(`集合预报完成 #${run.id} · 超警概率 ${Math.round((run.metrics.p_warn || 0) * 100)}%`);
      await loadAll();
      await showRun(run.id);
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function runSchedulerNow() {
    try {
      const data = await api('/api/system/scheduler/run-now', { method: 'POST' });
      toast(`定时起报已执行 #${data.run.id} · 洪峰 ${fmt(data.run.peak)} m³/s`);
      await loadAll();
      await showRun(data.run.id);
      setView('forecast');
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function deleteDataset(id) {
    if (!window.confirm('确认删除该数据集？已被预报引用时会被拒绝。')) return;
    try {
      await api(`/api/datasets/${id}`, { method: 'DELETE' });
      toast('数据集已删除');
      await loadAll();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function deleteScheme(id) {
    if (!window.confirm('确认删除该方案版本？')) return;
    try {
      await api(`/api/schemes/${id}`, { method: 'DELETE' });
      toast('方案已删除');
      await loadAll();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function activateScheme(id) {
    try {
      const s = await api(`/api/schemes/${id}/activate`, { method: 'POST' });
      toast(`已切换到 ${s.name} v${s.version}`);
      await loadAll();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function ackAlert(id) {
    try {
      await api(`/api/alerts/${id}/ack`, {
        method: 'POST', body: JSON.stringify({ actor: 'web 值班员' }),
      });
      toast('预警已确认');
      await loadAll();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function ackQcAlert(id) {
    try {
      await api(`/api/qc-alerts/${id}/ack`, {
        method: 'POST', body: JSON.stringify({ actor: 'web 值班员' }),
      });
      toast('质控告警已确认');
      await loadAll();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function qcPatrolNow() {
    try {
      const data = await api('/api/system/qc-patrol/run-now', { method: 'POST' });
      toast(`质控巡检完成：扫描 ${data.scanned} 个数据集，新增告警 ${data.created_count} 条`);
      await loadAll();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function issueRun(id) {
    const actor = window.prompt('签发人（值班长）', '值班长');
    if (actor === null) return;
    if (!actor.trim()) {
      toast('签发人不能为空', true);
      return;
    }
    try {
      const run = await api(`/api/forecasts/${id}/issue`, {
        method: 'POST', body: JSON.stringify({ actor: actor.trim(), note: '' }),
      });
      toast(`已签发 #${run.id} · 产品编号 ${run.product_no}`);
      await loadAll();
      await showRun(run.id);
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function publishRun(id) {
    try {
      const run = await api(`/api/forecasts/${id}/publish`, {
        method: 'POST', body: JSON.stringify({ actor: '值班长' }),
      });
      toast(`已发布 #${run.id} · 签发发布留痕完成`);
      await loadAll();
      await showRun(run.id);
      setView('forecast');
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function ingestGolden() {
    try {
      const data = await api('/api/datasets/ingest-golden', {
        method: 'POST', body: JSON.stringify({ operator: 'web' }),
      });
      toast(`导入完成：新增 ${data.created.length}，跳过 ${data.skipped.length}`);
      await loadAll();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function uploadDataset(file) {
    const form = new FormData();
    form.append('file', file);
    form.append('actor', 'web');
    try {
      const ds = await api('/api/datasets', { method: 'POST', body: form });
      toast(`已入库 ${ds.code} · ${ds.n_steps} 段 · 问题 ${ds.qc_summary.issues_total} 处`);
      await loadAll();
    } catch (err) {
      toast(err.message, true);
    }
  }

  /* ---------------- 事件绑定 ---------------- */
  function bindEvents() {
    $$('#nav .nav-item').forEach((btn) => {
      btn.addEventListener('click', () => setView(btn.dataset.view));
    });

    document.addEventListener('click', async (event) => {
      const el = event.target.closest('[data-act]');
      if (!el) return;
      const act = el.dataset.act;
      const id = el.dataset.id ? Number(el.dataset.id) : null;
      switch (act) {
        case 'refresh': await loadAll(); break;
        case 'run-now': await runSchedulerNow(); break;
        case 'ingest-golden': await ingestGolden(); break;
        case 'upload-dataset': $('#uploadInput').click(); break;
        case 'dataset-delete': await deleteDataset(id); break;
        case 'scheme-new': openSchemeForm(null); break;
        case 'scheme-edit': {
          const scheme = state.schemes.find((s) => s.id === id);
          if (scheme) openSchemeForm(scheme);
          break;
        }
        case 'scheme-activate': await activateScheme(id); break;
        case 'scheme-delete': await deleteScheme(id); break;
        case 'scheme-params': {
          const scheme = state.schemes.find((s) => s.id === id);
          if (scheme) openSchemeParams(scheme);
          break;
        }
        case 'qc': await openQc(id); break;
        case 'qc-patrol': await qcPatrolNow(); break;
        case 'open-run': await showRun(id); break;
        case 'compare': await compareSelected(); break;
        case 'replay': await openReplay(id); break;
        case 'issue': await issueRun(id); break;
        case 'publish': await publishRun(id); break;
        case 'product': await openProduct(id); break;
        case 'alert-ack': await ackAlert(id); break;
        case 'qc-ack': await ackQcAlert(id); break;
        case 'modal-close': closeModal(); break;
        case 'toggle-compare': {
          if (el.checked) state.compare.add(id); else state.compare.delete(id);
          renderRuns();
          break;
        }
        default: break;
      }
    });

    $('#forecastForm').addEventListener('submit', submitForecast);
    $('#fCorrection').addEventListener('change', (e) => {
      $('#fWindow').disabled = !e.target.checked;
    });
    $('#fWindow').disabled = !$('#fCorrection').checked;

    $('#uploadInput').addEventListener('change', async (e) => {
      const file = e.target.files && e.target.files[0];
      if (file) await uploadDataset(file);
      e.target.value = '';
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') closeModal();
    });
  }

  async function boot() {
    bindEvents();
    setView('overview');
    try {
      await loadAll(false);
    } catch (err) {
      toast(`初始化失败：${err.message}`, true);
    }
  }

  boot();
})();
