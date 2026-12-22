// The decoder runs locally. Only a successfully read text value reaches the API.
let disposeScan = () => {},
  pauseCamera = () => {};
function decodeFrame(source) {
  const z = window.ZXing;
  if (!z) throw Error("Kod okuyucu yüklenemedi. Kodu elle girebilirsiniz.");
  const w = source.videoWidth || source.width,
    h = source.videoHeight || source.height;
  if (!w || !h) return null;
  const scale = Math.min(1, 1600 / Math.max(w, h));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
  const reader = new z.MultiFormatReader();
  const hints = new Map();
  hints.set(
    z.DecodeHintType.POSSIBLE_FORMATS,
    ["QR_CODE", "CODE_128", "CODE_39", "EAN_13", "EAN_8", "UPC_A", "ITF"].map(
      (k) => z.BarcodeFormat[k],
    ),
  );
  hints.set(z.DecodeHintType.TRY_HARDER, true);
  const bitmap = new z.BinaryBitmap(
    new z.HybridBinarizer(new z.HTMLCanvasElementLuminanceSource(canvas)),
  );
  try {
    return reader.decode(bitmap, hints).getText();
  } catch {
    return null;
  } finally {
    reader.reset();
  }
}

function scanPage() {
  $("title").textContent = "Barkod ve QR";
  $("subtitle").textContent =
    currentSite().name + " · Ürünü bulun veya etiket oluşturun.";
  $("actions").replaceChildren();
  $("content").innerHTML = `<div id="scanGrid">
  <section class="card pad"><h2>Kod okut</h2>
  <div class="viewfinder"><video id="camera" muted autoplay playsinline hidden></video>
  <div id="lensHint">${icon("scanner")}<span>Çizgili barkod veya QR kod</span></div></div>
  <div class="scanButtons"><button type="button" id="startCam" class="primary">Kamerayı aç</button><button type="button" id="readFile">Görsel seç</button></div>
  <input type="file" id="scanFile" accept="image/png,image/jpeg,image/webp" hidden>
  <p id="scanStatus" role="status">Görüntüler cihazınızda işlenir.</p>
  <form id="scanForm"><label for="scanCode">Ürün kodu veya barkod</label><div class="row"><input required id="scanCode" autocomplete="off" maxlength="48" placeholder="Yazın veya okuyucuyla okutun"><button type="submit">Bul</button></div></form>
  <label>Katalogdan seç<select id="pickSku"><option value="">Ürün seçin</option>${data.products.map((p) => `<option value="${esc(p.sku)}">${esc(p.name)} · ${esc(p.sku)}</option>`).join("")}</select></label></section>
  <section class="card pad" id="scanResult" aria-live="polite"></section></div>`;
  const result = $("scanResult"),
    video = $("camera"),
    status = $("scanStatus"),
    start = $("startCam"),
    input = $("scanCode"),
    pick = $("pickSku");
  let stream = null,
    timeout,
    seq = 0,
    closed = false;
  function blank() {
    result.innerHTML = `<div class="scanBlank">${icon("store")}<h2>Ürün ve etiket bilgileri</h2><p>Okutulan ürünün bu depodaki stoklarını görün. Barkod ve QR kodunu indirmek için katalogdan da seçim yapabilirsiniz.</p></div>`;
  }
  function stop() {
    seq++;
    delete start.dataset.pending;
    clearTimeout(timeout);
    stream?.getTracks().forEach((t) => t.stop());
    stream = null;
    video.srcObject = null;
    video.hidden = true;
    $("lensHint").hidden = false;
    start.textContent = "Kamerayı aç";
  }
  pauseCamera = () => {
    if (stream || start.dataset.pending) {
      stop();
      status.textContent = "Kamera kapatıldı.";
    }
  };
  disposeScan = () => {
    closed = true;
    stop();
    disposeScan = pauseCamera = () => {};
  };
  async function lookup(code) {
    stop();
    const ticket = seq;
    filter = "";
    input.value = code.trim();
    pick.value = "";
    blank();
    if (!/^[a-z0-9_-]{2,48}$/i.test(code.trim())) {
      status.textContent =
        "Desteklenmeyen kod. Ürün etiketi veya ambalaj barkodu kullanın.";
      return;
    }
    status.textContent = "Ürün aranıyor…";
    try {
      const p = await api(
        "scan?" +
          new URLSearchParams({
            code: code.trim(),
            warehouse_id: data.warehouse_id,
          }),
      );
      if (closed || ticket !== seq) return;
      filter = p.sku;
      pick.value = p.sku;
      status.textContent = "Ürün bulundu. Stok miktarı değişmedi.";
      const base = "/api/products/" + p.id + "/label/";
      result.innerHTML = `<div class="row"><h2>${esc(p.name)}</h2>${badge(p.available === 0 ? "empty" : p.available <= p.minimum ? "low" : "ok", p.available + " adet")}</div>
        <small>${esc(p.category)} · ${money(p.price)}</small>
        <div class="balances">${[
          ["Fiziksel", p.stock],
          ["Ayrılan", p.reserved],
          ["Satılabilir", p.available],
        ]
          .map(
            ([name, n]) =>
              `<div><small>${name}</small><strong>${n}</strong></div>`,
          )
          .join("")}</div>
        <div class="labelPreview"><img src="${base}barcode" alt="Code 128 barkod"><img src="${base}qr" alt="QR kod"><strong>${esc(p.sku)}</strong></div>
        <div class="downloads"><a href="${base}barcode" download="${p.sku}-barcode.png">Barkod PNG</a><a href="${base}qr" download="${p.sku}-qr.png">QR PNG</a><a href="${base}pdf" download="${p.sku}-label.pdf">Etiket PDF</a></div>
        <div class="row packaging"><div><small>Ambalaj barkodu</small><b>${esc(p.barcode || "Tanımlanmadı")}</b></div>${can("product") ? '<button id="aliasEdit" type="button">Düzenle</button>' : ""}</div>
        ${btn("receive", icon("add") + "Stok girişi", "primary", p.id)}`;
      if (window.matchMedia("(max-width:800px)").matches)
        result.scrollIntoView({ block: "nearest" });
      if ($("aliasEdit"))
        $("aliasEdit").onclick = () =>
          show(
            "Ambalaj barkodu",
            `<p>${esc(p.name)} · ${esc(p.sku)}</p><label>Ek barkod<input name="code" maxlength="48" value="${esc(p.barcode || "")}"></label><small>Boş kaydederek bağı kaldırabilirsiniz. Ürün kodu ve basılı etiketler geçerli kalır.</small>`,
            "Kaydet",
            async (f) => {
              await api("products/" + p.id + "/barcode", f, "PUT");
              filter = p.sku;
              return "Barkod güncellendi.";
            },
          );
    } catch (err) {
      if (!closed && ticket === seq) {
        status.textContent = err.message;
        input.select();
      }
    }
  }
  function tick(ticket) {
    if (closed || ticket !== seq) return;
    try {
      const value = video.readyState >= 2 && decodeFrame(video);
      if (value) {
        lookup(value);
        return;
      }
      timeout = setTimeout(() => tick(ticket), 280);
    } catch (err) {
      stop();
      status.textContent = err.message;
    }
  }
  start.onclick = async () => {
    if (stream || start.dataset.pending) {
      pauseCamera();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      status.textContent =
        "Kamera kullanılamıyor. HTTPS veya localhost üzerinden açın ya da görsel seçin.";
      return;
    }
    stop();
    blank();
    filter = "";
    input.value = "";
    pick.value = "";
    const ticket = seq;
    start.dataset.pending = "1";
    start.textContent = "Kapat";
    status.textContent = "Kamera izni bekleniyor…";
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } },
        audio: false,
      });
      if (closed || ticket !== seq) {
        media.getTracks().forEach((t) => t.stop());
        return;
      }
      stream = media;
      video.srcObject = media;
      video.hidden = false;
      $("lensHint").hidden = true;
      await video.play();
      if (closed || ticket !== seq) return;
      status.textContent = "Kodu tam olarak kadraja alın.";
      stream.getVideoTracks()[0].onended = () => {
        if (ticket === seq) pauseCamera();
      };
      tick(ticket);
    } catch (err) {
      if (closed || ticket !== seq) return;
      stop();
      status.textContent =
        err.name === "NotAllowedError"
          ? "Kamera izni verilmedi. Görsel seçebilir veya kodu yazabilirsiniz."
          : "Kamera açılamadı. Görsel seçebilir veya kodu yazabilirsiniz.";
    }
  };
  $("readFile").onclick = () => {
    pauseCamera();
    $("scanFile").click();
  };
  $("scanFile").onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    e.target.value = "";
    stop();
    const ticket = seq;
    blank();
    filter = "";
    input.value = "";
    pick.value = "";
    let image;
    try {
      if (
        file.size > 12 * 1024 * 1024 ||
        !["image/png", "image/jpeg", "image/webp"].includes(file.type)
      )
        throw Error();
      image = await createImageBitmap(file);
      if (closed || ticket !== seq) return;
      const code = decodeFrame(image);
      if (code) await lookup(code);
      else
        status.textContent =
          "Kod okunamadı. Tek bir etiketi net gösteren bir görsel seçin.";
    } catch {
      if (!closed && ticket === seq)
        status.textContent =
          "Görsel açılamadı. En fazla 12 MB boyutunda PNG, JPEG veya WebP seçin.";
    } finally {
      image?.close();
    }
  };
  $("scanForm").onsubmit = (e) => {
    e.preventDefault();
    lookup(input.value);
  };
  pick.onchange = () => {
    if (pick.value) lookup(pick.value);
    else {
      stop();
      filter = "";
      input.value = "";
      status.textContent = "Ürün seçin.";
      blank();
    }
  };
  if (filter) lookup(filter);
  else {
    blank();
    input.focus({ preventScroll: true });
  }
}

window.addEventListener("pagehide", () => pauseCamera());
