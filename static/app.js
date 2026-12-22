const $ = (id) => document.getElementById(id);
const paths = {
  customers: "M4 3h16v18l-4-2-4 2-4-2-4 2zM8 8h8M8 12h8M8 16h4",
  scanner: "M3 9V4h5m8 0h5v5m0 6v5h-5M8 20H3v-5M7 8v8m3-8v8m4-8v8m3-8v8",
  procurement:
    "M3 4h3l3 12h10l3-9H7M11 20a1 1 0 11-2 0 1 1 0 012 0m9 0a1 1 0 11-2 0 1 1 0 012 0",
  profit: "M3 18l7-7 4 4 7-9M14 6h7v7",
  sites: "M2 21V8l10-5 10 5v13H2zM6 21V11h12v10M6 15h12M6 19h12",
  reports: "M3 3v18h18M8 17v-5m5 5V5m5 12V9",
  users:
    "M16 20v-2a4 4 0 00-4-4H7a4 4 0 00-4 4v2M13 7a4 4 0 11-8 0 4 4 0 018 0M17 6h6m-3-3v6",
  home: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  stock: "M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7 4.8l9 5",
  orders: "M5 5h14l2 16H3zM9 8V5a3 3 0 016 0v3",
  moves: "M3 7h17l-4-4M21 17H4l4 4",
  plus: "M12 5v14M5 12h14",
  add: "M12 2v12m-4-4 4 4 4-4M4 14v6h16v-6",
  warn: "M12 3 2 21h20L12 3zM12 10v4m0 3v.1",
  money: "M3 6h18v14H3zM3 6l14-4v4M21 11h-6v4h6",
  store: "M2 21V8l10-5 10 5v13M6 21V11h12v10M6 15h12M6 19h12",
};
const icon = (name) =>
  `<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const money = (n) =>
  (n / 100).toLocaleString("tr-TR", {
    style: "currency",
    currency: "TRY",
    minimumFractionDigits: n % 100 ? 2 : 0,
  });
const date = (d) =>
  new Date(d).toLocaleString("tr-TR", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Europe/Istanbul",
  });
const sum = (xs, fn) => xs.reduce((total, x) => total + fn(x), 0);
const label = {
  open: "Hazırlanıyor",
  shipped: "Sevk edildi",
  cancelled: "İptal edildi",
};
const pages = {
  home: "Genel bakış",
  users: "Kullanıcılar",
  stock: "Ürünler",
  scanner: "Kod okut",
  orders: "Siparişler",
  customers: "Müşteriler",
  moves: "Hareketler",
  sites: "Depolar",
  procurement: "Satın alma",
  profit: "Kâr analizi",
  reports: "Raporlar",
};
const status = (p) =>
  p.available === 0 ? "empty" : p.available <= p.minimum ? "low" : "ok";
const badge = (k, v) => `<span class="pill ${k}">${v}</span>`;
const sku = (p) => `<b>${esc(p.name)}</b><small>${esc(p.sku)}</small>`;
const btn = (act, text, cls = "", id = "") =>
  rights[act] && !can(rights[act])
    ? ""
    : `<button type="button" class="${cls}" data-act="${act}" data-id="${id}">${text}</button>`;
const num = (id) => "SF-" + String(id).padStart(4, "0");
const table = (heads, rows) =>
  `<div class="scroll"><table><thead><tr>${heads.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${cell}</td>`).join("")}</tr>`).join("") || `<tr><td colspan="${heads.length}" class="none">Kayıt bulunamadı.</td></tr>`}</tbody></table></div>`;
let data,
  page = "home",
  filter = "",
  query = "",
  action,
  toastTimer;

const roles = {
  admin: "Yönetici",
  warehouse: "Depo görevlisi",
  sales: "Satış görevlisi",
  viewer: "İzleyici",
};
let user = null,
  users = [],
  expireTimer,
  version = 0;
const can = (key) => user?.permissions.includes(key);
const rights = {
  customers: "billing",
  statement: "billing",
  invoice: "billing",
  procurement: "finance",
  profit: "finance",
  product: "product",
  receive: "receive",
  order: "order",
  cancel: "cancelled",
  users: "users",
  invite: "users",
  edit: "users",
  newSite: "manage_sites",
  renameSite: "manage_sites",
  transfer: "transfer",
};
function lock(setup = false, message = "") {
  disposeScan();
  version++;
  clearTimeout(expireTimer);
  clearTimeout(toastTimer);
  user = null;
  data = null;
  profitDates = null;
  accountId = null;
  $("actions").onclick = null;
  users = [];
  page = "home";
  filter = query = "";
  action = null;
  $("modal").close();
  $("loginForm").reset();
  for (const id of [
    "content",
    "fields",
    "actions",
    "account",
    "site",
    "nav",
    "toast",
    "error",
    "subtitle",
    "msg",
  ])
    $(id).replaceChildren();
  document.body.classList.add("locked");
  $("loginTitle").textContent = setup ? "İlk yöneticiyi oluştur" : "Oturum aç";
  $("hint").textContent = setup
    ? "3–32 karakterlik bir kullanıcı adı ve en az 12 karakterlik bir parola seçin."
    : "Stok ve siparişlerinizi yönetmek için giriş yapın.";
  $("setupInfo").hidden = !setup;
  $("setupCode").required = setup;
  $("loginPass").minLength = setup ? 12 : 1;
  $("loginPass").autocomplete = setup ? "new-password" : "current-password";
  $("loginButton").textContent = setup
    ? "Yönetici hesabını oluştur"
    : "Giriş yap";
  $("loginButton").disabled = false;
  $("loginError").textContent = message;
}
async function session() {
  const epoch = version;
  try {
    const result = await api("auth/me");
    if (epoch !== version) return;
    if (result.setup) {
      lock(true);
      $("command").textContent = result.command;
      return;
    }
    user = result;
    $("account").innerHTML =
      `<div><b>${esc(user.username)}</b><small>${roles[user.role]}</small></div>${btn("password", "Parolam")}${btn("logout", "Çıkış yap")}`;
    document.body.classList.remove("locked");
    clearTimeout(expireTimer);
    expireTimer = setTimeout(
      () => lock(false, "Oturum süresi doldu."),
      Math.max(1000, user.remaining * 1000),
    );
    await refresh();
  } catch (e) {
    if (version === epoch)
      lock(false, "Bağlantıyı kontrol edip sayfayı yenileyin.");
  }
}
$("loginbrand").innerHTML = document.querySelector("aside .brand").innerHTML;
$("loginForm").onsubmit = async (e) => {
  e.preventDefault();
  const setup = !$("setupInfo").hidden;
  const body = {
    username: $("loginName").value.trim(),
    password: $("loginPass").value,
  };
  if (setup) body.code = $("setupCode").value.trim();
  $("loginButton").disabled = true;
  try {
    await api(setup ? "auth/setup" : "auth/login", body);
    $("loginForm").reset();
    await session();
  } catch (err) {
    $("loginError").textContent = err.message;
    $("loginPass").value = "";
  } finally {
    $("loginButton").disabled = false;
  }
};
function userList() {
  $("content").innerHTML =
    '<div class="card">' +
    table(
      ["Kullanıcı", "Rol", "Durum", "İşlem"],
      users.map((u) => [
        esc(u.username),
        roles[u.role],
        badge(u.active ? "ok" : "cancelled", u.active ? "Aktif" : "Pasif"),
        u.id === user.id ? "Siz" : btn("edit", "Düzenle", "link", u.id),
      ]),
    ) +
    "</div>";
}
const passwordInput = (key, title, optional = false) =>
  `<label>${title}<input type="password" name="${key}" autocomplete="${key === "current" ? "current" : "new"}-password" minlength="12" maxlength="128" ${optional ? "" : "required"}></label>`;
function editUser(id) {
  const current = users.find((u) => u.id === id);
  const names = current
    ? `<b>${esc(current.username)}</b>`
    : '<label>Kullanıcı adı<input name="username" autocomplete="off" required pattern="[A-Za-z0-9._\\-]{3,32}" placeholder="Örn. deniz.kaya"></label>';
  const selector = `<label>Rol<select name="role">${Object.entries(roles)
    .map(
      ([k, v]) =>
        `<option value="${k}" ${(current?.role || "viewer") === k ? "selected" : ""}>${v}</option>`,
    )
    .join("")}</select></label>`;
  const enabled = current
    ? `<label>Hesap durumu<select name="active"><option value="yes">Aktif</option><option value="no" ${!current.active ? "selected" : ""}>Pasif</option></select></label>`
    : "";
  show(
    current ? "Kullanıcıyı düzenle" : "Yeni kullanıcı",
    names +
      selector +
      enabled +
      passwordInput(
        "password",
        current ? "Yeni parola (isteğe bağlı)" : "İlk parola",
        !!current,
      ) +
      "<small>Parola en az 12 karakter olmalı. " +
      (current
        ? "Kaydedildiğinde açık oturumlar kapatılır."
        : "Kullanıcı, girişten sonra parolasını değiştirebilir.") +
      "</small>",
    "Kaydet",
    async (f) => {
      if (current) {
        f.active = f.active === "yes";
        if (!f.password) delete f.password;
      }
      await api(current ? "users/" + id : "users", f, current ? "PUT" : "POST");
      return current ? "Hesap güncellendi." : "Kullanıcı eklendi.";
    },
  );
}
function changePassword() {
  show(
    "Parolamı değiştir",
    passwordInput("current", "Mevcut parola") +
      passwordInput("password", "Yeni parola (en az 12 karakter)") +
      "<small>Diğer oturumlar kapatılacak.</small>",
    "Değiştir",
    async (f) => {
      await api("auth/password", f);
      await session();
      return "Parolanız değiştirildi.";
    },
  );
}

async function api(url, body, method = "POST") {
  const r = await fetch(
    "/api/" + url,
    body
      ? {
          method,
          headers: { "Content-Type": "application/json", "X-StockFlow": "1" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const v = await r.json();
  if (r.status === 401 && url !== "auth/login" && url !== "auth/setup") {
    lock(
      false,
      url === "auth/me" ? "" : "Oturumunuz sonlandı. Tekrar giriş yapın.",
    );
    throw new Error("Oturum sonlandı.");
  }
  if (!r.ok)
    throw new Error(
      typeof v.detail === "string"
        ? v.detail
        : "Alanları ve miktarları kontrol edin.",
    );
  return v;
}
let refreshId = 0;
const currentSite = () =>
  data.warehouses.find((w) => w.id === data.warehouse_id);
const siteOptions = (sites) =>
  sites.map((w) => `<option value="${w.id}">${esc(w.name)}</option>`).join("");
$("site").onchange = () => switchSite(Number($("site").value));
async function switchSite(wid) {
  if (!data || $("site").disabled) return;
  $("site").disabled = true;
  document.querySelector("main").inert = true;
  query = filter = "";
  try {
    await refresh(wid);
  } finally {
    if (data) $("site").value = data.warehouse_id;
    $("site").disabled = false;
    document.querySelector("main").inert = false;
  }
}
function sitesPage() {
  $("subtitle").textContent =
    "Depo bakiyeleri ve seçili deponun transfer geçmişi";
  $("actions").innerHTML =
    btn("newSite", icon("plus") + "Yeni depo") +
    btn("transfer", icon("moves") + "Transfer yap", "primary");
  const sites = data.warehouses,
    wid = data.warehouse_id;
  $("content").innerHTML = `<div class="siteCards">${sites
    .map(
      (w) => `<article class="card pad ${w.id === wid ? "selectedSite" : ""}">
  <div class="row"><h2>${esc(w.name)}</h2>${btn("renameSite", "Düzenle", "link", w.id)}</div>
  <div class="balances">${[
    ["Fiziksel", w.stock],
    ["Ayrılan", w.reserved],
    ["Satılabilir", w.available],
  ]
    .map(
      ([k, v]) =>
        `<div><small>${k}</small><strong>${v.toLocaleString("tr-TR")}</strong></div>`,
    )
    .join("")}</div>
  ${w.id === wid ? badge("ok", "Seçili depo") : btn("chooseSite", "Depoya geç", "", w.id)}</article>`,
    )
    .join("")}</div>
  <section class="card"><div class="row pad"><h2>Transfer geçmişi</h2><small id="transferCount"></small></div>
  <div class="filter"><input id="findTransfer" type="search" aria-label="Transfer ara" placeholder="Ürün, depo, kullanıcı veya transfer no…"><select id="direction" aria-label="Transfer yönü"><option value="">Tüm yönler</option><option value="in">Gelen</option><option value="out">Giden</option></select></div>
  <div id="history"></div></section>`;
  function update() {
    const term = $("findTransfer").value.trim().toLocaleLowerCase("tr-TR"),
      direction = $("direction").value;
    const rows = data.transfers.filter(
      (t) =>
        (!direction ||
          (direction === "in" ? t.destination : t.source) === wid) &&
        [
          transferCode(t.id),
          t.name,
          t.sku,
          t.source_name,
          t.destination_name,
          t.username,
          t.note,
        ]
          .join(" ")
          .toLocaleLowerCase("tr-TR")
          .includes(term),
    );
    $("transferCount").textContent = rows.length + " kayıt";
    $("history").innerHTML = table(
      ["Transfer", "Ürün", "Güzergâh", "Adet", "İşlemi yapan", "Açıklama"],
      rows.map((t) => [
        `<b>${transferCode(t.id)}</b><small>${new Date(t.created).toLocaleString("tr-TR", { timeZone: "Europe/Istanbul", dateStyle: "short", timeStyle: "short" })}</small>`,
        sku(t),
        esc(t.source_name) + " → " + esc(t.destination_name),
        badge(
          t.destination === wid ? "ok" : "low",
          (t.destination === wid ? "+" : "−") + t.quantity,
        ),
        esc(t.username),
        esc(t.note),
      ]),
    );
  }
  $("findTransfer").oninput = update;
  $("direction").onchange = update;
  update();
}
const transferCode = (id) => "TR-" + String(id).padStart(4, "0");
function editSite(id) {
  const site = data.warehouses.find((w) => w.id === id);
  show(
    site ? "Depoyu düzenle" : "Yeni depo",
    `<label>Depo adı<input name="name" required minlength="2" maxlength="36" value="${esc(site?.name || "")}" placeholder="Ankara şubesi"></label>`,
    "Kaydet",
    async (f) => {
      await api(
        site ? "warehouses/" + id : "warehouses",
        f,
        site ? "PUT" : "POST",
      );
      return site ? "Depo güncellendi." : "Depo oluşturuldu.";
    },
  );
}
function transfer() {
  const targets = data.warehouses.filter((w) => w.id !== data.warehouse_id);
  if (!targets.length)
    return show(
      "Hedef depo yok",
      "<p>Transfer için önce bir yönetici ikinci depoyu oluşturmalı.</p>",
      "",
    );
  if (!data.products.some((p) => p.available > 0))
    return show(
      "Stok yok",
      "<p>Seçili depoda taşınabilecek serbest stok yok.</p>",
      "",
    );
  const reference = crypto.randomUUID(),
    source = data.warehouse_id;
  show(
    "Depolar arası transfer",
    `<p>Çıkış deposu <b>${esc(currentSite().name)}</b></p>
  <label>Hedef depo<select required name="destination">${siteOptions(targets)}</select></label>
  <label>Ürün ve satılabilir stok<select required name="product_id">${options(null, true)}</select></label>` +
      field("Adet", "quantity", "number", 'min="1" max="1000000" value="1"') +
      field("Açıklama", "note", "text", 'value="Depolar arası transfer"') +
      '<p class="sub">Onayladığınızda stok hedef depoya geçer. Siparişlere ayrılan adetler taşınamaz.</p>',
    "Transferi onayla",
    async (f) => {
      const result = await api("transfers", {
        reference,
        source,
        destination: Number(f.destination),
        product_id: Number(f.product_id),
        quantity: Number(f.quantity),
        note: f.note,
      });
      return transferCode(result.id) + " tamamlandı.";
    },
  );
}

async function refresh(wid = data?.warehouse_id ?? 1) {
  const seq = ++refreshId;
  try {
    if (!user) return;
    const epoch = version;
    const next = await api("overview?warehouse_id=" + wid);
    const people = can("users") ? await api("users") : [];
    if (seq !== refreshId || epoch !== version || !user) return;
    data = next;
    $("site").innerHTML = siteOptions(data.warehouses);
    $("site").value = data.warehouse_id;
    users = people;
    $("error").textContent = "";
    render();
  } catch {
    $("error").textContent =
      "Veriler yüklenemedi. Bağlantıyı kontrol edip sayfayı yenileyin.";
  }
}
function go(next, f = "") {
  accountId = null;
  page = next;
  filter = f;
  query = "";
  render();
  window.scrollTo(0, 0);
}
function render() {
  disposeScan();
  $("actions").onclick = null;
  $("nav").innerHTML = Object.entries(pages)
    .map(([k, v]) => btn(k, icon(k) + v, k === page ? "active" : ""))
    .join("");
  $("title").textContent = pages[page];
  if (page === "procurement" && can("finance")) return buyingPage();
  if (page === "profit" && can("finance")) return profitPage();
  if (page === "scanner") return scanPage();
  if (page === "customers" && can("billing")) return accountPage();
  if (page === "sites") return sitesPage();
  if (page === "reports") return reportsPage();
  if (page === "users" && can("users")) {
    $("subtitle").textContent = "Hesapları, rolleri ve erişimi yönetin.";
    $("actions").innerHTML = btn(
      "invite",
      icon("plus") + "Yeni kullanıcı",
      "primary",
    );
    userList();
    return;
  }
  $("subtitle").textContent =
    page === "home"
      ? new Date(data.today + "T12:00:00").toLocaleDateString("tr-TR", {
          dateStyle: "full",
        })
      : {
          stock: "Fiziksel, ayrılan ve satışa hazır stoklar",
          orders: "Siparişleri ve sevkiyat durumlarını inceleyin.",
          moves: "Fiziksel stok giriş ve çıkışları",
        }[page];
  $("actions").innerHTML =
    btn("receive", icon("add") + "Stok girişi") +
    (page === "stock" && can("product")
      ? btn("product", icon("plus") + "Yeni ürün", "primary")
      : btn("order", icon("plus") + "Yeni sipariş", "primary"));
  if (page === "home") {
    dashboard();
    return;
  }
  const choices = {
    stock: { alert: "Kritik stoklar", ok: "Yeterli", empty: "Tükendi" },
    orders: label,
    moves: { in: "Girişler", out: "Çıkışlar" },
  }[page];
  $("content").innerHTML =
    `<div class="card"><div class="filter"><input type="search" id="search" aria-label="Ara" placeholder="${page === "orders" ? "Müşteri veya sipariş no" : "Ürün veya kod"} ara…" value="${esc(query)}"><select id="filter" aria-label="Filtrele"><option value="">Tümü</option>${Object.entries(
      choices,
    )
      .map(([k, v]) => `<option value="${k}">${v}</option>`)
      .join(
        "",
      )}</select><span id="count" class="sub"></span></div><div id="list"></div></div>`;
  $("filter").value = filter;
  $("filter").onchange = (e) => {
    filter = e.target.value;
    list();
  };
  $("search").oninput = (e) => {
    query = e.target.value;
    list();
  };
  list();
}
function orderTable(orders) {
  return table(
    ["Sipariş no", "Müşteri", "Oluşturulma", "Tutar", "Durum", "İşlem"],
    orders.map((o) => [
      num(o.id),
      esc(o.customer),
      date(o.created),
      money(o.total),
      badge(o.status, label[o.status]),
      btn("detail", "İncele", "link", o.id),
    ]),
  );
}
function list() {
  const matches = (s) =>
    s
      .toLocaleLowerCase("tr-TR")
      .includes(query.trim().toLocaleLowerCase("tr-TR"));
  let rows, html;
  if (page === "orders") {
    rows = data.orders.filter(
      (o) =>
        matches(num(o.id) + " " + o.customer) &&
        (!filter || o.status === filter),
    );
    html = orderTable(rows);
  } else if (page === "stock") {
    rows = data.products.filter(
      (p) =>
        matches(
          p.name + " " + p.sku + " " + p.category + " " + (p.barcode || ""),
        ) &&
        (!filter ||
          (filter === "alert" ? status(p) !== "ok" : filter === status(p))),
    );
    html = table(
      [
        "Ürün",
        "Kategori",
        "Birim fiyat",
        "Fiziksel",
        "Ayrılan",
        "Satılabilir",
        "Eşik",
        "Durum",
        "İşlem",
      ],
      rows.map((p) => [
        sku(p) + btn("label", "Etiket", "link", p.id),
        esc(p.category),
        money(p.price),
        p.stock,
        p.reserved,
        p.available,
        p.minimum,
        badge(
          status(p),
          { ok: "Yeterli", low: "Azaldı", empty: "Tükendi" }[status(p)],
        ),
        btn("receive", "Stok ekle", "link", p.id),
      ]),
    );
  } else {
    rows = data.movements.filter(
      (m) =>
        matches(m.name + " " + m.sku + " " + m.note) &&
        (!filter || (filter === "in" ? m.delta > 0 : m.delta < 0)),
    );
    html = table(
      ["Ürün", "Zaman", "İşlem", "Adet", "Açıklama", "Sipariş"],
      rows.map((m) => [
        sku(m),
        date(m.created),
        badge(m.delta > 0 ? "ok" : "low", m.delta > 0 ? "Giriş" : "Çıkış"),
        (m.delta > 0 ? "+" : "") + m.delta,
        esc(m.note),
        m.order_id ? btn("detail", num(m.order_id), "link", m.order_id) : "—",
      ]),
    );
  }
  $("count").textContent = rows.length + " kayıt";
  $("list").innerHTML = html;
}
function reportsPage() {
  $("subtitle").textContent = "Siparişler, stok hareketleri ve güncel envanter";
  $("actions").innerHTML = "";
  const first = new Date(data.today + "T12:00Z");
  first.setUTCDate(first.getUTCDate() - 29);
  $("content").innerHTML = `<form class="card reportRange" id="range">
  <label>Başlangıç<input type="date" name="start" required value="${first.toISOString().slice(0, 10)}"></label>
  <label>Bitiş<input type="date" name="end" required value="${data.today}"></label>
  <button class="primary">Raporu getir</button></form>
  <div id="preview" aria-live="polite"></div>`;
  const form = $("range"),
    preview = $("preview"),
    actions = $("actions");
  let attempt = 0;
  form.oninput = () => {
    attempt++;
    actions.replaceChildren();
    preview.textContent =
      "Yeni tarih aralığı için raporu getir düğmesine basın.";
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const ticket = ++attempt;
    const active = () => ticket === attempt && form.isConnected;
    const query = new URLSearchParams(new FormData(form));
    query.set("warehouse_id", data.warehouse_id);
    actions.replaceChildren();
    preview.textContent = "Rapor hazırlanıyor…";
    try {
      const result = await api("reports?" + query);
      if (!active()) return;
      const [summary, ...groups] = result.groups;
      const cards = summary.rows.map(([state, n, value]) => [
        state,
        n + " sipariş",
        money(value),
      ]);
      const low = groups[2].rows.filter((r) => r[4] <= r[5]).length;
      cards.push([
        "Güncel kritik stok",
        low + " ürün",
        "Tarih filtresinden bağımsız",
      ]);
      preview.innerHTML = `<div class="grid">${cards.map(([title, value, info]) => `<section class="card metric"><span class="label">${title}</span><strong>${value}</strong><small>${info}</small></section>`).join("")}</div><section class="card"><div class="reportTabs"></div><div id="reportBody"></div></section>`;
      const tabs = preview.querySelector(".reportTabs");
      groups.forEach((group, i) => {
        const button = document.createElement("button");
        button.textContent = group.name + " (" + group.rows.length + ")";
        button.onclick = () => {
          for (const item of tabs.children)
            item.setAttribute("aria-pressed", String(item === button));
          const note = [
            result.period +
              " · Oluşturma tarihine göre, güncel sipariş durumları",
            result.period +
              " · İşlem tarihine göre, girişler pozitif ve çıkışlar negatif",
            "Mevcut bakiyeler · Seçilen tarihlerden bağımsız",
          ][i];
          $("reportBody").innerHTML =
            `<p>${note}</p>` +
            table(
              group.heads,
              group.rows.map((row) =>
                row.map((v, k) =>
                  group.heads[k] === "Tutar (TL)" ? money(v) : esc(v),
                ),
              ),
            );
        };
        tabs.append(button);
      });
      tabs.firstChild.click();
      if (!can("export")) return;
      for (const format of ["xlsx", "pdf"]) {
        const b = document.createElement("button");
        b.textContent = format === "xlsx" ? "Excel indir" : "PDF indir";
        if (format === "xlsx") b.className = "primary";
        b.onclick = async () => {
          b.disabled = true;
          $("error").textContent = "";
          try {
            const r = await fetch(
              "/api/reports?" +
                query +
                "&format=" +
                format +
                "&revision=" +
                result.revision,
            );
            if (!active()) return;
            if (r.status === 401) return lock(false, "Oturumunuz sonlandı.");
            if (!r.ok)
              throw Error(
                r.status === 409
                  ? "Veriler değişti. Raporu yeniden getirin."
                  : "Dosya indirilemedi.",
              );
            const blob = await r.blob();
            if (!active()) return;
            const link = document.createElement("a");
            link.href = URL.createObjectURL(blob);
            link.download =
              "StockFlow_" +
              data.warehouse_id +
              "_" +
              query.get("start") +
              "_" +
              query.get("end") +
              "." +
              format;
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 30000);
          } catch (err) {
            if (active()) $("error").textContent = err.message;
          } finally {
            b.disabled = false;
          }
        };
        actions.append(b);
      }
    } catch (err) {
      if (active()) preview.textContent = err.message;
    }
  };
  form.requestSubmit();
}

function dashboard() {
  const p = data.products,
    orders = data.orders;
  const alerts = p
    .filter((x) => status(x) !== "ok")
    .sort((a, b) => a.available - b.available);
  const open = orders.filter((o) => o.status === "open");
  const cards = [
    [
      "money",
      "Stok değeri",
      money(sum(p, (x) => x.stock * x.price)),
      "Satış fiyatlarıyla",
      "",
    ],
    [
      "stock",
      "Toplam stok",
      sum(p, (x) => x.stock).toLocaleString("tr-TR") + " adet",
      p.length + " farklı ürün",
      "blue",
    ],
    [
      "orders",
      "Açık sipariş",
      open.length,
      money(sum(open, (o) => o.total)) + " tutarında",
      "violet",
    ],
    [
      "warn",
      "Kritik ürün",
      alerts.length,
      alerts.filter((x) => !x.available).length + " ürün tükendi",
      "orange",
    ],
  ];
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(data.today + "T12:00:00Z");
    d.setUTCDate(d.getUTCDate() + i - 6);
    return {
      day: d.toLocaleDateString("tr-TR", { weekday: "short", timeZone: "UTC" }),
      count: orders.filter((o) =>
        o.created.startsWith(d.toISOString().slice(0, 10)),
      ).length,
    };
  });
  const max = 4 * Math.ceil(Math.max(4, ...days.map((d) => d.count)) / 4);
  $("content").innerHTML =
    `<div class="grid">${cards.map(([i, t, v, s, c]) => `<div class="card metric"><div class="label">${t}<span class="tile ${c}">${icon(i)}</span></div><strong>${v}</strong><small>${s}</small></div>`).join("")}</div>
    <div class="split"><div class="card pad"><div class="row"><div><h2>Sipariş trafiği</h2><small>Son 7 günde oluşturulan siparişler</small></div><b>${sum(days, (d) => d.count)} sipariş</b></div>
    <div class="chart">${[0, 1, 2, 3, 4].map((i) => `<div class="axis" style="bottom:${25 * i}%"><span>${(max * i) / 4}</span></div>`).join("")}${days.map((d, i) => `<div class="bar ${i === 6 ? "last" : ""}" style="height:${(d.count * 100) / max}%"><b>${d.count}</b><span>${d.day}</span></div>`).join("")}</div></div>
    <div class="card pad"><div class="row"><h2>Stok uyarıları</h2>${btn("alerts", "Tümünü gör →", "link")}</div>
    <div class="alerts">${
      alerts
        .slice(0, 4)
        .map(
          (item) =>
            `<div class="row alert"><div>${sku(item)}</div>${badge(status(item), item.available ? item.available + " kaldı" : "Tükendi")}${btn("receive", "+ Ekle", "", item.id)}</div>`,
        )
        .join("") || '<div class="none">Kritik stokta ürün yok.</div>'
    }</div></div></div>
    <div class="card"><div class="row pad"><h2>Son siparişler</h2>${btn("orders", "Tümünü gör →", "link")}</div>${orderTable(orders.slice(0, 5))}</div>`;
}
const field = (title, name, type = "text", extra = "") =>
  `<label>${title}<input required name="${name}" type="${type}" ${type === "text" ? 'maxlength="80"' : ""} ${extra}></label>`;
const options = (id, available = false) =>
  data.products
    .filter((p) => !available || p.available > 0)
    .map(
      (p) =>
        `<option value="${p.id}" ${p.id === id ? "selected" : ""}>${esc(p.name)} · ${p.available} adet</option>`,
    )
    .join("");
function show(title, html, submit, handler) {
  $("mt").textContent = title;
  $("fields").innerHTML = html;
  $("msg").textContent = "";
  $("submit").textContent = submit;
  $("submit").hidden = !submit;
  $("submit").style.display = submit ? "flex" : "none";
  action = handler;
  if (!$("modal").open) $("modal").showModal();
}
function product() {
  show(
    "Yeni ürün · " + currentSite().name,
    field("Ürün adı", "name") +
      `<div class="row"><label>Ürün kodu<input required name="sku" pattern="[a-zA-Z0-9_\\-]{2,24}" maxlength="24" placeholder="AKS-101"></label>${field("Kategori", "category")}</div>` +
      '<label>Ambalaj barkodu (isteğe bağlı)<input name="barcode" maxlength="48" placeholder="Örn. 8691234567890"></label>' +
      field(
        "Birim satış fiyatı (₺)",
        "price",
        "number",
        'min="0.01" step="0.01" max="1000000"',
      ) +
      `<div class="row">${field("Açılış stoğu", "stock", "number", 'min="0" max="1000000" value="0"')}${field("Uyarı eşiği", "minimum", "number", 'min="0" max="1000000" value="5"')}</div>`,
    "Ürünü kaydet",
    async (f) => {
      await api("products", {
        warehouse_id: data.warehouse_id,
        ...f,
        price: Math.round(Number(f.price) * 100),
        stock: Number(f.stock),
        minimum: Number(f.minimum),
      });
      return "Ürün kaydedildi.";
    },
  );
}
function receive(id) {
  if (!data.products.length) return product();
  show(
    "Stok girişi · " + currentSite().name,
    `<label>Ürün<select name="pid">${options(id)}</select></label>` +
      field(
        "Gelen miktar",
        "quantity",
        "number",
        'min="1" max="1000000" value="1"',
      ) +
      field("Açıklama", "note", "text", 'value="Tedarikçi teslimatı"'),
    "Stoğa ekle",
    async (f) => {
      await api("products/" + f.pid + "/receipts", {
        warehouse_id: data.warehouse_id,
        quantity: Number(f.quantity),
        note: f.note,
      });
      return "Stok girişi kaydedildi.";
    },
  );
}
function addLine() {
  const used = new Set(
    [...$("lines").querySelectorAll("select")].map((el) => Number(el.value)),
  );
  const next = data.products.find((p) => p.available > 0 && !used.has(p.id));
  if (!next) {
    $("msg").textContent = "Seçilecek başka ürün yok.";
    return;
  }
  $("lines").insertAdjacentHTML(
    "beforeend",
    `<div class="line"><select aria-label="Ürün" required>${options(next.id, true)}</select><input aria-label="Adet" required type="number" value="1" min="1" max="1000000">${btn("remove", "×", "icon")}</div>`,
  );
  updateTotal();
}
function lineData() {
  return [...$("lines").children].map((el) => ({
    product_id: Number(el.querySelector("select").value),
    quantity: Number(el.querySelector("input").value),
  }));
}
function updateTotal() {
  $("msg").textContent = "";
  const lines = lineData();
  $("total").textContent = money(
    sum(
      lines,
      (l) =>
        data.products.find((p) => p.id === l.product_id).price * l.quantity,
    ),
  );
}
function order() {
  if (!data.products.some((p) => p.available > 0)) {
    show(
      "Satılabilir ürün yok",
      "<p>Önce ürün ekleyin veya stok girişi yapın.</p>" +
        btn(data.products.length ? "receive" : "product", "Stok oluştur"),
      "",
    );
    return;
  }
  const reference = crypto.randomUUID();
  show(
    "Yeni sipariş · " + currentSite().name,
    `<label>Müşteri kartı<select id="buyerId" name="customer_id"><option value="">Adı elle gir</option>${accountChoices()}</select></label>` +
      field("Müşteri", "customer") +
      '<h3>Ürün ve adet</h3><div id="lines"></div>' +
      btn("addline", "+ Satır ekle", "link") +
      '<div class="row total">Sipariş tutarı<b id="total"></b></div><p class="sub">Kaydettiğinizde ürünler ayrılır. Fiziksel stok sevkiyatta düşer.</p>',
    "Siparişi kaydet",
    async (f) => {
      const lines = lineData();
      if (!lines.length) throw new Error("En az bir ürün seçin.");
      const r = await api("orders", {
        warehouse_id: data.warehouse_id,
        customer: f.customer,
        customer_id: Number(f.customer_id) || null,
        reference,
        lines,
      });
      return num(r.id) + " oluşturuldu.";
    },
  );
  $("buyerId").onchange = () => {
    const c = data.customers.find((c) => c.id === Number($("buyerId").value));
    const input = $("fields").querySelector('[name="customer"]');
    input.readOnly = Boolean(c);
    input.value = c?.name || "";
  };
  $("lines").oninput = updateTotal;
  addLine();
}
function detail(id, mode) {
  const o = data.orders.find((item) => item.id === id);
  if (!o) return;
  const open = o.status === "open",
    cancel = mode === "cancel";
  show(
    "Sipariş " + num(id),
    `<div class="row"><b>${esc(o.customer)}</b>${badge(o.status, label[o.status])}</div><p class="sub">${date(o.created)}</p>` +
      table(
        ["Ürün", "Adet", "Tutar"],
        o.lines.map((l) => [sku(l), l.quantity, money(l.quantity * l.price)]),
      ) +
      `<div class="row total">Toplam<b>${money(o.total)}</b></div>` +
      (o.status === "shipped" && can("billing")
        ? o.invoice_id
          ? invoiceLink(o.invoice_id)
          : btn("invoice", "Fatura oluştur", "primary", o.id)
        : "") +
      (open
        ? cancel
          ? '<p class="danger">Sipariş iptal edilecek ve ayrılan ürünler tekrar satışa açılacak.</p>'
          : (can("shipped")
              ? "<p>Sevkiyatı onayladığınızda fiziksel stok düşer.</p>"
              : "") + btn("cancel", "Siparişi iptal et", "link danger", id)
        : ""),
    open
      ? cancel && can("cancelled")
        ? "İptali onayla"
        : can("shipped")
          ? "Sevkiyatı onayla"
          : ""
      : "",
    async () => {
      await api(
        "orders/" + id + "/" + (cancel ? "cancelled" : "shipped"),
        {},
        "PUT",
      );
      return cancel ? "Sipariş iptal edildi." : "Sevkiyat kaydedildi.";
    },
  );
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]");
  if (!b || $("submit").disabled) return;
  const { act, id } = b.dataset;
  if (!user || (rights[act] && !can(rights[act]))) return;
  if (Object.hasOwn(pages, act)) return go(act);
  switch (act) {
    case "statement":
      accountId = Number(id);
      return accountPage();
    case "invoice":
      return invoiceDialog(data.orders.find((o) => o.id === Number(id)));
    case "label": {
      const product = data.products.find((p) => p.id === Number(id));
      go("scanner", product.sku);
      return;
    }
    case "chooseSite":
      return switchSite(Number(id));
    case "newSite":
    case "renameSite":
      return editSite(Number(id));
    case "transfer":
      return transfer();
    case "logout":
      api("auth/logout", {})
        .then(() => lock())
        .catch(() => {
          $("error").textContent =
            "Çıkış tamamlanamadı. Bağlantıyı kontrol edin.";
        });
      break;
    case "invite":
    case "edit":
      editUser(Number(id));
      break;
    case "password":
      changePassword();
      break;
    case "alerts":
      go("stock", "alert");
      break;
    case "product":
      product();
      break;
    case "receive":
      receive(Number(id));
      break;
    case "order":
      order();
      break;
    case "detail":
      detail(Number(id));
      break;
    case "cancel":
      detail(Number(id), "cancel");
      break;
    case "close":
      $("modal").close();
      break;
    case "addline":
      addLine();
      break;
    case "remove":
      b.parentElement.remove();
      updateTotal();
      break;
  }
});
$("form").onsubmit = async (e) => {
  e.preventDefault();
  if (!action || $("submit").disabled || $("submit").hidden) return;
  $("submit").disabled = true;
  try {
    const message = await action(Object.fromEntries(new FormData(e.target)));
    $("modal").close();
    $("toast").textContent = message;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => ($("toast").textContent = ""), 3000);
    if (page !== "scanner") filter = "";
    query = "";
    await refresh();
  } catch (err) {
    $("msg").textContent = err.message;
  } finally {
    $("submit").disabled = false;
  }
};
document.addEventListener("visibilitychange", () => {
  if (document.hidden) pauseCamera();
  else if (!$("modal").open && user && page !== "scanner") session();
});
$("modal").addEventListener("close", () => {
  $("fields").replaceChildren();
  action = null;
});
session();
