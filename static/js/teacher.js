(function () {
  "use strict";

  const {
    request,
    el,
    clearEl,
    showToast,
    clearFieldErrors,
    applyFieldErrors,
    initShellNavigation,
    renderPagination,
    debounce,
  } = JECRC;

  const state = {
    courses: [],
    attendanceSheet: [],
    marksSheet: [],
    studentsPage: 1,
  };

  function todayIso() {
    const d = new Date();
    const yyyy = d.getFullYear();
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const dd = String(d.getDate()).padStart(2, "0");
    return `${yyyy}-${mm}-${dd}`;
  }

  function populateCourseDropdown(selectId) {
    const sel = document.getElementById(selectId);
    const current = sel.value;
    clearEl(sel);
    for (const c of state.courses) {
      sel.appendChild(el("option", { value: String(c.id) }, `${c.code} - ${c.name} (Sem ${c.semester})`));
    }
    if (current) sel.value = current;
  }

  async function initTeacherData() {
    const [crsRes, deptRes] = await Promise.all([
      request("/api/v1/courses?per_page=100"),
      request("/api/v1/departments"),
    ]);
    state.courses = crsRes.items || [];

    ["att-course-select", "mrk-course-select", "sum-course-select"].forEach(populateCourseDropdown);

    const tStuCourse = document.getElementById("t-stu-course-filter");
    clearEl(tStuCourse);
    tStuCourse.appendChild(el("option", { value: "" }, "All My Courses"));
    for (const c of state.courses) {
      tStuCourse.appendChild(el("option", { value: String(c.id) }, `${c.code} - ${c.name}`));
    }

    const tDeptFilter = document.getElementById("t-stu-dept-filter");
    clearEl(tDeptFilter);
    tDeptFilter.appendChild(el("option", { value: "" }, "All Departments"));
    for (const d of deptRes.departments || []) {
      tDeptFilter.appendChild(el("option", { value: String(d.id) }, d.name));
    }

    const dateInput = document.getElementById("att-date-input");
    const today = todayIso();
    dateInput.max = today;
    if (!dateInput.value) dateInput.value = today;

    renderCourseCards();
  }

  function renderCourseCards() {
    const grid = document.getElementById("teacher-courses-grid");
    clearEl(grid);
    if (state.courses.length === 0) {
      grid.appendChild(el("div", { className: "card muted" }, "No courses are currently assigned to you."));
      return;
    }

    for (const c of state.courses) {
      const card = el(
        "article",
        { className: "card course-card" },
        el(
          "div",
          null,
          el("div", { className: "course-code" }, c.code),
          el("h3", null, c.name),
          el(
            "p",
            { className: "muted" },
            `Semester ${c.semester} • ${c.credits} Credits • ${c.enrolled_count} Enrolled`
          )
        ),
        el(
          "div",
          { className: "btn-group" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: () => openTabWithCourse("attendance", "att-course-select", c.id, loadAttendanceSheet),
            },
            "Attendance"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => openTabWithCourse("marks", "mrk-course-select", c.id, loadMarksSheet),
            },
            "Marks"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => openTabWithCourse("summary", "sum-course-select", c.id, loadCourseSummary),
            },
            "Summary"
          )
        )
      );
      grid.appendChild(card);
    }
  }

  function openTabWithCourse(tabName, selectId, courseId, loader) {
    document.querySelector(`.nav-link[data-tab="${tabName}"]`).click();
    document.getElementById(selectId).value = String(courseId);
    loader().catch((e) => showToast(e.message, "error"));
  }

  // ---- ATTENDANCE ----
  async function loadAttendanceSheet() {
    clearFieldErrors(document.getElementById("tab-attendance"));
    const courseId = document.getElementById("att-course-select").value;
    const dateVal = document.getElementById("att-date-input").value;
    if (!courseId) return;
    if (!dateVal || dateVal > todayIso()) {
      applyFieldErrors({ date: "Select a valid date today or in the past." }, document.getElementById("tab-attendance"));
      return;
    }

    const data = await request(`/api/v1/attendance/sheet?course_id=${courseId}&date=${encodeURIComponent(dateVal)}`);
    state.attendanceSheet = data.items || [];
    renderAttendanceSheet();
  }

  function renderAttendanceSheet() {
    const tbody = document.getElementById("att-sheet-tbody");
    clearEl(tbody);
    if (state.attendanceSheet.length === 0) {
      tbody.appendChild(
        el("tr", null, el("td", { colspan: "3", className: "muted" }, "No students enrolled in this course."))
      );
      return;
    }

    for (const row of state.attendanceSheet) {
      const presentBtn = el(
        "button",
        {
          type: "button",
          className: `status-btn ${row.status === "Present" ? "active-present" : ""}`,
          onClick: () => {
            row.status = "Present";
            renderAttendanceSheet();
          },
        },
        "Present"
      );
      const absentBtn = el(
        "button",
        {
          type: "button",
          className: `status-btn ${row.status === "Absent" ? "active-absent" : ""}`,
          onClick: () => {
            row.status = "Absent";
            renderAttendanceSheet();
          },
        },
        "Absent"
      );

      tbody.appendChild(
        el(
          "tr",
          null,
          el("td", null, row.roll_no),
          el("td", null, row.name),
          el("td", null, el("div", { className: "status-toggle" }, presentBtn, absentBtn))
        )
      );
    }
  }

  document.getElementById("load-att-sheet-btn").addEventListener("click", () => {
    loadAttendanceSheet().catch((e) => showToast(e.message, "error"));
  });

  document.getElementById("mark-all-present-btn").addEventListener("click", () => {
    state.attendanceSheet.forEach((r) => (r.status = "Present"));
    renderAttendanceSheet();
  });

  document.getElementById("mark-all-absent-btn").addEventListener("click", () => {
    state.attendanceSheet.forEach((r) => (r.status = "Absent"));
    renderAttendanceSheet();
  });

  document.getElementById("save-att-sheet-btn").addEventListener("click", async () => {
    clearFieldErrors(document.getElementById("tab-attendance"));
    const courseId = Number(document.getElementById("att-course-select").value);
    const dateVal = document.getElementById("att-date-input").value;
    if (!dateVal || dateVal > todayIso()) {
      applyFieldErrors({ date: "Attendance date cannot be in the future." }, document.getElementById("tab-attendance"));
      showToast("Attendance date cannot be in the future.", "error");
      return;
    }
    if (state.attendanceSheet.length === 0) {
      showToast("Load a course attendance sheet first.", "error");
      return;
    }

    try {
      const res = await request("/api/v1/attendance/bulk", {
        method: "POST",
        body: {
          course_id: courseId,
          date: dateVal,
          records: state.attendanceSheet.map((r) => ({
            enrollment_id: r.enrollment_id,
            status: r.status,
          })),
        },
      });
      showToast(res.message, "success");
    } catch (err) {
      applyFieldErrors(err.fields, document.getElementById("tab-attendance"));
      showToast(err.message, "error");
    }
  });

  // ---- MARKS ----
  const DEFAULT_ASSESSMENTS = ["Mid-Term 1", "Mid-Term 2", "Assignment", "End-Term"];

  function getSelectedAssessment() {
    const sel = document.getElementById("mrk-assessment-select");
    const custom = document.getElementById("mrk-assessment-input");
    if (sel.value === "__custom__") {
      return custom.value.trim();
    }
    return sel.value.trim();
  }

  function syncAssessmentOptions(existingAssessments, activeValue) {
    const sel = document.getElementById("mrk-assessment-select");
    const custom = document.getElementById("mrk-assessment-input");
    const seen = new Set(DEFAULT_ASSESSMENTS);
    const ordered = [...DEFAULT_ASSESSMENTS];
    for (const name of existingAssessments || []) {
      if (name && !seen.has(name)) {
        seen.add(name);
        ordered.push(name);
      }
    }

    clearEl(sel);
    for (const name of ordered) {
      sel.appendChild(el("option", { value: name }, name));
    }
    sel.appendChild(el("option", { value: "__custom__" }, "+ Custom Assessment..."));

    if (seen.has(activeValue)) {
      sel.value = activeValue;
      custom.classList.add("hidden");
    } else if (activeValue) {
      sel.value = "__custom__";
      custom.value = activeValue;
      custom.classList.remove("hidden");
    } else {
      sel.value = DEFAULT_ASSESSMENTS[0];
      custom.classList.add("hidden");
    }
  }

  async function loadMarksSheet() {
    clearFieldErrors(document.getElementById("tab-marks"));
    const courseId = document.getElementById("mrk-course-select").value;
    const assessment = getSelectedAssessment();
    if (!courseId) return;
    if (!assessment) {
      applyFieldErrors({ assessment: "Select or enter an assessment name." }, document.getElementById("tab-marks"));
      return;
    }

    const data = await request(
      `/api/v1/marks/sheet?course_id=${courseId}&assessment=${encodeURIComponent(assessment)}`
    );
    syncAssessmentOptions(data.existing_assessments, data.assessment);
    state.marksSheet = data.items || [];
    document.getElementById("mrk-max-input").value = String(data.max_marks || 50);
    document.getElementById("mrk-sheet-info").textContent =
      `${data.course_code}: ${data.assessment} (Existing assessments: ${
        data.existing_assessments.join(", ") || "None"
      })`;

    const tbody = document.getElementById("mrk-sheet-tbody");
    clearEl(tbody);
    if (state.marksSheet.length === 0) {
      tbody.appendChild(
        el("tr", null, el("td", { colspan: "3", className: "muted" }, "No students enrolled in this course."))
      );
      return;
    }

    for (const row of state.marksSheet) {
      const input = el("input", {
        type: "number",
        className: "input mark-input",
        min: "0",
        max: String(data.max_marks || 100),
        step: "0.5",
        value: row.obtained === "" ? "" : String(row.obtained),
        dataset: { enrollmentId: row.enrollment_id },
      });
      tbody.appendChild(el("tr", null, el("td", null, row.roll_no), el("td", null, row.name), el("td", null, input)));
    }
  }

  document.getElementById("mrk-assessment-select").addEventListener("change", () => {
    const sel = document.getElementById("mrk-assessment-select");
    const custom = document.getElementById("mrk-assessment-input");
    if (sel.value === "__custom__") {
      custom.classList.remove("hidden");
      custom.value = "";
      custom.focus();
      return;
    }
    custom.classList.add("hidden");
    loadMarksSheet().catch((e) => showToast(e.message, "error"));
  });

  document.getElementById("mrk-course-select").addEventListener("change", () => {
    loadMarksSheet().catch((e) => showToast(e.message, "error"));
  });

  document.getElementById("mrk-max-input").addEventListener("input", () => {
    const maxVal = document.getElementById("mrk-max-input").value;
    if (maxVal && Number(maxVal) > 0) {
      document.querySelectorAll("#mrk-sheet-tbody .mark-input").forEach((inp) => {
        inp.max = maxVal;
      });
    }
  });

  document.getElementById("load-mrk-sheet-btn").addEventListener("click", () => {
    loadMarksSheet().catch((e) => showToast(e.message, "error"));
  });

  document.getElementById("save-mrk-sheet-btn").addEventListener("click", async () => {
    const panel = document.getElementById("tab-marks");
    clearFieldErrors(panel);
    const courseId = Number(document.getElementById("mrk-course-select").value);
    const assessment = getSelectedAssessment();
    const maxMarks = Number(document.getElementById("mrk-max-input").value);

    if (!assessment) {
      applyFieldErrors({ assessment: "Assessment name is required." }, panel);
      return;
    }
    if (!Number.isFinite(maxMarks) || maxMarks <= 0) {
      applyFieldErrors({ max_marks: "Max marks must be greater than 0." }, panel);
      return;
    }

    const inputs = Array.from(document.querySelectorAll("#mrk-sheet-tbody .mark-input"));
    const records = [];
    for (const input of inputs) {
      if (input.value.trim() === "") continue;
      const val = Number(input.value);
      if (!Number.isFinite(val) || val < 0 || val > maxMarks) {
        input.classList.add("invalid");
        showToast(`Marks must be between 0 and ${maxMarks}.`, "error");
        return;
      }
      input.classList.remove("invalid");
      records.push({
        enrollment_id: Number(input.dataset.enrollmentId),
        obtained: val,
      });
    }

    if (records.length === 0) {
      showToast("Enter at least one student's marks before saving.", "error");
      return;
    }

    try {
      const res = await request("/api/v1/marks/bulk", {
        method: "POST",
        body: { course_id: courseId, assessment, max_marks: maxMarks, records },
      });
      showToast(res.message, "success");
    } catch (err) {
      applyFieldErrors(err.fields, panel);
      showToast(err.message, "error");
    }
  });

  // ---- SUMMARY ----
  async function loadCourseSummary() {
    const courseId = document.getElementById("sum-course-select").value;
    if (!courseId) return;
    const data = await request(`/api/v1/reports/course/${courseId}`);
    document.getElementById("sum-enrolled").textContent = String(data.summary.enrolled_count);
    document.getElementById("sum-avg-att").textContent = `${data.summary.avg_attendance_pct}%`;
    document.getElementById("sum-avg-marks").textContent = `${data.summary.avg_marks_pct}%`;
    document.getElementById("sum-low-att").textContent = String(data.summary.low_attendance_count);

    const tbody = document.getElementById("summary-tbody");
    clearEl(tbody);
    if (data.students.length === 0) {
      tbody.appendChild(el("tr", null, el("td", { colspan: "5", className: "muted" }, "No students enrolled.")));
      return;
    }

    for (const s of data.students) {
      const attCell = el("td");
      if (s.attendance_pct === null) {
        attCell.appendChild(el("span", { className: "muted" }, "No classes"));
      } else {
        attCell.appendChild(document.createTextNode(`${s.present_classes}/${s.total_classes} (${s.attendance_pct}%) `));
        if (s.below_threshold) attCell.appendChild(el("span", { className: "badge badge-warn" }, "< 75%"));
      }
      tbody.appendChild(
        el(
          "tr",
          null,
          el("td", null, s.roll_no),
          el("td", null, s.name),
          attCell,
          el("td", null, s.marks_pct !== null ? `${s.total_obtained}/${s.total_max} (${s.marks_pct}%)` : "-"),
          el("td", null, el("span", { className: "badge badge-neutral" }, s.grade))
        )
      );
    }
  }

  document.getElementById("load-summary-btn").addEventListener("click", () => {
    loadCourseSummary().catch((e) => showToast(e.message, "error"));
  });

  // ---- MY STUDENTS ----
  async function loadMyStudents() {
    const q = document.getElementById("t-stu-search").value.trim();
    const courseId = document.getElementById("t-stu-course-filter").value;
    const deptId = document.getElementById("t-stu-dept-filter").value;
    const sem = document.getElementById("t-stu-sem-filter").value;

    const params = new URLSearchParams({ page: String(state.studentsPage), per_page: "20" });
    if (q) params.set("q", q);
    if (courseId) params.set("course_id", courseId);
    if (deptId) params.set("department_id", deptId);
    if (sem) params.set("semester", sem);

    const data = await request(`/api/v1/students?${params.toString()}`);
    const tbody = document.getElementById("t-students-tbody");
    clearEl(tbody);

    if (data.items.length === 0) {
      tbody.appendChild(el("tr", null, el("td", { colspan: "5", className: "muted" }, "No matching students found.")));
    } else {
      for (const s of data.items) {
        tbody.appendChild(
          el(
            "tr",
            null,
            el("td", null, s.roll_no),
            el("td", null, s.name),
            el("td", null, s.department_name || "-"),
            el("td", null, String(s.semester)),
            el("td", null, s.email)
          )
        );
      }
    }

    renderPagination(
      document.getElementById("t-students-pagination"),
      data.page,
      data.pages,
      data.total,
      (nextPage) => {
        state.studentsPage = nextPage;
        loadMyStudents().catch((e) => showToast(e.message, "error"));
      }
    );
  }

  document.getElementById("t-stu-search").addEventListener(
    "input",
    debounce(() => {
      state.studentsPage = 1;
      loadMyStudents().catch((e) => showToast(e.message, "error"));
    })
  );
  ["t-stu-course-filter", "t-stu-dept-filter", "t-stu-sem-filter"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => {
      state.studentsPage = 1;
      loadMyStudents().catch((e) => showToast(e.message, "error"));
    });
  });

  initShellNavigation((tab) => {
    if (tab === "attendance") loadAttendanceSheet().catch((e) => showToast(e.message, "error"));
    if (tab === "marks") loadMarksSheet().catch((e) => showToast(e.message, "error"));
    if (tab === "summary") loadCourseSummary().catch((e) => showToast(e.message, "error"));
    if (tab === "students") loadMyStudents().catch((e) => showToast(e.message, "error"));
  });

  initTeacherData().catch((err) => showToast(err.message, "error"));
})();
