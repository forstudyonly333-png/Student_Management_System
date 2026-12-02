/* Shared API client, safe DOM helpers (XSS-free), validation, and UI utilities */
(function (global) {
  "use strict";

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function setCsrfToken(token) {
    if (!token) return;
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta) meta.setAttribute("content", token);
  }

  function clearEl(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  /**
   * Create a DOM element safely. Text children are always assigned via textContent.
   */
  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [key, val] of Object.entries(attrs)) {
        if (val === undefined || val === null) continue;
        if (key === "className") {
          node.className = val;
        } else if (key === "dataset") {
          for (const [dKey, dVal] of Object.entries(val)) {
            node.dataset[dKey] = String(dVal);
          }
        } else if (key.startsWith("on") && typeof val === "function") {
          node.addEventListener(key.slice(2).toLowerCase(), val);
        } else {
          node.setAttribute(key, String(val));
        }
      }
    }
    for (const child of children) {
      if (child === undefined || child === null) continue;
      if (Array.isArray(child)) {
        for (const nested of child) {
          if (nested !== undefined && nested !== null) {
            node.appendChild(
              typeof nested === "string" || typeof nested === "number"
                ? document.createTextNode(String(nested))
                : nested
            );
          }
        }
      } else if (typeof child === "string" || typeof child === "number") {
        node.appendChild(document.createTextNode(String(child)));
      } else {
        node.appendChild(child);
      }
    }
    return node;
  }

  function showToast(message, type = "success") {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const toast = el("div", { className: `toast toast-${type}`, role: "status" }, message);
    container.appendChild(toast);
    setTimeout(() => {
      if (toast.parentNode) toast.parentNode.removeChild(toast);
    }, 4200);
  }

  function clearFieldErrors(root = document) {
    root.querySelectorAll("[data-field-error]").forEach((span) => {
      span.textContent = "";
    });
    root.querySelectorAll(".invalid").forEach((input) => {
      input.classList.remove("invalid");
    });
  }

  function applyFieldErrors(fields, root = document) {
    if (!fields) return;
    for (const [field, msg] of Object.entries(fields)) {
      const span = root.querySelector(`[data-field-error="${CSS.escape(field)}"]`);
      if (span) {
        span.textContent = msg;
        const group = span.closest(".form-group");
        const input = group ? group.querySelector("input, select") : null;
        if (input) input.classList.add("invalid");
      }
    }
  }

  async function request(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = Object.assign({ Accept: "application/json" }, options.headers || {});
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      headers["X-CSRFToken"] = getCsrfToken();
    }

    const response = await fetch(url, {
      method,
      headers,
      credentials: "same-origin",
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });

    let data = {};
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      data = await response.json();
    }

    if (response.status === 401 && !url.includes("/auth/login")) {
      window.location.href = "/login";
      throw new Error("Session expired.");
    }

    if (!response.ok) {
      const err = new Error(data.error || `Request failed (${response.status})`);
      err.status = response.status;
      err.fields = data.fields || {};
      throw err;
    }

    if (data.csrf_token) {
      setCsrfToken(data.csrf_token);
    }
    return data;
  }

  function confirmDialog(message, title = "Confirm Action") {
    const modal = document.getElementById("confirm-modal");
    const msgEl = document.getElementById("confirm-message");
    const titleEl = document.getElementById("confirm-title");
    const acceptBtn = document.getElementById("confirm-accept-btn");
    if (!modal || !msgEl || !acceptBtn) {
      return Promise.resolve(false);
    }
    titleEl.textContent = title;
    msgEl.textContent = message;
    modal.classList.remove("hidden");

    return new Promise((resolve) => {
      function cleanup(result) {
        modal.classList.add("hidden");
        acceptBtn.removeEventListener("click", onAccept);
        modal.querySelectorAll("[data-close-confirm]").forEach((btn) => {
          btn.removeEventListener("click", onCancel);
        });
        resolve(result);
      }
      function onAccept() {
        cleanup(true);
      }
      function onCancel() {
        cleanup(false);
      }
      acceptBtn.addEventListener("click", onAccept);
      modal.querySelectorAll("[data-close-confirm]").forEach((btn) => {
        btn.addEventListener("click", onCancel);
      });
    });
  }

  function initShellNavigation(onTabChange) {
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    const toggleBtn = document.getElementById("mobile-nav-toggle");

    function closeMobileDrawer() {
      if (sidebar) sidebar.classList.remove("open");
      if (backdrop) backdrop.classList.add("hidden");
    }

    if (toggleBtn && sidebar) {
      toggleBtn.addEventListener("click", () => {
        const isOpen = sidebar.classList.toggle("open");
        if (backdrop) backdrop.classList.toggle("hidden", !isOpen);
      });
    }
    if (backdrop) {
      backdrop.addEventListener("click", closeMobileDrawer);
    }

    document.querySelectorAll(".nav-link[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tab = btn.dataset.tab;
        document.querySelectorAll(".nav-link[data-tab]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
        const panel = document.getElementById(`tab-${tab}`);
        if (panel) panel.classList.add("active");
        closeMobileDrawer();
        if (onTabChange) onTabChange(tab);
      });
    });

    const logoutBtn = document.getElementById("logout-btn");
    if (logoutBtn) {
      logoutBtn.addEventListener("click", async () => {
        try {
          const res = await request("/api/v1/auth/logout", { method: "POST" });
          window.location.href = res.redirect_url || "/login";
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    }

    request("/api/v1/auth/me")
      .then((res) => {
        const label = document.getElementById("user-display");
        if (label && res.user) {
          label.textContent = `${res.user.display_name} (${res.user.identifier})`;
        }
      })
      .catch(() => {});
  }

  function renderPagination(container, page, pages, total, onPage) {
    clearEl(container);
    if (total === 0) {
      container.appendChild(el("span", { className: "muted" }, "0 records"));
      return;
    }
    const info = el("span", { className: "muted" }, `Page ${page} of ${pages} (${total} total)`);
    const prev = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary btn-sm",
        disabled: page <= 1 ? "disabled" : null,
        onClick: () => onPage(page - 1),
      },
      "Previous"
    );
    const next = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary btn-sm",
        disabled: page >= pages ? "disabled" : null,
        onClick: () => onPage(page + 1),
      },
      "Next"
    );
    container.appendChild(info);
    container.appendChild(el("div", { className: "btn-group" }, prev, next));
  }

  function renderReportCard(container, reportData) {
    clearEl(container);
    const s = reportData.student;
    const sum = reportData.summary;

    const card = el("article", { className: "report-card" });

    const header = el(
      "div",
      { className: "report-header" },
      el(
        "div",
        null,
        el("h3", null, "JECRC Student Academic Report Card"),
        el("p", { className: "muted" }, "Official Semester Performance & Attendance Statement")
      ),
      el(
        "div",
        { className: "btn-group" },
        el("span", { className: "badge badge-neutral" }, `CGPA: ${sum.cgpa.toFixed(2)} / 10`),
        el("span", { className: "badge badge-ok" }, `Overall: ${sum.overall_percentage.toFixed(1)}%`)
      )
    );
    card.appendChild(header);

    const profileGrid = el(
      "div",
      { className: "profile-grid" },
      el("div", { className: "profile-item" }, el("span", null, "Roll Number"), el("strong", null, s.roll_no)),
      el("div", { className: "profile-item" }, el("span", null, "Student Name"), el("strong", null, s.name)),
      el("div", { className: "profile-item" }, el("span", null, "Department"), el("strong", null, s.department_name || "-")),
      el("div", { className: "profile-item" }, el("span", null, "Semester"), el("strong", null, `Semester ${s.semester}`)),
      el("div", { className: "profile-item" }, el("span", null, "Email"), el("strong", null, s.email)),
      el("div", { className: "profile-item" }, el("span", null, "Overall Attendance"), el("strong", null, `${sum.overall_attendance_pct}%`))
    );
    card.appendChild(profileGrid);

    const tbody = el("tbody");
    if (reportData.courses.length === 0) {
      tbody.appendChild(
        el("tr", null, el("td", { colspan: "7", className: "muted" }, "No course enrollments recorded yet."))
      );
    } else {
      for (const c of reportData.courses) {
        const attCell = el("td");
        if (c.attendance_pct === null) {
          attCell.appendChild(el("span", { className: "muted" }, "No classes"));
        } else {
          attCell.appendChild(document.createTextNode(`${c.present_classes}/${c.total_classes} (${c.attendance_pct}%) `));
          if (c.below_threshold) {
            attCell.appendChild(el("span", { className: "badge badge-warn" }, "Below 75%"));
          }
        }

        const assessText =
          c.assessments.length > 0
            ? c.assessments.map((a) => `${a.assessment}: ${a.obtained}/${a.max_marks}`).join(" | ")
            : "Pending";

        tbody.appendChild(
          el(
            "tr",
            null,
            el("td", null, c.code),
            el("td", null, c.name),
            el("td", null, String(c.credits)),
            attCell,
            el("td", null, assessText),
            el("td", null, c.marks_pct !== null ? `${c.marks_pct}%` : "-"),
            el("td", null, el("span", { className: c.grade === "F" ? "badge badge-warn" : "badge badge-neutral" }, c.grade))
          )
        );
      }
    }

    const table = el(
      "div",
      { className: "table-wrap" },
      el(
        "table",
        { className: "data-table" },
        el(
          "thead",
          null,
          el(
            "tr",
            null,
            el("th", null, "Code"),
            el("th", null, "Course"),
            el("th", null, "Credits"),
            el("th", null, "Attendance"),
            el("th", null, "Assessments"),
            el("th", null, "Total %"),
            el("th", null, "Grade")
          )
        ),
        tbody
      )
    );
    card.appendChild(table);
    card.appendChild(
      el(
        "p",
        { className: "muted mt-3" },
        "Grading Scale (10-pt): O >=90% (10), A+ >=80% (9), A >=70% (8), B+ >=60% (7), B >=50% (6), C >=45% (5), P >=40% (4), F <40% (0)."
      )
    );

    container.appendChild(card);
  }

  function debounce(fn, delayMs = 220) {
    let timer = null;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), delayMs);
    };
  }

  global.JECRC = {
    request,
    el,
    clearEl,
    showToast,
    clearFieldErrors,
    applyFieldErrors,
    confirmDialog,
    initShellNavigation,
    renderPagination,
    renderReportCard,
    debounce,
  };
})(window);
