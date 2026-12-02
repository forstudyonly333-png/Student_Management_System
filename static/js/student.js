(function () {
  "use strict";

  const {
    request,
    el,
    clearEl,
    showToast,
    initShellNavigation,
    renderReportCard,
    debounce,
  } = JECRC;

  const state = {
    studentId: null,
    report: null,
  };

  async function initStudentPortal() {
    const me = await request("/api/v1/auth/me");
    state.studentId = me.user.student_id;
    const report = await request(`/api/v1/reports/student/${state.studentId}`);
    state.report = report;

    renderReportCard(document.getElementById("student-report-container"), report);
    renderAttendanceTable(report.courses);
    renderMarksTable(report.courses);
    await loadMyCourses();
  }

  async function loadMyCourses() {
    const q = document.getElementById("s-crs-search").value.trim();
    const sem = document.getElementById("s-crs-sem-filter").value;
    const params = new URLSearchParams({ page: "1", per_page: "50" });
    if (q) params.set("q", q);
    if (sem) params.set("semester", sem);

    const data = await request(`/api/v1/courses?${params.toString()}`);
    const tbody = document.getElementById("s-courses-tbody");
    clearEl(tbody);

    if (data.items.length === 0) {
      tbody.appendChild(el("tr", null, el("td", { colspan: "5", className: "muted" }, "No enrolled courses match.")));
      return;
    }

    for (const c of data.items) {
      tbody.appendChild(
        el(
          "tr",
          null,
          el("td", null, c.code),
          el("td", null, c.name),
          el("td", null, `Semester ${c.semester}`),
          el("td", null, String(c.credits)),
          el("td", null, c.faculty_name || "-")
        )
      );
    }
  }

  function renderAttendanceTable(courses) {
    const tbody = document.getElementById("s-attendance-tbody");
    clearEl(tbody);
    if (courses.length === 0) {
      tbody.appendChild(el("tr", null, el("td", { colspan: "4", className: "muted" }, "No attendance records.")));
      return;
    }

    for (const c of courses) {
      let badge;
      if (c.attendance_pct === null) {
        badge = el("span", { className: "badge badge-neutral" }, "No Classes Yet");
      } else if (c.below_threshold) {
        badge = el("span", { className: "badge badge-warn" }, "Warning: Below 75%");
      } else {
        badge = el("span", { className: "badge badge-ok" }, "Eligible (>= 75%)");
      }

      tbody.appendChild(
        el(
          "tr",
          null,
          el("td", null, `${c.code} - ${c.name}`),
          el("td", null, `${c.present_classes} / ${c.total_classes}`),
          el("td", null, c.attendance_pct !== null ? `${c.attendance_pct}%` : "-"),
          el("td", null, badge)
        )
      );
    }
  }

  function renderMarksTable(courses) {
    const tbody = document.getElementById("s-marks-tbody");
    clearEl(tbody);
    let rowsAdded = 0;
    for (const c of courses) {
      for (const m of c.assessments) {
        rowsAdded++;
        tbody.appendChild(
          el(
            "tr",
            null,
            el("td", null, `${c.code} - ${c.name}`),
            el("td", null, m.assessment),
            el("td", null, String(m.obtained)),
            el("td", null, String(m.max_marks))
          )
        );
      }
    }
    if (rowsAdded === 0) {
      tbody.appendChild(el("tr", null, el("td", { colspan: "4", className: "muted" }, "No marks published yet.")));
    }
  }

  document.getElementById("print-report-btn").addEventListener("click", () => window.print());
  document.getElementById("s-crs-search").addEventListener(
    "input",
    debounce(() => loadMyCourses().catch((e) => showToast(e.message, "error")))
  );
  document.getElementById("s-crs-sem-filter").addEventListener("change", () => {
    loadMyCourses().catch((e) => showToast(e.message, "error"));
  });

  initShellNavigation();
  initStudentPortal().catch((err) => showToast(err.message, "error"));
})();
