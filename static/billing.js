let accountId = null;
const accountCode = (id) => "M-" + String(id).padStart(4, "0");
const invoiceCode = (id) => "FT-" + String(id).padStart(6, "0");
const invoiceLink = (id) =>
  `<a class="invoiceLink" href="/api/invoices/${id}/pdf" download>${invoiceCode(id)} · PDF</a>`;
const accountLabel = (n) =>
  n > 0 ? "Müşteri borçlu" : n < 0 ? "Müşteri alacaklı" : "Kapalı bakiye";
const accountChoices = () =>
  data.customers
    .filter((c) => c.active)
    .map(
      (c) =>
        `<option value="${c.id}">${esc(c.name)} · ${accountCode(c.id)}</option>`,
    )
    .join("");
const movementNames = {
  debit: "Borç",
  credit: "Alacak",
  payment: "Tahsilat",
  invoice: "Fatura",
};

function editCustomer(c) {
  show(
    c ? "Müşteriyi düzenle" : "Yeni müşteri",
    field("Ad veya firma", "name", "text", `value="${esc(c?.name || "")}"`) +
      `<label>Telefon veya e-posta<input name="contact" maxlength="100" value="${esc(c?.contact || "")}"></label>
    <label>Fatura adresi<input name="address" maxlength="180" value="${esc(c?.address || "")}"></label>
    <label>Durum<select name="active"><option value="1">Aktif</option><option value="0" ${c && !c.active ? "selected" : ""}>Pasif</option></select></label>`,
    "Kaydet",
    async (f) => {
      const r = await api(
        c ? "customers/" + c.id : "customers",
        { ...f, active: f.active === "1" },
        c ? "PUT" : "POST",
      );
      accountId = r.id;
      return "Müşteri kaydedildi.";
    },
  );
}

function addEntry(c) {
  const reference = crypto.randomUUID();
  show(
    "Cari hareket · " + c.name,
    `<label>İşlem<select name="kind"><option value="payment">Tahsilat</option>${c.active ? '<option value="debit">Müşteriye borç yaz</option>' : ""}<option value="credit">Müşteriye alacak yaz</option></select></label>` +
      field(
        "Tutar (₺)",
        "amount",
        "number",
        'min="0.01" step="0.01" max="10000000000"',
      ) +
      field("Açıklama", "note") +
      "<small>Borç müşteri bakiyesini artırır. Tahsilat ve alacak azaltır. Yanlış kayıtlar ters yönde yeni bir hareketle düzeltilir.</small>",
    "Hareketi kaydet",
    async (f) => {
      await api("customers/" + c.id + "/entries", {
        ...f,
        amount: Math.round(Number(f.amount) * 100),
        reference,
      });
      return "Cari hareket kaydedildi.";
    },
  );
}

async function accountPage() {
  $("subtitle").textContent = "Tüm depolar · Müşteri kartları ve cari hesaplar";
  $("actions").replaceChildren();
  $("content").innerHTML = '<div id="billingView">Yükleniyor…</div>';
  const root = $("billingView");
  try {
    if (accountId) {
      const {
        customer: c,
        entries,
        balance,
      } = await api("customers/" + accountId + "/ledger");
      if (!root.isConnected) return;
      $("actions").innerHTML =
        '<button id="allCustomers">Tüm müşteriler</button><button id="editCustomer">Düzenle</button>' +
        (can("finance")
          ? '<button class="primary" id="addEntry">+ Cari hareket</button>'
          : "");
      $("allCustomers").onclick = () => go("customers");
      $("editCustomer").onclick = () => editCustomer(c);
      if ($("addEntry")) $("addEntry").onclick = () => addEntry(c);
      const positive = sum(entries, (e) => Math.max(0, e.delta)),
        negative = sum(entries, (e) => Math.max(0, -e.delta));
      root.innerHTML =
        `<section class="card pad customerCard"><div><h2>${esc(c.name)}</h2><small>${accountCode(c.id)} · ${esc(c.contact || "İletişim yok")}</small><small>${esc(c.address || "")}</small></div>${badge(c.active ? "ok" : "low", c.active ? "Aktif" : "Pasif")}</section>` +
        cardsFor([
          ["Toplam borç", money(positive), "Fatura ve borç kayıtları"],
          ["Toplam alacak", money(negative), "Tahsilat dahil"],
          [
            "Tahsilat",
            money(sum(entries, (e) => (e.kind === "payment" ? e.amount : 0))),
            "Alacak içinde",
          ],
          ["Bakiye", money(Math.abs(balance)), accountLabel(balance)],
        ]) +
        `<section class="card"><div class="pad row"><h2>Hesap ekstresi</h2><small>${entries.length} hareket</small></div>${table(
          ["Tarih", "İşlem", "Açıklama", "Borç", "Alacak", "Bakiye", "Belge"],
          entries.map((e) => [
            fullDate(e.created) + "<small>" + esc(e.username) + "</small>",
            badge(e.delta > 0 ? "low" : "ok", movementNames[e.kind]),
            esc(e.note),
            e.delta > 0 ? money(e.amount) : "—",
            e.delta < 0 ? money(e.amount) : "—",
            money(e.balance),
            e.kind === "invoice" ? invoiceLink(e.id) : "—",
          ]),
        )}</section><p class="sub ledgerNote">Pozitif bakiye müşterinin borcunu, negatif bakiye müşterinin alacağını gösterir. Örnek faturalar mali belge değildir.</p>`;
      return;
    }
    const customers = await api("customers");
    if (!root.isConnected) return;
    $("actions").innerHTML =
      '<button id="newCustomer" class="primary">+ Yeni müşteri</button>';
    $("newCustomer").onclick = () => editCustomer();
    root.innerHTML =
      cardsFor([
        [
          "Müşteriler",
          customers.length,
          customers.filter((c) => c.active).length + " aktif",
        ],
        [
          "Alacağımız",
          money(sum(customers, (c) => Math.max(c.balance, 0))),
          "Borçlu müşteriler",
        ],
        [
          "Borcumuz",
          money(sum(customers, (c) => Math.max(-c.balance, 0))),
          "Alacaklı müşteriler",
        ],
        ["Net bakiye", money(sum(customers, (c) => c.balance)), "Tüm hesaplar"],
      ]) +
      '<section class="card"><div class="filter"><input id="findCustomer" type="search" placeholder="Ad, müşteri kodu veya iletişim ara…" aria-label="Müşteri ara"><select id="balanceFilter" aria-label="Hesap filtresi"><option value="">Tümü</option><option value="debit">Borçlu</option><option value="credit">Alacaklı</option><option value="inactive">Pasif</option></select></div><div id="customerRows"></div></section>';
    function listCustomers() {
      const term = $("findCustomer").value.trim().toLocaleLowerCase("tr-TR"),
        state = $("balanceFilter").value;
      const records = customers.filter(
        (c) =>
          [c.name, c.contact, accountCode(c.id)]
            .join(" ")
            .toLocaleLowerCase("tr-TR")
            .includes(term) &&
          (!state ||
            (state === "debit"
              ? c.balance > 0
              : state === "credit"
                ? c.balance < 0
                : !c.active)),
      );
      $("customerRows").innerHTML = table(
        ["Müşteri", "İletişim", "Durum", "Bakiye", "İşlem"],
        records.map((c) => [
          "<b>" + esc(c.name) + "</b><small>" + accountCode(c.id) + "</small>",
          esc(c.contact || "—"),
          badge(c.active ? "ok" : "low", c.active ? "Aktif" : "Pasif"),
          money(Math.abs(c.balance)) +
            "<small>" +
            accountLabel(c.balance) +
            "</small>",
          btn("statement", "Ekstre", "link", c.id),
        ]),
      );
    }
    $("findCustomer").oninput = listCustomers;
    $("balanceFilter").onchange = listCustomers;
    listCustomers();
  } catch (err) {
    if (root.isConnected) root.textContent = err.message;
  }
}

function invoiceDialog(o) {
  const c = data.customers.find((c) => c.id === o.customer_id);
  const choices = accountChoices();
  if (!choices || (c && !c.active))
    return show(
      "Aktif müşteri gerekli",
      "<p>Müşteriler bölümünde müşteri kartı oluşturun veya bağlı kartı yeniden etkinleştirin.</p>",
      "",
    );
  show(
    "Örnek fatura · " + num(o.id),
    `<p>Siparişteki müşteri · ${esc(o.customer)}</p>` +
      (c
        ? `<p><b>${esc(c.name)} · ${accountCode(c.id)}</b></p>`
        : `<label>Cari hesap<select name="buyer" required><option value="">Doğru müşteri kartını seçin</option>${choices}</select></label>`) +
      `<p>Seçilen hesaba ${money(o.total)} borç kaydedilecek. Fatura sonradan değiştirilemez.</p><small>Bu örnek PDF mali belge değildir. Vergi ayrıca hesaplanmaz.</small>`,
    "Faturayı oluştur",
    async (f) => {
      const customer_id = c?.id || Number(f.buyer);
      const r = await api("orders/" + o.id + "/invoice", { customer_id });
      page = "customers";
      accountId = customer_id;
      return invoiceCode(r.id) + " oluşturuldu.";
    },
  );
}
