(() => {
  "use strict";

  try {
    localStorage.removeItem("tharunika_auth_token");
  } catch {
    // Storage may be disabled by the browser.
  }

  const state = {
    config: {
      store_name: "The Style Muse",
      store_subtitle: "WOMEN'S ATELIER",
      free_shipping_threshold: 2999,
      shipping_fee: 149,
      gst_rate: 5,
      payment_mode: "upi_qr",
      upi_vpa: "gokkulnath9102@okaxis",
      whatsapp_phone: "919876543210",
      support_email: "concierge@tharunika.in",
      boutique_address: "Nungambakkam High Road, Chennai, Tamil Nadu",
    },
    products: [],
    filters: { category: "All", size: "All", sort: "featured", search: "" },
    cart: loadStorage("tharunika_cart", []),
    wishlist: loadStorage("tharunika_wishlist", []),
    couponCode: "",
    quote: null,
    pendingUpiOrder: null,
    authToken: sessionStorage.getItem("tharunika_auth_token") || "",
    currentUser: null,
  };

  function loadStorage(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function saveStorage(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      // Ignore storage quota errors
    }
  }

  function authHeaders() {
    return state.authToken ? { Authorization: `Bearer ${state.authToken}` } : {};
  }

  function formatINR(amount) {
    return "₹" + Number(amount || 0).toLocaleString("en-IN");
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  let toastTimer;
  function showToast(message) {
    const el = document.getElementById("toast");
    el.textContent = message;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
  }

  async function api(url, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    const res = await fetch(url, { ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  // ---------- Modals & Drawers ----------
  function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.hidden = false;
  }

  function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.hidden = true;
  }

  function openDrawer(name) {
    document.getElementById(`${name}Backdrop`).hidden = false;
    document.getElementById(`${name}Drawer`).hidden = false;
  }

  function closeDrawer(name) {
    document.getElementById(`${name}Backdrop`).hidden = true;
    document.getElementById(`${name}Drawer`).hidden = true;
  }

  // ---------- Unified Role-Based View Routing ----------
  function updateAuthButton() {
    const label = document.getElementById("authBtnLabel");
    if (!label) return;
    if (!state.currentUser) {
      label.textContent = "Sign In";
    } else if (state.currentUser.role === "admin") {
      label.textContent = "Admin";
    } else {
      const firstName = String(state.currentUser.name || "Account").split(" ")[0];
      label.textContent = firstName;
    }
  }

  function prefillCheckoutFromUser() {
    if (!state.currentUser || state.currentUser.role !== "user") return;
    const form = document.getElementById("checkoutForm");
    if (!form) return;
    if (form.elements.name && !form.elements.name.value) form.elements.name.value = state.currentUser.name || "";
    if (form.elements.email && !form.elements.email.value) form.elements.email.value = state.currentUser.email || "";
    if (form.elements.phone && !form.elements.phone.value) form.elements.phone.value = state.currentUser.phone || "";
  }

  function showStorefrontPage() {
    document.getElementById("storefrontView").hidden = false;
    document.getElementById("adminPageView").hidden = true;
    updateAuthButton();
    prefillCheckoutFromUser();
  }

  async function showAdminPage() {
    document.getElementById("storefrontView").hidden = true;
    document.getElementById("adminPageView").hidden = false;
    const emailEl = document.getElementById("adminSignedInEmail");
    if (emailEl && state.currentUser) emailEl.textContent = state.currentUser.email;
    updateAuthButton();
    window.scrollTo({ top: 0, behavior: "smooth" });
    await loadAdminData();
  }

  async function restoreSession() {
    if (!state.authToken) {
      showStorefrontPage();
      return;
    }
    try {
      const res = await api("/api/auth/me", { headers: authHeaders() });
      state.currentUser = res.user;
      if (res.user.role === "admin") {
        await showAdminPage();
      } else {
        showStorefrontPage();
      }
    } catch {
      state.authToken = "";
      state.currentUser = null;
      sessionStorage.removeItem("tharunika_auth_token");
      showStorefrontPage();
    }
  }

  async function handleUnifiedLogin(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const errEl = document.getElementById("loginError");
    errEl.textContent = "";
    const fd = new FormData(form);
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: fd.get("email"),
          password: fd.get("password"),
        }),
      });
      state.authToken = res.token;
      state.currentUser = res.user;
      sessionStorage.setItem("tharunika_auth_token", res.token);
      form.reset();
      closeModal("authModal");

      if (res.user.role === "admin") {
        showToast("Signed in as Admin.");
        await showAdminPage();
      } else {
        showStorefrontPage();
        showToast(`Welcome back, ${res.user.name}!`);
      }
    } catch (err) {
      errEl.textContent = err.message;
    }
  }

  async function handleRegister(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const errEl = document.getElementById("registerError");
    errEl.textContent = "";
    const fd = new FormData(form);
    try {
      const res = await api("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          name: fd.get("name"),
          email: fd.get("email"),
          phone: fd.get("phone"),
          password: fd.get("password"),
        }),
      });
      state.authToken = res.token;
      state.currentUser = res.user;
      sessionStorage.setItem("tharunika_auth_token", res.token);
      form.reset();
      closeModal("authModal");
      showStorefrontPage();
      showToast(`Welcome to ${state.config.store_name}, ${res.user.name}!`);
    } catch (err) {
      errEl.textContent = err.message;
    }
  }

  async function handleSignOut() {
    try {
      if (state.authToken) {
        await api("/api/auth/logout", { method: "POST", headers: authHeaders() });
      }
    } catch {
      // ignore network error on logout
    }
    state.authToken = "";
    state.currentUser = null;
    sessionStorage.removeItem("tharunika_auth_token");
    closeModal("accountModal");
    showStorefrontPage();
    showToast("Signed out.");
  }

  async function openCustomerAccount() {
    if (!state.currentUser) return openModal("authModal");
    document.getElementById("accountUserInfo").textContent = `${state.currentUser.name} • ${state.currentUser.email}`;
    const listEl = document.getElementById("myOrdersList");
    listEl.innerHTML = `<p style="color:var(--ink-muted)">Loading your orders...</p>`;
    openModal("accountModal");
    listEl.innerHTML = `<div class="empty-state">Use the order ID and private tracking code from your receipt to check delivery progress.</div>`;
  }

  // ---------- Store Config & Live Branding ----------
  function applyStoreConfig() {
    const cfg = state.config;
    if (cfg.store_name) {
      document.querySelectorAll(".brand-name").forEach((el) => (el.textContent = cfg.store_name));
      document.title = `${cfg.store_name} — Exclusive Women's Dress Boutique`;
    }
    if (cfg.store_subtitle) {
      document.querySelectorAll(".brand-sub").forEach((el) => (el.textContent = cfg.store_subtitle));
    }
    if (cfg.announcement) {
      const bar = document.querySelector(".announcement-bar span");
      if (bar) bar.textContent = cfg.announcement;
    }
    if (cfg.boutique_address) {
      document.querySelectorAll("[data-store-address]").forEach((el) => (el.textContent = cfg.boutique_address));
    }
    if (cfg.support_email) {
      document.querySelectorAll("[data-store-email]").forEach((el) => (el.textContent = cfg.support_email));
    }
    if (cfg.whatsapp_phone) {
      const digits = String(cfg.whatsapp_phone).replace(/[^0-9]/g, "");
      const waUrl = `https://wa.me/${digits}?text=${encodeURIComponent(
        "Hi! I would love styling or sizing help from " + (cfg.store_name || "The Style Muse") + "."
      )}`;
      ["whatsappFloatBtn", "whatsappInlineBtn"].forEach((id) => {
        const a = document.getElementById(id);
        if (a) a.href = waUrl;
      });
    }
  }

  async function loadConfig() {
    try {
      state.config = await api("/api/config");
      applyStoreConfig();
      const modeText = "Payment: Google Pay / UPI QR • Admin verifies payment";
      document.getElementById("paymentModeFooter").innerHTML = `<span>${escapeHtml(modeText)}</span>`;
      const hint = document.getElementById("upiModeHint");
      if (hint) {
        hint.textContent = "Scan with Google Pay or another UPI app, pay the exact amount, then submit the transaction reference.";
      }
    } catch {
      // Keep default config
    }
  }

  // ---------- Catalog ----------
  async function fetchProducts() {
    const params = new URLSearchParams();
    if (state.filters.category !== "All") params.set("category", state.filters.category);
    if (state.filters.size !== "All") params.set("size", state.filters.size);
    if (state.filters.sort) params.set("sort", state.filters.sort);
    if (state.filters.search.trim()) params.set("search", state.filters.search.trim());

    const grid = document.getElementById("productGrid");
    try {
      const data = await api(`/api/products?${params.toString()}`);
      state.products = data.products || [];
      renderProducts();
    } catch (err) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">${escapeHtml(err.message)}</div>`;
    }
  }

  function renderProducts() {
    const grid = document.getElementById("productGrid");
    const countEl = document.getElementById("catalogCount");
    countEl.textContent = `Showing ${state.products.length} curated women's dress${state.products.length === 1 ? "" : "es"}`;

    if (!state.products.length) {
      grid.innerHTML = `
        <div class="empty-state" style="grid-column:1/-1">
          <p>No dresses matched your filters. Try clearing your search or choosing another category.</p>
        </div>`;
      return;
    }

    grid.innerHTML = state.products
      .map((p) => {
        const discountPct = p.mrp > p.price ? Math.round(((p.mrp - p.price) / p.mrp) * 100) : 0;
        const wished = state.wishlist.includes(p.id);
        const outOfStock = p.stock <= 0;
        return `
          <article class="product-card">
            <div class="product-media" data-open-product="${p.id}">
              <img src="${escapeHtml(p.image_url)}" alt="${escapeHtml(p.name)}" loading="lazy" onerror="this.onerror=null;this.src='/assets/fallback-dress.svg';" />
              ${p.badge ? `<span class="product-badge">${escapeHtml(p.badge)}</span>` : ""}
              <button class="wishlist-toggle ${wished ? "active" : ""}" data-toggle-wishlist="${p.id}" aria-label="Toggle wishlist">
                <svg width="17" height="17" viewBox="0 0 24 24" fill="${wished ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.9"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>
              </button>
            </div>
            <div class="product-info">
              <span class="product-cat">${escapeHtml(p.category)}</span>
              <h3 class="product-title" data-open-product="${p.id}">${escapeHtml(p.name)}</h3>
              <span class="product-fabric">${escapeHtml(p.fabric)}</span>
              <div class="price-row">
                <span class="price-now">${formatINR(p.price)}</span>
                ${p.mrp > p.price ? `<span class="price-mrp">${formatINR(p.mrp)}</span>` : ""}
                ${discountPct > 0 ? `<span class="price-off">${discountPct}% OFF</span>` : ""}
              </div>
              <div class="card-actions">
                <button class="btn btn-outline" data-open-product="${p.id}">Details</button>
                <button class="btn btn-primary" data-quick-add="${p.id}" ${outOfStock ? "disabled" : ""}>
                  ${outOfStock ? "Sold Out" : "Add to Bag"}
                </button>
              </div>
            </div>
          </article>`;
      })
      .join("");
  }

  function openProductDetail(productId) {
    const p = state.products.find((item) => item.id === productId);
    if (!p) return;
    const defaultSize = (p.sizes && p.sizes[0]) || "Free Size";
    const discountPct = p.mrp > p.price ? Math.round(((p.mrp - p.price) / p.mrp) * 100) : 0;

    document.getElementById("productModalBody").innerHTML = `
      <div class="pm-grid">
        <img class="pm-img" src="${escapeHtml(p.image_url)}" alt="${escapeHtml(p.name)}" onerror="this.onerror=null;this.src='/assets/fallback-dress.svg';" />
        <div>
          <span class="product-cat">${escapeHtml(p.category)}</span>
          <h3 id="pmTitle">${escapeHtml(p.name)}</h3>
          <div class="price-row" style="margin:8px 0 14px">
            <span class="price-now" style="font-size:1.35rem">${formatINR(p.price)}</span>
            ${p.mrp > p.price ? `<span class="price-mrp">${formatINR(p.mrp)}</span>` : ""}
            ${discountPct > 0 ? `<span class="price-off">Save ${discountPct}%</span>` : ""}
          </div>
          <p style="color:var(--ink-muted);margin:0 0 14px">${escapeHtml(p.description)}</p>

          <div style="display:flex;justify-content:space-between;align-items:center">
            <strong style="font-size:0.86rem">Select Size</strong>
            <button type="button" class="link-btn" style="color:var(--accent);font-size:0.82rem" id="pmSizeGuideLink">Size Guide</button>
          </div>
          <div class="size-pills" id="pmSizePills">
            ${(p.sizes || ["Free Size"])
              .map(
                (sz, idx) =>
                  `<button type="button" class="size-pill ${idx === 0 ? "active" : ""}" data-select-size="${escapeHtml(sz)}">${escapeHtml(sz)}</button>`
              )
              .join("")}
          </div>

          <div class="pm-specs">
            <div><strong>Fabric:</strong> ${escapeHtml(p.fabric)}</div>
            <div><strong>Color:</strong> ${escapeHtml(p.color)}</div>
            <div><strong>Care:</strong> ${escapeHtml(p.care)}</div>
            <div><strong>Availability:</strong> ${p.stock > 0 ? `${p.stock} piece(s) ready to ship` : "Currently sold out"}</div>
          </div>

          <div style="display:flex;gap:10px;flex-wrap:wrap">
            <button type="button" class="btn btn-primary" style="flex:1" id="pmAddBtn" ${p.stock <= 0 ? "disabled" : ""}>
              ${p.stock <= 0 ? "Sold Out" : "Add to Shopping Bag"}
            </button>
            <button type="button" class="btn btn-outline" id="pmBuyNowBtn" ${p.stock <= 0 ? "disabled" : ""}>
              Buy Now
            </button>
          </div>
        </div>
      </div>
      <div class="reviews-block">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
          <h4 style="margin:0">Customer Reviews</h4>
          <span id="pmReviewSummary" style="font-size:0.84rem;color:var(--ink-muted)">Loading reviews...</span>
        </div>
        <div id="pmReviewsList"></div>
        <form id="pmReviewForm" style="margin-top:14px;display:grid;gap:8px">
          <div class="form-grid">
            <label><span>Your Name *</span><input type="text" name="customer_name" required placeholder="e.g. Lakshmi S." value="${escapeHtml(state.currentUser?.name || "")}" /></label>
            <label><span>Rating</span><select name="rating"><option value="5">★★★★★ (5)</option><option value="4">★★★★☆ (4)</option><option value="3">★★★☆☆ (3)</option><option value="2">★★☆☆☆ (2)</option><option value="1">★☆☆☆☆ (1)</option></select></label>
          </div>
          <label><span>Your Review *</span><input type="text" name="comment" required placeholder="Share how the fit and fabric felt..." /></label>
          <button type="submit" class="btn btn-outline btn-sm" style="width:fit-content">Post Review</button>
        </form>
      </div>`;

    let selectedSize = defaultSize;
    document.querySelectorAll("#pmSizePills .size-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#pmSizePills .size-pill").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        selectedSize = btn.dataset.selectSize;
      });
    });

    document.getElementById("pmSizeGuideLink")?.addEventListener("click", () => openModal("sizeGuideModal"));
    document.getElementById("pmAddBtn")?.addEventListener("click", () => {
      addToCart(p, selectedSize);
      closeModal("productModal");
      openDrawer("cart");
    });
    document.getElementById("pmBuyNowBtn")?.addEventListener("click", () => {
      addToCart(p, selectedSize);
      closeModal("productModal");
      openCheckout();
    });

    loadProductReviews(p.id);
    document.getElementById("pmReviewForm")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.currentTarget);
      try {
        await api(`/api/products/${p.id}/reviews`, {
          method: "POST",
          body: JSON.stringify({
            customer_name: fd.get("customer_name"),
            rating: Number(fd.get("rating") || 5),
            comment: fd.get("comment"),
          }),
        });
        ev.currentTarget.reset();
        showToast("Thank you for your review!");
        loadProductReviews(p.id);
      } catch (err) {
        showToast(err.message);
      }
    });

    openModal("productModal");
  }

  async function loadProductReviews(productId) {
    const listEl = document.getElementById("pmReviewsList");
    const sumEl = document.getElementById("pmReviewSummary");
    if (!listEl || !sumEl) return;
    try {
      const res = await api(`/api/products/${productId}/reviews`);
      sumEl.textContent = res.count
        ? `${res.average_rating} ★ (${res.count} review${res.count === 1 ? "" : "s"})`
        : "No reviews yet";
      if (!res.reviews.length) {
        listEl.innerHTML = `<p style="font-size:0.84rem;color:var(--ink-muted)">Be the first to review this dress.</p>`;
        return;
      }
      listEl.innerHTML = res.reviews
        .map(
          (r) => `
          <div class="review-card">
            <div style="display:flex;justify-content:space-between;margin-bottom:4px">
              <strong>${escapeHtml(r.customer_name)}</strong>
              <span class="review-stars">${"★".repeat(r.rating)}${"☆".repeat(5 - r.rating)}</span>
            </div>
            <div>${escapeHtml(r.comment)}</div>
          </div>`
        )
        .join("");
    } catch {
      sumEl.textContent = "";
    }
  }

  // ---------- Wishlist ----------
  function toggleWishlist(productId) {
    const idx = state.wishlist.indexOf(productId);
    if (idx >= 0) {
      state.wishlist.splice(idx, 1);
      showToast("Removed from wishlist.");
    } else {
      state.wishlist.push(productId);
      showToast("Saved to your wishlist.");
    }
    saveStorage("tharunika_wishlist", state.wishlist);
    updateHeaderBadges();
    renderProducts();
    renderWishlistDrawer();
  }

  function renderWishlistDrawer() {
    const box = document.getElementById("wishlistItemsContainer");
    const items = state.products.filter((p) => state.wishlist.includes(p.id));
    if (!items.length) {
      box.innerHTML = `<div class="empty-state"><p>Your wishlist is empty. Tap the heart on any dress to save it here.</p></div>`;
      return;
    }
    box.innerHTML = items
      .map(
        (p) => `
        <div class="cart-item">
          <img src="${escapeHtml(p.image_url)}" alt="${escapeHtml(p.name)}" onerror="this.onerror=null;this.src='/assets/fallback-dress.svg';" />
          <div>
            <strong>${escapeHtml(p.name)}</strong>
            <div style="font-size:0.84rem;color:var(--ink-muted)">${formatINR(p.price)}</div>
            <div style="display:flex;gap:8px;margin-top:8px">
              <button class="btn btn-primary btn-sm" data-wish-to-bag="${p.id}">Move to Bag</button>
              <button class="btn btn-outline btn-sm" data-toggle-wishlist="${p.id}">Remove</button>
            </div>
          </div>
        </div>`
      )
      .join("");
  }

  // ---------- Shopping Bag ----------
  function addToCart(product, size) {
    const chosenSize = size || (product.sizes && product.sizes[0]) || "Free Size";
    const existing = state.cart.find((c) => c.product_id === product.id && c.size === chosenSize);
    if (existing) {
      if (existing.quantity < Math.min(10, product.stock)) {
        existing.quantity += 1;
      } else {
        showToast("Maximum available quantity reached for this dress.");
        return;
      }
    } else {
      state.cart.push({
        product_id: product.id,
        name: product.name,
        price: product.price,
        image_url: product.image_url,
        size: chosenSize,
        quantity: 1,
      });
    }
    saveStorage("tharunika_cart", state.cart);
    updateHeaderBadges();
    refreshCartQuote();
    showToast(`Added ${product.name} (${chosenSize}) to bag.`);
  }

  function updateCartQty(productId, size, delta) {
    const idx = state.cart.findIndex((c) => c.product_id === productId && c.size === size);
    if (idx < 0) return;
    state.cart[idx].quantity += delta;
    if (state.cart[idx].quantity <= 0) {
      state.cart.splice(idx, 1);
    }
    saveStorage("tharunika_cart", state.cart);
    updateHeaderBadges();
    refreshCartQuote();
  }

  function updateHeaderBadges() {
    const totalQty = state.cart.reduce((sum, item) => sum + item.quantity, 0);
    document.getElementById("cartCount").textContent = String(totalQty);
    document.getElementById("wishlistCount").textContent = String(state.wishlist.length);
  }

  async function refreshCartQuote() {
    const container = document.getElementById("cartItemsContainer");
    const footer = document.getElementById("cartFooter");
    const feedback = document.getElementById("couponFeedback");

    if (!state.cart.length) {
      state.quote = null;
      container.innerHTML = `<div class="empty-state"><p>Your shopping bag is currently empty.</p><p>Explore our sarees, lehengas, kurtis, and evening gowns to begin.</p></div>`;
      footer.hidden = true;
      return;
    }

    footer.hidden = false;
    container.innerHTML = state.cart
      .map(
        (item) => `
        <div class="cart-item">
          <img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.name)}" onerror="this.onerror=null;this.src='/assets/fallback-dress.svg';" />
          <div>
            <strong>${escapeHtml(item.name)}</strong>
            <div style="font-size:0.82rem;color:var(--ink-muted)">Size: ${escapeHtml(item.size)} &bull; ${formatINR(item.price)}</div>
            <div style="display:flex;justify-content:space-between;align-items:center">
              <div class="qty-controls">
                <button type="button" data-qty-dec="${item.product_id}|${escapeHtml(item.size)}">&minus;</button>
                <span>${item.quantity}</span>
                <button type="button" data-qty-inc="${item.product_id}|${escapeHtml(item.size)}">+</button>
              </div>
              <strong>${formatINR(item.price * item.quantity)}</strong>
            </div>
          </div>
        </div>`
      )
      .join("");

    try {
      const quote = await api("/api/cart/quote", {
        method: "POST",
        body: JSON.stringify({
          items: state.cart.map((c) => ({ product_id: c.product_id, size: c.size, quantity: c.quantity })),
          coupon_code: state.couponCode,
        }),
      });
      state.quote = quote;
      feedback.style.color = "var(--success)";
      feedback.textContent = quote.coupon_code
        ? `Coupon ${quote.coupon_code} applied — you saved ${formatINR(quote.discount)}!`
        : "";
      renderTotalsInto("cartTotals", quote);
    } catch (err) {
      feedback.style.color = "var(--danger)";
      feedback.textContent = err.message;
      if (state.couponCode) {
        state.couponCode = "";
        try {
          const fallbackQuote = await api("/api/cart/quote", {
            method: "POST",
            body: JSON.stringify({
              items: state.cart.map((c) => ({ product_id: c.product_id, size: c.size, quantity: c.quantity })),
              coupon_code: "",
            }),
          });
          state.quote = fallbackQuote;
          renderTotalsInto("cartTotals", fallbackQuote);
        } catch {
          // ignore
        }
      }
    }
  }

  function renderTotalsInto(elId, q) {
    const el = document.getElementById(elId);
    if (!el || !q) return;
    el.innerHTML = `
      <div class="total-line"><span>Subtotal</span><span>${formatINR(q.subtotal)}</span></div>
      ${q.discount > 0 ? `<div class="total-line" style="color:var(--success)"><span>Coupon (${escapeHtml(q.coupon_code)})</span><span>&minus; ${formatINR(q.discount)}</span></div>` : ""}
      <div class="total-line"><span>Shipping</span><span>${q.shipping_fee === 0 ? "FREE" : formatINR(q.shipping_fee)}</span></div>
      <div class="total-line"><span>GST (${state.config.gst_rate}%)</span><span>${formatINR(q.tax_amount)}</span></div>
      <div class="total-line grand"><span>Total Payable</span><span>${formatINR(q.total_amount)}</span></div>
    `;
  }

  // ---------- Checkout & Payment Gateway ----------
  async function openCheckout() {
    if (!state.cart.length) {
      showToast("Add at least one dress to your bag first.");
      return;
    }
    await refreshCartQuote();
    if (!state.quote) return;

    closeDrawer("cart");
    prefillCheckoutFromUser();
    document.getElementById("checkoutError").textContent = "";
    document.getElementById("checkoutSummaryItems").innerHTML = state.quote.items
      .map(
        (i) => `
        <div class="summary-row">
          <span>${escapeHtml(i.name)} (${escapeHtml(i.size)}) &times; ${i.quantity}</span>
          <strong>${formatINR(i.line_total)}</strong>
        </div>`
      )
      .join("");
    renderTotalsInto("checkoutSummaryTotals", state.quote);
    openModal("checkoutModal");
  }

  async function handleCheckoutSubmit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const errorEl = document.getElementById("checkoutError");
    const submitBtn = document.getElementById("placeOrderBtn");
    errorEl.textContent = "";

    const fd = new FormData(form);
    const customer = {
      name: String(fd.get("name") || "").trim(),
      email: String(fd.get("email") || "").trim(),
      phone: String(fd.get("phone") || "").trim(),
      address_line: String(fd.get("address_line") || "").trim(),
      city: String(fd.get("city") || "").trim(),
      state: String(fd.get("state") || "").trim(),
      pincode: String(fd.get("pincode") || "").trim(),
    };
    const paymentMethod = String(fd.get("payment_method") || "UPI_QR");

    submitBtn.disabled = true;
    submitBtn.textContent = "Processing...";

    try {
      const res = await api("/api/payments/create-order", {
        method: "POST",
        body: JSON.stringify({
          customer,
          items: state.cart.map((c) => ({ product_id: c.product_id, size: c.size, quantity: c.quantity })),
          coupon_code: state.couponCode,
          payment_method: paymentMethod,
        }),
      });

      if (!res.payment_required) {
        completeOrderSuccess(res.order, res.order.tracking_token);
        return;
      }

      if (res.upi) {
        state.pendingUpiOrder = { order: res.order, upi: res.upi };
        document.getElementById("upiPayAmount").textContent = formatINR(res.order.total_amount);
        document.getElementById("upiPayOrderRef").textContent = `Order ${res.order.order_number}`;
        document.getElementById("upiPayVpa").textContent = res.upi.upi_vpa;
        document.getElementById("upiPayQr").src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(res.upi.qr_svg)}`;
        document.getElementById("upiOpenAppLink").href = res.upi.upi_uri;
        closeModal("checkoutModal");
        openModal("upiPaymentModal");
      } else {
        throw new Error("UPI payment details could not be created. Please try again.");
      }
    } catch (err) {
      errorEl.textContent = err.message;
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Pay & Place Order";
    }
  }

  async function submitUpiPaymentReference(event) {
    event.preventDefault();
    if (!state.pendingUpiOrder) return;
    const btn = document.getElementById("submitUpiReferenceBtn");
    const errorEl = document.getElementById("upiReferenceError");
    errorEl.textContent = "";
    btn.disabled = true;
    btn.textContent = "Submitting reference...";
    try {
      const { order } = state.pendingUpiOrder;
      const paymentReference = String(new FormData(event.currentTarget).get("payment_reference") || "").trim();
      const submitted = await api("/api/payments/upi/reference", {
        method: "POST",
        body: JSON.stringify({
          order_number: order.order_number,
          tracking_token: order.tracking_token,
          payment_reference: paymentReference,
        }),
      });
      state.pendingUpiOrder = null;
      closeModal("upiPaymentModal");
      completeOrderSuccess(submitted.order, order.tracking_token);
    } catch (err) {
      errorEl.textContent = err.message;
    } finally {
      btn.disabled = false;
      btn.textContent = "Submit payment reference";
    }
  }

  function formatOrderStatus(status) {
    const map = {
      PENDING_APPROVAL: "Pending Admin Approval",
      PLACED: "Pending Admin Approval",
      CONFIRMED: "Confirmed by Admin",
      PACKED: "Packed",
      SHIPPED: "Shipped",
      DELIVERED: "Delivered",
      CANCELLED: "Rejected / Cancelled",
    };
    return map[status] || status;
  }

  function formatPaymentStatus(status) {
    const map = {
      AWAITING_PAYMENT: "Awaiting payment",
      PAYMENT_REPORTED: "Reference submitted • Awaiting verification",
      PAID: "Payment confirmed",
      COD_PENDING: "Cash on delivery",
    };
    return map[status] || status;
  }

  function completeOrderSuccess(order, trackingToken = order.tracking_token) {
    state.cart = [];
    state.couponCode = "";
    saveStorage("tharunika_cart", []);
    updateHeaderBadges();
    refreshCartQuote();
    fetchProducts();
    closeModal("checkoutModal");

    document.getElementById("confirmationBody").innerHTML = `
      <div style="text-align:center;margin-bottom:18px">
        <span class="status-pill ${escapeHtml(order.order_status)}" style="font-size:0.82rem;padding:6px 14px">Order: ${escapeHtml(formatOrderStatus(order.order_status))}</span>
        <span class="status-pill ${escapeHtml(order.payment_status)}" style="font-size:0.82rem;padding:6px 14px;margin-left:6px">Payment: ${escapeHtml(formatPaymentStatus(order.payment_status))}</span>
        <h3 id="cfTitle" style="margin-top:10px">Order Sent, ${escapeHtml(order.customer_name)}!</h3>
        <p class="modal-sub" style="margin-bottom:6px">Order confirmation and payment confirmation are handled separately. We will verify your UPI reference before marking payment as confirmed.</p>
        <p class="modal-sub" style="margin-bottom:6px">Save this private tracking code: <strong>${escapeHtml(trackingToken || "")}</strong></p>
        ${order.payment_reference ? `<small style="color:var(--ink-muted)">UPI transaction reference: ${escapeHtml(order.payment_reference)}</small>` : ""}
      </div>
      <div class="order-card">
        <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:10px">
          <span><strong>Payment:</strong> ${escapeHtml(order.payment_method)} — ${escapeHtml(formatPaymentStatus(order.payment_status))}</span>
          <span><strong>Total:</strong> ${formatINR(order.total_amount)}</span>
        </div>
        <div style="font-size:0.86rem;color:var(--ink-muted);margin-bottom:10px">
          <strong>Delivering to:</strong> ${escapeHtml(order.address_line)}, ${escapeHtml(order.city)}, ${escapeHtml(order.state)} - ${escapeHtml(order.pincode)}
        </div>
        <div style="border-top:1px solid var(--border);padding-top:10px;display:grid;gap:6px;font-size:0.86rem">
          ${order.items
            .map(
              (i) => `<div class="summary-row"><span>${escapeHtml(i.name)} (${escapeHtml(i.size)}) &times; ${i.quantity}</span><strong>${formatINR(i.line_total)}</strong></div>`
            )
            .join("")}
        </div>
      </div>
      <div style="display:flex;gap:10px;margin-top:18px;justify-content:flex-end">
        <button class="btn btn-outline btn-sm" onclick="window.print()">Print Receipt</button>
        <button class="btn btn-primary btn-sm" data-close-modal="confirmationModal">Continue Shopping</button>
      </div>`;

    openModal("confirmationModal");
  }

  // ---------- Order Tracking ----------
  async function handleTrackSubmit(event) {
    event.preventDefault();
    const q = document.getElementById("trackQueryInput").value.trim();
    const trackingToken = document.getElementById("trackingTokenInput").value.trim();
    const box = document.getElementById("trackResults");
    if (!q) return;
    box.innerHTML = `<p style="color:var(--ink-muted)">Searching orders...</p>`;
    try {
      const res = await api("/api/orders/track", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ order_number: q, tracking_token: trackingToken }),
      });
      if (!res.orders.length) {
        box.innerHTML = `<div class="empty-state">No orders found for "${escapeHtml(q)}".</div>`;
        return;
      }
      const steps = [
        { key: "PENDING_APPROVAL", label: "Awaiting Admin" },
        { key: "CONFIRMED", label: "Confirmed" },
        { key: "PACKED", label: "Packed" },
        { key: "SHIPPED", label: "Shipped" },
        { key: "DELIVERED", label: "Delivered" },
      ];
      box.innerHTML = res.orders
        .map((o) => {
          const normStatus = o.order_status === "PLACED" ? "PENDING_APPROVAL" : o.order_status;
          const currentIdx = steps.findIndex((s) => s.key === normStatus);
          return `
            <div class="order-card">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                <strong>${escapeHtml(o.order_number)}</strong>
                <span class="status-pill ${escapeHtml(o.order_status)}">${escapeHtml(formatOrderStatus(o.order_status))}</span>
              </div>
              <div style="font-size:0.84rem;color:var(--ink-muted);margin-top:4px">
                ${formatINR(o.total_amount)} &bull; ${escapeHtml(o.payment_method)} (${escapeHtml(formatPaymentStatus(o.payment_status))})
              </div>
              ${
                o.order_status === "CANCELLED"
                  ? `<p class="error-msg" style="margin:10px 0">This order was rejected/cancelled by the boutique admin.</p>`
                  : `<div class="timeline">${steps
                      .map((s, idx) => `<div class="timeline-step ${currentIdx >= idx ? "done" : ""}">${s.label}</div>`)
                      .join("")}</div>`
              }
              <div style="font-size:0.82rem;color:var(--ink-muted)">
                ${o.items.map((i) => `${escapeHtml(i.name)} (${escapeHtml(i.size)}) × ${i.quantity}`).join(", ")}
              </div>
            </div>`;
        })
        .join("");
    } catch (err) {
      box.innerHTML = `<p class="error-msg">${escapeHtml(err.message)}</p>`;
    }
  }

  // ---------- Full-Page Admin Studio ----------
  async function loadAdminData() {
    try {
      const hdr = authHeaders();
      const [ordersData, productsData, inquiriesData] = await Promise.all([
        api("/api/admin/orders", { headers: hdr }),
        api("/api/products"),
        api("/api/admin/inquiries", { headers: hdr }),
      ]);
      const { stats, orders } = ordersData;
      document.getElementById("adminKpis").innerHTML = `
        <div class="kpi-card"><span>Pending Approval</span><strong style="color:${stats.pending_approval_count > 0 ? "#92400e" : "inherit"}">${stats.pending_approval_count || 0}</strong></div>
        <div class="kpi-card"><span>Revenue</span><strong>${formatINR(stats.total_revenue)}</strong></div>
        <div class="kpi-card"><span>Total Orders</span><strong>${stats.total_orders}</strong></div>
        <div class="kpi-card"><span>Low Stock (&le;5)</span><strong>${stats.low_stock_count}</strong></div>`;

      renderAdminOrders(orders);
      renderAdminProducts(productsData.products || []);
      renderAdminInquiries(inquiriesData.inquiries || [], inquiriesData.subscribers || []);
      populateSettingsForm();
    } catch (err) {
      showToast(err.message);
      handleSignOut();
    }
  }

  function renderAdminOrders(orders) {
    const panel = document.getElementById("adminTabOrders");
    if (!orders.length) {
      panel.innerHTML = `<div class="empty-state">No orders placed yet. Orders placed on the storefront will appear here for your approval.</div>`;
      return;
    }
    const pendingCount = orders.filter((o) => o.order_status === "PENDING_APPROVAL" || o.order_status === "PLACED").length;
    const reportedPayments = orders.filter((o) => o.payment_method === "UPI_QR" && o.payment_status === "PAYMENT_REPORTED").length;
    const banner = pendingCount || reportedPayments
      ? `<div class="pending-banner"><span><strong>${pendingCount} order${pendingCount === 1 ? "" : "s"}</strong> awaiting order confirmation · <strong>${reportedPayments} payment${reportedPayments === 1 ? "" : "s"}</strong> to verify.</span><button class="btn btn-outline btn-sm" id="refreshAdminOrdersBtn">Refresh Orders</button></div>`
      : `<div style="display:flex;justify-content:flex-end;margin-bottom:12px"><button class="btn btn-outline btn-sm" id="refreshAdminOrdersBtn">Refresh Orders</button></div>`;

    const postConfirmStatuses = ["CONFIRMED", "PACKED", "SHIPPED", "DELIVERED", "CANCELLED"];
    panel.innerHTML = `${banner}
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr><th>Order ID</th><th>Customer</th><th>Items</th><th>Total</th><th>Payment</th><th>Admin Action / Status</th></tr>
          </thead>
          <tbody>
            ${orders
              .map((o) => {
                const isPending = o.order_status === "PENDING_APPROVAL" || o.order_status === "PLACED";
                const orderAction = isPending
                  ? `<div style="display:flex;gap:6px;flex-wrap:wrap">
                       <button class="btn btn-accept btn-sm" data-admin-order-action="CONFIRMED" data-order-num="${escapeHtml(o.order_number)}">Confirm order</button>
                       <button class="btn btn-outline btn-sm" style="border-color:var(--danger);color:var(--danger)" data-admin-order-action="CANCELLED" data-order-num="${escapeHtml(o.order_number)}">Reject</button>
                     </div>`
                  : `<select data-admin-order-status="${escapeHtml(o.order_number)}">
                      ${postConfirmStatuses.map((s) => `<option value="${s}" ${s === o.order_status ? "selected" : ""}>${formatOrderStatus(s)}</option>`).join("")}
                     </select>`;
                const paymentAction = o.payment_method === "UPI_QR"
                  ? o.payment_status === "PAYMENT_REPORTED"
                    ? `<button class="btn btn-accept btn-sm" data-admin-payment-confirm="${escapeHtml(o.order_number)}">Confirm payment</button>`
                    : `<small>${escapeHtml(formatPaymentStatus(o.payment_status))}</small>`
                  : `<small>${escapeHtml(formatPaymentStatus(o.payment_status))}</small>`;
                return `
                <tr>
                  <td><strong>${escapeHtml(o.order_number)}</strong><br/><span class="status-pill ${escapeHtml(o.order_status)}">${escapeHtml(formatOrderStatus(o.order_status))}</span>${o.order_confirmed_at ? `<br/><small>Confirmed by ${escapeHtml(o.order_confirmed_by)} · ${escapeHtml(new Date(o.order_confirmed_at).toLocaleString())}</small>` : ""}</td>
                  <td><strong>${escapeHtml(o.customer_name)}</strong><br/><small style="color:var(--ink-muted)">${escapeHtml(o.customer_phone)} · ${escapeHtml(o.customer_email)}</small><details><summary>Delivery details</summary><small>${escapeHtml(o.address_line)}, ${escapeHtml(o.city)}, ${escapeHtml(o.state)} ${escapeHtml(o.pincode)}</small></details></td>
                  <td>${o.items.map((i) => `${escapeHtml(i.name)} (${escapeHtml(i.size)}) ×${i.quantity}`).join("<br/>")}</td>
                  <td><strong>${formatINR(o.total_amount)}</strong><br/><small>Items ${formatINR(o.subtotal)} · Discount ${formatINR(o.discount)} · Shipping ${formatINR(o.shipping_fee)} · Tax ${formatINR(o.tax_amount)}</small></td>
                  <td><span class="status-pill ${escapeHtml(o.payment_status)}">${escapeHtml(o.payment_method)}</span><br/><small>${escapeHtml(formatPaymentStatus(o.payment_status))}</small>${o.payment_reference ? `<br/><strong>UTR:</strong> ${escapeHtml(o.payment_reference)}<br/><small>Submitted ${escapeHtml(o.payment_reference_submitted_at || "")}</small>` : ""}${o.payment_confirmed_at ? `<br/><small>Verified by ${escapeHtml(o.payment_confirmed_by)} · ${escapeHtml(new Date(o.payment_confirmed_at).toLocaleString())}</small>` : ""}<div style="margin-top:8px">${paymentAction}</div></td>
                  <td>${orderAction}</td>
                </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>`;
  }

  function renderAdminProducts(products) {
    const panel = document.getElementById("adminTabProducts");
    panel.innerHTML = `
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr><th>Dress</th><th>Category</th><th>Price</th><th>Stock</th><th>Actions</th></tr>
          </thead>
          <tbody>
            ${products
              .map(
                (p) => `
                <tr>
                  <td><strong>${escapeHtml(p.name)}</strong><br/><small style="color:var(--ink-muted)">${escapeHtml(p.fabric)}</small></td>
                  <td>${escapeHtml(p.category)}</td>
                  <td>${formatINR(p.price)}</td>
                  <td>
                    <input type="number" min="0" value="${p.stock}" style="width:72px;padding:4px 8px;border:1px solid var(--border);border-radius:8px" data-admin-stock-input="${p.id}" />
                  </td>
                  <td style="display:flex;gap:6px">
                    <button class="btn btn-outline btn-sm" data-admin-save-stock="${p.id}">Update</button>
                    <button class="btn btn-outline btn-sm" style="border-color:var(--danger);color:var(--danger)" data-admin-del-product="${p.id}">Delete</button>
                  </td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  }

  function renderAdminInquiries(inquiries, subscribers) {
    const panel = document.getElementById("adminTabInquiries");
    if (!panel) return;
    const inqHtml = inquiries.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Name</th><th>Topic</th><th>Contact</th><th>Message</th></tr></thead><tbody>${inquiries
          .map(
            (i) =>
              `<tr><td><strong>${escapeHtml(i.name)}</strong></td><td>${escapeHtml(i.topic)}</td><td>${escapeHtml(i.email)}<br/><small>${escapeHtml(i.phone)}</small></td><td>${escapeHtml(i.message)}</td></tr>`
          )
          .join("")}</tbody></table></div>`
      : `<p style="color:var(--ink-muted)">No styling or contact inquiries yet.</p>`;
    const subHtml = subscribers.length
      ? `<p style="font-size:0.86rem;color:var(--ink-muted)">${subscribers.map((s) => escapeHtml(s.email)).join(", ")}</p>`
      : `<p style="color:var(--ink-muted)">No newsletter subscribers yet.</p>`;
    panel.innerHTML = `<h4 style="margin:0 0 10px">Customer Inquiries (${inquiries.length})</h4>${inqHtml}<h4 style="margin:20px 0 8px">Private List Subscribers (${subscribers.length})</h4>${subHtml}`;
  }

  function populateSettingsForm() {
    const form = document.getElementById("storeSettingsForm");
    if (!form) return;
    ["store_name", "store_subtitle", "whatsapp_phone", "support_email", "announcement", "boutique_address"].forEach(
      (field) => {
        if (form.elements[field]) form.elements[field].value = state.config[field] || "";
      }
    );
  }

  async function handleAddProduct(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const msg = document.getElementById("addProductMsg");
    const fd = new FormData(form);
    const payload = {
      name: fd.get("name"),
      category: fd.get("category"),
      price: Number(fd.get("price")),
      mrp: Number(fd.get("mrp") || fd.get("price")),
      fabric: fd.get("fabric"),
      color: fd.get("color"),
      sizes: fd.get("sizes"),
      stock: Number(fd.get("stock")),
      badge: fd.get("badge"),
      image_url: fd.get("image_url") || "/assets/fallback-dress.svg",
      care: fd.get("care"),
      description: fd.get("description"),
      featured: fd.get("featured") === "on",
    };

    try {
      await api("/api/products", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify(payload),
      });
      form.reset();
      msg.style.color = "var(--success)";
      msg.textContent = "Dress added to storefront!";
      await Promise.all([loadAdminData(), fetchProducts()]);
      showToast("New dress published to storefront.");
    } catch (err) {
      msg.style.color = "var(--danger)";
      msg.textContent = err.message;
    }
  }

  // ---------- Event Wiring ----------
  function setCategory(cat) {
    state.filters.category = cat;
    document.getElementById("categoryFilter").value = cat;
    document.querySelectorAll("[data-nav-category]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.navCategory === cat);
    });
    fetchProducts();
  }

  function bindEvents() {
    document.getElementById("yearSpan").textContent = String(new Date().getFullYear());

    document.querySelectorAll("[data-nav-category]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (document.getElementById("storefrontView").hidden) showStorefrontPage();
        setCategory(btn.dataset.navCategory);
        document.getElementById("catalog").scrollIntoView({ behavior: "smooth" });
      });
    });

    document.querySelectorAll("[data-cat-tile]").forEach((tile) => {
      tile.addEventListener("click", () => {
        setCategory(tile.dataset.catTile);
        document.getElementById("catalog").scrollIntoView({ behavior: "smooth" });
      });
    });

    let searchDebounce;
    document.getElementById("searchInput").addEventListener("input", (e) => {
      clearTimeout(searchDebounce);
      searchDebounce = setTimeout(() => {
        state.filters.search = e.target.value;
        fetchProducts();
      }, 220);
    });

    document.getElementById("categoryFilter").addEventListener("change", (e) => setCategory(e.target.value));
    document.getElementById("sizeFilter").addEventListener("change", (e) => {
      state.filters.size = e.target.value;
      fetchProducts();
    });
    document.getElementById("sortFilter").addEventListener("change", (e) => {
      state.filters.sort = e.target.value;
      fetchProducts();
    });

    document.querySelectorAll("[data-copy-code]").forEach((chip) => {
      chip.addEventListener("click", () => {
        const code = chip.dataset.copyCode;
        state.couponCode = code;
        document.getElementById("couponInput").value = code;
        refreshCartQuote();
        showToast(`Coupon ${code} ready in your bag!`);
      });
    });

    // Global delegated clicks
    document.addEventListener("click", async (e) => {
      const target = e.target.closest("button, [data-open-product]");
      if (!target) return;

      if (target.dataset.closeModal) return closeModal(target.dataset.closeModal);
      if (target.dataset.closeDrawer) return closeDrawer(target.dataset.closeDrawer);

      if (target.dataset.authTab) {
        const tab = target.dataset.authTab;
        document.querySelectorAll("[data-auth-tab]").forEach((b) => b.classList.toggle("active", b.dataset.authTab === tab));
        document.getElementById("unifiedLoginForm").hidden = tab !== "login";
        document.getElementById("registerForm").hidden = tab !== "register";
        return;
      }

      if (target.dataset.toggleWishlist) {
        e.stopPropagation();
        return toggleWishlist(Number(target.dataset.toggleWishlist));
      }
      if (target.dataset.quickAdd) {
        e.stopPropagation();
        const p = state.products.find((item) => item.id === Number(target.dataset.quickAdd));
        if (p) addToCart(p);
        return;
      }
      if (target.dataset.wishToBag) {
        const p = state.products.find((item) => item.id === Number(target.dataset.wishToBag));
        if (p) {
          addToCart(p);
          closeDrawer("wishlist");
          openDrawer("cart");
        }
        return;
      }
      if (target.dataset.openProduct) {
        return openProductDetail(Number(target.dataset.openProduct));
      }
      if (target.dataset.qtyDec) {
        const [id, sz] = target.dataset.qtyDec.split("|");
        return updateCartQty(Number(id), sz, -1);
      }
      if (target.dataset.qtyInc) {
        const [id, sz] = target.dataset.qtyInc.split("|");
        return updateCartQty(Number(id), sz, 1);
      }

      if (target.dataset.adminTab) {
        const tab = target.dataset.adminTab;
        document.querySelectorAll("[data-admin-tab]").forEach((b) => b.classList.toggle("active", b.dataset.adminTab === tab));
        document.getElementById("adminTabOrders").hidden = tab !== "orders";
        document.getElementById("adminTabProducts").hidden = tab !== "products";
        document.getElementById("adminTabAddProduct").hidden = tab !== "addProduct";
        document.getElementById("adminTabInquiries").hidden = tab !== "inquiries";
        document.getElementById("adminTabSettings").hidden = tab !== "settings";
        return;
      }

      if (target.dataset.adminSaveStock) {
        const id = Number(target.dataset.adminSaveStock);
        const input = document.querySelector(`[data-admin-stock-input="${id}"]`);
        if (!input) return;
        try {
          await api(`/api/products/${id}`, {
            method: "PUT",
            headers: authHeaders(),
            body: JSON.stringify({ stock: Number(input.value) }),
          });
          showToast("Stock updated.");
          await Promise.all([loadAdminData(), fetchProducts()]);
        } catch (err) {
          showToast(err.message);
        }
        return;
      }

      if (target.id === "refreshAdminOrdersBtn") {
        await loadAdminData();
        showToast("Orders refreshed.");
        return;
      }

      if (target.dataset.adminOrderAction) {
        const newStatus = target.dataset.adminOrderAction;
        const orderNum = target.dataset.orderNum;
        if (newStatus === "CANCELLED" && !window.confirm(`Reject and cancel order ${orderNum}?`)) return;
        try {
          await api(`/api/admin/orders/${encodeURIComponent(orderNum)}/status`, {
            method: "PATCH",
            headers: authHeaders(),
            body: JSON.stringify({ order_status: newStatus }),
          });
          showToast(newStatus === "CONFIRMED" ? `Order ${orderNum} accepted & confirmed!` : `Order ${orderNum} rejected.`);
          await Promise.all([loadAdminData(), fetchProducts()]);
        } catch (err) {
          showToast(err.message);
        }
        return;
      }

      if (target.dataset.adminPaymentConfirm) {
        const orderNum = target.dataset.adminPaymentConfirm;
        if (!window.confirm(`Confirm payment for ${orderNum} only after checking that the amount and UPI reference match your bank or Google Pay account.`)) return;
        try {
          await api(`/api/admin/orders/${encodeURIComponent(orderNum)}/payment/confirm`, {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({}),
          });
          showToast(`Payment for ${orderNum} confirmed.`);
          await Promise.all([loadAdminData(), fetchProducts()]);
        } catch (err) {
          showToast(err.message);
        }
        return;
      }

      if (target.dataset.adminDelProduct) {
        const id = Number(target.dataset.adminDelProduct);
        if (!window.confirm("Remove this dress from the catalog?")) return;
        try {
          await api(`/api/products/${id}`, {
            method: "DELETE",
            headers: authHeaders(),
          });
          showToast("Dress removed.");
          await Promise.all([loadAdminData(), fetchProducts()]);
        } catch (err) {
          showToast(err.message);
        }
      }
    });

    document.addEventListener("change", async (e) => {
      const sel = e.target.closest("[data-admin-order-status]");
      if (!sel) return;
      const orderNum = sel.dataset.adminOrderStatus;
      try {
        await api(`/api/admin/orders/${encodeURIComponent(orderNum)}/status`, {
          method: "PATCH",
          headers: authHeaders(),
          body: JSON.stringify({ order_status: sel.value }),
        });
        showToast(`Order ${orderNum} marked ${sel.value}.`);
        await loadAdminData();
      } catch (err) {
        showToast(err.message);
      }
    });

    document.getElementById("openCartBtn").addEventListener("click", () => {
      refreshCartQuote();
      openDrawer("cart");
    });
    document.getElementById("cartBackdrop").addEventListener("click", () => closeDrawer("cart"));
    document.getElementById("openWishlistBtn").addEventListener("click", () => {
      renderWishlistDrawer();
      openDrawer("wishlist");
    });
    document.getElementById("wishlistBackdrop").addEventListener("click", () => closeDrawer("wishlist"));

    document.getElementById("applyCouponBtn").addEventListener("click", () => {
      state.couponCode = document.getElementById("couponInput").value.trim().toUpperCase();
      refreshCartQuote();
    });
    document.getElementById("proceedCheckoutBtn").addEventListener("click", openCheckout);
    document.getElementById("checkoutForm").addEventListener("submit", handleCheckoutSubmit);
    document.getElementById("upiReferenceForm").addEventListener("submit", submitUpiPaymentReference);

    document.getElementById("openTrackBtn").addEventListener("click", () => openModal("trackModal"));
    document.getElementById("footerTrackBtn").addEventListener("click", () => openModal("trackModal"));
    document.getElementById("trackForm").addEventListener("submit", handleTrackSubmit);

    document.getElementById("heroSizeGuideBtn").addEventListener("click", () => openModal("sizeGuideModal"));
    document.getElementById("footerSizeBtn").addEventListener("click", () => openModal("sizeGuideModal"));

    // Unified Sign In / Account / Admin Button
    document.getElementById("openAuthBtn").addEventListener("click", () => {
      if (!state.currentUser) {
        document.getElementById("loginError").textContent = "";
        document.getElementById("registerError").textContent = "";
        openModal("authModal");
      } else if (state.currentUser.role === "admin") {
        showAdminPage();
      } else {
        openCustomerAccount();
      }
    });

    document.getElementById("unifiedLoginForm").addEventListener("submit", handleUnifiedLogin);
    document.getElementById("registerForm").addEventListener("submit", handleRegister);
    document.getElementById("adminSignOutBtn").addEventListener("click", handleSignOut);
    document.getElementById("customerSignOutBtn").addEventListener("click", handleSignOut);
    document.getElementById("adminPreviewStoreBtn").addEventListener("click", () => {
      showStorefrontPage();
      showToast("Previewing storefront — click Admin in header to return.");
    });

    document.getElementById("addProductForm").addEventListener("submit", handleAddProduct);

    document.getElementById("contactForm")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const form = ev.currentTarget;
      const fb = document.getElementById("contactFeedback");
      const fd = new FormData(form);
      try {
        await api("/api/contact", {
          method: "POST",
          body: JSON.stringify({
            name: fd.get("name"),
            email: fd.get("email"),
            phone: fd.get("phone"),
            topic: fd.get("topic"),
            message: fd.get("message"),
          }),
        });
        form.reset();
        fb.style.color = "var(--success)";
        fb.textContent = "Message sent! Our styling concierge will reply shortly.";
        showToast("Inquiry received.");
      } catch (err) {
        fb.style.color = "var(--danger)";
        fb.textContent = err.message;
      }
    });

    document.getElementById("newsletterForm")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const input = document.getElementById("newsletterEmail");
      const fb = document.getElementById("newsletterFeedback");
      try {
        const res = await api("/api/newsletter", {
          method: "POST",
          body: JSON.stringify({ email: input.value }),
        });
        input.value = "";
        fb.style.color = "var(--success)";
        fb.textContent = res.already_subscribed
          ? "You're already on our Private List!"
          : "Welcome to the Private List!";
      } catch (err) {
        fb.style.color = "var(--danger)";
        fb.textContent = err.message;
      }
    });

    document.getElementById("storeSettingsForm")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fb = document.getElementById("settingsFeedback");
      const fd = new FormData(ev.currentTarget);
      const payload = Object.fromEntries(fd.entries());
      try {
        await api("/api/admin/settings", {
          method: "PUT",
          headers: authHeaders(),
          body: JSON.stringify(payload),
        });
        await loadConfig();
        fb.style.color = "var(--success)";
        fb.textContent = "Live store settings saved!";
        showToast("Store branding & settings updated.");
      } catch (err) {
        fb.style.color = "var(--danger)";
        fb.textContent = err.message;
      }
    });

    document.getElementById("productPhotoFile")?.addEventListener("change", async (ev) => {
      const file = ev.target.files?.[0];
      if (!file) return;
      const msg = document.getElementById("addProductMsg");
      msg.style.color = "var(--ink-muted)";
      msg.textContent = "Uploading photo...";
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const res = await api("/api/admin/upload", {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({ filename: file.name, data_url: reader.result }),
          });
          document.getElementById("addProductImageUrl").value = res.image_url;
          msg.style.color = "var(--success)";
          msg.textContent = "Photo uploaded! Ready to save dress.";
        } catch (err) {
          msg.style.color = "var(--danger)";
          msg.textContent = err.message;
        }
      };
      reader.readAsDataURL(file);
    });
  }

  async function init() {
    bindEvents();
    updateHeaderBadges();
    await Promise.all([loadConfig(), fetchProducts()]);
    await restoreSession();
    refreshCartQuote();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
