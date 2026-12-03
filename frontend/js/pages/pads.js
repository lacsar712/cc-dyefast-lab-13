/* 色牢度染厂台 · pads
 * F13：读 page.sealed_cards 旁证，已封样批号亮只读锁灯（写口在色卡席）。 */
(function () {
  DF.bindPage({
    active: 'pads',
    apiBase: '/api/pads',
    preferredKeys: ['id', 'run_no', 'lot_no', 'recipe_no', 'speed_mpm', 'status', 'note'],
    formMap: {
      speed_mpm: (v) => Number(v),
    },
    afterRefresh(data) {
      const host = document.getElementById("sealed-hint");
      if (!host) return;
      const sealedCards = (data.page && data.page.sealed_cards) || [];
      if (!sealedCards.length) {
        host.innerHTML = "<p class='muted'>当前无已封样色卡批号</p>";
        return;
      }
      host.innerHTML = "<ul>" + sealedCards.map((h) =>
        `<li><strong>${DF.esc(h.lot_no)}</strong> · ${DF.esc(h.card_no)} · ` +
        `<span class="st-ok">已封样·只读</span> · 禁回改草稿</li>`
      ).join("") + "</ul>";
    },
  });
})();
