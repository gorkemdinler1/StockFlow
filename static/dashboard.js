// Shared application shell. All results and charts use the selected warehouse.
let period = 7,
  measure = "value",
  lastLoad;
const navSections = [
  ["Çalışma alanı", ["home", "orders", "customers", "procurement"]],
  ["Envanter", ["stock", "moves", "sites", "scanner"]],
  ["Yönetim", ["reports", "profit", "users"]],
];
function showMenu(open) {
  document.body.classList.toggle("menuOpen", open);
  $("menu").setAttribute("aria-expanded", String(open));
  if (open) $("closeMenu").focus();
}
function closeShell() {
  showMenu(false);
  if ($("profile")) $("profile").open = false;
  $("finder").close();
  $("lookup").value = "";
  $("matches").replaceChildren();
}
function accountMenu() {
  $("account").innerHTML =
    `<details id="profile"><summary aria-label="Hesap menüsü"><span class="avatar">${esc(user.username.slice(0, 2).toLocaleUpperCase("tr-TR"))}</span><span class="who"><b>${esc(user.username)}</b><small>${roles[user.role]}</small></span>${icon("down")}</summary><div class="profileOptions">${btn("password", icon("key") + "Parolam")}${btn("logout", icon("logout") + "Çıkış yap")}</div></details>`;
}
function initShell() {
  $("menu").innerHTML = icon("menu");
  $("openSearch").innerHTML =
    icon("search") + "<span>Ürün veya sipariş ara…</span><kbd>Ctrl K</kbd>";
  $("whMark").innerHTML = icon("store");
  $("docs").innerHTML = icon("docs") + "API dokümanı" + icon("right");
  $("reloadData").innerHTML = icon("refresh");
  $("reloadData").onclick = async () => {
    const control = $("reloadData");
    control.disabled = true;
    try {
      await refresh();
    } finally {
      control.disabled = false;
    }
  };
  $("notifications").onclick = () => go("stock", "alert");
  $("menu").onclick = () => showMenu(true);
  $("closeMenu").onclick = $("shade").onclick = () => {
    showMenu(false);
    $("menu").focus();
  };
  document.addEventListener("click", (e) => {
    if (!e.target.closest("summary") && $("profile")) $("profile").open = false;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") showMenu(false);
    if (
      (e.ctrlKey || e.metaKey) &&
      e.key.toLowerCase() === "k" &&
      user &&
      data &&
      !$("modal").open
    ) {
      e.preventDefault();
      openFinder();
    }
  });
  $("openSearch").onclick = openFinder;
  $("exitSearch").onclick = closeShell;
  $("lookup").oninput = searchWorkspace;
}
function renderShell() {
  closeShell();
  const alerts = data.products.filter((p) => status(p) !== "ok").length;
  $("notifications").innerHTML = icon("bell") + (alerts ? "<i></i>" : "");
  $("notifications").title = alerts + " kritik ürün";
  $("reloadData").title =
    "Yenile · Son güncelleme " + lastLoad.toLocaleTimeString("tr-TR");
  $("nav").innerHTML = navSections
    .map(([group, keys]) => {
      const items = keys
        .map((k) =>
          btn(
            k,
            icon(k) +
              pages[k] +
              (k === "orders" && data.orders.some((o) => o.status === "open")
                ? `<span class="navCount">${data.orders.filter((o) => o.status === "open").length}</span>`
                : ""),
            k === page ? "active" : "",
          ),
        )
        .join("");
      return items
        ? `<div class="navGroup"><div class="groupName">${group}</div>${items}</div>`
        : "";
    })
    .join("");
  $("nav").querySelector(".active")?.setAttribute("aria-current", "page");
}
function openFinder() {
  if (!data) return;
  $("lookup").value = "";
  searchWorkspace();
  $("finder").showModal();
  $("lookup").focus();
}
function searchWorkspace() {
  const q = $("lookup").value.trim().toLocaleLowerCase("tr-TR");
  const match = (s) => s.toLocaleLowerCase("tr-TR").includes(q);
  const entries = Object.entries(pages)
    .filter(([k, v]) => (!rights[k] || can(rights[k])) && match(v))
    .map(([k, v]) => [k, v, "Sayfa", () => go(k)]);
  if (q) {
    for (const p of data.products
      .filter((p) => match([p.name, p.sku, p.barcode, p.category].join(" ")))
      .slice(0, 6)) {
      entries.push([
        "stock",
        p.name,
        p.sku + " · " + p.available + " adet",
        () => {
          go("stock");
          $("search").value = query = p.sku;
          list();
        },
      ]);
    }
    for (const o of data.orders
      .filter((o) => match(num(o.id) + " " + o.customer))
      .slice(0, 6)) {
      entries.push([
        "orders",
        num(o.id) + " · " + o.customer,
        label[o.status],
        () => detail(o.id),
      ]);
    }
  }
  $("matches").innerHTML =
    entries
      .map(
        ([k, title, sub]) =>
          `<button>${icon(k)}<span>${esc(title)}</span><small>${esc(sub)}</small></button>`,
      )
      .join("") || '<p class="none">Sonuç bulunamadı.</p>';
  $("matches")
    .querySelectorAll("button")
    .forEach(
      (b, i) =>
        (b.onclick = () => {
          closeShell();
          entries[i][3]();
        }),
    );
  $("lookup").onkeydown = (e) => {
    if (e.key === "Enter") $("matches").querySelector("button")?.click();
    if (e.key === "ArrowDown") $("matches").querySelector("button")?.focus();
  };
}

const fmtQty = (n) => n.toLocaleString("tr-TR");
const chartColors = ["#059c86", "#f4ab3c", "#f06464"];
const compact = (n) =>
  n >= 1000000
    ? Number((n / 1000000).toFixed(2)).toLocaleString("tr-TR") + " Mn"
    : n >= 1000
      ? Number((n / 1000).toFixed(1)).toLocaleString("tr-TR") + " bin"
      : fmtQty(n);
function dailyActivity(snapshot, length) {
  const days = new Map(),
    products = new Map();
  for (let i = length - 1; i >= 0; i--) {
    const dt = new Date(snapshot.today + "T12:00:00Z");
    dt.setUTCDate(dt.getUTCDate() - i);
    const key = dt.toISOString().slice(0, 10);
    days.set(key, {
      key,
      label: dt.toLocaleDateString("tr-TR", {
        day: "numeric",
        month: "short",
        timeZone: "UTC",
      }),
      orders: 0,
      ordered: 0,
      shipped: 0,
      sales: 0,
    });
  }
  const shippedOn = new Map();
  for (const m of snapshot.movements)
    if (m.order_id && m.delta < 0)
      shippedOn.set(m.order_id, m.created.slice(0, 10));
  for (const o of snapshot.orders) {
    const d = days.get(o.created.slice(0, 10));
    if (d) {
      d.orders++;
      d.ordered += o.total;
    }
    const ship = days.get(shippedOn.get(o.id));
    if (!ship || o.status !== "shipped") continue;
    ship.shipped++;
    ship.sales += o.total;
    for (const line of o.lines) {
      const item = products.get(line.product_id) || {
        name: line.name,
        sku: line.sku,
        units: 0,
        value: 0,
      };
      item.units += line.quantity;
      item.value += line.quantity * line.price;
      products.set(line.product_id, item);
    }
  }
  return {
    days: [...days.values()],
    ranking: [...products.values()].sort((a, b) => b.value - a.value),
  };
}

function activityPlot(days) {
  const cash = measure === "value";
  const a = cash ? "ordered" : "orders",
    b = cash ? "sales" : "shipped";
  const format = (n) => (cash ? money(n) : fmtQty(n) + " sipariş");
  const max = Math.max(1, ...days.flatMap((d) => [d[a], d[b]]));
  const power = 10 ** Math.floor(Math.log10(max / 4));
  const step = Math.max(
    cash ? 100 : 1,
    Math.ceil(Math.ceil(max / 4 / power) * power),
  );
  const x = (i) => ((i + 0.5) * 700) / days.length,
    y = (n) => 180 - (n / step) * 44;
  const points = days.map((d, i) => [x(i), y(d[b])]);
  let line = "M" + points[0].join(" ");
  for (let i = 1; i < points.length; i++) {
    const [px, py] = points[i - 1],
      [cx, cy] = points[i],
      dx = (cx - px) * 0.42;
    line += ` C${px + dx} ${py} ${cx - dx} ${cy} ${cx} ${cy}`;
  }
  const labels = Array.from(
    { length: 5 },
    (_, i) =>
      `<div class="gridLine" style="bottom:${(i * 44) / 1.8}%"><span>${cash ? "₺" + compact((i * step) / 100) : fmtQty(i * step)}</span></div>`,
  ).join("");
  const hit = days
    .map(
      (d, i) =>
        `<button type="button" class="dayPoint" aria-label="${d.label}, oluşturulan ${format(d[a])}, sevk edilen ${format(d[b])}"><i class="column" style="height:${(180 - y(d[a])) / 1.8}%"></i><i class="dot" style="top:${y(d[b]) / 1.8}%"></i><span class="xTick" ${i % Math.ceil(days.length / 7) === 0 ? "" : "hidden"}>${d.label}</span></button>`,
    )
    .join("");
  $("activity").innerHTML =
    `<div class="plot">${labels}<div class="dayRow">${hit}</div>
  <svg class="curve" preserveAspectRatio="none" viewBox="0 0 700 180" aria-hidden="true"><defs><linearGradient id="fade" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#0bb499" stop-opacity=".23"/><stop offset="1" stop-color="#0bb499" stop-opacity=".015"/></linearGradient></defs>
  <path d="${line} L${x(days.length - 1)} 180 L${x(0)} 180 Z" fill="url(#fade)"/><path d="${line}" fill="none" stroke="#049c86" stroke-width="2.8" vector-effect="non-scaling-stroke"/></svg>
  <div id="chartTip" hidden></div></div>`;
  const tip = $("chartTip");
  $("activity")
    .querySelectorAll(".dayPoint")
    .forEach((el, i) => {
      const d = days[i];
      function reveal() {
        tip.innerHTML = `<b>${d.label}</b><span>Oluşturulan <b>${format(d[a])}</b></span><span>Sevk edilen <b>${format(d[b])}</b></span>`;
        tip.hidden = false;
        tip.style.left =
          Math.max(
            -30,
            Math.min(
              el.offsetLeft + el.offsetWidth / 2 - tip.offsetWidth / 2,
              el.parentElement.offsetWidth - tip.offsetWidth,
            ),
          ) + "px";
      }
      el.onmouseenter = el.onfocus = el.onclick = reveal;
      el.onmouseleave = el.onblur = () => {
        tip.hidden = true;
      };
    });
  $("plotTotal").textContent = format(sum(days, (d) => d[b]));
  $("plotCaption").textContent = cash
    ? "Sevk edilen satış tutarı"
    : "Sevk edilen siparişler";
}
function stockRing(products) {
  const groups = [
    ["ok", "Yeterli"],
    ["low", "Düşük"],
    ["empty", "Tükendi"],
  ].map(([key, name], i) => ({
    key,
    name,
    color: chartColors[i],
    count: products.filter((p) => status(p) === key).length,
  }));
  let offset = 0;
  const total = products.length;
  const slices = groups
    .map((g) => {
      if (!g.count) return "";
      const size = (100 * g.count) / total;
      const gap = size === 100 ? 0 : Math.min(1.3, size / 3);
      const arc = `<circle cx="80" cy="80" r="66" pathLength="100" stroke="${g.color}" stroke-dasharray="${size - gap} ${100 - size + gap}" stroke-dashoffset="${-offset - gap / 2}" data-stock="${g.key}"><title>${g.name} · ${g.count} ürün</title></circle>`;
      offset += size;
      return arc;
    })
    .join("");
  return `<div class="ring"><svg viewBox="0 0 160 160" role="img" aria-label="Stok durumu">${slices || '<circle cx="80" cy="80" r="66" stroke="#edf1f6"/>'}</svg><div><b>${total}</b><small>Ürün çeşidi</small></div></div><div class="ringLegend">${groups.map((g) => `<button data-stock="${g.key}"><i style="background:${g.color}"></i>${g.name}<b>${g.count}</b><small>%${total ? Math.round((100 * g.count) / total) : 0}</small></button>`).join("")}</div>`;
}
function rankChart(rows, color, unitLabel) {
  return rows.length
    ? rows
        .slice(0, 5)
        .map(
          (r) =>
            `<div class="rank"><div class="row"><span>${esc(r.name)} <small>${fmtQty(r.units)} ${unitLabel}</small></span><b>${money(r.value)}</b></div><div class="track"><i style="width:${(100 * r.value) / rows[0].value}%;background:${color}"></i></div></div>`,
        )
        .join("")
    : '<p class="none">Gösterilecek veri yok.</p>';
}
function dashboard() {
  const p = data.products,
    orders = data.orders,
    open = orders.filter((o) => o.status === "open");
  const alerts = p
    .filter((x) => status(x) !== "ok")
    .sort((a, b) => a.available - b.available);
  const total = sum(p, (x) => x.stock),
    reserved = sum(p, (x) => x.reserved);
  const categories = new Map();
  for (const item of p) {
    const group = categories.get(item.category) || {
      name: item.category,
      units: 0,
      value: 0,
    };
    group.units += item.stock;
    group.value += item.stock * item.price;
    categories.set(item.category, group);
  }
  const metrics = [
    [
      "money",
      "Stok değeri",
      money(sum(p, (x) => x.price * x.stock)),
      "Satış fiyatlarıyla",
      "stock",
      "",
    ],
    [
      "stock",
      "Toplam stok",
      fmtQty(total),
      fmtQty(reserved) + " adet ayrıldı",
      "stock",
      "",
    ],
    [
      "orders",
      "Açık sipariş",
      fmtQty(open.length),
      money(sum(open, (o) => o.total)) + " tutarında",
      "orders",
      "open",
    ],
    [
      "warn",
      "Kritik stok",
      fmtQty(alerts.length),
      alerts.filter((x) => !x.available).length + " ürün tükendi",
      "stock",
      "alert",
    ],
  ];
  const more = (target, title = "Tümünü gör") =>
    btn(target, title + icon("arrow"), "link seeAll");
  const head = (title, action = "") =>
    `<div class="dashHead"><h2>${title}</h2>${action}</div>`;
  const recent = orders.slice(0, 5);
  $("content").innerHTML = `<div class="overview">
  <div class="kpis">${metrics.map(([ico, title, n, sub], i) => `<button class="card kpi tone${i}" data-metric="${i}"><span class="kpiTitle"><i>${icon(ico)}</i>${title}${icon("right")}</span><strong>${n}${i === 1 ? " <em>adet</em>" : ""}</strong><small>${sub}</small></button>`).join("")}</div>
  <div class="dashRow">
  <section class="card graphPanel">
    ${head("Satış ve siparişler", `<select aria-label="Grafik dönemi" id="period">${[7, 14, 30].map((n) => `<option value="${n}" ${period === n ? "selected" : ""}>Son ${n} gün</option>`).join("")}</select>`)}
    <div class="chartInfo"><div><strong id="plotTotal"></strong><small id="plotCaption"></small></div>
    <div class="segmented"><button data-unit="value">Tutar</button><button data-unit="count">Sipariş</button></div></div>
    <div id="activity"></div>
    <div class="keys"><span><i></i>Oluşturulan</span><span><i></i>Sevk edilen</span></div>
  </section>
  <section class="card distribution">${head("Stok durumu", btn("stock", icon("right"), "icon"))}
    ${stockRing(p)}
  </section>
  </div>
  <div class="dashRow">
    <section class="card recent">${head("Son siparişler", more("orders"))}
      ${table(
        ["Sipariş", "Müşteri", "Tutar", "Durum", ""],
        recent.map((o) => [
          btn("detail", num(o.id), "link orderNo", o.id),
          esc(o.customer),
          "<b>" + money(o.total) + "</b>",
          badge(o.status, label[o.status]),
          btn(
            "detail",
            icon("right") + '<span class="srOnly">İncele</span>',
            "icon",
            o.id,
          ),
        ]),
      )}
    </section>
    <section class="card attention">${head("Stok uyarıları", more("alerts"))}
      <div class="needs">${
        alerts
          .slice(0, 5)
          .map(
            (item) =>
              `<div class="need"><span class="articleIcon">${icon(item.category === "Aydınlatma" ? "lamp" : item.category === "Aksesuar" ? "monitor" : "stock")}</span><div>${sku(item)}</div>${badge(status(item), item.available ? fmtQty(item.available) + " adet" : "Tükendi")}${btn("receive", icon("plus") + '<span class="srOnly">Stok ekle</span>', "addStock", item.id)}</div>`,
          )
          .join("") || '<p class="none">Kritik stokta ürün yok.</p>'
      }</div>
    </section>
  </div>
  <div class="dashRow ranks">
    <section class="card">${head("En çok satış getiren ürünler", '<small id="rankPeriod"></small>')}<div id="salesRanking"></div></section>
    <section class="card">${head("Kategoriye göre stok değeri")}<div>${rankChart(
      [...categories.values()]
        .filter((c) => c.value)
        .sort((a, b) => b.value - a.value),
      "#7989df",
      "adet",
    )}</div></section>
  </div>
  </div>`;
  $("content")
    .querySelectorAll("[data-metric]")
    .forEach((el) => {
      const [, , , , target, f] = metrics[Number(el.dataset.metric)];
      el.onclick = () => go(target, f);
    });
  $("content")
    .querySelectorAll("[data-stock]")
    .forEach((el) => (el.onclick = () => go("stock", el.dataset.stock)));
  $("content")
    .querySelector(".distribution button")
    .setAttribute("aria-label", "Ürünlere git");
  function plot() {
    const { days, ranking } = dailyActivity(data, period);
    $("rankPeriod").textContent = "Son " + period + " gün";
    $("salesRanking").innerHTML = rankChart(ranking, "#10af94", "adet");
    $("content")
      .querySelectorAll("[data-unit]")
      .forEach((el) => {
        el.setAttribute("aria-pressed", String(measure === el.dataset.unit));
        el.onclick = () => {
          measure = el.dataset.unit;
          plot();
        };
      });
    activityPlot(days);
  }
  $("period").onchange = (e) => {
    period = Number(e.target.value);
    plot();
  };
  plot();
}
