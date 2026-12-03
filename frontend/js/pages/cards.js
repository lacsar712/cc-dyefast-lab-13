/* 色牢度染厂台 · cards
 * F13：已封样终态只读，齐套灯以 can_rework 为据，禁止把已封样涂成可回改。
 * 拒因停在色卡详情条（card-detail-bar），回改走 /api/cards/{id}/status。 */
(function () {
  const REWORK_REFUSAL = "已封样色卡禁止回改草稿";

  DF.bindPage({
    active: 'cards',
    apiBase: '/api/cards',
    preferredKeys: ['id', 'card_no', 'lot_no', 'grade_no', 'status', 'note'],
    formMap: {},

    renderItems(items) {
      const host = document.getElementById("data-table");
      if (!host) return;
      if (!items?.length) { host.innerHTML = "<p class='muted'>暂无数据</p>"; return; }
      const head = ["编号", "色卡号", "坯布批号", "判级号", "状态", "封样锁", "可回改", "回改操作"]
        .map((h) => `<th>${DF.esc(h)}</th>`).join("");
      const body = items.map((row) => {
        const lock = row.can_rework
          ? "<span class='st-warn'>未封样</span>"
          : "<span class='st-ok'>已封样·锁</span>";
        const lamp = row.can_rework
          ? "<span class='st-ok'>可回改</span>"
          : `<span class='st-bad' title="${DF.esc(row.rework_refusal || REWORK_REFUSAL)}">禁回改</span>`;
        const btn = row.can_rework
          ? `<button type="button" class="btn-rework" data-id="${row.id}" data-write-only>回改</button>`
          : `<button type="button" class="btn-rework" data-id="${row.id}" disabled
               title="${DF.esc(row.rework_refusal || REWORK_REFUSAL)}">封样只读</button>`;
        return `<tr>
          <td>${DF.esc(row.id)}</td><td>${DF.esc(row.card_no)}</td><td>${DF.esc(row.lot_no)}</td>
          <td>${DF.esc(row.grade_no)}</td>
          <td><span class="${DF.statusTone(row.status)}">${DF.esc(row.status)}</span></td>
          <td>${lock}</td><td>${lamp}</td><td>${btn}</td>
        </tr>`;
      }).join("");
      host.innerHTML = `<table class="data"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
    },

    showDetail(item) {
      const bar = document.getElementById("card-detail-bar");
      if (!bar) return;
      if (!item) { bar.textContent = "记录不存在"; return; }
      bar.textContent = JSON.stringify({
        id: item.id, card_no: item.card_no, lot_no: item.lot_no,
        status: item.status, sealed: item.sealed, can_rework: item.can_rework,
        拒因: item.rework_refusal || "（无）",
      }, null, 2);
      const btn = document.getElementById("btn-rework");
      if (btn) btn.disabled = !item.can_rework;
    },

    onReady(refresh) {
      const loadDetail = async (id) => {
        if (!id) { DF.flash("请填写色卡编号", true); return; }
        try {
          const data = await DF.api("GET", "/api/cards");
          this.showDetail((data.items || []).find((x) => String(x.id) === String(id)));
        } catch (ex) {
          document.getElementById("card-detail-bar").textContent = String(ex.message || ex);
        }
      };

      document.getElementById("btn-detail")?.addEventListener("click", () =>
        loadDetail(document.getElementById("detail-id")?.value?.trim()));

      document.getElementById("data-table")?.addEventListener("click", (e) => {
        const t = e.target.closest(".btn-rework");
        if (!t || t.disabled) return;
        document.getElementById("detail-id").value = t.dataset.id;
        loadDetail(t.dataset.id);
      });

      document.getElementById("btn-rework")?.addEventListener("click", async () => {
        const id = document.getElementById("detail-id")?.value?.trim();
        const status = document.getElementById("rework-status")?.value;
        if (!id) { DF.flash("请先读详情选定色卡", true); return; }
        try {
          await DF.api("POST", `/api/cards/${id}/status`, { status });
          DF.flash("状态回改成功", false);
          await refresh();
          await loadDetail(id);
        } catch (ex) {
          DF.flash(String(ex.message || ex), true);
          // 拒因停在色卡详情条
          document.getElementById("card-detail-bar").textContent = `拒因：${ex.message || ex}`;
          await refresh();
          await loadDetail(id);
        }
      });
    },
  });
})();
