"use strict";

const $ = (id) => document.getElementById(id);
const state = { session: null, view: "browse", browsePage: 1, staffPage: 1, selectedBook: null,
  editBook: null, receiptBook: null, receiptAttempt: null, reservationAttempt: null, searchVersion: 0, reservationVersion: 0, staffVersion: 0 };
const pageSize = 24;
const statusText = { Requested: "待店员确认", Ready: "可到店取书", Unavailable: "暂无法供货", Completed: "已取书", Cancelled: "已取消" };
const stockText = (book) => Number(book.available_quantity) > 0
  ? `已登记可用 ${book.available_quantity} 册` : "库存待店员确认";
const moneyFormat = new Intl.NumberFormat("zh-CN", { style: "currency", currency: "CNY" });
const money = (cents) => moneyFormat.format(Number(cents || 0) / 100);
const isStaff = () => state.session?.identity?.role === "staff";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(text, className, handler) {
  const node = el("button", `button ${className}`, text);
  node.type = "button";
  node.addEventListener("click", handler);
  return node;
}

function empty(target, title, description) {
  const box = el("div", "empty-state");
  box.append(el("strong", "", title), el("span", "", description));
  target.replaceChildren(box);
}

function notice(message, error = false) {
  const node = $("notice");
  const dismiss = button("×", "", () => { node.hidden = true; });
  dismiss.setAttribute("aria-label", "关闭提示");
  node.className = `notice${error ? " error" : ""}`;
  node.replaceChildren(dismiss, document.createTextNode(message));
  node.hidden = false;
}

function formError(id, message = "") {
  $(id).textContent = message;
  $(id).hidden = !message;
}

async function api(path, { method = "GET", body } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = state.session?.csrf_token || "";
  let response;
  try {
    response = await fetch(path, { method, headers, credentials: "same-origin",
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}) });
  } catch (cause) {
    const error = new Error("暂时无法连接 BookBridge，请检查网络后重试。");
    error.cause = cause;
    error.confirmed = false;
    throw error;
  }
  let data;
  try { data = await response.json(); }
  catch {
    const error = new Error("暂时无法读取结果，请稍后重试。");
    error.confirmed = false;
    throw error;
  }
  if (!response.ok) {
    const error = new Error(data.error || `请求未完成（${response.status}）。`);
    error.status = response.status;
    error.confirmed = true;
    throw error;
  }
  return data;
}

function showView(view, load = true) {
  if (view === "staff" && !isStaff()) return;
  state.view = view;
  for (const tab of document.querySelectorAll("[data-view]")) {
    const key = tab.dataset.view;
    $("view-" + key).hidden = key !== view;
    tab.classList.toggle("active", key === view);
    if (key === view) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  if (load) {
    if (view === "browse") loadBooks();
    if (view === "reservations") loadReservations();
    if (view === "staff") loadStaff();
  }
}

function bookCover(book) {
  const art = el("div", "book-art");
  art.setAttribute("aria-hidden", "true");
  const cover = el("div", `book-cover cover-${Math.abs(Number(book.id) || 0) % 6}`);
  cover.append(el("span", "cover-wordmark", "BOOKBRIDGE"), el("span", "cover-title", book.title),
    el("span", "cover-line"), el("span", "cover-author", book.author));
  art.append(cover);
  return art;
}

function renderPager(scope, data) {
  const pages = Math.max(1, Math.ceil(data.total / data.page_size));
  $(scope + "-pager").hidden = pages <= 1;
  $(scope + "-prev").disabled = data.page <= 1;
  $(scope + "-next").disabled = data.page >= pages;
  $(scope + "-page").textContent = `第 ${data.page} / ${pages} 页 · 共 ${data.total} 种`;
}

function renderBooks(books, total) {
  $("book-count").textContent = `共 ${total} 种图书`;
  if (!books.length) {
    const filtered = $("search-input").value.trim() || $("category-filter").value;
    if (filtered) empty($("book-grid"), "没有找到匹配的图书", "请更换书名、条码或分类再试。");
    else empty($("book-grid"), "暂无可预约图书", "请稍后再来查看。");
    return;
  }
  $("book-grid").replaceChildren();
  for (const book of books) {
    const card = el("article", "book-card");
    card.append(bookCover(book));
    const info = el("div", "book-info");
    info.append(el("span", "category-label", book.category), el("h3", "", book.title));
    if (book.author) info.append(el("p", "book-author", book.author));
    const bottom = el("div", "book-bottom");
    const priceRow = el("div", "book-price-row");
    const price = el("span", "book-price", money(book.price_cents));
    const inStock = Number(book.available_quantity) > 0;
    priceRow.append(price, el("span", `stock-label${inStock ? "" : " unavailable"}`,
      stockText(book)));
    const open = button("查看图书", "outline", () => openBook(book.id));
    const arrow = el("span", "", "↗"); arrow.setAttribute("aria-hidden", "true"); open.append(arrow);
    open.setAttribute("aria-label", `查看《${book.title}》`);
    bottom.append(priceRow, open); info.append(bottom); card.append(info); $("book-grid").append(card);
  }
}

async function loadBooks(page = state.browsePage) {
  const searchVersion = ++state.searchVersion;
  const params = new URLSearchParams({ q: $("search-input").value.trim(), category: $("category-filter").value,
    sort: $("sort-select").value, page: String(page), page_size: String(pageSize) });
  $("book-grid").setAttribute("aria-busy", "true");
  try {
    const data = await api("/api/books?" + params);
    if (searchVersion !== state.searchVersion) return;
    state.browsePage = data.page;
    renderPager("browse", data);
    const selectedCategory = $("category-filter").value;
    const all = el("option", "", "全部分类"); all.value = "";
    $("category-filter").replaceChildren(all);
    const categories = [...new Set([...(data.categories || []), ...(selectedCategory ? [selectedCategory] : [])])].sort();
    for (const name of categories) { const option = el("option", "", name); option.value = name; $("category-filter").append(option); }
    $("category-filter").value = selectedCategory;
    renderBooks(data.books, data.total);
  } catch (error) {
    if (searchVersion === state.searchVersion) {
      empty($("book-grid"), "书目加载失败", error.message);
      $("book-count").textContent = "";
      $("browse-pager").hidden = true;
    }
  } finally { if (searchVersion === state.searchVersion) $("book-grid").removeAttribute("aria-busy"); }
}

async function openBook(id) {
  try {
    const data = await api(`/api/books/${id}`);
    state.selectedBook = data.book || data;
    state.reservationAttempt = null;
    const book = state.selectedBook;
    const content = el("div", "dialog-book-layout");
    const details = el("div", "");
    const title = el("h2", "", book.title); title.id = "book-dialog-title";
    details.append(el("p", "category-label", book.category), title);
    if (book.author) details.append(el("p", "book-author", book.author));
    if (book.barcode) details.append(el("p", "muted", `条码 ${book.barcode}`));
    details.append(el("p", "book-price", money(book.price_cents)), el("p", "muted", stockText(book)));
    content.append(bookCover(book), details); $("book-dialog-content").replaceChildren(content);
    $("reserve-quantity").value = "1";
    $("reserve-name").value = "";
    $("reserve-name").disabled = false;
    $("reserve-quantity").disabled = false;
    $("reserve-submit").textContent = "提交预约";
    formError("reserve-error");
    const reservable = !isStaff() && book.is_listed;
    $("reserve-form").hidden = !reservable;
    $("reserve-unavailable").hidden = reservable;
    $("reserve-unavailable").textContent = isStaff() ? "你正在使用店长账号浏览图书。"
      : "本书目前无法预约。";
    updateReservationTotal();
    $("book-dialog").showModal();
  } catch (error) { notice(error.message, true); }
}

function updateReservationTotal() {
  const quantity = Number($("reserve-quantity").value);
  $("reserve-total").textContent = Number.isInteger(quantity) && quantity > 0 && state.selectedBook
    ? `图书合计 ${money(quantity * state.selectedBook.price_cents)}` : "请输入正整数。";
}

async function withBusy(buttonNode, dialog, operation) {
  if (buttonNode.disabled) return;
  const original = buttonNode.textContent;
  buttonNode.disabled = true; buttonNode.textContent = "正在保存…";
  if (dialog) dialog.dataset.busy = "true";
  try { await operation(); }
  finally {
    buttonNode.disabled = false;
    if (buttonNode.textContent === "正在保存…") buttonNode.textContent = original;
    if (dialog) delete dialog.dataset.busy;
  }
}

async function refreshData() {
  if (state.view === "staff") await loadStaff();
  else if (state.view === "reservations") await loadReservations();
  else await loadBooks();
}

async function submitReservation(event) {
  event.preventDefault();
  if (!$("reserve-form").reportValidity() || !state.selectedBook) return;
  const quantity = Number($("reserve-quantity").value);
  if (!Number.isInteger(quantity) || quantity < 1) { formError("reserve-error", "请输入大于零的整数册数。"); return; }
  const pickupName = $("reserve-name").value.trim();
  if (!pickupName) { formError("reserve-error", "请填写取书称呼，便于店员查找预约。"); $("reserve-name").focus(); return; }
  if (!state.reservationAttempt) state.reservationAttempt = {
    book_id: state.selectedBook.id, quantity, pickup_name: pickupName, request_key: crypto.randomUUID()
  };
  const attempt = state.reservationAttempt;
  await withBusy($("reserve-submit"), $("book-dialog"), async () => {
    formError("reserve-error");
    $("reserve-name").disabled = true;
    $("reserve-quantity").disabled = true;
    try {
      const data = await api("/api/reservations", { method: "POST", body: attempt });
      const reservation = data.reservation || data;
      state.reservationAttempt = null;
      $("book-dialog").close();
      notice(`预约已提交，编号 ${reservation.reference}。请保存编号，在本浏览器查看备书状态。`);
      $("reservation-filter").value = "";
      showView("reservations", false);
      await refreshData();
    } catch (error) {
      if (error.confirmed) {
        state.reservationAttempt = null;
        $("reserve-quantity").disabled = false;
        $("reserve-name").disabled = false;
        $("reserve-submit").textContent = "提交预约";
      } else {
        $("reserve-quantity").disabled = true;
        $("reserve-name").disabled = true;
        $("reserve-submit").textContent = "重试这笔预约";
      }
      formError("reserve-error", error.message + (!error.confirmed ? " 尚未收到确认。请重试同一笔预约，系统会核对是否已保存。" : ""));
    }
  });
}

function renderReservations(reservations) {
  const list = $("reservation-list");
  if (!reservations.length) {
    const filtered = $("reservation-filter").value || $("reservation-search")?.value.trim();
    empty(list, "没有预约记录", filtered ? "请调整筛选条件或核对查询内容。"
      : isStaff() ? "顾客提交的预约会显示在这里。" : "可以先到选书页选择图书，再提交取书需求。");
    return;
  }
  list.replaceChildren();
  for (const reservation of reservations) {
    const card = el("article", "reservation-card");
    const details = el("div", "");
    details.append(el("p", "reservation-ref", `预约编号 ${reservation.reference}`), el("h3", "", reservation.title),
      el("p", "reservation-meta", `取书称呼：${reservation.pickup_name} · ${reservation.quantity} 册 · 单价 ${money(reservation.unit_price_cents)}`));
    if (reservation.created_at) {
      const date = new Date(reservation.created_at);
      const readableDate = Number.isNaN(date.getTime()) ? reservation.created_at : date.toLocaleString("zh-CN", { dateStyle: "medium", timeStyle: "short" });
      details.append(el("p", "reservation-meta", `预约时间 ${readableDate}`));
    }
    if (!isStaff() && reservation.status === "Ready") {
      if (reservation.pickup_code) details.append(el("p", "pickup-code", `取书码 ${reservation.pickup_code}`));
      details.append(el("p", "pickup-hint", "书已备好。请到下角中路 42 号，向店员出示预约编号和取书码。"));
    }
    if (!isStaff() && reservation.status === "Requested") details.append(el("p", "pickup-hint", "店员正在核实库存。看到“可到店取书”后再前往门店。"));
    const amount = el("div", "reservation-amount");
    amount.append(el("strong", "", money(reservation.amount_cents)), el("small", "", "预约金额"));
    const actions = el("div", "reservation-actions");
    const statusClass = { Ready: "listed", Completed: "completed", Unavailable: "unlisted", Cancelled: "cancelled", Requested: "pending" }[reservation.status] || "";
    actions.append(el("span", `badge ${statusClass}`, statusText[reservation.status] || reservation.status));
    function addAction(action, label, style) {
      actions.append(button(label, style + " small", (event) => updateReservation(reservation, action, event.currentTarget)));
    }
    if (isStaff()) {
      if (reservation.status === "Requested") {
        addAction("ready", "已备齐，可取书", "primary");
        addAction("decline", "暂无法供货", "outline");
      }
      if (reservation.status === "Ready") addAction("complete", "核码取书", "primary");
    } else if (["Requested", "Ready"].includes(reservation.status)) addAction("cancel", "取消预约", "danger");
    card.append(details, amount, actions); list.append(card);
  }
}

async function loadReservations() {
  if (!state.session?.identity) return;
  const requestVersion = ++state.reservationVersion;
  try {
    const params = new URLSearchParams({ status: $("reservation-filter").value });
    if (isStaff()) params.set("q", $("reservation-search").value.trim());
    const data = await api("/api/reservations?" + params);
    if (requestVersion === state.reservationVersion) renderReservations(data.reservations);
  } catch (error) { if (requestVersion === state.reservationVersion) empty($("reservation-list"), "预约记录加载失败", error.message); }
}

const reservationActions = {
  cancel: { title: "取消预约", prompt: "确认取消这笔预约？", success: "预约已取消。" },
  ready: { title: "确认已备齐", prompt: "请先清点并留好实物。确认后顾客即可看到取书码并到店取书。", success: "已标记为可到店取书。" },
  decline: { title: "暂无法供货", prompt: "确认本次无法备书？顾客将看到暂无法供货。", success: "本次预约已标记为暂无法供货。" },
  complete: { title: "核码取书", prompt: "请核对书名、册数及预约编号，并输入顾客出示的六位取书码。核验成功后再交书。", success: "取书码核验成功，该预约已登记取书。" }
};

function confirmReservationAction(reservation, action) {
  const dialog = $("confirmation-dialog");
  if (dialog.open) return Promise.resolve(null);
  const config = reservationActions[action];
  const codeField = $("collection-code");
  if (codeField) {
    codeField.value = "";
    codeField.disabled = action !== "complete";
    codeField.required = action === "complete";
    $("collection-code-field").hidden = codeField.disabled;
  }
  $("confirmation-heading").textContent = config.title;
  $("confirmation-message").textContent = `${reservation.reference} · ${reservation.pickup_name} · 《${reservation.title}》${reservation.quantity} 册。${config.prompt}`;
  $("confirmation-submit").textContent = config.title;
  $("confirmation-submit").className = `button ${["cancel", "decline"].includes(action) ? "danger" : "primary"}`;
  dialog.returnValue = "keep";
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => {
      const body = action === "complete" ? { pickup_code: codeField.value } : {};
      if (codeField) codeField.value = "";
      resolve(dialog.returnValue === "confirm" ? body : null);
    }, { once: true });
    dialog.showModal();
    if (action === "complete") codeField.focus();
  });
}

async function updateReservation(reservation, action, target) {
  const body = await confirmReservationAction(reservation, action);
  if (!body) return;
  await withBusy(target, null, async () => {
    try {
      await api(`/api/reservations/${reservation.id}/${action}`, { method: "POST", body });
      notice(reservationActions[action].success);
      await refreshData();
    } catch (error) {
      let message = error.message;
      if (action === "ready" && /confirmed stock|库存/i.test(message)) {
        message = "已登记的可用册数不足。实际收书后，请在“书目与统计”中查找该书，按实收册数“增加库存”，再确认备齐。";
      } else if (action === "complete" && /code|attempt|尝试|取书码/i.test(message)) {
        message = error.status === 429 ? "核验尝试过于频繁，请稍后再试。" : "取书码未通过核验。请核对预约编号和顾客出示的六位取书码。";
      }
      notice(message, true);
    }
  });
}

function renderCatalogue(books) {
  const body = $("catalogue-body"); body.replaceChildren();
  if (!books.length) { const row = el("tr", ""); const cell = el("td", "", "没有找到相应书目。"); cell.colSpan = 6; row.append(cell); body.append(row); return; }
  for (const book of books) {
    const row = el("tr", "");
    const title = el("td", ""); title.append(el("strong", "", book.title), el("small", "", book.author));
    const status = el("td", ""); status.append(el("span", `badge ${book.is_listed ? "listed" : "unlisted"}`, book.is_listed ? "已上架" : "已下架"));
    const actions = el("td", ""); const buttons = el("div", "table-actions");
    buttons.append(button("编辑", "outline small", () => editBook(book)), button("增加库存", "secondary small", () => receiveStock(book)));
    actions.append(buttons);
    row.append(title, el("td", "", book.category), el("td", "", money(book.price_cents)), el("td", "", book.available_quantity), status, actions);
    body.append(row);
  }
}

async function loadStaff(page = state.staffPage) {
  if (!isStaff()) return;
  const requestVersion = ++state.staffVersion;
  try {
    const params = new URLSearchParams({ show_unlisted: "1", sort: "title", q: $("staff-search").value.trim(),
      page: String(page), page_size: String(pageSize) });
    const [catalogue, summary] = await Promise.all([api("/api/books?" + params), api("/api/summary")]);
    if (requestVersion !== state.staffVersion || !isStaff()) return;
    state.staffPage = catalogue.page;
    renderPager("staff", catalogue);
    renderCatalogue(catalogue.books);
    $("summary-count").textContent = summary.count;
    $("summary-quantity").textContent = summary.completed_quantity;
    $("summary-amount").textContent = money(summary.amount_cents);
  } catch (error) {
    if (requestVersion === state.staffVersion) {
      $("summary-count").textContent = "—"; $("summary-quantity").textContent = "—"; $("summary-amount").textContent = "—";
      $("catalogue-body").replaceChildren();
      $("staff-pager").hidden = true;
      notice(error.message, true);
    }
  }
}

function editBook(book = null) {
  state.editBook = book;
  $("book-form").reset();
  $("edit-heading").textContent = book ? "编辑图书" : "添加图书";
  $("edit-title").value = book?.title || "";
  $("edit-author").value = book?.author || "";
  $("edit-category").value = book?.category || "";
  $("edit-price").value = book ? (book.price_cents / 100).toFixed(2) : "";
  $("edit-stock").value = "0";
  $("edit-stock").disabled = Boolean(book);
  $("initial-stock-field").hidden = Boolean(book);
  $("edit-stock-note").hidden = !book;
  $("edit-listed").checked = book ? Boolean(book.is_listed) : true;
  formError("book-form-error");
  $("edit-dialog").showModal();
}

async function saveBook(event) {
  event.preventDefault();
  if (!$("book-form").reportValidity()) return;
  const data = { title: $("edit-title").value.trim(), author: $("edit-author").value.trim(), category: $("edit-category").value.trim(),
    price: $("edit-price").value, is_listed: $("edit-listed").checked };
  if (!state.editBook) data.available_quantity = Number($("edit-stock").value);
  await withBusy($("book-save"), $("edit-dialog"), async () => {
    formError("book-form-error");
    try {
      await api(state.editBook ? `/api/books/${state.editBook.id}` : "/api/books", { method: state.editBook ? "PATCH" : "POST", body: data });
      $("edit-dialog").close(); notice(state.editBook ? "图书资料已更新。" : "图书已添加。"); await refreshData();
    } catch (error) { formError("book-form-error", error.message); }
  });
}

function receiveStock(book) {
  state.receiptBook = book;
  state.receiptAttempt = null;
  $("receipt-quantity").disabled = false;
  $("receipt-save").textContent = "确认增加";
  $("receipt-title").textContent = book.title;
  $("receipt-current").textContent = `当前库存 ${book.available_quantity} 册。`;
  $("receipt-quantity").value = "1";
  formError("receipt-error"); $("receipt-dialog").showModal();
}

async function saveReceipt(event) {
  event.preventDefault();
  if (!$("receipt-form").reportValidity()) return;
  const quantity = Number($("receipt-quantity").value);
  if (!Number.isInteger(quantity) || quantity <= 0) { formError("receipt-error", "请输入大于零的整数册数。"); return; }
  if (!state.receiptAttempt) state.receiptAttempt = { quantity, request_key: crypto.randomUUID() };
  await withBusy($("receipt-save"), $("receipt-dialog"), async () => {
    formError("receipt-error");
    $("receipt-quantity").disabled = true;
    try {
      await api(`/api/books/${state.receiptBook.id}/receipts`, { method: "POST", body: state.receiptAttempt });
      state.receiptAttempt = null;
      $("receipt-dialog").close(); notice(`库存已增加 ${quantity} 册。`); await refreshData();
    } catch (error) {
      if (error.confirmed) {
        state.receiptAttempt = null;
        $("receipt-quantity").disabled = false;
      } else $("receipt-save").textContent = "重试本次入库";
      formError("receipt-error", error.message + (error.confirmed ? "" : " 请重试本次入库，系统会核对是否已登记。"));
    }
  });
}

async function signOut() {
  const control = $("staff-logout");
  control.disabled = true;
  try {
    await api("/api/staff/logout", { method: "POST", body: {} });
    location.replace("/");
  } catch (error) {
    notice(error.message, true);
    control.disabled = false;
  }
}

document.querySelectorAll("[data-view]").forEach((node) => node.addEventListener("click", () => showView(node.dataset.view)));
document.querySelectorAll("[data-close]").forEach((node) => node.addEventListener("click", () => {
  const dialog = $(node.dataset.close); if (dialog.dataset.busy !== "true") dialog.close();
}));
document.querySelectorAll("dialog").forEach((dialog) => dialog.addEventListener("cancel", (event) => {
  if (dialog.dataset.busy === "true") event.preventDefault();
}));
$("book-dialog").addEventListener("close", () => {
  if (state.reservationAttempt) notice("预约结果尚未确认。请先查看“我的预约”，再决定是否重新提交。", true);
});
$("receipt-dialog")?.addEventListener("close", () => {
  if (state.receiptAttempt) notice("入库结果待确认，请先查看当前库存，再决定是否重新登记。", true);
});
$("staff-logout")?.addEventListener("click", signOut);
$("search-form").addEventListener("submit", (event) => { event.preventDefault(); loadBooks(1); });
$("category-filter").addEventListener("change", () => loadBooks(1));
$("sort-select").addEventListener("change", () => loadBooks(1));
$("staff-search-form")?.addEventListener("submit", (event) => { event.preventDefault(); loadStaff(1); });

function bindPager(scope, load, currentPage) {
  for (const [direction, offset] of [["prev", -1], ["next", 1]]) {
    $(scope + "-" + direction)?.addEventListener("click", async () => {
      await load(currentPage() + offset);
      if (state.view === scope) $(scope + "-heading").scrollIntoView({ block: "start" });
    });
  }
}
bindPager("browse", loadBooks, () => state.browsePage);
bindPager("staff", loadStaff, () => state.staffPage);
$("reservation-filter").addEventListener("change", loadReservations);
$("reservation-search-form")?.addEventListener("submit", (event) => { event.preventDefault(); loadReservations(); });
$("reserve-quantity").addEventListener("input", updateReservationTotal);
$("reserve-form").addEventListener("submit", submitReservation);
$("add-book")?.addEventListener("click", () => editBook());
$("book-form")?.addEventListener("submit", saveBook);
$("receipt-form")?.addEventListener("submit", saveReceipt);

async function start() {
  try {
    state.session = await api("/api/session");
    if (Boolean($("tab-staff")) !== isStaff()) {
      location.replace("/staff");
      return;
    }
    if (isStaff()) showView("reservations", false);
    await refreshData();
  } catch (error) {
    empty($("book-grid"), "暂时无法打开 BookBridge", "请刷新页面重试。");
    notice(error.message, true);
  }
}
window.addEventListener("pageshow", (event) => { if (event.persisted) location.reload(); });
start();
