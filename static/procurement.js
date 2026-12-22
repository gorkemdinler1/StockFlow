let profitDates = null;
const poCode = (id) => "SA-" + String(id).padStart(4, "0");
const poLabels = {
  open: "Bekliyor",
  received: "Teslim alındı",
  cancelled: "İptal edildi",
};
const cash = (n) => (n == null ? "—" : money(n));
const pct = (n) =>
  n == null
    ? "—"
    : "%" + n.toLocaleString("tr-TR", { maximumFractionDigits: 2 });
const cardsFor = (rows) =>
  `<div class="grid finance">${rows.map(([title, value, info]) => `<section class="card metric"><span class="label">${title}</span><strong>${value}</strong><small>${info}</small></section>`).join("")}</div>`;
const purchaseButton = (key, title, id = "", cls = "link") =>
  `<button type="button" class="${cls}" data-buy="${key}" data-id="${id}">${title}</button>`;
const fullDate = (s) =>
  new Date(s).toLocaleDateString("tr-TR", { timeZone: "Europe/Istanbul" });

async function buyingPage() {
  $("subtitle").textContent = currentSite().name + " · Sipariş ve mal kabul";
  $("actions").replaceChildren();
  $("content").innerHTML = '<div id="buyView">Yükleniyor…</div>';
  const root = $("buyView");
  try {
    const { orders, suppliers } = await api(
      "procurement?warehouse_id=" + data.warehouse_id,
    );
    if (!root.isConnected) return;
    const open = orders.filter((o) => o.status === "open"),
      done = orders.filter((o) => o.status === "received");
    $("actions").innerHTML =
      purchaseButton("supplier", "+ Tedarikçi", "", "") +
      purchaseButton("new", "+ Satın alma", "", "primary");
    root.innerHTML =
      cardsFor([
        [
          "Aktif tedarikçi",
          suppliers.filter((s) => s.active).length,
          "Tüm depolar",
        ],
        ["Açık sipariş", open.length, money(sum(open, (o) => o.total))],
        ["Teslim alınan", done.length, "Tüm zamanlar"],
        [
          "Toplam alım",
          money(sum(done, (o) => o.total)),
          "Teslim alınan siparişler",
        ],
      ]) +
      `<section class="card"><div class="pad row"><h2>Satın alma siparişleri</h2><select id="poFilter" aria-label="Sipariş durumu"><option value="">Tümü</option><option value="open">Bekliyor</option><option value="received">Teslim alındı</option><option value="cancelled">İptal edildi</option></select></div><div id="poList"></div></section>
    <section class="card financeSection"><h2 class="pad">Tedarikçiler</h2>${table(
      ["Firma", "İletişim", "Durum", "İşlem"],
      suppliers.map((s) => [
        esc(s.name),
        esc(s.contact || "—"),
        badge(s.active ? "ok" : "low", s.active ? "Aktif" : "Pasif"),
        purchaseButton("supplier", "Düzenle", s.id),
      ]),
    )}</section>`;
    function listOrders() {
      const state = $("poFilter").value;
      $("poList").innerHTML = table(
        ["Sipariş", "Tedarikçi", "Ürün çeşidi", "Tutar", "Durum", "İşlem"],
        orders
          .filter((o) => !state || o.status === state)
          .map((o) => [
            `<b>${poCode(o.id)}</b><small>${fullDate(o.created)}</small>`,
            esc(o.supplier),
            o.lines.length,
            money(o.total),
            badge(o.status, poLabels[o.status]),
            purchaseButton("view", "İncele", o.id),
          ]),
      );
    }
    $("poFilter").onchange = listOrders;
    listOrders();
    function handle(e) {
      const b = e.target.closest("[data-buy]");
      if (!b || !root.isConnected || !can("finance")) return;
      const id = Number(b.dataset.id);
      if (b.dataset.buy === "supplier")
        return editSupplier(suppliers.find((s) => s.id === id));
      if (b.dataset.buy === "new")
        return newPurchase(suppliers.filter((s) => s.active));
      if (b.dataset.buy === "view")
        return viewPurchase(orders.find((o) => o.id === id));
    }
    root.onclick = handle;
    $("actions").onclick = handle;
  } catch (e) {
    if (root.isConnected) root.textContent = e.message;
  }
}
function editSupplier(s) {
  show(
    s ? "Tedarikçi düzenle" : "Yeni tedarikçi",
    field(
      "Firma adı",
      "name",
      "text",
      `minlength="2" value="${esc(s?.name || "")}"`,
    ) +
      `<label>İletişim<input name="contact" maxlength="120" placeholder="E-posta veya telefon" value="${esc(s?.contact || "")}"></label>
    <label>Durum<select name="active"><option value="1">Aktif</option><option value="0" ${s && !s.active ? "selected" : ""}>Pasif</option></select></label>`,
    "Kaydet",
    async (f) => {
      await api(
        s ? "suppliers/" + s.id : "suppliers",
        { ...f, active: f.active === "1" },
        s ? "PUT" : "POST",
      );
      return "Tedarikçi kaydedildi.";
    },
  );
}
function newPurchase(suppliers) {
  if (!suppliers.length)
    return show(
      "Aktif tedarikçi yok",
      "<p>Önce bir tedarikçi ekleyin veya mevcut bir firmayı etkinleştirin.</p>",
      "",
    );
  if (!data.products.length)
    return show(
      "Ürün yok",
      "<p>Önce Ürünler sayfasından ürün ekleyin.</p>",
      "",
    );
  const reference = crypto.randomUUID(),
    warehouse_id = data.warehouse_id;
  const lines = () =>
    [...$("poLines").children].map((r) => ({
      product_id: Number(r.querySelector("select").value),
      quantity: Number(r.querySelector(".qty").value),
      unit_cost: Math.round(Number(r.querySelector(".cost").value) * 100),
    }));
  show(
    "Satın alma · " + currentSite().name,
    `<label>Tedarikçi<select name="supplier_id">${suppliers.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join("")}</select></label>
    <div id="poLines"></div><button id="addPoLine" class="link" type="button">+ Satır ekle</button>
    <div class="row total">Toplam<b id="poTotal"></b></div><p class="sub">Stok, teslim almayı onayladığınızda artar.</p>`,
    "Sipariş oluştur",
    async (f) => {
      const result = await api("purchases", {
        reference,
        warehouse_id,
        supplier_id: Number(f.supplier_id),
        lines: lines(),
      });
      return poCode(result.id) + " oluşturuldu.";
    },
  );
  const update = () => {
    $("poTotal").textContent = money(
      sum(lines(), (l) => l.quantity * l.unit_cost),
    );
  };
  function add() {
    const used = lines().map((l) => l.product_id),
      p = data.products.find((p) => !used.includes(p.id));
    if (!p || used.length >= 50) return;
    const r = document.createElement("div");
    r.className = "poLine";
    r.innerHTML = `<label>Ürün<select>${options(p.id)}</select></label><div class="row"><label>Adet<input class="qty" type="number" required min="1" max="1000000" value="1"></label><label>Birim maliyet (₺)<input class="cost" type="number" required step=".01" min=".01" max="1000000"></label><button type="button" class="icon" aria-label="Satırı sil">×</button></div>`;
    r.querySelector("button").onclick = () => {
      if (lines().length > 1) r.remove();
      update();
    };
    $("poLines").append(r);
    update();
  }
  $("poLines").oninput = update;
  $("addPoLine").onclick = add;
  add();
}
function viewPurchase(o, cancel = false) {
  const open = o.status === "open";
  show(
    poCode(o.id) + " · " + poLabels[o.status],
    `<p><b>${esc(o.supplier)}</b> · ${esc(currentSite().name)}</p><small>${fullDate(o.created)} · ${esc(o.creator)}</small>` +
      table(
        ["Ürün", "Adet", "Birim maliyet", "Tutar"],
        o.lines.map((l) => [
          sku(l),
          l.quantity,
          money(l.unit_cost),
          money(l.quantity * l.unit_cost),
        ]),
      ) +
      `<div class="row total">Toplam<b>${money(o.total)}</b></div>` +
      (open
        ? cancel
          ? "<p>Sipariş iptal edilecek. Stok değişmeyecek.</p>"
          : '<p>Onayladığınızda tüm ürünler stoğa girer.</p><button class="link danger" type="button" id="cancelPo">Siparişi iptal et</button>'
        : `<p>${fullDate(o.closed)} · ${esc(o.closer)}</p>`),
    open ? (cancel ? "İptali onayla" : "Tümünü teslim al") : "",
    async () => {
      await api(
        "purchases/" + o.id + "/" + (cancel ? "cancelled" : "received"),
        {},
        "PUT",
      );
      return cancel ? "Sipariş iptal edildi." : "Mal kabul tamamlandı.";
    },
  );
  if (open && !cancel) $("cancelPo").onclick = () => viewPurchase(o, true);
}

function profitPage() {
  $("actions").replaceChildren();
  $("subtitle").textContent =
    currentSite().name + " · Sevkiyat tarihine göre brüt kâr";
  const first = new Date(data.today + "T12:00Z");
  first.setUTCDate(first.getUTCDate() - 29);
  const dates = profitDates || [first.toISOString().slice(0, 10), data.today];
  $("content").innerHTML =
    `<form class="card reportRange" id="profitRange"><label>Başlangıç<input type="date" name="start" value="${dates[0]}" required></label><label>Bitiş<input type="date" name="end" value="${dates[1]}" required></label><button class="primary">Analiz et</button></form><div id="profitBody" aria-live="polite"></div>`;
  const form = $("profitRange"),
    body = $("profitBody");
  let attempt = 0;
  form.oninput = () => {
    attempt++;
    body.textContent = "Yeni aralık için Analiz et düğmesine basın.";
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const ticket = ++attempt,
      active = () => form.isConnected && ticket === attempt;
    const q = new URLSearchParams(new FormData(form));
    q.set("warehouse_id", data.warehouse_id);
    body.textContent = "Hesaplanıyor…";
    try {
      const { items, total: t, receipts } = await api("profit?" + q);
      if (!active()) return;
      profitDates = [q.get("start"), q.get("end")];
      const gap = receipts.filter((r) => r.unit_cost == null);
      body.innerHTML =
        cardsFor([
          ["Sevk edilen satış", money(t.revenue), t.sold + " adet"],
          [
            "Satış maliyeti",
            t.missing ? "Eksik" : money(t.known_cost),
            t.missing
              ? t.missing + " adedin maliyeti eksik"
              : "İlk giren ilk çıkar",
          ],
          [
            "Brüt kâr",
            cash(t.profit),
            t.missing ? "Maliyet bekleniyor" : "Marj " + pct(t.margin),
          ],
          [
            "Güncel stok maliyeti",
            t.unpriced ? "Eksik" : money(t.stock_cost),
            t.stock + " adet · Bugün",
          ],
        ]) +
        (gap.length
          ? `<div class="card pad costNotice"><b>${gap.length} stok girişinde maliyet eksik</b> <a href="#costHistory">Giriş maliyetlerine git</a></div>`
          : "") +
        `<section class="card"><div class="pad"><h2>Ürün bazında kârlılık</h2><small>Satış tutarı − sevk edilen ürünlerin FIFO maliyeti. Vergi ve işletme giderleri hariç.</small></div>
      ${table(
        [
          "Ürün",
          "Sevk",
          "Satış",
          "Maliyet",
          "Brüt kâr",
          "Marj",
          "Stok maliyeti",
        ],
        items
          .sort((a, b) => b.revenue - a.revenue)
          .map((p) => [
            sku(p),
            p.sold,
            money(p.revenue),
            p.missing ? "Eksik" : money(p.known_cost),
            p.profit == null
              ? "—"
              : `<b class="${p.profit < 0 ? "loss" : "gain"}">${money(p.profit)}</b>`,
            pct(p.margin),
            p.unpriced ? "Eksik" : money(p.stock_cost),
          ]),
      )}</section>
      <section id="costHistory" class="card financeSection"><div class="pad"><h2>Giriş maliyetleri</h2><small>Tüm tarihler · ${gap.length} girişte maliyet eksik. Transferlerde kaynak depodaki maliyet kullanılır.</small></div>
      ${table(
        ["Ürün", "Depo", "Giriş", "Adet", "Birim maliyet", "Toplam"],
        [...gap, ...receipts.filter((r) => r.unit_cost != null)].map((r) => [
          sku(r),
          esc(r.warehouse),
          "#" +
            r.id +
            " · " +
            fullDate(r.created) +
            "<small>" +
            esc(r.note) +
            "</small>",
          r.delta,
          r.unit_cost == null
            ? purchaseButton("cost", "Maliyet gir", r.id)
            : money(r.unit_cost),
          r.unit_cost == null ? "—" : money(r.delta * r.unit_cost),
        ]),
      )}</section>`;
      body.onclick = (e) => {
        const b = e.target.closest('[data-buy="cost"]');
        if (!b) return;
        const r = gap.find((r) => r.id === Number(b.dataset.id));
        show(
          "Giriş maliyeti",
          `<p>${esc(r.warehouse)} · #${r.id} · ${esc(r.name)} · ${r.delta} adet</p>` +
            field(
              "Birim maliyet (₺)",
              "unit_cost",
              "number",
              'min="0" max="1000000" step=".01"',
            ) +
            "<p>Bu kayıt geçmiş kâr hesaplarını da günceller. Kaydettikten sonra değiştirilemez.</p>",
          "Maliyeti kaydet",
          async (f) => {
            await api(
              "receipt-costs/" + r.id,
              { unit_cost: Math.round(Number(f.unit_cost) * 100) },
              "PUT",
            );
            return "Maliyet kaydedildi.";
          },
        );
      };
    } catch (err) {
      if (active()) body.textContent = err.message;
    }
  };
  form.requestSubmit();
}
