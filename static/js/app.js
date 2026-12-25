const CART_KEY = "kisync_cart_v1";

function showToast(msg) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.remove("show"), 3200);
}

function getCart() {
  try {
    return JSON.parse(localStorage.getItem(CART_KEY) || "[]");
  } catch {
    return [];
  }
}

function saveCart(cart) {
  localStorage.setItem(CART_KEY, JSON.stringify(cart));
  updateCartBadge();
}

function updateCartBadge() {
  const cart = getCart();
  const count = cart.reduce((acc, item) => acc + item.quantity, 0);
  const badge = document.getElementById("cartBadge");
  if (badge) badge.textContent = Number.isInteger(count) ? count : count.toFixed(1);
}

function stepCardQty(spanId, delta, maxStock) {
  const el = document.getElementById(spanId);
  if (!el) return;
  const cur = parseFloat(el.textContent || "1");
  const next = Math.max(1, Math.min(maxStock || 999, cur + delta));
  el.textContent = Number.isInteger(next) ? next : next.toFixed(1);
}

function addCardToCart(product, spanId) {
  const el = document.getElementById(spanId);
  const qty = el ? parseFloat(el.textContent || "1") : 1;
  addToCart(product, qty);
}

function addToCart(product, qty = 1) {
  const cart = getCart();
  const existing = cart.find((i) => i.product_id === product.id);
  const step = Math.max(0.5, Number(qty || 1));
  if (existing) {
    if (existing.quantity + step > product.stock_qty) {
      showToast(`Only ${product.stock_qty} ${product.unit} available in stock.`);
      return;
    }
    existing.quantity = Math.round((existing.quantity + step) * 100) / 100;
  } else {
    if (product.stock_qty < step) {
      showToast(`Only ${product.stock_qty} ${product.unit} available in stock.`);
      return;
    }
    cart.push({
      product_id: product.id,
      name: product.name,
      price: Number(product.price),
      unit: product.unit,
      farm_name: product.farm_name,
      distance_km: Number(product.distance_km || 5),
      max_stock: Number(product.stock_qty),
      quantity: step,
    });
  }
  saveCart(cart);
  renderCart();
  showToast(`Added ${step} ${product.unit} of ${product.name} to basket.`);
}

function addExactToCart(item) {
  const cart = getCart();
  const existing = cart.find((i) => i.product_id === item.product_id);
  if (existing) {
    existing.quantity = Math.min(item.max_stock || 999, Math.round((existing.quantity + item.quantity) * 100) / 100);
  } else {
    cart.push(item);
  }
  saveCart(cart);
  renderCart();
}

function changeCartQty(productId, delta) {
  const cart = getCart();
  const item = cart.find((i) => i.product_id === productId);
  if (!item) return;
  const next = Math.round((item.quantity + delta) * 100) / 100;
  if (next <= 0) {
    saveCart(cart.filter((i) => i.product_id !== productId));
  } else if (next > item.max_stock) {
    showToast(`Max available stock is ${item.max_stock} ${item.unit}.`);
    return;
  } else {
    item.quantity = next;
    saveCart(cart);
  }
  renderCart();
}

function clearCart() {
  saveCart([]);
  renderCart();
}

function openCartDrawer() {
  document.getElementById("drawerBackdrop")?.classList.add("open");
  document.getElementById("cartDrawer")?.classList.add("open");
  renderCart();
}

function closeCartDrawer() {
  document.getElementById("drawerBackdrop")?.classList.remove("open");
  document.getElementById("cartDrawer")?.classList.remove("open");
}

function computeDistanceSlab(distanceKm, fulfilment) {
  if (fulfilment === "pickup") {
    return { fee: 0, label: "Farm / Collection Point Pickup (₹0)" };
  }
  const d = Math.max(0, Number(distanceKm || 0));
  if (d <= 3) return { fee: 20, label: "0–3 km slab (₹20)" };
  if (d <= 8) return { fee: 40, label: "3–8 km slab (₹40)" };
  if (d <= 15) return { fee: 70, label: "8–15 km slab (₹70)" };
  return { fee: 100, label: "15+ km hybrid partner slab (₹100)" };
}

function renderCart() {
  const listEl = document.getElementById("cartItems");
  if (!listEl) return;
  const cart = getCart();
  const checkoutArea = document.getElementById("checkoutArea");
  const receiptBox = document.getElementById("orderReceiptBox");

  if (receiptBox && cart.length > 0) {
    receiptBox.style.display = "none";
  }

  if (cart.length === 0) {
    listEl.innerHTML = `<p style="color: var(--muted); text-align:center; padding: 24px 0;">${escapeHtml(typeof t === "function" ? t("cart_empty") : "Your basket is empty.")}</p>`;
    if (checkoutArea) checkoutArea.style.display = "none";
    return;
  }

function getBulkDiscountForItem(qty, unitPrice) {
  const gross = qty * unitPrice;
  const rate = qty >= 20 ? 0.10 : qty >= 5 ? 0.05 : 0;
  const discount = Math.round(gross * rate * 100) / 100;
  return { rate, discount, net: Math.round((gross - discount) * 100) / 100 };
}

  if (checkoutArea) checkoutArea.style.display = "block";
  let subtotal = 0;
  let maxDist = 0;

  listEl.innerHTML = cart
    .map((item) => {
      const calc = getBulkDiscountForItem(item.quantity, item.price);
      subtotal += calc.net;
      maxDist = Math.max(maxDist, item.distance_km || 5);
      const discTag = calc.rate > 0 ? `<span class="badge badge-ultra" style="margin-left:4px;">-${Math.round(calc.rate * 100)}% bulk</span>` : "";
      return `
        <div class="cart-item">
          <div>
            <strong>${escapeHtml(item.name)}</strong>${discTag}
            <div style="font-size:0.78rem; color:var(--muted);">
              ${escapeHtml(item.farm_name)} (${item.distance_km} km) · ₹${item.price}/${escapeHtml(item.unit)}
            </div>
          </div>
          <div style="display:flex; align-items:center; gap:10px;">
            <div class="qty-ctrl">
              <button type="button" onclick="changeCartQty(${item.product_id}, -1)">−</button>
              <span>${item.quantity}</span>
              <button type="button" onclick="changeCartQty(${item.product_id}, 1)">+</button>
            </div>
            <strong>₹${calc.net.toFixed(0)}</strong>
          </div>
        </div>
      `;
    })
    .join("");

  const distInput = document.getElementById("checkoutDistance");
  if (distInput && !distInput.dataset.touched) {
    distInput.value = maxDist.toFixed(1);
  }
  updateCheckoutTotals(subtotal);
}

function updateCheckoutTotals(explicitSubtotal) {
  const cart = getCart();
  const subtotal =
    typeof explicitSubtotal === "number"
      ? explicitSubtotal
      : cart.reduce((acc, i) => acc + getBulkDiscountForItem(i.quantity, i.price).net, 0);

  const fulfilment = document.getElementById("checkoutFulfilment")?.value || "pickup";
  const distVal = parseFloat(document.getElementById("checkoutDistance")?.value || "5");
  const addrWrap = document.getElementById("checkoutAddressWrap");
  const distWrap = document.getElementById("checkoutDistanceWrap");

  if (addrWrap) addrWrap.style.display = fulfilment === "delivery" ? "block" : "none";
  if (distWrap) distWrap.style.display = fulfilment === "delivery" ? "block" : "none";

  const slab = computeDistanceSlab(distVal, fulfilment);
  const total = subtotal + slab.fee;

  const subEl = document.getElementById("summarySubtotal");
  const delEl = document.getElementById("summaryDelivery");
  const slabEl = document.getElementById("summarySlabNote");
  const totEl = document.getElementById("summaryTotal");

  if (subEl) subEl.textContent = `₹${subtotal.toFixed(2)}`;
  if (delEl) delEl.textContent = `₹${slab.fee.toFixed(2)}`;
  if (slabEl) slabEl.textContent = slab.label;
  if (totEl) totEl.textContent = `₹${total.toFixed(2)}`;
}

async function submitOrder(event) {
  event.preventDefault();
  const cart = getCart();
  if (cart.length === 0) {
    showToast("Your basket is empty.");
    return;
  }

  const payload = {
    customer_name: document.getElementById("checkoutName").value.trim(),
    customer_phone: document.getElementById("checkoutPhone").value.trim(),
    customer_address: document.getElementById("checkoutAddress").value.trim(),
    fulfilment_type: document.getElementById("checkoutFulfilment").value,
    pickup_slot: document.getElementById("checkoutSlot")?.value || "Morning (7–10 AM)",
    distance_km: parseFloat(document.getElementById("checkoutDistance").value || "5"),
    payment_method: document.getElementById("checkoutPayment").value,
    items: cart.map((i) => ({ product_id: i.product_id, quantity: i.quantity })),
  };

  const btn = document.getElementById("confirmOrderBtn");
  btn.disabled = true;
  btn.textContent = "Confirming...";

  try {
    const res = await fetch("/api/orders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.error || "Could not place order.");
      return;
    }

    clearCart();
    saveRecentOrderCode(data.order_code);
    const receipt = document.getElementById("orderReceiptBox");
    if (receipt) {
      receipt.style.display = "block";
      receipt.innerHTML = `
        <div class="summary-box" style="border: 1px solid var(--accent); background: var(--accent-soft);">
          <strong style="color: var(--primary); font-size: 1rem;">Order Confirmed! Code: ${escapeHtml(data.order_code)}</strong>
          <p style="margin:6px 0 0; font-size:0.86rem;">
            Slot: ${escapeHtml(data.pickup_slot || "")}. Subtotal: ₹${data.subtotal} + Delivery: ₹${data.delivery_fee} = <strong>₹${data.total_amount}</strong> (${escapeHtml(data.payment_method.toUpperCase())}).
          </p>
          <p style="margin:6px 0 0; font-size:0.8rem; color:var(--muted);">
            Save your code <strong>${escapeHtml(data.order_code)}</strong> to track status anytime.
          </p>
        </div>
      `;
    }
    showToast(`Order ${data.order_code} confirmed!`);
  } catch (err) {
    showToast("Network error while placing order.");
  } finally {
    btn.disabled = false;
    btn.textContent = "Confirm & Reserve Stock";
  }
}

function openQrModal(title, svgUrl, linkUrl) {
  const modal = document.getElementById("qrModal");
  if (!modal) return;
  document.getElementById("qrModalTitle").textContent = title;
  document.getElementById("qrModalImg").src = svgUrl;
  const linkEl = document.getElementById("qrModalLink");
  linkEl.href = linkUrl;
  linkEl.textContent = linkUrl;
  const dl = document.getElementById("qrDownloadBtn");
  if (dl) dl.href = svgUrl;
  modal.classList.add("open");
}

function closeQrModal() {
  document.getElementById("qrModal")?.classList.remove("open");
}

function saveRecentOrderCode(code) {
  try {
    const list = JSON.parse(localStorage.getItem("kisync_recent_orders") || "[]");
    const next = [code, ...list.filter((c) => c !== code)].slice(0, 5);
    localStorage.setItem("kisync_recent_orders", JSON.stringify(next));
  } catch {}
}

function openTrackModal() {
  const chipsEl = document.getElementById("recentOrderChips");
  if (chipsEl) {
    let list = ["KS-1001"];
    try {
      const saved = JSON.parse(localStorage.getItem("kisync_recent_orders") || "[]");
      list = Array.from(new Set([...saved, "KS-1001"])).slice(0, 5);
    } catch {}
    chipsEl.innerHTML = list
      .map(
        (c) => `<button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('trackCodeInput').value='${escapeHtml(c)}'; lookupOrder();">${escapeHtml(c)}</button>`
      )
      .join("");
  }
  document.getElementById("trackModal")?.classList.add("open");
}

function closeTrackModal() {
  document.getElementById("trackModal")?.classList.remove("open");
}

async function lookupOrder(e) {
  if (e) e.preventDefault();
  const code = document.getElementById("trackCodeInput").value.trim();
  const out = document.getElementById("trackResult");
  if (!code) return;
  out.innerHTML = "Searching...";
  try {
    const res = await fetch(`/api/orders/${encodeURIComponent(code)}`);
    const data = await res.json();
    if (!res.ok) {
      out.innerHTML = `<p style="color:var(--danger);">${escapeHtml(data.error || "Order not found")}</p>`;
      return;
    }
    const itemsHtml = data.items
      .map((i) => `<li>${escapeHtml(i.product_name)} × ${i.quantity} — ₹${i.line_total} (${escapeHtml(i.farm_name)})</li>`)
      .join("");
    out.innerHTML = `
      <div class="summary-box">
        <div class="summary-line"><strong>Order ${escapeHtml(data.order_code)}</strong><span class="badge badge-ultra">${escapeHtml(data.status)}</span></div>
        <div style="font-size:0.84rem; color:var(--muted); margin-bottom:8px;">
          Customer: ${escapeHtml(data.customer_name)} · ${escapeHtml(data.fulfilment_type)} (${data.distance_km} km) · Slot: ${escapeHtml(data.pickup_slot || "Morning")}
        </div>
        <ul style="margin:0 0 8px; padding-left:18px; font-size:0.86rem;">${itemsHtml}</ul>
        <div class="summary-line summary-total"><span>Total Paid / Due</span><span>₹${data.total_amount}</span></div>
      </div>
    `;
  } catch {
    out.innerHTML = `<p style="color:var(--danger);">Could not check order status.</p>`;
  }
}

function startVoiceSearch(inputId, onRecognized) {
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    showToast("Voice search requires Chrome, Edge, or a Web Speech API browser.");
    return;
  }
  const btn = document.getElementById("voiceSearchBtn");
  const lang = localStorage.getItem("kisync_lang") || "en";
  const rec = new SpeechRec();
  rec.lang = getSpeechLangCode(lang);
  rec.interimResults = false;
  rec.maxAlternatives = 1;

  if (btn) btn.classList.add("listening");
  showToast(`Listening (${rec.lang})... Speak product name or page`);

  rec.onresult = (event) => {
    const transcript = (event.results[0][0].transcript || "").trim();
    const lower = transcript.toLowerCase();
    // Simple voice navigation shortcuts
    if (lower.includes("farmer dashboard") || lower.includes("farmer portal")) {
      window.location.href = "/farmer";
      return;
    }
    if (lower.includes("local jobs") || lower.includes("farm jobs")) {
      window.location.href = "/jobs";
      return;
    }
    if (lower.includes("smart match") || lower.includes("demand")) {
      window.location.href = "/smart-match";
      return;
    }
    const input = document.getElementById(inputId);
    if (input) {
      input.value = transcript;
      if (typeof onRecognized === "function") onRecognized(transcript);
    }
    showToast(`Heard: "${transcript}"`);
  };

  rec.onerror = () => {
    showToast("Could not hear clearly. Please try again.");
  };

  rec.onend = () => {
    if (btn) btn.classList.remove("listening");
  };

  rec.start();
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

document.addEventListener("DOMContentLoaded", () => {
  const savedLang = localStorage.getItem("kisync_lang") || "mr";
  applyLanguage(savedLang);
  updateCartBadge();
});
