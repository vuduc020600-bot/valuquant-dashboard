(function () {
  const LS_OPEN = "vq_real_open_v1";
  const LS_CLOSED = "vq_real_closed_v1";
  let OPEN = [], CLOSED = [];
  let modalState = null, closeId = null;

  function loadStore() {
    try { OPEN = JSON.parse(localStorage.getItem(LS_OPEN) || "[]"); } catch { OPEN = []; }
    try { CLOSED = JSON.parse(localStorage.getItem(LS_CLOSED) || "[]"); } catch { CLOSED = []; }
  }
  function saveStore() {
    localStorage.setItem(LS_OPEN, JSON.stringify(OPEN));
    localStorage.setItem(LS_CLOSED, JSON.stringify(CLOSED));
  }

  // Tạo DOM cho Tab Sổ Lệnh Thật & 2 Modal theo đúng style VALUQUANT
  function ensureDOM() {
    if (document.getElementById("rtModal")) return;
    const modalsHtml = `
      <div id="rtModal" class="hidden fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
        <div class="panel panel-highlight max-w-md w-full p-6 space-y-4">
          <div class="flex justify-between items-start border-b border-white/[0.08] pb-3">
            <div><h3 id="rtMTitle" class="text-base font-bold text-white"></h3><p id="rtMSub" class="text-xs text-slate-400 mt-0.5"></p></div>
            <button onclick="RealTrades.closeModal()" class="text-slate-400 hover:text-white text-xl">&times;</button>
          </div>
          <div class="bg-[#080d17] border border-sky-500/30 rounded-xl p-3 text-xs space-y-1.5 font-mono-num">
            <div class="flex justify-between"><span class="text-slate-400 font-sans">Giá tín hiệu gốc:</span><b id="rtMSigPx" class="text-sky-300"></b></div>
            <div class="flex justify-between pt-1.5 border-t border-white/[0.06]"><span class="text-amber-300 font-sans font-medium">Giá báo Thoát (+<span id="rtMTgtLbl">10</span>% gốc):</span><b id="rtMExitPx" class="text-emerald-400 text-sm"></b></div>
          </div>
          <div class="grid grid-cols-2 gap-3 text-xs">
            <div><label class="block text-[11px] text-slate-400 mb-1">Số CP thật</label><input id="rtMShares" type="number" step="100" min="1" oninput="RealTrades.calcModal()" class="w-full bg-[#080c14] border border-white/[0.15] rounded-xl px-3 py-2 font-mono-num font-bold text-white"></div>
            <div><label class="block text-[11px] text-slate-400 mb-1">Giá mua thật (VNĐ)</label><input id="rtMRealPx" type="number" step="50" min="100" oninput="RealTrades.calcModal()" class="w-full bg-[#080c14] border border-white/[0.15] rounded-xl px-3 py-2 font-mono-num font-bold text-emerald-300"></div>
            <div><label class="block text-[11px] text-slate-400 mb-1">Target (% theo giá gốc)</label>
              <select id="rtMTgt" onchange="RealTrades.calcModal()" class="w-full bg-[#080c14] border border-white/[0.15] rounded-xl px-3 py-2 font-mono-num font-bold text-emerald-300">
                <option value="10">10%</option><option value="20">20%</option><option value="30">30%</option>
              </select>
            </div>
            <div><label class="block text-[11px] text-slate-400 mb-1">Số phiên theo dõi (Sửa được)</label><input id="rtMDays" type="number" min="1" max="500" class="w-full bg-[#080c14] border border-white/[0.15] rounded-xl px-3 py-2 font-mono-num font-bold text-amber-300"></div>
          </div>
          <div class="flex justify-between text-xs bg-white/[0.03] px-3 py-2 rounded-xl border border-white/[0.06]">
            <span class="text-slate-400">Vốn giải ngân thật:</span><b id="rtMCap" class="font-mono-num text-white"></b>
          </div>
          <div class="flex gap-2">
            <button onclick="RealTrades.saveModal()" class="flex-1 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs">Lưu Sổ Lệnh Thật</button>
            <button onclick="RealTrades.closeModal()" class="px-4 py-2.5 rounded-xl bg-white/[0.06] text-slate-300 text-xs">Hủy</button>
          </div>
        </div>
      </div>

      <div id="rtCloseModal" class="hidden fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
        <div class="panel max-w-md w-full p-6 space-y-4">
          <div class="flex justify-between items-center border-b border-white/[0.08] pb-3">
            <h3 class="text-sm font-bold text-white">Chốt / Đóng Lệnh Thật</h3>
            <button onclick="document.getElementById('rtCloseModal').classList.add('hidden')" class="text-slate-400 hover:text-white text-xl">&times;</button>
          </div>
          <div id="rtCloseInfo" class="text-xs text-slate-300 bg-white/[0.03] p-3 rounded-xl border border-white/[0.06]"></div>
          <div class="grid grid-cols-2 gap-3 text-xs">
            <div><label class="block text-[11px] text-slate-400 mb-1">Giá bán thực tế</label><input id="rtSellPx" type="number" step="50" class="w-full bg-[#080c14] border border-white/[0.15] rounded-xl px-3 py-2 font-mono-num font-bold text-emerald-300"></div>
            <div><label class="block text-[11px] text-slate-400 mb-1">Lý do thoát</label>
              <select id="rtSellReason" class="w-full bg-[#080c14] border border-white/[0.15] rounded-xl px-3 py-2 text-white">
                <option value="Đạt Target tín hiệu">Đạt Target tín hiệu</option>
                <option value="Hết hạn theo dõi">Hết hạn theo dõi</option>
                <option value="Chốt chủ động / Cắt lỗ">Chốt chủ động / Cắt lỗ</option>
              </select>
            </div>
          </div>
          <div class="flex gap-2">
            <button onclick="RealTrades.confirmClose()" class="flex-1 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs">Xác nhận Chốt</button>
            <button onclick="document.getElementById('rtCloseModal').classList.add('hidden')" class="px-4 py-2.5 rounded-xl bg-white/[0.06] text-slate-300 text-xs">Hủy</button>
          </div>
        </div>
      </div>`;
    document.body.insertAdjacentHTML("beforeend", modalsHtml);
  }

  // Tính toán trạng thái lệnh thật dựa trên DATA_STORE thật từ GitHub
  function evalTrade(rt) {
    const stock = DATA_STORE[rt.ticker];
    const currPx = stock ? stock.current.close : rt.realPx;
    const exitPx = Math.round(rt.sigPx * (1 + rt.tgt / 100)); // Mốc thoát theo GIÁ TÍN HIỆU GỐC!

    let held = rt.heldInit || 0, maxHigh = currPx, hitDate = null;
    if (stock && stock.history.length) {
      const hist = stock.history;
      let idx = hist.findIndex(b => b.date >= rt.sigDate);
      if (idx >= 0) {
        held = (hist.length - 1) - idx;
        for (let j = idx + 1; j < hist.length; j++) {
          if (hist[j].high > maxHigh) maxHigh = hist[j].high;
          if (!hitDate && hist[j].high >= exitPx) hitDate = hist[j].date;
        }
      }
    }

    const hitTarget = (currPx >= exitPx) || (hitDate !== null);
    const expired = held >= rt.maxDays;
    const cap = rt.shares * rt.realPx;
    const pnl = (currPx - rt.realPx) * rt.shares;
    const pnlPct = cap > 0 ? (pnl / cap) * 100 : 0;
    const progress = exitPx > rt.sigPx ? ((currPx - rt.sigPx) / (exitPx - rt.sigPx)) * 100 : 0;
    return { currPx, exitPx, held, hitTarget, hitDate, expired, cap, pnl, pnlPct, progress };
  }

  function updateNavBadge() {
    const badge = document.getElementById("navRealBadge");
    if (!badge) return;
    let cnt = 0;
    OPEN.forEach(rt => { const ev = evalTrade(rt); if (ev.hitTarget || ev.expired) cnt++; });
    badge.innerText = cnt;
    badge.classList.toggle("hidden", cnt === 0);
  }

  function renderView() {
    const root = document.getElementById("viewReal");
    if (!root) return;
    let totCap = 0, totPnl = 0, alerts = [];
    const openRows = OPEN.map(rt => {
      const ev = evalTrade(rt);
      totCap += ev.cap; totPnl += ev.pnl;
      if (ev.hitTarget || ev.expired) alerts.push({ rt, ev });
      const barW = Math.min(100, Math.max(0, ev.progress));
      const badge = ev.hitTarget
        ? `<span class="px-2 py-0.5 rounded bg-emerald-500 text-slate-950 text-[10px] font-bold animate-pulse">🔔 ĐẠT TARGET ${ev.hitDate ? '('+ev.hitDate+')' : ''}</span>`
        : (ev.expired ? `<span class="px-2 py-0.5 rounded bg-amber-500 text-slate-950 text-[10px] font-bold">⏰ HẾT HẠN</span>`
        : `<span class="px-2 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/30 text-[10px] font-bold">ĐANG THEO DÕI</span>`);

      return `<tr class="hover:bg-white/[0.03] ${ev.hitTarget ? 'bg-emerald-500/[0.06]' : ''}">
        <td class="py-3 px-2.5 font-sans"><b class="text-white text-xs">${rt.ticker}</b> • <span class="text-slate-300">${rt.stratName}</span><div class="text-[10px] text-slate-500 font-mono-num mt-0.5">Tín hiệu: ${rt.sigDate} • Khớp thật: ${rt.realDate}</div></td>
        <td class="py-3 px-2.5"><b class="text-white">${rt.shares.toLocaleString('vi-VN')}</b><div class="text-[11px] text-slate-400">@ ${rt.realPx.toLocaleString('vi-VN')}</div></td>
        <td class="py-3 px-2.5"><b class="text-white">${ev.currPx.toLocaleString('vi-VN')}</b><div class="text-[11px] font-bold ${ev.pnl>=0?'text-emerald-400':'text-rose-400'}">${ev.pnl>=0?'+':''}${(ev.pnl/1e6).toFixed(2)}tr (${ev.pnlPct>=0?'+':''}${ev.pnlPct.toFixed(1)}%)</div></td>
        <td class="py-3 px-2.5 min-w-[190px]"><div class="flex justify-between text-[11px] mb-1"><span class="text-slate-400">Gốc ${rt.sigPx.toLocaleString('vi-VN')}</span><b class="text-emerald-300">${ev.exitPx.toLocaleString('vi-VN')} (+${rt.tgt}%)</b></div><div class="h-1.5 bg-white/[0.07] rounded-full overflow-hidden"><div class="h-full ${ev.hitTarget?'bg-emerald-400':'bg-sky-400'}" style="width:${barW}%"></div></div></td>
        <td class="py-3 px-2.5"><span class="${ev.expired?'text-amber-300 font-bold':'text-slate-200'}">${ev.held}/${rt.maxDays}p</span> <button onclick="RealTrades.openEdit('${rt.id}')" class="ml-1 px-1.5 py-0.5 rounded bg-white/[0.07] hover:bg-sky-500/20 text-sky-300 text-[10px]">✎ Sửa</button></td>
        <td class="py-3 px-2.5">${badge}</td>
        <td class="py-3 px-2.5 text-right whitespace-nowrap"><button onclick="RealTrades.openClose('${rt.id}')" class="px-2.5 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/35 border border-emerald-500/40 text-emerald-300 text-[11px] font-bold mr-1">Chốt</button><button onclick="RealTrades.delOpen('${rt.id}')" class="px-2 py-1 rounded-lg bg-white/[0.04] hover:bg-rose-500/20 text-slate-400 hover:text-rose-300 text-[11px]">Xóa</button></td>
      </tr>`;
    }).join("");

    let sumClosed = 0;
    const closedRows = CLOSED.map(c => {
      const pnl = (c.sellPx - c.realPx) * c.shares, pct = ((c.sellPx - c.realPx) / c.realPx) * 100;
      sumClosed += pnl;
      return `<tr class="hover:bg-white/[0.03]"><td class="py-2.5 px-3 font-sans"><b class="text-white">${c.ticker}</b> • <span class="text-slate-400">${c.stratName}</span></td><td class="py-2.5 px-3 text-slate-300">${c.realDate} &rarr; ${c.closeDate}</td><td class="py-2.5 px-3 text-white">${c.shares.toLocaleString('vi-VN')}</td><td class="py-2.5 px-3">${c.realPx.toLocaleString('vi-VN')} &rarr; <b class="text-white">${c.sellPx.toLocaleString('vi-VN')}</b></td><td class="py-2.5 px-3 font-bold ${pnl>=0?'text-emerald-400':'text-rose-400'}">${pnl>=0?'+':''}${(pnl/1e6).toFixed(2)}tr (${pct>=0?'+':''}${pct.toFixed(1)}%)</td><td class="py-2.5 px-3 text-right text-sky-300">${c.reason} <button onclick="RealTrades.delClosed('${c.id}')" class="ml-2 text-slate-500 hover:text-rose-400">&times;</button></td></tr>`;
    }).join("");

    const alertHtml = alerts.length ? `<section class="panel p-4 border-rose-500/40 bg-gradient-to-r from-rose-500/[0.07] via-[#0c121e] to-amber-500/[0.05] space-y-3">
      <div class="flex items-center gap-2"><span class="w-2.5 h-2.5 rounded-full bg-rose-500 animate-ping"></span><b class="text-sm text-white">Cảnh Báo Thoát Lệnh Thật (${alerts.length} lệnh cần xử lý)</b></div>
      <div class="grid grid-cols-1 md:grid-cols-3 gap-3">${alerts.map(({rt,ev}) => `<div class="bg-[#09121e] border ${ev.hitTarget?'border-emerald-500/50':'border-amber-500/50'} rounded-xl p-3 flex justify-between items-center gap-2"><div><b class="text-white">${rt.ticker}</b> <span class="text-xs ${ev.hitTarget?'text-emerald-300':'text-amber-300'} font-semibold">${ev.hitTarget?`Đạt Target +${rt.tgt}% gốc!`:`Hết ${rt.maxDays}p theo dõi!`}</span><div class="text-[11px] font-mono-num text-slate-400 mt-0.5">Giá: ${ev.currPx.toLocaleString('vi-VN')} (Mốc ${ev.exitPx.toLocaleString('vi-VN')})</div></div><button onclick="RealTrades.openClose('${rt.id}')" class="px-2.5 py-1 rounded-lg bg-emerald-500 text-slate-950 font-bold text-xs">Chốt</button></div>`).join("")}</div>
    </section>` : '';

    root.innerHTML = `${alertHtml}
      <section class="grid grid-cols-2 xl:grid-cols-4 gap-4">
        <div class="panel p-4"><span class="text-xs text-slate-400">Tổng Vốn Đang Giữ</span><div class="text-2xl font-bold text-white font-mono-num mt-1">${(totCap/1e6).toFixed(1)} tr đ</div><p class="text-xs text-slate-500 mt-1">${OPEN.length} lệnh mở</p></div>
        <div class="panel p-4"><span class="text-xs text-slate-400">Lãi/Lỗ Tạm Tính Thật</span><div class="text-2xl font-bold font-mono-num mt-1 ${totPnl>=0?'text-emerald-400':'text-rose-400'}">${totPnl>=0?'+':''}${(totPnl/1e6).toFixed(2)} tr</div><p class="text-xs text-slate-500 mt-1 font-mono-num">${totCap?((totPnl/totCap)*100).toFixed(2):0}% trên vốn</p></div>
        <div class="panel p-4"><span class="text-xs text-slate-400">Lệnh Cần Thoát Ngay</span><div class="text-2xl font-bold text-amber-300 font-mono-num mt-1">${alerts.length} lệnh</div><p class="text-xs text-slate-500 mt-1">Đạt Target hoặc hết hạn</p></div>
        <div class="panel p-4"><span class="text-xs text-slate-400">Tổng Lãi Đã Chốt</span><div class="text-2xl font-bold text-sky-400 font-mono-num mt-1">${sumClosed>=0?'+':''}${(sumClosed/1e6).toFixed(2)} tr</div><p class="text-xs text-slate-500 mt-1">${CLOSED.length} lệnh đã đóng</p></div>
      </section>
      <section class="panel p-5 overflow-x-auto">
        <div class="flex flex-wrap justify-between items-center gap-2 mb-3">
          <div><h3 class="text-sm font-bold text-white">Danh Sách Lệnh Thật Đang Theo Dõi</h3><p class="text-xs text-slate-400">Cảnh báo thoát tính theo <b>Giá tín hiệu gốc</b> • Số phiên tự tăng mỗi ngày khi cập nhật data</p></div>
          <button onclick="switchMainTab('arena')" class="px-3 py-1.5 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-xs font-semibold">+ Thêm từ Lịch sử lệnh</button>
        </div>
        <table class="w-full text-left border-collapse text-xs font-mono-num"><thead class="border-b border-white/[0.08] text-[10px] text-slate-400 uppercase"><tr><th class="py-2.5 px-2.5">Mã • Chiến lược</th><th class="py-2.5 px-2.5">SL @ Giá thật</th><th class="py-2.5 px-2.5">Hiện tại (Lãi thật)</th><th class="py-2.5 px-2.5">Mục tiêu (+T% giá gốc)</th><th class="py-2.5 px-2.5">Theo dõi</th><th class="py-2.5 px-2.5">Trạng thái</th><th class="py-2.5 px-2.5 text-right">Xử lý</th></tr></thead><tbody class="divide-y divide-white/[0.05]">${openRows || '<tr><td colspan="7" class="py-8 text-center text-slate-500 font-sans">Chưa có lệnh thật nào. Vào Lịch sử lệnh ở tab So Sánh bấm <b>+ Vào lệnh</b> nhé!</td></tr>'}</tbody></table>
      </section>
      <section class="panel p-5 overflow-x-auto">
        <h3 class="text-sm font-bold text-white mb-3">Nhật Ký Lệnh Thật Đã Chốt</h3>
        <table class="w-full text-left border-collapse text-xs font-mono-num"><thead class="border-b border-white/[0.08] text-[10px] text-slate-400 uppercase"><tr><th class="py-2 px-3">Mã • Chiến lược</th><th class="py-2 px-3">Ngày vào &rarr; Bán</th><th class="py-2 px-3">SL</th><th class="py-2 px-3">Mua &rarr; Bán thật</th><th class="py-2 px-3">Lãi thực thu</th><th class="py-2 px-3 text-right">Lý do</th></tr></thead><tbody class="divide-y divide-white/[0.05]">${closedRows || '<tr><td colspan="6" class="py-5 text-center text-slate-500 font-sans">Chưa có lệnh nào đã chốt.</td></tr>'}</tbody></table>
      </section>`;
    updateNavBadge();
  }

  // API công khai cho nút bấm
  window.RealTrades = {
    openNew(ticker, stratId, sigDate, sigPx, held) {
      ensureDOM();
      const st = STRATEGIES.find(s => s.id === stratId);
      const curPx = DATA_STORE[ticker] ? DATA_STORE[ticker].current.close : sigPx;
      modalState = { mode: 'new', ticker, stratId, stratName: st ? st.name : stratId, sigDate, sigPx, held };
      document.getElementById("rtMTitle").innerText = `Vào Lệnh Thật • ${ticker}`;
      document.getElementById("rtMSub").innerText = `${modalState.stratName} • Ngày tín hiệu: ${sigDate}`;
      document.getElementById("rtMSigPx").innerText = sigPx.toLocaleString('vi-VN') + " đ";
      document.getElementById("rtMShares").value = 5000;
      document.getElementById("rtMRealPx").value = curPx;
      document.getElementById("rtMTgt").value = String(appState.targetPct || 10);
      document.getElementById("rtMDays").value = appState.winHorizon || 90;
      this.calcModal();
      document.getElementById("rtModal").classList.remove("hidden");
    },
    openEdit(id) {
      ensureDOM();
      const rt = OPEN.find(x => x.id === id);
      modalState = { mode: 'edit', id, sigPx: rt.sigPx };
      document.getElementById("rtMTitle").innerText = `Sửa Lệnh Thật • ${rt.ticker}`;
      document.getElementById("rtMSub").innerText = `${rt.stratName} • Tín hiệu: ${rt.sigDate}`;
      document.getElementById("rtMSigPx").innerText = rt.sigPx.toLocaleString('vi-VN') + " đ";
      document.getElementById("rtMShares").value = rt.shares;
      document.getElementById("rtMRealPx").value = rt.realPx;
      document.getElementById("rtMTgt").value = String(rt.tgt);
      document.getElementById("rtMDays").value = rt.maxDays;
      this.calcModal();
      document.getElementById("rtModal").classList.remove("hidden");
    },
    calcModal() {
      const sh = +document.getElementById("rtMShares").value || 0;
      const px = +document.getElementById("rtMRealPx").value || 0;
      const tgt = +document.getElementById("rtMTgt").value || 10;
      document.getElementById("rtMTgtLbl").innerText = tgt;
      document.getElementById("rtMExitPx").innerText = Math.round(modalState.sigPx * (1 + tgt / 100)).toLocaleString('vi-VN') + " đ";
      document.getElementById("rtMCap").innerText = (sh * px).toLocaleString('vi-VN') + " đ";
    },
    saveModal() {
      const shares = +document.getElementById("rtMShares").value || 0;
      const realPx = +document.getElementById("rtMRealPx").value || 0;
      const tgt = +document.getElementById("rtMTgt").value || 10;
      const maxDays = +document.getElementById("rtMDays").value || 60;
      if (shares <= 0 || realPx <= 0) return;
      if (modalState.mode === 'new') {
        OPEN.unshift({ id: "RT" + Date.now(), ticker: modalState.ticker, stratId: modalState.stratId, stratName: modalState.stratName, sigDate: modalState.sigDate, sigPx: modalState.sigPx, realDate: new Date().toISOString().slice(0, 10), shares, realPx, tgt, maxDays, heldInit: modalState.held });
      } else {
        const rt = OPEN.find(x => x.id === modalState.id);
        Object.assign(rt, { shares, realPx, tgt, maxDays });
      }
      saveStore(); this.closeModal(); renderView();
      if (appState.mainTab !== 'real') switchMainTab('real');
    },
    closeModal() { document.getElementById("rtModal").classList.add("hidden"); },
    openClose(id) {
      ensureDOM(); closeId = id;
      const rt = OPEN.find(x => x.id === id), ev = evalTrade(rt);
      document.getElementById("rtCloseInfo").innerHTML = `Mã <b class="text-white">${rt.ticker}</b> • ${rt.shares.toLocaleString('vi-VN')} CP • Mua thật: <b>${rt.realPx.toLocaleString('vi-VN')} đ</b>`;
      document.getElementById("rtSellPx").value = ev.currPx;
      document.getElementById("rtSellReason").value = ev.hitTarget ? "Đạt Target tín hiệu" : (ev.expired ? "Hết hạn theo dõi" : "Chốt chủ động / Cắt lỗ");
      document.getElementById("rtCloseModal").classList.remove("hidden");
    },
    confirmClose() {
      const rt = OPEN.find(x => x.id === closeId);
      const sellPx = +document.getElementById("rtSellPx").value || rt.realPx;
      CLOSED.unshift({ ...rt, sellPx, closeDate: new Date().toISOString().slice(0, 10), reason: document.getElementById("rtSellReason").value });
      OPEN = OPEN.filter(x => x.id !== closeId);
      saveStore(); document.getElementById("rtCloseModal").classList.add("hidden"); renderView();
    },
    delOpen(id) { if (confirm("Xóa lệnh thật này?")) { OPEN = OPEN.filter(x => x.id !== id); saveStore(); renderView(); } },
    delClosed(id) { if (confirm("Xóa dòng lịch sử này?")) { CLOSED = CLOSED.filter(x => x.id !== id); saveStore(); renderView(); } }
  };

  // Hook nhẹ nhàng vào các hàm có sẵn của index.html
  loadStore();
  const origBadge = window.formatTradeStatusBadge;
  window.formatTradeStatusBadge = function (tr) {
    let html = origBadge(tr);
    if (tr.isPending) {
      let ticker = appState.inspectedTicker, stratId = appState.inspectedStratId;
      if (appState.mainTab === 'arena' && appState.expandedRowKey) {
        const idx = appState.expandedRowKey.indexOf('_');
        if (idx > 0) { ticker = appState.expandedRowKey.slice(0, idx); stratId = appState.expandedRowKey.slice(idx + 1); }
      }
      const already = OPEN.some(x => x.ticker === ticker && x.sigDate === tr.date && x.stratId === stratId);
      html += already
        ? `<span class="ml-1.5 px-1.5 py-0.5 rounded bg-white/10 text-emerald-400 text-[10px]">✓ Đã vào sổ</span>`
        : `<button onclick="event.stopPropagation();RealTrades.openNew('${ticker}','${stratId}','${tr.date}',${tr.entry},${tr.sessionsHeld})" class="ml-1.5 px-2 py-0.5 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-[10px] font-bold">+ Vào lệnh</button>`;
    }
    return html;
  };

  const origSwitch = window.switchMainTab;
  window.switchMainTab = function (tab) {
    if (tab === 'real') {
      appState.mainTab = 'real';
      document.getElementById("viewArena").classList.add("hidden");
      document.getElementById("viewDeepDive").classList.add("hidden");
      document.getElementById("viewReal").classList.remove("hidden");
      document.getElementById("tabArena").className = "px-3 py-1.5 rounded-md text-xs font-semibold text-slate-400 hover:text-white transition";
      document.getElementById("tabDeepDive").className = "px-3 py-1.5 rounded-md text-xs font-semibold text-slate-400 hover:text-white transition";
      document.getElementById("tabReal").className = "px-3 py-1.5 rounded-md text-xs font-semibold bg-emerald-500 text-slate-950 transition flex items-center gap-1.5";
      renderView();
      return;
    }
    const vr = document.getElementById("viewReal"); if (vr) vr.classList.add("hidden");
    const tr = document.getElementById("tabReal"); if (tr) tr.className = "px-3 py-1.5 rounded-md text-xs font-semibold text-slate-400 hover:text-white transition flex items-center gap-1.5";
    origSwitch(tab);
  };

  const origRenderArena = window.renderArena;
  window.renderArena = function () { origRenderArena(); updateNavBadge(); };
  updateNavBadge();
})();
