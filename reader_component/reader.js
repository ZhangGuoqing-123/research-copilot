/* 研报阅览器交互逻辑。文档 HTML 通过 Streamlit RENDER_EVENT 的 args.doc 注入；
 * 批注清单通过 Streamlit.setComponentValue 回传 Python。 */
(function () {
  var root    = document.getElementById("rv-root");
  var doc     = document.getElementById("rv-doc");
  var wrap    = document.getElementById("rv-doc-wrap");
  var sidebar = document.getElementById("rv-sidebar");
  var stage   = document.getElementById("rv-stage");
  var addBtn  = document.getElementById("rv-add-btn");
  var pop      = document.getElementById("rv-popover");
  var popQuote = document.getElementById("rv-pop-quote");
  var popInput = document.getElementById("rv-pop-input");
  var popSave  = document.getElementById("rv-pop-save");
  var popCancel= document.getElementById("rv-pop-cancel");
  var submitBtn= document.getElementById("rv-submit");

  var annotations = [];   // {id, selected, comment}
  var seq = 0;
  var pendingRange = null;
  var docLoaded = false;

  var svgNS = "http://www.w3.org/2000/svg";
  var linkSvg = document.createElementNS(svgNS, "svg");
  linkSvg.id = "rv-link-svg";
  stage.appendChild(linkSvg);

  function setFrameHeight() {
    if (window.Streamlit && Streamlit.setFrameHeight) Streamlit.setFrameHeight(730);
  }

  function loadDoc(htmlStr) {
    doc.innerHTML = htmlStr || "<p style='color:#aaa'>（空文档）</p>";
    annotations = []; seq = 0;
    renderSidebar(); refreshSubmit();
    docLoaded = true;
    requestAnimationFrame(redrawLinks);
  }

  // ——— 选区有效性 ———
  function selectionInDoc(sel) {
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null;
    var r = sel.getRangeAt(0);
    var txt = sel.toString().trim();
    if (!txt) return null;
    if (!doc.contains(r.commonAncestorContainer)) return null;
    var node = r.commonAncestorContainer;
    while (node && node !== doc) {
      if (node.classList && node.classList.contains("rv-annot")) return null;
      node = node.parentNode;
    }
    return { range: r, text: txt };
  }

  function onSelectionChange() {
    if (pop.style.display === "block") return;
    var sel = window.getSelection();
    var hit = selectionInDoc(sel);
    if (!hit) { addBtn.style.display = "none"; return; }
    var rects = hit.range.getClientRects();
    if (!rects.length) { addBtn.style.display = "none"; return; }
    var last = rects[rects.length - 1];
    var rootBox = root.getBoundingClientRect();
    addBtn.style.display = "block";
    var left = last.right - rootBox.left;
    var top  = last.bottom - rootBox.top + 6;
    left = Math.min(left, rootBox.width - 70);
    addBtn.style.left = Math.max(8, left) + "px";
    addBtn.style.top  = top + "px";
  }
  document.addEventListener("selectionchange", onSelectionChange);
  wrap.addEventListener("scroll", function () { addBtn.style.display = "none"; redrawLinks(); });

  addBtn.addEventListener("mousedown", function (e) { e.preventDefault(); });
  addBtn.addEventListener("click", function () {
    var sel = window.getSelection();
    var hit = selectionInDoc(sel);
    if (!hit) return;
    pendingRange = { range: hit.range.cloneRange(), text: hit.text };
    addBtn.style.display = "none";
    openPopover(hit.range, hit.text);
  });

  function openPopover(range, text) {
    popQuote.textContent = text;
    popInput.value = "";
    pop.style.display = "block";
    var rects = range.getClientRects();
    var last = rects[rects.length - 1];
    var rootBox = root.getBoundingClientRect();
    var left = last.left - rootBox.left;
    var top  = last.bottom - rootBox.top + 8;
    left = Math.min(left, rootBox.width - 292);
    top  = Math.min(top, rootBox.height - 160);
    pop.style.left = Math.max(8, left) + "px";
    pop.style.top  = Math.max(8, top) + "px";
    setTimeout(function () { popInput.focus(); }, 30);
  }
  function closePopover() {
    pop.style.display = "none";
    pendingRange = null;
    var s = window.getSelection(); if (s) s.removeAllRanges();
  }
  popCancel.addEventListener("click", closePopover);
  popInput.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); popSave.click(); }
    if (e.key === "Escape") closePopover();
  });

  popSave.addEventListener("click", function () {
    var comment = popInput.value.trim();
    if (!comment || !pendingRange) { closePopover(); return; }
    var id = "hl-" + (++seq);
    wrapRange(pendingRange.range, id);
    annotations.push({ id: id, selected: pendingRange.text, comment: comment });
    closePopover();
    renderSidebar();
    refreshSubmit();
    requestAnimationFrame(redrawLinks);
  });

  function wrapRange(range, id) {
    try {
      var span = document.createElement("span");
      span.className = "rv-hl";
      span.dataset.hid = id;
      span.appendChild(range.extractContents());
      range.insertNode(span);
      span.addEventListener("mouseenter", function () { setActive(id, true); });
      span.addEventListener("mouseleave", function () { setActive(id, false); });
      span.addEventListener("click", function () { focusCard(id); });
    } catch (err) { console.warn("wrapRange failed", err); }
  }

  function highlightEls(id) {
    return Array.prototype.slice.call(doc.querySelectorAll('.rv-hl[data-hid="' + id + '"]'));
  }
  function cardEl(id) { return sidebar.querySelector('.rv-card[data-hid="' + id + '"]'); }

  function setActive(id, on) {
    highlightEls(id).forEach(function (el) { el.classList.toggle("rv-hl-active", on); });
    var c = cardEl(id); if (c) c.classList.toggle("rv-card-active", on);
    var line = linkSvg.querySelector('path[data-hid="' + id + '"]');
    if (line) line.setAttribute("stroke", on ? "#FFC400" : "#E6D27A");
  }
  function focusCard(id) {
    var c = cardEl(id);
    if (c) { c.scrollIntoView({ behavior: "smooth", block: "center" }); flash(id); }
  }
  function flash(id) { setActive(id, true); setTimeout(function () { setActive(id, false); }, 900); }

  function renderSidebar() {
    sidebar.innerHTML = "";
    if (!annotations.length) {
      var h = document.createElement("div");
      h.className = "rv-empty-hint";
      h.textContent = "选中正文文字即可添加批注，批注会出现在这里。";
      sidebar.appendChild(h);
      sidebar.style.minHeight = "";
      redrawLinks();
      return;
    }
    annotations.forEach(function (a, i) {
      var card = document.createElement("div");
      card.className = "rv-card";
      card.dataset.hid = a.id;
      card.innerHTML =
        '<button class="rv-card-del" title="删除批注">×</button>' +
        '<div class="rv-card-head"><span class="rv-card-icon">✎</span>批注 ' + (i + 1) + '</div>' +
        '<div class="rv-card-quote"></div>' +
        '<div class="rv-card-comment"></div>';
      card.querySelector(".rv-card-quote").textContent = a.selected;
      card.querySelector(".rv-card-comment").textContent = a.comment;
      card.querySelector(".rv-card-del").addEventListener("click", function (e) {
        e.stopPropagation(); removeAnnotation(a.id);
      });
      card.addEventListener("mouseenter", function () { setActive(a.id, true); });
      card.addEventListener("mouseleave", function () { setActive(a.id, false); });
      card.addEventListener("click", function () {
        var el = highlightEls(a.id)[0];
        if (el) { el.scrollIntoView({ behavior: "smooth", block: "center" }); flash(a.id); }
      });
      sidebar.appendChild(card);
    });
    positionCards();
  }

  function removeAnnotation(id) {
    highlightEls(id).forEach(function (span) {
      var parent = span.parentNode;
      while (span.firstChild) parent.insertBefore(span.firstChild, span);
      parent.removeChild(span);
      parent.normalize();
    });
    annotations = annotations.filter(function (a) { return a.id !== id; });
    renderSidebar();
    refreshSubmit();
    requestAnimationFrame(redrawLinks);
  }

  function positionCards() {
    var sideBox = sidebar.getBoundingClientRect();
    var lastBottom = 0;
    annotations.forEach(function (a) {
      var el = highlightEls(a.id)[0];
      var card = cardEl(a.id);
      if (!el || !card) return;
      var elBox = el.getBoundingClientRect();
      var target = elBox.top - sideBox.top + sidebar.scrollTop;
      if (target < lastBottom + 8) target = lastBottom + 8;
      card.style.position = "absolute";
      card.style.left = "0";
      card.style.right = "14px";
      card.style.top = Math.max(8, target) + "px";
      lastBottom = target + card.offsetHeight;
    });
    sidebar.style.minHeight = (lastBottom + 40) + "px";
    redrawLinks();
  }

  function redrawLinks() {
    while (linkSvg.firstChild) linkSvg.removeChild(linkSvg.firstChild);
    var stageBox = stage.getBoundingClientRect();
    linkSvg.setAttribute("viewBox", "0 0 " + stageBox.width + " " + stageBox.height);
    annotations.forEach(function (a) {
      var el = highlightEls(a.id)[0];
      var card = cardEl(a.id);
      if (!el || !card) return;
      var elBox = el.getBoundingClientRect();
      var cardBox = card.getBoundingClientRect();
      var x1 = elBox.right - stageBox.left;
      var y1 = elBox.top - stageBox.top + elBox.height / 2;
      var x2 = cardBox.left - stageBox.left;
      var y2 = cardBox.top - stageBox.top + 16;
      if (y1 < -20 || y1 > stageBox.height + 20) return;
      var path = document.createElementNS(svgNS, "path");
      var mx = (x1 + x2) / 2;
      path.setAttribute("d", "M " + x1 + " " + y1 + " C " + mx + " " + y1 + " " + mx + " " + y2 + " " + x2 + " " + y2);
      path.setAttribute("fill", "none");
      path.setAttribute("stroke", "#E6D27A");
      path.setAttribute("stroke-width", "1.4");
      path.dataset.hid = a.id;
      linkSvg.appendChild(path);
      var dot = document.createElementNS(svgNS, "circle");
      dot.setAttribute("cx", x1); dot.setAttribute("cy", y1); dot.setAttribute("r", "2.5");
      dot.setAttribute("fill", "#FFC400");
      linkSvg.appendChild(dot);
    });
  }

  function refreshSubmit() {
    var n = annotations.length;
    submitBtn.textContent = "提交给 AI 批量修改 (" + n + ")";
    submitBtn.disabled = n === 0;
  }
  submitBtn.addEventListener("click", function () {
    if (!annotations.length) return;
    var edits = annotations.map(function (a) { return { selected: a.selected, comment: a.comment }; });
    if (window.Streamlit && Streamlit.setComponentValue) {
      Streamlit.setComponentValue({ action: "submit", edits: edits, ts: Date.now() });
    }
    submitBtn.textContent = "已提交，AI 修改中…";
    submitBtn.disabled = true;
  });

  document.addEventListener("mousedown", function (e) {
    if (pop.style.display === "block" && !pop.contains(e.target) && e.target !== addBtn) {
      closePopover();
    }
  });
  window.addEventListener("resize", function () { positionCards(); });
  sidebar.addEventListener("scroll", redrawLinks);

  // ——— Streamlit 生命周期 ———
  function onRender(ev) {
    var args = (ev && ev.detail && ev.detail.args) || {};
    if (!docLoaded && typeof args.doc === "string") {
      loadDoc(args.doc);
    }
    setFrameHeight();
    requestAnimationFrame(redrawLinks);
  }
  if (window.Streamlit) {
    Streamlit.events.addEventListener(Streamlit.RENDER_EVENT, onRender);
    Streamlit.setComponentReady();
    setFrameHeight();
  }

  // 直接打开 index.html 预览（非 Streamlit）时，加载内置示例，方便单测样式
  if (!window.parent || window.parent === window) {
    loadDoc("<h1>示例研报标题</h1><p>这是一段<strong>示例正文</strong>，用于在没有 Streamlit 的情况下预览样式与交互。请选中这句话试试高亮与批注。</p><h2>第二节</h2><p>另一段正文。<span class='rv-annot'>〔核对：⚠️ 这是一条内联核对批注〕</span></p>");
  }
})();
