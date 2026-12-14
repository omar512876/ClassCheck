// Reports page: one grid, one drawer, one envelope. No dependencies.
(function () {
  "use strict";

  var dataEl = document.getElementById("report-data");
  if (!dataEl) return;

  var report;
  try {
    report = JSON.parse(dataEl.textContent);
  } catch (error) {
    return;
  }

  var configEl = document.getElementById("report-config");
  var config = {
    classId: configEl ? configEl.dataset.classId : report.header.context.classroom_id,
    csrf: configEl ? configEl.dataset.csrf : ""
  };
  var gridWrap = document.getElementById("report-grid-wrap");
  var grid = document.getElementById("report-grid");
  var tbody = document.getElementById("report-grid-body");
  var statusEl = document.getElementById("report-status");
  var emptyRow = document.getElementById("report-empty-row");
  var sortSelect = document.getElementById("report-sort");
  var drawer = document.getElementById("report-drawer");
  var drawerBody = document.getElementById("drawer-body");
  var drawerTitle = document.getElementById("drawer-title");
  var drawerContext = document.getElementById("drawer-context");
  var drawerScope = document.getElementById("drawer-scope");
  var closeButton = document.getElementById("drawer-close");
  var tooltip = document.getElementById("grid-tooltip");

  var assignments = (report.breakdown && report.breakdown.assignments) || [];
  var bandMeta = (report.breakdown && report.breakdown.bands) || {};
  var SUMMARY_LABELS = {
    students: "Students", assignments: "Assignments", analyzed: "Scored", missing: "Missing",
    high: "High signal", mixed: "Mixed", low: "Low", average: "Average score",
    changed: "Changed from baseline", needs_attention: "Needs attention",
    score: "Current score", detectors: "Detectors scoring", segments: "Segments",
    runs: "Stored runs", words: "Words"
  };
  var BAND_TITLES = { low: "Low", mixed: "Mixed", high: "High signal", missing: "Missing" };
  var FILTERS = {
    all: function () { return true; },
    attention: function (student) {
      return student.cells.some(function (cell) { return cell.needs_attention; });
    },
    missing: function (student) {
      return student.cells.some(function (cell) { return cell.missing; });
    },
    changed: function (student) {
      return student.cells.some(function (cell) { return cell.changed; });
    }
  };

  var ROW_HEIGHT = 66;
  var VIRTUAL_BUFFER = 5;
  var VIRTUAL_THRESHOLD = 80;

  var state = {
    filter: "all",
    sort: "name",
    open: null,
    rows: [],
    activeRow: 0,
    activeCol: 0,
    lastTrigger: null,
    renderedStart: 0,
    renderedEnd: 0
  };
  var cache = {};
  var scrollTicking = false;

  // ---------- small helpers ----------

  function esc(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function round(value) {
    return Math.round(Number(value));
  }

  function formatWhen(value) {
    if (!value) return "";
    var text = String(value);
    return text.length > 10 ? text.slice(0, 10) : text;
  }

  function summaryHtml(summary) {
    if (!summary) return "";
    var order = [
      "score", "students", "assignments", "analyzed", "missing", "high", "mixed", "low",
      "average", "changed", "needs_attention", "detectors", "segments", "runs", "words"
    ];
    var parts = [];
    order.forEach(function (key) {
      if (!(key in summary)) return;
      var value = summary[key];
      if (value === null || value === undefined) return;
      var display = (key === "average" || key === "score") ? round(value) + "/100" : String(value);
      parts.push(
        '<div class="stat-card"><span class="stat-label">' + esc(SUMMARY_LABELS[key] || key) +
        '</span><strong class="stat-value">' + esc(display) + "</strong></div>"
      );
    });
    return parts.length ? '<div class="panel-summary">' + parts.join("") + "</div>" : "";
  }

  function bandBanner(score, band, bandLabel, sub) {
    var meta = bandMeta[band] || { symbol: "", label: BAND_TITLES[band] || "Missing" };
    var label = (bandLabel || meta.label || "Missing");
    var scoreText = score === null || score === undefined ? "" : " · " + round(score) + "/100";
    return (
      '<div class="band-banner band--' + esc(band) + '">' +
      '<span class="band-symbol" aria-hidden="true">' + esc(meta.symbol || "") + "</span>" +
      "<div><p class=\"band-title\">" + esc(label) + esc(scoreText) + "</p>" +
      (sub ? '<p class="band-sub">' + esc(sub) + "</p>" : "") + "</div></div>"
    );
  }

  function distributionHtml(dist) {
    var keys = ["low", "mixed", "high", "missing"];
    var total = keys.reduce(function (sum, key) { return sum + (dist[key] || 0); }, 0);
    return '<ul class="dist">' + keys.map(function (key) {
      var count = dist[key] || 0;
      var pct = total ? (count / total) * 100 : 0;
      return (
        "<li><span>" + esc(BAND_TITLES[key]) + "</span>" +
        '<span class="dist-track" aria-hidden="true"><span class="dist-fill band--' + key +
        '" style="width:' + pct.toFixed(1) + '%"></span></span>' +
        "<strong>" + count + "</strong></li>"
      );
    }).join("") + "</ul>";
  }

  function sparkline(trend) {
    if (!trend || !trend.length) {
      return '<p class="panel-empty">No scored work yet, so there is no trend to show.</p>';
    }
    var width = 260, height = 68, padX = 14, padY = 10;
    var count = trend.length;
    function x(index) { return count === 1 ? width / 2 : padX + (index * (width - 2 * padX) / (count - 1)); }
    function y(score) { return height - padY - (score / 100) * (height - 2 * padY); }
    var points = trend.map(function (point, index) {
      return x(index).toFixed(1) + "," + y(point.score).toFixed(1);
    }).join(" ");
    var guides = [30, 60].map(function (value) {
      return '<line class="spark-guide" x1="0" x2="' + width + '" y1="' + y(value).toFixed(1) +
        '" y2="' + y(value).toFixed(1) + '"></line>';
    }).join("");
    var dots = trend.map(function (point, index) {
      return '<circle class="spark-dot spark-' + esc(point.band) + '" cx="' + x(index).toFixed(1) +
        '" cy="' + y(point.score).toFixed(1) + '" r="4.5"><title>' +
        esc(point.title + ": " + round(point.score) + "/100, " + point.band) + "</title></circle>";
    }).join("");
    var spoken = trend.map(function (point) {
      return point.title + " " + round(point.score) + " out of 100, " + point.band;
    }).join("; ");
    return (
      '<svg class="sparkline" viewBox="0 0 ' + width + " " + height +
      '" role="img" aria-label="Score trend: ' + esc(spoken) + '">' +
      guides + '<polyline points="' + points + '"></polyline>' + dots + "</svg>"
    );
  }

  function actionsHtml(scope, id) {
    return (
      '<div class="panel-actions">' +
      '<a class="button button--small button--secondary" href="/reports/print/' + scope + "/" + id +
      '" target="_blank" rel="noopener">Print / Save PDF</a>' +
      '<button type="button" class="button button--small button--secondary" data-share="' +
      scope + "-" + id + '">Create share link</button></div>' +
      '<div class="share-slot" data-share-slot="' + scope + "-" + id + '"></div>'
    );
  }

  function idFromPayload(payload) {
    var context = payload.header.context || {};
    if (payload.header.scope === "class") return context.classroom_id;
    if (payload.header.scope === "assignment") return context.assignment_id;
    if (payload.header.scope === "student") return context.student_id;
    return context.submission_id;
  }

  // ---------- URL state ----------

  function readUrl() {
    var params = new URLSearchParams(window.location.search);
    var filter = params.get("filter");
    state.filter = Object.prototype.hasOwnProperty.call(FILTERS, filter) ? filter : "all";
    state.sort = params.get("sort") === "signal" ? "signal" : "name";
    state.open = params.get("open") || null;
  }

  function writeUrl() {
    var params = new URLSearchParams();
    if (state.filter !== "all") params.set("filter", state.filter);
    if (state.sort !== "name") params.set("sort", state.sort);
    if (state.open) params.set("open", state.open);
    var query = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
  }

  // ---------- grid rendering ----------

  function cellMatchesFilter(cell) {
    if (state.filter === "attention") return cell.needs_attention;
    if (state.filter === "missing") return cell.missing;
    if (state.filter === "changed") return cell.changed;
    return true;
  }

  function cellHtml(cell, rowIndex, colIndex) {
    var hasScore = cell.score !== null && cell.score !== undefined;
    var classes = "grid-cell band--" + cell.band +
      (cell.disagree ? " grid-cell--disagree" : "") +
      (cell.changed ? " grid-cell--changed" : "") +
      (cell.submission_id ? "" : " grid-cell--empty") +
      (state.filter !== "all" && !cellMatchesFilter(cell) ? " is-dimmed" : "");
    var label = cell.student_name + ", " + cell.assignment_title + ": ";
    if (hasScore) {
      label += round(cell.score) + " out of 100, " + cell.band_label;
      if (cell.disagree) label += ", detectors disagree";
      if (cell.changed) label += ", changed from their own earlier work";
    } else {
      label += cell.status_label;
    }
    if (cell.date) label += ", " + cell.date;
    var meta = bandMeta[cell.band] || {};
    var content;
    if (hasScore) {
      content =
        '<span class="cell-score">' + round(cell.score) + "</span>" +
        '<span class="cell-band"><span class="cell-icon" aria-hidden="true">' + esc(meta.symbol || "") +
        "</span>" + esc(cell.band_label) +
        (cell.disagree ? ' <span class="cell-flag" aria-hidden="true">\u2194</span>' : "") + "</span>";
    } else {
      content =
        '<span class="cell-score cell-score--empty" aria-hidden="true">\u2013</span>' +
        '<span class="cell-band">' + esc(cell.status_label) + "</span>";
    }
    if (cell.changed) {
      content += '<span class="cell-change" aria-hidden="true">' +
        (cell.delta && cell.delta > 0 ? "\u2191" : "\u2193") + "</span>";
    }
    return (
      "<td><button type=\"button\" class=\"" + classes + '" data-cell-row="' + rowIndex +
      '" data-cell-col="' + colIndex + '" data-assignment-id="' + esc(cell.assignment_id) +
      '" data-submission-id="' + esc(cell.submission_id || "") +
      '" data-score="' + (hasScore ? esc(cell.score) : "") +
      '" data-band="' + esc(cell.band) + '" data-band-label="' + esc(cell.band_label) +
      '" data-status-label="' + esc(cell.status_label) + '" data-date="' + esc(cell.date || "") +
      '" data-spread="' + (cell.spread === null || cell.spread === undefined ? "" : esc(cell.spread)) +
      '" data-baseline="' + (cell.baseline === null || cell.baseline === undefined ? "" : esc(cell.baseline)) +
      '" data-delta="' + (cell.delta === null || cell.delta === undefined ? "" : esc(cell.delta)) +
      '" data-needs-attention="' + (cell.needs_attention ? "1" : "0") +
      '" data-missing="' + (cell.missing ? "1" : "0") +
      '" data-changed="' + (cell.changed ? "1" : "0") + '"' +
      (cell.submission_id ? ' data-open="submission-' + esc(cell.submission_id) + '"' : ' aria-disabled="true"') +
      ' tabindex="' + (rowIndex === state.activeRow && colIndex === state.activeCol ? "0" : "-1") +
      '" aria-label="' + esc(label) + '">' + content + "</button></td>"
    );
  }

  function rowHtml(student, rowIndex) {
    var meta = student.average === null || student.average === undefined
      ? "No scores" : "Avg " + round(student.average);
    if (student.changed_count) meta += " \u00b7 " + student.changed_count + " changed";
    var cells = student.cells.map(function (cell, colIndex) {
      return cellHtml(cell, rowIndex, colIndex);
    }).join("");
    return (
      '<tr class="report-row" data-student-id="' + esc(student.id) + '" data-row="' + rowIndex + '">' +
      '<th scope="row" class="grid-row-head-cell">' +
      '<button type="button" class="grid-row-head" data-open="student-' + esc(student.id) +
      '" aria-label="Open student report: ' + esc(student.name) + '">' +
      '<span class="row-name">' + esc(student.name) + "</span>" +
      '<span class="row-meta">' + esc(meta) + "</span></button></th>" +
      cells + "</tr>"
    );
  }

  function useVirtual() {
    return state.rows.length > VIRTUAL_THRESHOLD;
  }

  function columnCount() {
    return assignments.length + 1;
  }

  function renderWindow() {
    if (!tbody) return;
    if (!state.rows.length) {
      tbody.innerHTML = "";
      state.renderedStart = 0;
      state.renderedEnd = 0;
      return;
    }
    if (!useVirtual()) {
      tbody.innerHTML = state.rows.map(function (student, index) {
        return rowHtml(student, index);
      }).join("");
      state.renderedStart = 0;
      state.renderedEnd = state.rows.length;
      return;
    }
    var viewport = gridWrap.clientHeight || 600;
    var scrollTop = gridWrap.scrollTop;
    var start = Math.max(0, Math.floor(scrollTop / ROW_HEIGHT) - VIRTUAL_BUFFER);
    var end = Math.min(state.rows.length, Math.ceil((scrollTop + viewport) / ROW_HEIGHT) + VIRTUAL_BUFFER);
    var parts = [];
    if (start > 0) {
      parts.push('<tr class="grid-spacer" aria-hidden="true"><td colspan="' + columnCount() +
        '" style="height:' + (start * ROW_HEIGHT) + 'px;padding:0;border:0"></td></tr>');
    }
    for (var index = start; index < end; index += 1) {
      parts.push(rowHtml(state.rows[index], index));
    }
    if (end < state.rows.length) {
      parts.push('<tr class="grid-spacer" aria-hidden="true"><td colspan="' + columnCount() +
        '" style="height:' + ((state.rows.length - end) * ROW_HEIGHT) + 'px;padding:0;border:0"></td></tr>');
    }
    tbody.innerHTML = parts.join("");
    state.renderedStart = start;
    state.renderedEnd = end;
  }

  function computeRows() {
    var rows = report.items.filter(FILTERS[state.filter]);
    rows.sort(state.sort === "signal"
      ? function (a, b) {
          var left = a.max_score === null || a.max_score === undefined ? -1 : a.max_score;
          var right = b.max_score === null || b.max_score === undefined ? -1 : b.max_score;
          return right - left || a.name.localeCompare(b.name) || a.id - b.id;
        }
      : function (a, b) {
          return a.name.localeCompare(b.name) || a.id - b.id;
        });
    state.rows = rows;
  }

  function updateChrome() {
    document.querySelectorAll(".filter-chip").forEach(function (chip) {
      chip.setAttribute("aria-pressed", chip.dataset.filter === state.filter ? "true" : "false");
    });
    if (sortSelect) sortSelect.value = state.sort;
    if (emptyRow) emptyRow.hidden = state.rows.length > 0;
    if (statusEl) {
      var total = report.meta && report.meta.window
        ? report.meta.window.total : report.items.length;
      var text = state.filter === "all"
        ? (total > report.items.length
          ? "Showing " + report.items.length + " of " + total + " students"
          : total + " students")
        : "Showing " + state.rows.length + " of " + total + " students";
      text += " \u00b7 " + report.summary.assignments + " assignments \u00b7 " +
        report.summary.analyzed + " scored";
      statusEl.textContent = text;
    }
  }

  function setRoving(row, col) {
    if (!tbody) return;
    var found = false;
    tbody.querySelectorAll(".grid-cell").forEach(function (cell) {
      var isTarget = Number(cell.dataset.cellRow) === row && Number(cell.dataset.cellCol) === col;
      if (isTarget) found = true;
      cell.tabIndex = isTarget ? 0 : -1;
    });
    if (!found) {
      var first = tbody.querySelector(".grid-cell");
      if (first) {
        first.tabIndex = 0;
        state.activeRow = Number(first.dataset.cellRow);
        state.activeCol = Number(first.dataset.cellCol);
      }
    }
  }

  function refreshGrid(resetActive) {
    computeRows();
    if (resetActive || state.activeRow >= state.rows.length || state.activeCol >= assignments.length) {
      state.activeRow = 0;
      state.activeCol = 0;
    }
    if (gridWrap) gridWrap.scrollTop = 0;
    renderWindow();
    updateChrome();
    setRoving(state.activeRow, state.activeCol);
  }

  // ---------- keyboard, focus and tooltip on the grid ----------

  function ensureRowVisible(row) {
    if (!useVirtual() || !gridWrap) return;
    var top = row * ROW_HEIGHT;
    var bottom = top + ROW_HEIGHT;
    var header = 62;
    if (top < gridWrap.scrollTop + header) {
      gridWrap.scrollTop = Math.max(0, top - header);
    } else if (bottom > gridWrap.scrollTop + gridWrap.clientHeight) {
      gridWrap.scrollTop = bottom - gridWrap.clientHeight + 4;
    }
    if (row < state.renderedStart || row >= state.renderedEnd) {
      renderWindow();
    }
  }

  function focusCell(row, col) {
    if (!state.rows.length || !assignments.length) return;
    var maxRow = state.rows.length - 1;
    var maxCol = assignments.length - 1;
    row = Math.max(0, Math.min(maxRow, row));
    col = Math.max(0, Math.min(maxCol, col));
    state.activeRow = row;
    state.activeCol = col;
    ensureRowVisible(row);
    setRoving(row, col);
    var target = tbody.querySelector('.grid-cell[data-cell-row="' + row + '"][data-cell-col="' + col + '"]');
    if (target) target.focus({ preventScroll: true });
  }

  function moveCell(rowDelta, colDelta) {
    focusCell(state.activeRow + rowDelta, state.activeCol + colDelta);
  }

  function captureFocus() {
    var active = document.activeElement;
    if (!active || !tbody || !tbody.contains(active)) return null;
    if (active.dataset.cellRow !== undefined) {
      return { type: "cell", row: Number(active.dataset.cellRow), col: Number(active.dataset.cellCol) };
    }
    if (active.dataset.open) {
      var tr = active.closest("tr");
      return { type: "open", open: active.dataset.open, row: tr ? Number(tr.dataset.row) : 0 };
    }
    return null;
  }

  function restoreFocus(info) {
    if (!info) return;
    var element = null;
    if (info.type === "cell") {
      element = tbody.querySelector('.grid-cell[data-cell-row="' + info.row + '"][data-cell-col="' + info.col + '"]');
    } else {
      element = tbody.querySelector('tr[data-row="' + info.row + '"] [data-open="' + info.open + '"]');
    }
    if (element) element.focus({ preventScroll: true });
  }

  function tooltipText(cell) {
    var parts = [];
    if (cell.dataset.score !== "") {
      parts.push(round(cell.dataset.score) + "/100 \u00b7 " + cell.dataset.bandLabel);
      if (cell.dataset.spread !== "" && Number(cell.dataset.spread) > 30) {
        parts.push("detectors disagree by " + cell.dataset.spread + " points");
      }
      if (cell.dataset.changed === "1") parts.push("changed from own earlier work");
      if (cell.dataset.date) parts.push(cell.dataset.date);
    } else {
      parts.push(cell.dataset.statusLabel || "Missing");
      if (cell.dataset.date) parts.push(cell.dataset.date);
    }
    return parts.join(" \u00b7 ");
  }

  function showTooltip(cell) {
    if (!tooltip) return;
    tooltip.textContent = tooltipText(cell);
    tooltip.hidden = false;
    var rect = cell.getBoundingClientRect();
    var box = tooltip.getBoundingClientRect();
    var left = rect.left + rect.width / 2 - box.width / 2;
    left = Math.max(8, Math.min(left, window.innerWidth - box.width - 8));
    var top = rect.top - box.height - 8;
    if (top < 8) top = rect.bottom + 8;
    tooltip.style.left = left + "px";
    tooltip.style.top = top + "px";
  }

  function hideTooltip() {
    if (tooltip) tooltip.hidden = true;
  }

  // ---------- drawer ----------

  function parseOpen(key) {
    if (!key) return null;
    if (key === "class") return { scope: "class", id: config.classId, key: "class" };
    var match = /^(assignment|student|submission)-(\d+)$/.exec(key);
    if (!match) return null;
    return { scope: match[1], id: match[2], key: match[1] + "-" + match[2] };
  }

  function findTrigger(key) {
    if (!key) return null;
    var selector = key === "class" ? '[data-open="class"]' : '[data-open="' + key + '"]';
    return document.querySelector(selector);
  }

  function fetchReport(scope, id) {
    var key = scope + "/" + id;
    if (cache[key]) return Promise.resolve(cache[key]);
    return fetch("/api/reports/" + scope + "/" + id, {
      credentials: "same-origin",
      headers: { "Accept": "application/json" }
    }).then(function (response) {
      if (!response.ok) throw new Error("Report request failed");
      return response.json();
    }).then(function (payload) {
      cache[key] = payload;
      return payload;
    });
  }

  function skeletonHtml() {
    return (
      '<div class="panel" aria-hidden="true">' +
      '<div class="skeleton skeleton--title"></div>' +
      '<div class="skeleton skeleton--box"></div>' +
      '<div class="skeleton"></div><div class="skeleton skeleton--short"></div>' +
      '<div class="skeleton"></div><div class="skeleton skeleton--short"></div>' +
      "</div>"
    );
  }

  function openDrawer(scope, id, key) {
    if (!drawer) return;
    hideTooltip();
    drawer.classList.add("is-open");
    drawer.setAttribute("aria-hidden", "false");
    drawerTitle.textContent = "Loading report\u2026";
    drawerContext.textContent = "";
    drawerScope.textContent = scope === "class" ? "Class overview" : scope + " report";
    drawerBody.innerHTML = skeletonHtml();
    drawerBody.setAttribute("aria-busy", "true");
    drawer.scrollTop = 0;

    var request = scope === "class" ? Promise.resolve(report) : fetchReport(scope, id);
    request.then(function (payload) {
      if (state.open !== key) return;
      renderDrawer(payload);
    }).catch(function () {
      if (state.open !== key) return;
      drawerTitle.textContent = "Could not load this report";
      drawerBody.innerHTML =
        '<div class="drawer-error"><p class="panel-note">Check your connection and try again.</p>' +
        '<button type="button" class="button button--small" data-retry="' + esc(key) + '">Try again</button></div>';
      drawerBody.setAttribute("aria-busy", "false");
    });
  }

  function activate(openKey, trigger, fromDrawer) {
    var parsed = parseOpen(openKey);
    if (!parsed) return;
    state.open = parsed.key;
    state.lastTrigger = fromDrawer ? null : (trigger || findTrigger(openKey));
    writeUrl();
    openDrawer(parsed.scope, parsed.id, parsed.key);
    if (!fromDrawer && closeButton) closeButton.focus({ preventScroll: true });
  }

  function closeDrawer(restoreFocus) {
    if (!drawer || !drawer.classList.contains("is-open")) return;
    drawer.classList.remove("is-open");
    drawer.setAttribute("aria-hidden", "true");
    drawerBody.innerHTML = "";
    state.open = null;
    writeUrl();
    var trigger = state.lastTrigger;
    state.lastTrigger = null;
    if (restoreFocus !== false) {
      if (trigger && document.contains(trigger)) {
        trigger.focus({ preventScroll: true });
      } else if (tbody) {
        var active = tbody.querySelector('.grid-cell[data-cell-row="' + state.activeRow + '"][data-cell-col="' + state.activeCol + '"]') ||
          tbody.querySelector(".grid-cell");
        if (active) active.focus({ preventScroll: true });
      }
    }
  }

  function descriptionFor(payload) {
    var scope = payload.header.scope;
    var context = payload.header.context || {};
    if (scope === "class") {
      return context.student_count + " students \u00b7 " + context.assignment_count + " assignments" +
        (context.school_year ? " \u00b7 " + context.school_year : "");
    }
    if (scope === "assignment") {
      var rooms = (context.classrooms || []).map(function (room) { return room.name; }).join(", ");
      return (context.due_date ? "Due " + context.due_date + " \u00b7 " : "") + rooms;
    }
    if (scope === "student") return "Class: " + (context.classroom_name || "");
    return context.student_name + " \u00b7 " + (context.classroom_name || "") +
      (context.due_date ? " \u00b7 due " + context.due_date : "");
  }

  function renderDrawer(payload) {
    var scope = payload.header.scope;
    drawerScope.textContent = scope === "class" ? "Class overview" : scope + " report";
    drawerTitle.textContent = payload.header.title;
    drawerContext.textContent = descriptionFor(payload);
    drawerBody.setAttribute("aria-busy", "false");
    if (scope === "submission") drawerBody.innerHTML = submissionPanel(payload);
    else if (scope === "student") drawerBody.innerHTML = studentPanel(payload);
    else if (scope === "assignment") drawerBody.innerHTML = assignmentPanel(payload);
    else drawerBody.innerHTML = classPanel(payload);
  }

  function submissionPanel(payload) {
    var breakdown = payload.breakdown;
    var overall = breakdown.overall;
    var baseline = breakdown.baseline || {};
    var status = breakdown.submission || {};
    var html = '<div class="panel">';
    var isExcluded = Boolean(overall.excluded || status.status === "excluded");
    var sub = isExcluded ? "Not counted in averages or distributions"
      : (status.date ? "Submitted " + status.date : (overall.words ? overall.words + " words" : ""));
    html += bandBanner(overall.score, overall.band, isExcluded ? "Excluded" : overall.band_label, sub);
    html += summaryHtml(payload.summary);
    if (isExcluded) {
      html += '<p class="panel-note">This student is excluded from the assignment. Their stored analysis is kept for reference only.</p>';
    }
    if (overall.disagree) {
      html += '<p class="panel-note panel-note--alert">The detectors disagree' +
        (overall.spread !== null && overall.spread !== undefined ? " by " + esc(overall.spread) + " points" : "") +
        ". Treat this score as inconclusive and read each detector below.</p>";
    }
    if (isExcluded) {
      // No baseline comparison for excluded work.
    } else if (baseline.earlier_average !== null && baseline.earlier_average !== undefined) {
      html += '<p class="baseline-line">Own earlier average: <strong>' + round(baseline.earlier_average) +
        "/100</strong> \u2192 this work <strong>" +
        (overall.score !== null && overall.score !== undefined ? round(overall.score) + "/100" : "\u2013") +
        "</strong>" +
        (baseline.delta !== null && baseline.delta !== undefined
          ? " (" + (baseline.delta > 0 ? "+" : "") + esc(baseline.delta) + ")" : "") +
        (baseline.changed ? ' <span class="band-chip band--high">Changed from baseline</span>' : "") +
        "</p>";
    } else {
      html += '<p class="panel-note">No earlier scored work yet, so there is no own-work baseline to compare.</p>';
    }

    html += '<div class="panel-section"><h3>Segments</h3>';
    if (breakdown.segments.length) {
      html += breakdown.segments.map(function (segment) {
        return (
          '<div class="seg-card band--' + esc(segment.band) + '">' +
          '<div class="seg-head"><span>Segment ' + esc(segment.segment_no) + "</span>" +
          (segment.score !== null && segment.score !== undefined
            ? "<span>" + round(segment.score) + "/100</span>" : "") +
          '<span class="band-chip">' + esc(segment.band_label) + "</span></div>" +
          "<blockquote>" + esc(segment.excerpt) + "</blockquote></div>"
        );
      }).join("");
    } else {
      html += '<p class="panel-empty">No segment scores were stored for this run. Re-analyze the submission to add them.</p>';
    }
    html += "</div>";

    html += '<div class="panel-section"><h3>Detectors side by side</h3><div class="detector-grid">';
    if (breakdown.detectors.length) {
      html += breakdown.detectors.map(function (detector) {
        var scoreText = detector.error || detector.score === null || detector.score === undefined
          ? "Unavailable" + (detector.error ? ": " + detector.error : "")
          : round(detector.score) + "/100 \u00b7 " + detector.band_label;
        return (
          '<article class="detector-card"><h4>' + esc(detector.name) + "</h4>" +
          (detector.version ? '<p class="detector-meta">Version ' + esc(detector.version) + "</p>" : "") +
          (detector.description ? '<p class="detector-meta">' + esc(detector.description) + "</p>" : "") +
          '<p class="detector-score">' + esc(scoreText) + "</p>" +
          (detector.source ? '<p class="detector-meta">' + esc(detector.source) + "</p>" : "") +
          "</article>"
        );
      }).join("");
    } else {
      html += '<p class="panel-empty">No detector rows were stored.</p>';
    }
    html += "</div></div>";

    if (breakdown.history.length) {
      html += '<div class="panel-section"><h3>Run history</h3><ul class="run-list">' +
        breakdown.history.map(function (run) {
          return (
            '<li class="run-row"><span><strong>v' + esc(run.version) + "</strong>" +
            (run.is_latest ? " \u00b7 current" : "") + "</span>" +
            "<span>" + (run.score !== null && run.score !== undefined
              ? round(run.score) + "/100 \u00b7 " + esc(run.band_label) : "No score") + "</span>" +
            '<span class="muted">' + esc(formatWhen(run.created_at)) + "</span></li>"
          );
        }).join("") + "</ul></div>";
    }
    html += actionsHtml("submission", idFromPayload(payload));
    html += '<p class="panel-note">' + esc(payload.meta.disclaimer) + "</p></div>";
    return html;
  }

  function studentPanel(payload) {
    var breakdown = payload.breakdown;
    var change = breakdown.baseline_change || {};
    var html = '<div class="panel">';
    html += summaryHtml(payload.summary);
    if (change.earlier_average !== null && change.earlier_average !== undefined &&
        change.latest_score !== null && change.latest_score !== undefined) {
      html += '<p class="baseline-line">Earlier average <strong>' + round(change.earlier_average) +
        "/100</strong> \u2192 latest (" + esc(change.latest_title) + ") <strong>" + round(change.latest_score) +
        "/100</strong>" +
        (change.delta !== null && change.delta !== undefined
          ? " (" + (change.delta > 0 ? "+" : "") + esc(change.delta) + ")" : "") +
        (change.changed ? ' <span class="band-chip band--high">Changed from baseline</span>' : "") +
        "</p>";
    } else {
      html += '<p class="panel-note">Not enough earlier scored work yet for a baseline. Compare the assignments below.</p>';
    }
    html += '<div class="panel-section"><h3>Trend</h3>' + sparkline(breakdown.trend) +
      '<p class="panel-note">Scale 0 to 100. The dashed lines mark the Mixed (30) and High signal (60) thresholds.</p></div>';
    html += '<div class="panel-section"><h3>Assignments</h3>';
    if (payload.items.length) {
      html += '<ul class="panel-list">' + payload.items.map(function (cell) {
        var meta = cell.status_label + (cell.date ? " \u00b7 " + cell.date : "");
        if (cell.baseline !== null && cell.baseline !== undefined && cell.delta !== null && cell.delta !== undefined) {
          meta += " \u00b7 own earlier avg " + round(cell.baseline) + " (" +
            (cell.delta > 0 ? "+" : "") + cell.delta + ")";
        }
        if (cell.disagree) meta += " \u00b7 detectors disagree";
        var scoreLabel = cell.score !== null && cell.score !== undefined
          ? round(cell.score) + "/100 \u00b7 " + cell.band_label : cell.status_label;
        var open = cell.submission_id ? ' data-open="submission-' + esc(cell.submission_id) + '"' : ' aria-disabled="true"';
        return (
          '<li><button type="button" class="panel-item"' + open + ">" +
          "<span><strong>" + esc(cell.assignment_title) + "</strong><small>" + esc(meta) + "</small></span>" +
          '<span class="item-score band--' + esc(cell.band) + '">' + esc(scoreLabel) + "</span></button></li>"
        );
      }).join("") + "</ul>";
    } else {
      html += '<p class="panel-empty">No assignments yet.</p>';
    }
    html += "</div>";
    html += actionsHtml("student", idFromPayload(payload));
    html += '<p class="panel-note">' + esc(payload.meta.disclaimer) + "</p></div>";
    return html;
  }

  function assignmentPanel(payload) {
    var breakdown = payload.breakdown;
    var html = '<div class="panel">';
    html += summaryHtml(payload.summary);
    html += '<div class="panel-section"><h3>Band distribution</h3>' +
      distributionHtml(breakdown.distribution) + "</div>";
    if (breakdown.disagreeing && breakdown.disagreeing.length) {
      html += '<p class="panel-note panel-note--alert">' + breakdown.disagreeing.length +
        " submission" + (breakdown.disagreeing.length === 1 ? "" : "s") +
        " where detectors disagree. Open " + (breakdown.disagreeing.length === 1 ? "it" : "them") +
        " to see both scores side by side.</p>";
    }
    html += '<div class="panel-section"><h3>High signal submissions</h3>';
    if (breakdown.outliers.length) {
      html += '<ul class="panel-list">' + breakdown.outliers.map(function (item) {
        return (
          '<li><button type="button" class="panel-item" data-open="submission-' + esc(item.submission_id) + '">' +
          "<span><strong>" + esc(item.student_name) + "</strong><small>" + esc(item.band_label) +
          "</small></span>" +
          '<span class="item-score band--high">' + round(item.score) + "/100</span></button></li>"
        );
      }).join("") + "</ul>";
    } else {
      html += '<p class="panel-empty">None in the High signal band.</p>';
    }
    html += "</div>";
    html += '<div class="panel-section"><h3>Missing or not analyzed</h3>';
    if (breakdown.missing.length) {
      html += '<ul class="panel-list">' + breakdown.missing.map(function (item) {
        var open = item.submission_id ? ' data-open="submission-' + esc(item.submission_id) + '"' : ' aria-disabled="true"';
        return (
          '<li><button type="button" class="panel-item"' + open + ">" +
          "<span><strong>" + esc(item.student_name) + "</strong><small>" + esc(item.status_label) +
          "</small></span></button></li>"
        );
      }).join("") + "</ul>";
    } else {
      html += '<p class="panel-empty">Everyone has a score for this assignment.</p>';
    }
    html += "</div>";
    html += actionsHtml("assignment", idFromPayload(payload));
    html += '<p class="panel-note">' + esc(payload.meta.disclaimer) + "</p></div>";
    return html;
  }

  function classPanel(payload) {
    var breakdown = payload.breakdown;
    var html = '<div class="panel">';
    html += summaryHtml(payload.summary);
    html += '<div class="panel-section"><h3>Band distribution</h3>' +
      distributionHtml(breakdown.distribution) + "</div>";
    html += '<div class="panel-section"><h3>Needs attention</h3>';
    if (breakdown.needs_attention.length) {
      html += '<ul class="panel-list">' + breakdown.needs_attention.map(function (item) {
        var meta = item.assignment_title + " \u00b7 " +
          (item.score !== null && item.score !== undefined ? round(item.score) + "/100" : "no score") +
          " \u00b7 " + item.reason;
        var open = item.submission_id
          ? ' data-open="submission-' + esc(item.submission_id) + '"'
          : ' data-open="student-' + esc(item.student_id) + '"';
        return (
          '<li><button type="button" class="panel-item"' + open + ">" +
          "<span><strong>" + esc(item.student_name) + "</strong><small>" + esc(meta) +
          "</small></span>" +
          '<span class="item-score band--' + esc(item.band) + '">' +
          esc(BAND_TITLES[item.band] || "Needs attention") + "</span></button></li>"
        );
      }).join("") + "</ul>";
    } else {
      html += '<p class="panel-empty">Nothing needs attention right now.</p>';
    }
    html += "</div>";
    html += '<div class="panel-section"><h3>Assignments</h3><ul class="panel-list">' +
      breakdown.assignments.map(function (assignment) {
        var meta = (assignment.due_date ? "Due " + assignment.due_date : "No due date") + " \u00b7 " +
          (assignment.average !== null && assignment.average !== undefined
            ? "avg " + round(assignment.average) + "/100" : "no scores") + " \u00b7 " +
          assignment.missing + " missing \u00b7 " + assignment.needs_attention + " need attention";
        return (
          '<li><button type="button" class="panel-item" data-open="assignment-' + esc(assignment.id) + '">' +
          "<span><strong>" + esc(assignment.title) + "</strong><small>" + esc(meta) + "</small></span>" +
          '<span class="item-score">' + (assignment.average !== null && assignment.average !== undefined
            ? round(assignment.average) : "\u2013") + "</span></button></li>"
        );
      }).join("") + "</ul></div>";
    html += actionsHtml("class", idFromPayload(payload));
    html += '<p class="panel-note">' + esc(payload.meta.disclaimer) + "</p></div>";
    return html;
  }

  // ---------- sharing ----------

  function createShare(button) {
    var spec = button.dataset.share || "";
    var split = spec.lastIndexOf("-");
    if (split < 1) return;
    var scope = spec.slice(0, split);
    var id = spec.slice(split + 1);
    var slot = drawerBody.querySelector('[data-share-slot="' + spec + '"]');
    button.disabled = true;
    button.textContent = "Creating link\u2026";
    fetch("/api/reports/" + scope + "/" + id + "/snapshot", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": config.csrf, "Accept": "application/json" }
    }).then(function (response) {
      if (!response.ok) throw new Error("Snapshot failed");
      return response.json();
    }).then(function (data) {
      button.disabled = false;
      button.textContent = "Share link ready";
      if (slot) {
        var url = new URL(data.url, window.location.origin).href;
        slot.innerHTML =
          '<div class="share-result"><input type="text" readonly value="' + esc(url) +
          '" aria-label="Frozen share link"><button type="button" class="button button--small button--secondary" data-copy>Copy</button></div>';
        slot.querySelector("input").select();
      }
    }).catch(function () {
      button.disabled = false;
      button.textContent = "Try share link again";
      if (slot) slot.innerHTML = '<p class="panel-note">Could not create a share link. Check your connection.</p>';
    });
  }

  function copyShare(button) {
    var input = button.parentNode.querySelector("input");
    if (!input) return;
    input.select();
    function done() { button.textContent = "Copied"; }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(input.value).then(done, function () {
        try { document.execCommand("copy"); done(); } catch (error) { /* select only */ }
      });
    } else {
      try { document.execCommand("copy"); done(); } catch (error) { /* select only */ }
    }
  }

  // ---------- wiring ----------

  readUrl();
  computeRows();
  refreshGrid(false);

  document.querySelectorAll(".filter-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      var filter = chip.dataset.filter;
      if (!Object.prototype.hasOwnProperty.call(FILTERS, filter) || filter === state.filter) return;
      state.filter = filter;
      writeUrl();
      refreshGrid(true);
    });
  });

  if (sortSelect) {
    sortSelect.addEventListener("change", function () {
      state.sort = sortSelect.value === "signal" ? "signal" : "name";
      writeUrl();
      refreshGrid(true);
    });
  }

  if (emptyRow) {
    emptyRow.addEventListener("click", function (event) {
      if (event.target.closest("[data-clear-filter]")) {
        state.filter = "all";
        writeUrl();
        refreshGrid(true);
      }
    });
  }

  var classPicker = document.getElementById("report-class-picker");
  if (classPicker) {
    classPicker.addEventListener("change", function () {
      var option = classPicker.options[classPicker.selectedIndex];
      if (option && option.dataset.url) window.location.href = option.dataset.url;
    });
  }

  if (grid && tbody) {
    grid.addEventListener("click", function (event) {
      var trigger = event.target.closest("[data-open]");
      if (trigger) {
        if (trigger.classList.contains("grid-cell")) {
          state.activeRow = Number(trigger.dataset.cellRow);
          state.activeCol = Number(trigger.dataset.cellCol);
          setRoving(state.activeRow, state.activeCol);
        }
        event.preventDefault();
        activate(trigger.dataset.open, trigger, false);
        return;
      }
      var blocked = event.target.closest('.grid-cell[aria-disabled="true"]');
      if (blocked && statusEl) {
        statusEl.textContent = blocked.getAttribute("aria-label") + " \u2014 no submission recorded yet.";
      }
    });

    grid.addEventListener("keydown", function (event) {
      var target = event.target;
      if (!target.classList || !target.classList.contains("grid-cell")) return;
      var handled = true;
      if (event.key === "ArrowRight") moveCell(0, 1);
      else if (event.key === "ArrowLeft") moveCell(0, -1);
      else if (event.key === "ArrowDown") moveCell(1, 0);
      else if (event.key === "ArrowUp") moveCell(-1, 0);
      else if (event.key === "Home") focusCell(state.activeRow, 0);
      else if (event.key === "End") focusCell(state.activeRow, assignments.length - 1);
      else handled = false;
      if (handled) event.preventDefault();
    });

    grid.addEventListener("focusin", function (event) {
      var cell = event.target.closest(".grid-cell");
      if (!cell) return;
      state.activeRow = Number(cell.dataset.cellRow);
      state.activeCol = Number(cell.dataset.cellCol);
      setRoving(state.activeRow, state.activeCol);
      showTooltip(cell);
    });

    grid.addEventListener("focusout", hideTooltip);

    grid.addEventListener("mouseover", function (event) {
      var cell = event.target.closest(".grid-cell");
      if (cell) showTooltip(cell);
    });
    grid.addEventListener("mouseout", function (event) {
      if (event.target.closest(".grid-cell")) hideTooltip();
    });
  }

  if (gridWrap) {
    gridWrap.addEventListener("scroll", function () {
      hideTooltip();
      if (!useVirtual() || scrollTicking) return;
      scrollTicking = true;
      window.requestAnimationFrame(function () {
        scrollTicking = false;
        var focusInfo = captureFocus();
        renderWindow();
        restoreFocus(focusInfo);
      });
    });
  }

  if (drawer) {
    drawer.addEventListener("click", function (event) {
      if (event.target.closest("#drawer-close")) {
        closeDrawer(true);
        return;
      }
      var trigger = event.target.closest("[data-open]");
      if (trigger) {
        event.preventDefault();
        activate(trigger.dataset.open, null, true);
        return;
      }
      var shareButton = event.target.closest("[data-share]");
      if (shareButton && !shareButton.disabled) {
        createShare(shareButton);
        return;
      }
      var copyButton = event.target.closest("[data-copy]");
      if (copyButton) {
        copyShare(copyButton);
        return;
      }
      var retry = event.target.closest("[data-retry]");
      if (retry) {
        activate(retry.dataset.retry, state.lastTrigger, true);
      }
    });

    // Keep clicks inside the drawer from reaching the grid underneath.
    drawer.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        event.stopPropagation();
        closeDrawer(true);
      }
    });
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      hideTooltip();
      if (drawer && drawer.classList.contains("is-open")) {
        event.preventDefault();
        closeDrawer(true);
      }
    }
  });

  // Deep link: open the report named in the URL once everything is wired.
  if (state.open) {
    var initial = parseOpen(state.open);
    if (initial) {
      activate(initial.key, null, true);
    } else {
      state.open = null;
      writeUrl();
    }
  }
})();
