const $ = (id) => document.getElementById(id);
const paths = {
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
  orders: "Siparişler",
  moves: "Hareketler",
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
$("warehouse").innerHTML = icon("store");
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
  product: "product",
  receive: "receive",
  order: "order",
  cancel: "cancelled",
  users: "users",
  invite: "users",
  edit: "users",
};
function lock(setup = false, message = "") {
  version++;
  clearTimeout(expireTimer);
  clearTimeout(toastTimer);
  user = null;
  data = null;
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
async function refresh() {
  try {
    if (!user) return;
    const epoch = version;
    const next = await api("overview");
    const people = can("users") ? await api("users") : [];
    if (epoch !== version || !user) return;
    data = next;
    users = people;
    $("error").textContent = "";
    render();
  } catch {
    $("error").textContent =
      "Veriler yüklenemedi. Bağlantıyı kontrol edip sayfayı yenileyin.";
  }
}
function go(next, f = "") {
  page = next;
  filter = f;
  query = "";
  render();
  window.scrollTo(0, 0);
}
function render() {
  $("nav").innerHTML = Object.entries(pages)
    .map(([k, v]) => btn(k, icon(k) + v, k === page ? "active" : ""))
    .join("");
  $("title").textContent = pages[page];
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
        matches(p.name + " " + p.sku + " " + p.category) &&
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
        sku(p),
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
    "Yeni ürün",
    field("Ürün adı", "name") +
      `<div class="row"><label>Ürün kodu<input required name="sku" pattern="[a-zA-Z0-9_\\-]{2,24}" maxlength="24" placeholder="AKS-101"></label>${field("Kategori", "category")}</div>` +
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
    "Stok girişi",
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
    "Yeni sipariş",
    field("Müşteri", "customer") +
      '<h3>Ürün ve adet</h3><div id="lines"></div>' +
      btn("addline", "+ Satır ekle", "link") +
      '<div class="row total">Sipariş tutarı<b id="total"></b></div><p class="sub">Kaydettiğinizde ürünler ayrılır. Fiziksel stok sevkiyatta düşer.</p>',
    "Siparişi kaydet",
    async (f) => {
      const lines = lineData();
      if (!lines.length) throw new Error("En az bir ürün seçin.");
      const r = await api("orders", { customer: f.customer, reference, lines });
      return num(r.id) + " oluşturuldu.";
    },
  );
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
    filter = "";
    query = "";
    await refresh();
  } catch (err) {
    $("msg").textContent = err.message;
  } finally {
    $("submit").disabled = false;
  }
};
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !$("modal").open && user) session();
});
$("modal").addEventListener("close", () => {
  $("fields").replaceChildren();
  action = null;
});
session();
