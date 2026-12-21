/* INFINI — витрина: каталог, фильтры, выбор покрытия, корзина. Без сборки и зависимостей. */
(function () {
  "use strict";

  var DATA = window.INFINI;
  var PRODUCTS = DATA.products;
  var PLATINGS = DATA.platings;
  var CART_KEY = "infini-cart-v1";
  var VIEW_KEY = "infini-view-v1";
  var SORTS = {
    "default": "По порядку",
    "price-asc": "Сначала дешевле",
    "price-desc": "Сначала дороже",
    "stock": "Сначала в наличии"
  };
  var ON_ORDER_CAP = 10; // сколько штук «под заказ» можно положить в корзину

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function money(n) {
    var s = Number(n).toLocaleString("ru-RU");
    return DATA.currency.after ? s + "\u00a0" + DATA.currency.symbol : DATA.currency.symbol + "\u00a0" + s;
  }

  function plural(n, one, few, many) {
    var m10 = n % 10, m100 = n % 100;
    if (m10 === 1 && m100 !== 11) return one;
    if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
    return many;
  }

  function byId(id) {
    for (var i = 0; i < PRODUCTS.length; i++) if (PRODUCTS[i].id === Number(id)) return PRODUCTS[i];
    return null;
  }
  function pad(n) { return n < 10 ? "0" + n : String(n); }
  function platingLabel(p, key) { return (p.labels && p.labels[key]) || PLATINGS[key].label; }
  function stockOf(p, key) { return (p.stock && p.stock[key]) | 0; }
  function priceOf(p, key) { return p.price[key]; }
  // фото под выбранное покрытие (если задано images), иначе общее фото
  function imageFor(p, key) { return (p.images && p.images[key]) || p.image; }
  function photoShowsPlating(p, key) { return !!(p.images && p.images[key]) || key === p.photoPlating; }
  function capOf(p, key) { var s = stockOf(p, key); return s > 0 ? s : ON_ORDER_CAP; }

  function availability(p, key) {
    var s = stockOf(p, key);
    if (s <= 0) return { cls: "avail--order", text: "Под заказ" };
    if (s <= 2) return { cls: "avail--low", text: "Осталось " + s + "\u00a0шт." };
    return { cls: "avail--in", text: "В наличии · " + s + "\u00a0шт." };
  }

  /* ---------- состояние ---------- */
  var state = {
    cat: "all",
    plating: "all",
    sel: {},            // выбранное покрытие по изделиям (id -> ключ)
    cart: loadCart(),   // [{id, plating, qty}]
    view: loadView(),   // вид коллекции: столбцы, список, подробности, сортировка
    lastFocus: null
  };

  function selected(p) {
    return state.sel[p.id] || (state.plating !== "all" ? state.plating : p.photoPlating);
  }

  function loadCart() {
    try {
      var raw = JSON.parse(localStorage.getItem(CART_KEY) || "[]");
      if (!Array.isArray(raw)) return [];
      return raw.filter(function (l) {
        var p = byId(l && l.id);
        return p && PLATINGS[l.plating] && l.qty > 0;
      }).map(function (l) {
        var p = byId(l.id);
        return { id: p.id, plating: l.plating, qty: Math.min(l.qty | 0, capOf(p, l.plating)) };
      });
    } catch (e) { return []; }
  }
  function saveCart() {
    try { localStorage.setItem(CART_KEY, JSON.stringify(state.cart)); } catch (e) { /* без хранилища тоже работает */ }
  }

  function loadView() {
    var v = { cols: 0, list: false, details: true, sort: "default" };
    try {
      var raw = JSON.parse(localStorage.getItem(VIEW_KEY) || "{}");
      if (raw && typeof raw === "object") {
        if (raw.cols >= 1 && raw.cols <= 4) v.cols = raw.cols | 0;
        v.list = raw.list === true;
        v.details = raw.details !== false;
        if (SORTS[raw.sort]) v.sort = raw.sort;
      }
    } catch (e) { /* без хранилища — настройки по умолчанию */ }
    return v;
  }
  function saveView() {
    try { localStorage.setItem(VIEW_KEY, JSON.stringify(state.view)); } catch (e) { /* ok */ }
  }

  /* ---------- фильтры ---------- */
  var catEl = $("#fCat"), plEl = $("#fPlating"), gridEl = $("#grid");

  function renderFilters() {
    var cats = [{ key: "all", label: "Все", count: PRODUCTS.length }];
    Object.keys(DATA.categories).forEach(function (k) {
      cats.push({
        key: k, label: DATA.categories[k],
        count: PRODUCTS.filter(function (p) { return p.category === k; }).length
      });
    });
    catEl.innerHTML = cats.map(function (c) {
      return '<button type="button" class="chip" data-cat="' + c.key + '" aria-pressed="' + (state.cat === c.key) + '">' +
        esc(c.label) + ' <span class="chip__n">' + c.count + "</span></button>";
    }).join("");

    var pls = [{ key: "all", label: "Любое" }].concat(Object.keys(PLATINGS).map(function (k) {
      return { key: k, label: PLATINGS[k].label };
    }));
    plEl.innerHTML = pls.map(function (c) {
      var dot = c.key === "all" ? "" : '<i class="dot dot--' + c.key + '"></i>';
      return '<button type="button" class="chip" data-plating="' + c.key + '" aria-pressed="' + (state.plating === c.key) + '">' +
        dot + esc(c.label) + "</button>";
    }).join("");
  }

  function visible(p) {
    if (state.cat !== "all" && p.category !== state.cat) return false;
    if (state.plating !== "all" && stockOf(p, state.plating) <= 0) return false;
    return true;
  }

  /* ---------- карточки ---------- */
  function specsHtml(p) {
    var rows = ["Серебро 925", "Вес: ~" + String(p.weight).replace(".", ",") + "\u00a0г" + (p.category === "earrings" ? " (пара)" : "")];
    if (p.size) rows.push("Размер: " + p.size);
    if (p.chain) rows.push("Цепочка: " + p.chain);
    return rows.map(function (r) { return "<li>" + esc(r) + "</li>"; }).join("");
  }

  function cardHtml(p, i) {
    var swatches = Object.keys(PLATINGS).map(function (k) {
      var label = platingLabel(p, k);
      return '<button type="button" class="sw sw--' + k + '" data-plating="' + k + '" aria-pressed="false" ' +
        'aria-label="' + esc(label) + '" title="' + esc(label) + '">' +
        '<i class="sw__dot"></i><span>' + esc(label) + "</span></button>";
    }).join("");

    return '<article class="card" data-id="' + p.id + '" style="--i:' + i + '">' +
      '<div class="card__media">' +
        '<img src="' + esc(p.image) + '" alt="' + esc(p.type + " «" + p.name + "»") + '" width="640" height="640" loading="lazy" decoding="async">' +
        '<span class="card__photo-note" data-role="note" hidden></span>' +
      "</div>" +
      '<div class="card__body"><div class="card__inner">' +
        '<div class="card__main">' +
          '<p class="card__type">' + esc(p.type) + "</p>" +
          '<h3 class="card__title"><span class="card__no">' + pad(p.id) + ".</span> " + esc(p.name) + "</h3>" +
          '<p class="card__tag">' + esc(p.tagline) + "</p>" +
          '<ul class="specs">' + specsHtml(p) + "</ul>" +
        "</div>" +
        '<div class="card__side">' +
          '<div class="plating" role="group" aria-label="Покрытие: ' + esc(p.name) + '">' +
            '<span class="plating__label"><span class="plating__word">Покрытие</span><em class="plating__current" data-role="current"></em></span>' +
            '<div class="plating__opts">' + swatches + "</div>" +
          "</div>" +
          '<p class="avail" data-role="avail"><i></i><span></span></p>' +
          '<div class="buy">' +
            '<p class="price" data-role="price"></p>' +
            '<button type="button" class="btn btn--dark btn--sm" data-action="add" data-role="btn"></button>' +
          "</div>" +
        "</div>" +
      "</div></div>" +
    "</article>";
  }

  function refreshCard(card) {
    var p = byId(card.getAttribute("data-id"));
    var sel = selected(p);
    card.setAttribute("data-plating", sel);

    $$(".sw", card).forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.getAttribute("data-plating") === sel));
    });
    $('[data-role="current"]', card).textContent = platingLabel(p, sel);

    $('[data-role="price"]', card).textContent = money(priceOf(p, sel));

    var av = availability(p, sel);
    var avEl = $('[data-role="avail"]', card);
    avEl.className = "avail " + av.cls;
    $("span", avEl).textContent = av.text;

    $('[data-role="btn"]', card).textContent = stockOf(p, sel) > 0 ? "В корзину" : "Заказать";

    var img = $(".card__media img", card);
    var src = imageFor(p, sel);
    if (img.getAttribute("src") !== src) img.setAttribute("src", src);

    var note = $('[data-role="note"]', card);
    if (!photoShowsPlating(p, sel)) {
      note.hidden = false;
      note.textContent = "На фото — " + platingLabel(p, p.photoPlating).toLowerCase();
    } else {
      note.hidden = true;
    }
  }

  function sortList(list) {
    var mode = state.view.sort;
    if (mode === "default") return list;
    return list.slice().sort(function (a, b) {
      var sa = selected(a), sb = selected(b);
      if (mode === "price-asc") return priceOf(a, sa) - priceOf(b, sb) || a.id - b.id;
      if (mode === "price-desc") return priceOf(b, sb) - priceOf(a, sa) || a.id - b.id;
      return (stockOf(b, sb) > 0) - (stockOf(a, sa) > 0) || a.id - b.id; // «в наличии» вперёд
    });
  }

  function renderGrid() {
    var list = sortList(PRODUCTS.filter(visible));
    gridEl.innerHTML = list.map(cardHtml).join("");
    $$(".card", gridEl).forEach(refreshCard);

    $("#empty").hidden = list.length > 0;
    $("#resultCount").textContent = list.length + " " + plural(list.length, "изделие", "изделия", "изделий");
  }

  /* ---------- вид коллекции ---------- */
  // сколько столбцов имеет смысл предлагать на этой ширине экрана
  function colOptions() {
    var w = window.innerWidth;
    return w < 600 ? [1, 2] : w < 1000 ? [2, 3] : [2, 3, 4];
  }
  function defaultCols() { return window.innerWidth < 600 ? 2 : 3; }
  function effectiveCols() {
    return colOptions().indexOf(state.view.cols) >= 0 ? state.view.cols : defaultCols();
  }

  function colsIcon(n) {
    var w = 22, gap = 2, cw = (w - gap * (n - 1)) / n, out = "";
    for (var i = 0; i < n; i++) {
      out += '<rect x="' + (i * (cw + gap)).toFixed(2) + '" y="4" width="' + cw.toFixed(2) + '" height="14" rx="1"/>';
    }
    return '<svg viewBox="0 0 22 22" width="22" height="22" aria-hidden="true" focusable="false" fill="currentColor">' + out + "</svg>";
  }
  var LIST_ICON = '<svg viewBox="0 0 22 22" width="22" height="22" aria-hidden="true" focusable="false" fill="currentColor">' +
    '<rect x="0" y="3" width="6" height="4" rx="1"/><rect x="8" y="4" width="14" height="2" rx="1"/>' +
    '<rect x="0" y="9" width="6" height="4" rx="1"/><rect x="8" y="10" width="14" height="2" rx="1"/>' +
    '<rect x="0" y="15" width="6" height="4" rx="1"/><rect x="8" y="16" width="14" height="2" rx="1"/></svg>';

  function renderView() {
    var v = state.view, cols = effectiveCols();
    $("#vCols").innerHTML = colOptions().map(function (n) {
      var label = n + "\u00a0" + plural(n, "столбец", "столбца", "столбцов");
      return '<button type="button" class="seg__btn" data-view="' + n + '" aria-pressed="' + (!v.list && cols === n) + '" ' +
        'aria-label="' + label + '" title="' + label + '">' + colsIcon(n) + "</button>";
    }).join("") +
      '<button type="button" class="seg__btn" data-view="list" aria-pressed="' + v.list + '" aria-label="Список" title="Список">' + LIST_ICON + "</button>";

    gridEl.style.setProperty("--cols", v.list ? 1 : cols);
    gridEl.setAttribute("data-cols", v.list ? "list" : String(cols));
    gridEl.classList.toggle("grid--list", v.list);
    gridEl.classList.toggle("grid--lite", !v.details);
    $("#vDetails").setAttribute("aria-pressed", String(v.details));
    $("#sort").value = v.sort;
  }

  /* ---------- корзина ---------- */
  var cartEl = $("#cart"), overlayEl = $("#overlay"), toastEl = $("#toast");

  function lineKey(l) { return l.id + "|" + l.plating; }
  function cartCount() { return state.cart.reduce(function (n, l) { return n + l.qty; }, 0); }
  function cartTotal() {
    return state.cart.reduce(function (sum, l) { return sum + priceOf(byId(l.id), l.plating) * l.qty; }, 0);
  }

  function addToCart(id, plating) {
    var p = byId(id);
    var line = state.cart.filter(function (l) { return l.id === p.id && l.plating === plating; })[0];
    var cap = capOf(p, plating);
    if (line && line.qty >= cap) {
      toast(stockOf(p, plating) > 0
        ? "В наличии только " + cap + "\u00a0шт."
        : "Не больше " + cap + "\u00a0шт. в одном заказе");
      return;
    }
    if (line) line.qty += 1; else state.cart.push({ id: p.id, plating: plating, qty: 1 });
    saveCart();
    updateCartBadge(true);
    toast("«" + p.name + "» · " + platingLabel(p, plating) + " — в корзине");
  }

  function changeQty(key, delta) {
    var line = state.cart.filter(function (l) { return lineKey(l) === key; })[0];
    if (!line) return;
    var p = byId(line.id);
    var next = line.qty + delta;
    if (next > capOf(p, line.plating)) {
      toast("Больше нет в наличии");
      return;
    }
    if (next <= 0) {
      state.cart = state.cart.filter(function (l) { return l !== line; });
    } else {
      line.qty = next;
    }
    saveCart();
    updateCartBadge(false);
    renderCart();
  }

  function removeLine(key) {
    state.cart = state.cart.filter(function (l) { return lineKey(l) !== key; });
    saveCart();
    updateCartBadge(false);
    renderCart();
  }

  function updateCartBadge(bump) {
    var n = cartCount();
    var el = $("#cartCount");
    el.textContent = n;
    el.hidden = n === 0;
    if (bump) {
      el.classList.remove("is-bump");
      void el.offsetWidth;
      el.classList.add("is-bump");
    }
    renderCart();
  }

  function orderText() {
    var lines = state.cart.map(function (l, i) {
      var p = byId(l.id);
      var unit = priceOf(p, l.plating);
      var order = stockOf(p, l.plating) > 0 ? "" : " (под заказ)";
      return (i + 1) + ". " + p.name + " — " + p.type.toLowerCase() + ", " + platingLabel(p, l.plating) + order + ": " +
        l.qty + " шт. × " + money(unit) + " = " + money(unit * l.qty);
    });
    return "Здравствуйте! Хочу заказать в INFINI:\n\n" + lines.join("\n") + "\n\nИтого: " + money(cartTotal());
  }

  function waLink(text) {
    var num = String(DATA.contacts.whatsapp || "").replace(/\D/g, "");
    return "https://wa.me/" + num + (text ? "?text=" + encodeURIComponent(text) : "");
  }

  function renderCart() {
    var body = $("#cartBody"), foot = $("#cartFoot");
    if (!state.cart.length) {
      body.innerHTML = '<div class="cart__empty"><p class="cart__empty-t">Корзина пуста</p>' +
        "<p>Выберите изделие и покрытие — оно появится здесь.</p>" +
        '<a class="btn btn--line" href="#collection" data-action="close">К коллекции</a></div>';
      foot.hidden = true;
      return;
    }
    body.innerHTML = '<ul class="lines">' + state.cart.map(function (l) {
      var p = byId(l.id), key = lineKey(l);
      var order = stockOf(p, l.plating) > 0 ? "" : '<span class="tag">под заказ</span>';
      return '<li class="line" data-key="' + key + '">' +
        '<img class="line__img" src="' + esc(imageFor(p, l.plating)) + '" alt="" width="72" height="72">' +
        '<div class="line__info">' +
          '<p class="line__name">' + esc(p.name) + "</p>" +
          '<p class="line__meta">' + esc(p.type) + " · " + esc(platingLabel(p, l.plating)) + " " + order + "</p>" +
          '<div class="qty" role="group" aria-label="Количество">' +
            '<button type="button" data-action="dec" aria-label="Меньше">−</button>' +
            "<span>" + l.qty + "</span>" +
            '<button type="button" data-action="inc" aria-label="Больше">+</button>' +
          "</div>" +
        "</div>" +
        '<div class="line__side">' +
          '<p class="line__price">' + money(priceOf(p, l.plating) * l.qty) + "</p>" +
          '<button type="button" class="link link--small" data-action="remove">Удалить</button>' +
        "</div>" +
      "</li>";
    }).join("") + "</ul>";

    $("#cartTotal").textContent = money(cartTotal());
    $("#checkout").setAttribute("href", waLink(orderText()));
    foot.hidden = false;
  }

  /* открыть / закрыть */
  function openCart() {
    state.lastFocus = document.activeElement;
    renderCart();
    cartEl.classList.add("is-open");
    overlayEl.classList.add("is-on");
    cartEl.setAttribute("aria-hidden", "false");
    document.body.classList.add("no-scroll");
    $("#cartClose").focus();
  }
  function closeCart() {
    cartEl.classList.remove("is-open");
    overlayEl.classList.remove("is-on");
    cartEl.setAttribute("aria-hidden", "true");
    document.body.classList.remove("no-scroll");
    if (state.lastFocus && state.lastFocus.focus) state.lastFocus.focus({ preventScroll: true });
  }
  function cartIsOpen() { return cartEl.classList.contains("is-open"); }

  var toastTimer;
  function toast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add("is-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("is-on"); }, 2200);
  }

  function copyOrder() {
    var text = orderText();
    var done = function () { toast("Заказ скопирован"); };
    var fail = function () { toast("Не удалось скопировать — выделите текст вручную"); };
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, fail);
      } else { fail(); }
    } catch (e) { fail(); }
  }

  /* ---------- события ---------- */
  catEl.addEventListener("click", function (e) {
    var b = e.target.closest("[data-cat]");
    if (!b) return;
    state.cat = b.getAttribute("data-cat");
    state.sel = {};
    renderFilters();
    renderGrid();
  });

  plEl.addEventListener("click", function (e) {
    var b = e.target.closest("[data-plating]");
    if (!b) return;
    state.plating = b.getAttribute("data-plating");
    state.sel = {};
    renderFilters();
    renderGrid();
  });

  $("#resetFilters").addEventListener("click", function () {
    state.cat = "all"; state.plating = "all"; state.sel = {};
    renderFilters();
    renderGrid();
  });

  gridEl.addEventListener("click", function (e) {
    var card = e.target.closest(".card");
    if (!card) return;
    var p = byId(card.getAttribute("data-id"));

    var sw = e.target.closest(".sw");
    if (sw) {
      state.sel[p.id] = sw.getAttribute("data-plating");
      refreshCard(card);
      return;
    }
    if (e.target.closest('[data-action="add"]')) {
      addToCart(p.id, selected(p));
    }
  });

  $("#cartOpen").addEventListener("click", openCart);
  $("#cartClose").addEventListener("click", closeCart);
  overlayEl.addEventListener("click", closeCart);
  $("#copyOrder").addEventListener("click", copyOrder);

  cartEl.addEventListener("click", function (e) {
    var act = e.target.closest("[data-action]");
    if (!act) return;
    var action = act.getAttribute("data-action");
    if (action === "close") { closeCart(); return; }
    var line = e.target.closest(".line");
    if (!line) return;
    var key = line.getAttribute("data-key");
    if (action === "inc") changeQty(key, 1);
    if (action === "dec") changeQty(key, -1);
    if (action === "remove") removeLine(key);
  });

  document.addEventListener("keydown", function (e) {
    if (!cartIsOpen()) return;
    if (e.key === "Escape") { closeCart(); return; }
    if (e.key === "Tab") {
      var f = $$('button, a[href], [tabindex]:not([tabindex="-1"])', cartEl).filter(function (n) { return n.offsetParent !== null; });
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });

  $("#vCols").addEventListener("click", function (e) {
    var b = e.target.closest("[data-view]");
    if (!b) return;
    var val = b.getAttribute("data-view");
    if (val === "list") { state.view.list = true; }
    else { state.view.list = false; state.view.cols = Number(val); }
    saveView();
    renderView();
  });
  $("#vDetails").addEventListener("click", function () {
    state.view.details = !state.view.details;
    saveView();
    renderView();
  });
  $("#sort").addEventListener("change", function (e) {
    state.view.sort = e.target.value;
    saveView();
    renderGrid();
  });
  var resizeTimer;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(renderView, 120);
  });

  /* ---------- старт ---------- */
  var wa = String(DATA.contacts.whatsapp || "").replace(/\D/g, "");
  if (wa) {
    var f = $("#footerWa");
    f.href = "https://wa.me/" + wa;
    f.hidden = false;
  }

  // шапка: прозрачная на первом экране, дальше — розовое стекло с логотипом
  var header = $(".site-header");
  var toTop = $("#toTop");
  var ticking = false;
  function onScroll() {
    ticking = false;
    header.classList.toggle("is-scrolled", window.scrollY > 40);
    toTop.classList.toggle("is-on", window.scrollY > 700);
  }

  // прокрутка по якорям (#collection, #about, #top) и кнопка «Наверх»
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function scrollToY(y) {
    window.scrollTo({ top: Math.max(0, y), behavior: reduceMotion ? "auto" : "smooth" });
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest('a[href^="#"]');
    if (!a) return;
    var id = a.getAttribute("href").slice(1);
    if (!id) return;
    if (id === "top") { e.preventDefault(); scrollToY(0); return; }
    var target = document.getElementById(id);
    if (!target) return;
    e.preventDefault();
    scrollToY(target.getBoundingClientRect().top + window.scrollY - (header.offsetHeight - 8));
  });
  toTop.addEventListener("click", function () { scrollToY(0); });
  window.addEventListener("scroll", function () {
    if (!ticking) { ticking = true; requestAnimationFrame(onScroll); }
  }, { passive: true });
  onScroll();

  renderFilters();
  renderView();
  renderGrid();
  updateCartBadge(false);
})();
