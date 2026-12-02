(function () {
  "use strict";

  const {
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
  } = JECRC;

  const state = {
    departments: [],
    facultyAll: [],
    coursesAll: [],
    studentsPage: 1,
    facultyPage: 1,
    coursesPage: 1,
    enrollmentsPage: 1,
  };

  function openModal(id) {
    const modal = document.getElementById(id);
    if (modal) modal.classList.remove("hidden");
  }

  function closeModal(id) {
    const modal = document.getElementById(id);
    if (modal) modal.classList.add("hidden");
  }

  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });

  function populateSelect(selectEl, items, valueKey, labelFn, placeholder) {
    const current = selectEl.value;
    clearEl(selectEl);
    if (placeholder !== null) {
      selectEl.appendChild(el("option", { value: "" }, placeholder));
    }
    for (const item of items) {
      selectEl.appendChild(el("option", { value: String(item[valueKey]) }, labelFn(item)));
    }
    if (current) selectEl.value = current;
  }

  async function loadLookups() {
    const [deptRes, facRes, crsRes] = await Promise.all([
      request("/api/v1/departments"),
      request("/api/v1/faculty?per_page=100"),
      request("/api/v1/courses?per_page=100"),
    ]);
    state.departments = deptRes.departments || [];
    state.facultyAll = facRes.items || [];
    state.coursesAll = crsRes.items || [];

    ["stu-dept-filter", "fac-dept-filter", "crs-dept-filter"].forEach((id) => {
      populateSelect(document.getElementById(id), state.departments, "id", (d) => d.name, "All Departments");
    });
    ["stu-dept", "fac-dept"].forEach((id) => {
      populateSelect(document.getElementById(id), state.departments, "id", (d) => d.name, null);
    });
    populateSelect(
      document.getElementById("stu-course-filter"),
      state.coursesAll,
      "id",
      (c) => `${c.code} - ${c.name}`,
      "All Courses"
    );
    populateSelect(
      document.getElementById("crs-faculty"),
      state.facultyAll,
      "id",
      (f) => `${f.name} (${f.employee_id})`,
      null
    );
    populateSelect(
      document.getElementById("enr-course-select"),
      state.coursesAll,
      "id",
      (c) => `${c.code} - ${c.name} (Sem ${c.semester})`,
      null
    );
  }

  async function loadOverview() {
    const data = await request("/api/v1/reports/admin-overview");
    document.getElementById("kpi-students").textContent = String(data.counts.students);
    document.getElementById("kpi-faculty").textContent = String(data.counts.faculty);
    document.getElementById("kpi-courses").textContent = String(data.counts.courses);
    document.getElementById("kpi-enrollments").textContent = String(data.counts.enrollments);
    document.getElementById("kpi-attendance").textContent = `${data.counts.overall_attendance_pct}%`;

    const tbody = document.getElementById("dept-summary-tbody");
    clearEl(tbody);
    for (const row of data.department_breakdown) {
      tbody.appendChild(
        el(
          "tr",
          null,
          el("td", null, row.department_name),
          el("td", null, String(row.student_count)),
          el("td", null, String(row.faculty_count))
        )
      );
    }

    renderDepartmentChart(data.department_breakdown);
  }

  function renderDepartmentChart(breakdown) {
    const container = document.getElementById("dept-chart-container");
    clearEl(container);
    if (!breakdown.length) {
      container.appendChild(el("p", { className: "muted" }, "No department data available."));
      return;
    }

    const ns = "http://www.w3.org/2000/svg";
    const width = 520;
    const height = 250;
    const padLeft = 40;
    const padBottom = 38;
    const padTop = 20;
    const chartH = height - padTop - padBottom;
    const maxVal = Math.max(1, ...breakdown.map((d) => d.student_count));
    const slotW = (width - padLeft - 20) / breakdown.length;
    const barW = Math.min(54, slotW * 0.62);

    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.setAttribute("class", "bar-chart-svg");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Department-wise student count bar chart");

    // Baseline axis
    const axis = document.createElementNS(ns, "line");
    axis.setAttribute("x1", String(padLeft));
    axis.setAttribute("y1", String(padTop + chartH));
    axis.setAttribute("x2", String(width - 10));
    axis.setAttribute("y2", String(padTop + chartH));
    axis.setAttribute("stroke", "#BAE6FD");
    axis.setAttribute("stroke-width", "1.5");
    svg.appendChild(axis);

    breakdown.forEach((d, idx) => {
      const barH = Math.round((d.student_count / maxVal) * (chartH - 12));
      const x = padLeft + idx * slotW + (slotW - barW) / 2;
      const y = padTop + chartH - barH;

      const rect = document.createElementNS(ns, "rect");
      rect.setAttribute("x", String(x));
      rect.setAttribute("y", String(y));
      rect.setAttribute("width", String(barW));
      rect.setAttribute("height", String(Math.max(2, barH)));
      rect.setAttribute("rx", "6");
      rect.setAttribute("fill", idx % 2 === 0 ? "#1D4ED8" : "#0284C7");
      svg.appendChild(rect);

      const valText = document.createElementNS(ns, "text");
      valText.setAttribute("x", String(x + barW / 2));
      valText.setAttribute("y", String(y - 6));
      valText.setAttribute("text-anchor", "middle");
      valText.setAttribute("font-size", "12");
      valText.setAttribute("font-weight", "700");
      valText.setAttribute("fill", "#0F172A");
      valText.textContent = String(d.student_count);
      svg.appendChild(valText);

      const labelText = document.createElementNS(ns, "text");
      labelText.setAttribute("x", String(x + barW / 2));
      labelText.setAttribute("y", String(padTop + chartH + 20));
      labelText.setAttribute("text-anchor", "middle");
      labelText.setAttribute("font-size", "12");
      labelText.setAttribute("fill", "#475569");
      labelText.textContent = d.department_name;
      svg.appendChild(labelText);
    });

    container.appendChild(svg);
  }

  // ---- STUDENTS ----
  async function loadStudents() {
    const q = document.getElementById("stu-search").value.trim();
    const dept = document.getElementById("stu-dept-filter").value;
    const sem = document.getElementById("stu-sem-filter").value;
    const course = document.getElementById("stu-course-filter").value;
    const [sort, order] = document.getElementById("stu-sort").value.split(":");

    const params = new URLSearchParams({
      page: String(state.studentsPage),
      per_page: "20",
      sort,
      order,
    });
    if (q) params.set("q", q);
    if (dept) params.set("department_id", dept);
    if (sem) params.set("semester", sem);
    if (course) params.set("course_id", course);

    const data = await request(`/api/v1/students?${params.toString()}`);
    const tbody = document.getElementById("students-tbody");
    clearEl(tbody);

    if (data.items.length === 0) {
      tbody.appendChild(el("tr", null, el("td", { colspan: "7", className: "muted" }, "No students found.")));
    } else {
      for (const s of data.items) {
        const actions = el(
          "div",
          { className: "btn-group" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => openEditStudent(s),
            },
            "Edit"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => jumpToStudentReport(s.id),
            },
            "Report"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-danger btn-sm",
              onClick: () => deleteStudent(s),
            },
            "Delete"
          )
        );

        tbody.appendChild(
          el(
            "tr",
            null,
            el("td", null, s.roll_no),
            el("td", null, s.name),
            el("td", null, s.department_name || "-"),
            el("td", null, String(s.semester)),
            el("td", null, s.email),
            el("td", null, s.phone),
            el("td", null, actions)
          )
        );
      }
    }

    renderPagination(
      document.getElementById("students-pagination"),
      data.page,
      data.pages,
      data.total,
      (nextPage) => {
        state.studentsPage = nextPage;
        loadStudents().catch((e) => showToast(e.message, "error"));
      }
    );
  }

  function validateStudentClient(payload, isEdit) {
    const errors = {};
    if (!/^(?=.*[A-Z])(?=.*\d)[A-Z0-9-]{5,25}$/.test(payload.roll_no.toUpperCase())) {
      errors.roll_no = "Format e.g. 22JECRC001 (5-25 uppercase letters/digits).";
    }
    if (payload.name.trim().length < 2) {
      errors.name = "Name must be at least 2 characters.";
    }
    if (!/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(payload.email)) {
      errors.email = "Enter a valid email address.";
    }
    if (!/^\+?[0-9]{10,15}$/.test(payload.phone.replace(/[\s()-]+/g, ""))) {
      errors.phone = "Phone must be 10-15 digits.";
    }
    if (!isEdit && ((payload.username && !payload.password) || (!payload.username && payload.password))) {
      errors.username = "Provide both username and password or leave both empty.";
      errors.password = "Provide both username and password or leave both empty.";
    }
    if (!isEdit && payload.password && payload.password.length < 6) {
      errors.password = "Password must be at least 6 characters.";
    }
    return errors;
  }

  document.getElementById("add-student-btn").addEventListener("click", () => {
    const form = document.getElementById("student-form");
    form.reset();
    clearFieldErrors(form);
    document.getElementById("stu-id").value = "";
    document.getElementById("student-modal-title").textContent = "Add Student";
    document.querySelectorAll(".stu-auth-only").forEach((n) => n.classList.remove("hidden"));
    openModal("student-modal");
  });

  function openEditStudent(s) {
    const form = document.getElementById("student-form");
    clearFieldErrors(form);
    document.getElementById("stu-id").value = String(s.id);
    document.getElementById("stu-roll-no").value = s.roll_no;
    document.getElementById("stu-name").value = s.name;
    document.getElementById("stu-email").value = s.email;
    document.getElementById("stu-phone").value = s.phone;
    document.getElementById("stu-dept").value = String(s.department_id);
    document.getElementById("stu-sem").value = String(s.semester);
    document.getElementById("student-modal-title").textContent = `Edit Student (${s.roll_no})`;
    document.querySelectorAll(".stu-auth-only").forEach((n) => n.classList.add("hidden"));
    openModal("student-modal");
  }

  document.getElementById("student-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    clearFieldErrors(form);
    const id = document.getElementById("stu-id").value;
    const isEdit = Boolean(id);

    const payload = {
      roll_no: document.getElementById("stu-roll-no").value.trim(),
      name: document.getElementById("stu-name").value.trim(),
      email: document.getElementById("stu-email").value.trim(),
      phone: document.getElementById("stu-phone").value.trim(),
      department_id: Number(document.getElementById("stu-dept").value),
      semester: Number(document.getElementById("stu-sem").value),
    };
    if (!isEdit) {
      const uname = document.getElementById("stu-username").value.trim();
      const pwd = document.getElementById("stu-password").value;
      if (uname) payload.username = uname;
      if (pwd) payload.password = pwd;
    }

    const clientErrors = validateStudentClient(payload, isEdit);
    if (Object.keys(clientErrors).length > 0) {
      applyFieldErrors(clientErrors, form);
      return;
    }

    try {
      const res = await request(isEdit ? `/api/v1/students/${id}` : "/api/v1/students", {
        method: isEdit ? "PUT" : "POST",
        body: payload,
      });
      showToast(res.message, "success");
      closeModal("student-modal");
      await Promise.all([loadStudents(), loadOverview()]);
    } catch (err) {
      applyFieldErrors(err.fields, form);
      showToast(err.message, "error");
    }
  });

  async function deleteStudent(s) {
    const ok = await confirmDialog(
      `Delete student ${s.name} (${s.roll_no})? This also removes their enrollments, attendance, and marks.`,
      "Delete Student"
    );
    if (!ok) return;
    try {
      const res = await request(`/api/v1/students/${s.id}`, { method: "DELETE" });
      showToast(res.message, "success");
      await Promise.all([loadStudents(), loadOverview()]);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // ---- FACULTY ----
  async function loadFaculty() {
    const q = document.getElementById("fac-search").value.trim();
    const dept = document.getElementById("fac-dept-filter").value;
    const [sort, order] = document.getElementById("fac-sort").value.split(":");
    const params = new URLSearchParams({
      page: String(state.facultyPage),
      per_page: "20",
      sort,
      order,
    });
    if (q) params.set("q", q);
    if (dept) params.set("department_id", dept);

    const data = await request(`/api/v1/faculty?${params.toString()}`);
    const tbody = document.getElementById("faculty-tbody");
    clearEl(tbody);

    if (data.items.length === 0) {
      tbody.appendChild(el("tr", null, el("td", { colspan: "5", className: "muted" }, "No faculty records found.")));
    } else {
      for (const f of data.items) {
        const actions = el(
          "div",
          { className: "btn-group" },
          el(
            "button",
            { type: "button", className: "btn btn-secondary btn-sm", onClick: () => openEditFaculty(f) },
            "Edit"
          ),
          el(
            "button",
            { type: "button", className: "btn btn-danger btn-sm", onClick: () => deleteFaculty(f) },
            "Delete"
          )
        );
        tbody.appendChild(
          el(
            "tr",
            null,
            el("td", null, f.employee_id),
            el("td", null, f.name),
            el("td", null, f.department_name || "-"),
            el("td", null, f.email),
            el("td", null, actions)
          )
        );
      }
    }

    renderPagination(
      document.getElementById("faculty-pagination"),
      data.page,
      data.pages,
      data.total,
      (nextPage) => {
        state.facultyPage = nextPage;
        loadFaculty().catch((e) => showToast(e.message, "error"));
      }
    );
  }

  document.getElementById("add-faculty-btn").addEventListener("click", () => {
    const form = document.getElementById("faculty-form");
    form.reset();
    clearFieldErrors(form);
    document.getElementById("fac-id").value = "";
    document.getElementById("faculty-modal-title").textContent = "Add Faculty";
    document.querySelectorAll(".fac-auth-only").forEach((n) => n.classList.remove("hidden"));
    openModal("faculty-modal");
  });

  function openEditFaculty(f) {
    const form = document.getElementById("faculty-form");
    clearFieldErrors(form);
    document.getElementById("fac-id").value = String(f.id);
    document.getElementById("fac-emp-id").value = f.employee_id;
    document.getElementById("fac-name").value = f.name;
    document.getElementById("fac-email").value = f.email;
    document.getElementById("fac-dept").value = String(f.department_id);
    document.getElementById("faculty-modal-title").textContent = `Edit Faculty (${f.employee_id})`;
    document.querySelectorAll(".fac-auth-only").forEach((n) => n.classList.add("hidden"));
    openModal("faculty-modal");
  }

  document.getElementById("faculty-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    clearFieldErrors(form);
    const id = document.getElementById("fac-id").value;
    const isEdit = Boolean(id);

    const payload = {
      employee_id: document.getElementById("fac-emp-id").value.trim(),
      name: document.getElementById("fac-name").value.trim(),
      email: document.getElementById("fac-email").value.trim(),
      department_id: Number(document.getElementById("fac-dept").value),
    };
    if (!isEdit) {
      const uname = document.getElementById("fac-username").value.trim();
      const pwd = document.getElementById("fac-password").value;
      if (uname) payload.username = uname;
      if (pwd) payload.password = pwd;
    }

    try {
      const res = await request(isEdit ? `/api/v1/faculty/${id}` : "/api/v1/faculty", {
        method: isEdit ? "PUT" : "POST",
        body: payload,
      });
      showToast(res.message, "success");
      closeModal("faculty-modal");
      await Promise.all([loadLookups(), loadFaculty(), loadOverview()]);
    } catch (err) {
      applyFieldErrors(err.fields, form);
      showToast(err.message, "error");
    }
  });

  async function deleteFaculty(f) {
    const ok = await confirmDialog(`Delete faculty member ${f.name} (${f.employee_id})?`, "Delete Faculty");
    if (!ok) return;
    try {
      const res = await request(`/api/v1/faculty/${f.id}`, { method: "DELETE" });
      showToast(res.message, "success");
      await Promise.all([loadLookups(), loadFaculty(), loadOverview()]);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // ---- COURSES ----
  async function loadCourses() {
    const q = document.getElementById("crs-search").value.trim();
    const dept = document.getElementById("crs-dept-filter").value;
    const sem = document.getElementById("crs-sem-filter").value;
    const [sort, order] = document.getElementById("crs-sort").value.split(":");
    const params = new URLSearchParams({
      page: String(state.coursesPage),
      per_page: "20",
      sort,
      order,
    });
    if (q) params.set("q", q);
    if (dept) params.set("department_id", dept);
    if (sem) params.set("semester", sem);

    const data = await request(`/api/v1/courses?${params.toString()}`);
    const tbody = document.getElementById("courses-tbody");
    clearEl(tbody);

    if (data.items.length === 0) {
      tbody.appendChild(el("tr", null, el("td", { colspan: "7", className: "muted" }, "No courses found.")));
    } else {
      for (const c of data.items) {
        const actions = el(
          "div",
          { className: "btn-group" },
          el(
            "button",
            { type: "button", className: "btn btn-secondary btn-sm", onClick: () => openEditCourse(c) },
            "Edit"
          ),
          el(
            "button",
            { type: "button", className: "btn btn-danger btn-sm", onClick: () => deleteCourse(c) },
            "Delete"
          )
        );
        tbody.appendChild(
          el(
            "tr",
            null,
            el("td", null, c.code),
            el("td", null, c.name),
            el("td", null, `Sem ${c.semester}`),
            el("td", null, String(c.credits)),
            el("td", null, c.faculty_name || "-"),
            el("td", null, String(c.enrolled_count)),
            el("td", null, actions)
          )
        );
      }
    }

    renderPagination(
      document.getElementById("courses-pagination"),
      data.page,
      data.pages,
      data.total,
      (nextPage) => {
        state.coursesPage = nextPage;
        loadCourses().catch((e) => showToast(e.message, "error"));
      }
    );
  }

  document.getElementById("add-course-btn").addEventListener("click", () => {
    const form = document.getElementById("course-form");
    form.reset();
    clearFieldErrors(form);
    document.getElementById("crs-id").value = "";
    document.getElementById("course-modal-title").textContent = "Add Course";
    openModal("course-modal");
  });

  function openEditCourse(c) {
    const form = document.getElementById("course-form");
    clearFieldErrors(form);
    document.getElementById("crs-id").value = String(c.id);
    document.getElementById("crs-code").value = c.code;
    document.getElementById("crs-name").value = c.name;
    document.getElementById("crs-credits").value = String(c.credits);
    document.getElementById("crs-sem").value = String(c.semester);
    document.getElementById("crs-faculty").value = String(c.faculty_id);
    document.getElementById("course-modal-title").textContent = `Edit Course (${c.code})`;
    openModal("course-modal");
  }

  document.getElementById("course-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    clearFieldErrors(form);
    const id = document.getElementById("crs-id").value;
    const isEdit = Boolean(id);
    const payload = {
      code: document.getElementById("crs-code").value.trim(),
      name: document.getElementById("crs-name").value.trim(),
      credits: Number(document.getElementById("crs-credits").value),
      semester: Number(document.getElementById("crs-sem").value),
      faculty_id: Number(document.getElementById("crs-faculty").value),
    };

    try {
      const res = await request(isEdit ? `/api/v1/courses/${id}` : "/api/v1/courses", {
        method: isEdit ? "PUT" : "POST",
        body: payload,
      });
      showToast(res.message, "success");
      closeModal("course-modal");
      await Promise.all([loadLookups(), loadCourses(), loadOverview()]);
    } catch (err) {
      applyFieldErrors(err.fields, form);
      showToast(err.message, "error");
    }
  });

  async function deleteCourse(c) {
    const ok = await confirmDialog(`Delete course ${c.code} - ${c.name}?`, "Delete Course");
    if (!ok) return;
    try {
      const res = await request(`/api/v1/courses/${c.id}`, { method: "DELETE" });
      showToast(res.message, "success");
      await Promise.all([loadLookups(), loadCourses(), loadOverview()]);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // ---- ENROLLMENTS & REPORTS ----
  let allStudentOptionsLoaded = false;
  async function ensureStudentDropdowns() {
    if (allStudentOptionsLoaded) return;
    const first = await request("/api/v1/students?page=1&per_page=100");
    let list = [...first.items];
    const reqs = [];
    for (let p = 2; p <= first.pages; p++) {
      reqs.push(request(`/api/v1/students?page=${p}&per_page=100`));
    }
    const rest = await Promise.all(reqs);
    for (const r of rest) list = list.concat(r.items);

    populateSelect(
      document.getElementById("enr-student-select"),
      list,
      "id",
      (s) => `${s.roll_no} - ${s.name} (${s.department_name} Sem ${s.semester})`,
      null
    );
    populateSelect(
      document.getElementById("rep-student-select"),
      list,
      "id",
      (s) => `${s.roll_no} - ${s.name} (${s.department_name} Sem ${s.semester})`,
      null
    );
    allStudentOptionsLoaded = true;
  }

  async function loadEnrollments() {
    const courseId = document.getElementById("enr-course-select").value;
    if (!courseId) return;
    const data = await request(
      `/api/v1/courses/${courseId}/enrollments?page=${state.enrollmentsPage}&per_page=20`
    );
    const tbody = document.getElementById("enrollments-tbody");
    clearEl(tbody);

    if (data.items.length === 0) {
      tbody.appendChild(
        el("tr", null, el("td", { colspan: "5", className: "muted" }, "No students enrolled in this course."))
      );
    } else {
      for (const item of data.items) {
        tbody.appendChild(
          el(
            "tr",
            null,
            el("td", null, item.roll_no),
            el("td", null, item.name),
            el("td", null, item.department_name || "-"),
            el("td", null, String(item.semester)),
            el(
              "td",
              null,
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-danger btn-sm",
                  onClick: () => unenrollStudent(courseId, item),
                },
                "Remove"
              )
            )
          )
        );
      }
    }

    renderPagination(
      document.getElementById("enrollments-pagination"),
      data.page,
      data.pages,
      data.total,
      (nextPage) => {
        state.enrollmentsPage = nextPage;
        loadEnrollments().catch((e) => showToast(e.message, "error"));
      }
    );
  }

  async function unenrollStudent(courseId, item) {
    const ok = await confirmDialog(`Remove ${item.roll_no} from this course?`, "Remove Enrollment");
    if (!ok) return;
    try {
      const res = await request(`/api/v1/courses/${courseId}/enrollments/${item.enrollment_id}`, {
        method: "DELETE",
      });
      showToast(res.message, "success");
      await Promise.all([loadEnrollments(), loadOverview()]);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("enr-course-select").addEventListener("change", () => {
    state.enrollmentsPage = 1;
    loadEnrollments().catch((e) => showToast(e.message, "error"));
  });

  document.getElementById("enroll-student-btn").addEventListener("click", async () => {
    const courseId = document.getElementById("enr-course-select").value;
    const studentId = Number(document.getElementById("enr-student-select").value);
    if (!courseId || !studentId) return;
    try {
      const res = await request(`/api/v1/courses/${courseId}/enrollments`, {
        method: "POST",
        body: { student_id: studentId },
      });
      showToast(res.message, "success");
      await Promise.all([loadEnrollments(), loadOverview()]);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  async function loadSelectedStudentReport(studentIdOverride) {
    await ensureStudentDropdowns();
    const select = document.getElementById("rep-student-select");
    if (studentIdOverride) select.value = String(studentIdOverride);
    const sid = select.value;
    if (!sid) return;
    const data = await request(`/api/v1/reports/student/${sid}`);
    renderReportCard(document.getElementById("admin-report-container"), data);
  }

  function jumpToStudentReport(studentId) {
    document.querySelector('.nav-link[data-tab="reports"]').click();
    loadSelectedStudentReport(studentId).catch((e) => showToast(e.message, "error"));
  }

  document.getElementById("load-student-report-btn").addEventListener("click", () => {
    loadSelectedStudentReport().catch((e) => showToast(e.message, "error"));
  });

  document.getElementById("admin-print-report-btn").addEventListener("click", () => window.print());

  // Filters & search listeners
  const triggerStudentSearch = debounce(() => {
    state.studentsPage = 1;
    loadStudents().catch((e) => showToast(e.message, "error"));
  });
  document.getElementById("stu-search").addEventListener("input", triggerStudentSearch);
  ["stu-dept-filter", "stu-sem-filter", "stu-course-filter", "stu-sort"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => {
      state.studentsPage = 1;
      loadStudents().catch((e) => showToast(e.message, "error"));
    });
  });

  const triggerFacultySearch = debounce(() => {
    state.facultyPage = 1;
    loadFaculty().catch((e) => showToast(e.message, "error"));
  });
  document.getElementById("fac-search").addEventListener("input", triggerFacultySearch);
  ["fac-dept-filter", "fac-sort"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => {
      state.facultyPage = 1;
      loadFaculty().catch((e) => showToast(e.message, "error"));
    });
  });

  const triggerCourseSearch = debounce(() => {
    state.coursesPage = 1;
    loadCourses().catch((e) => showToast(e.message, "error"));
  });
  document.getElementById("crs-search").addEventListener("input", triggerCourseSearch);
  ["crs-dept-filter", "crs-sem-filter", "crs-sort"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => {
      state.coursesPage = 1;
      loadCourses().catch((e) => showToast(e.message, "error"));
    });
  });

  initShellNavigation((tab) => {
    if (tab === "overview") loadOverview().catch((e) => showToast(e.message, "error"));
    if (tab === "students") loadStudents().catch((e) => showToast(e.message, "error"));
    if (tab === "faculty") loadFaculty().catch((e) => showToast(e.message, "error"));
    if (tab === "courses") loadCourses().catch((e) => showToast(e.message, "error"));
    if (tab === "enrollments") {
      ensureStudentDropdowns()
        .then(loadEnrollments)
        .catch((e) => showToast(e.message, "error"));
    }
    if (tab === "reports") {
      loadSelectedStudentReport().catch((e) => showToast(e.message, "error"));
    }
  });

  // Initial load
  loadLookups()
    .then(loadOverview)
    .catch((err) => showToast(err.message, "error"));
})();
