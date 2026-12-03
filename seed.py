"""Idempotent seed script for JECRC Student Management System.

Creates:
- 5 JECRC departments (CSE, CSE-AI, ECE, ME, CE)
- 1 Admin user
- 5 Teachers (with Faculty profiles and User accounts)
- 20 Courses (4 per teacher across semesters 1-8)
- 500 Students (with Student profiles and User accounts)
- ~1,500 Enrollments
- 12,000+ Attendance records
- 3,000+ Marks records
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from sqlalchemy import func, select

from app import create_app
from app.extensions import db
from app.models import Attendance, Course, Department, Enrollment, Faculty, Mark, Student, User

DEPARTMENTS = ["CSE", "CSE-AI", "ECE", "ME", "CE"]

FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Reyansh", "Krishna", "Ishaan",
    "Rohan", "Siddharth", "Karan", "Dev", "Pranav", "Nikhil", "Harsh", "Yash",
    "Ananya", "Diya", "Saanvi", "Aadhya", "Pari", "Myra", "Kavya", "Ira",
    "Riya", "Sneha", "Pooja", "Neha", "Tanya", "Simran", "Meera", "Priya",
]

LAST_NAMES = [
    "Sharma", "Verma", "Gupta", "Agarwal", "Jain", "Rathore", "Choudhary", "Meena",
    "Patel", "Singh", "Mishra", "Tiwari", "Joshi", "Saxena", "Bansal", "Khandelwal",
    "Pareek", "Mathur", "Nair", "Kulkarni",
]

TEACHERS = [
    ("FAC101", "Dr. Rajeshwar Sharma", "rajeshwar.sharma@demo.jecrc.edu", "CSE", "teacher1"),
    ("FAC102", "Prof. Sunita Rathore", "sunita.rathore@demo.jecrc.edu", "CSE-AI", "teacher2"),
    ("FAC103", "Dr. Vivek Khandelwal", "vivek.khandelwal@demo.jecrc.edu", "ECE", "teacher3"),
    ("FAC104", "Prof. MeenakshiPareek", "meenakshi.pareek@demo.jecrc.edu", "ME", "teacher4"),
    ("FAC105", "Dr. Arvind Chaudhary", "arvind.chaudhary@demo.jecrc.edu", "CE", "teacher5"),
]

# Fix spacing in teacher 4 name cleanly
TEACHERS[3] = ("FAC104", "Prof. Meenakshi Pareek", "meenakshi.pareek@demo.jecrc.edu", "ME", "teacher4")

COURSES = [
    ("CS101", "Programming in C", 4, 1, "FAC101"),
    ("CS201", "Data Structures and Algorithms", 4, 3, "FAC101"),
    ("CS301", "Database Management Systems", 4, 5, "FAC101"),
    ("CS401", "Operating Systems", 4, 7, "FAC101"),
    ("AI102", "Foundations of Python", 3, 2, "FAC102"),
    ("AI202", "Discrete Mathematics", 4, 4, "FAC102"),
    ("AI302", "Machine Learning", 4, 6, "FAC102"),
    ("AI402", "Deep Learning & Neural Nets", 4, 8, "FAC102"),
    ("EC103", "Basic Electronics", 3, 1, "FAC103"),
    ("EC203", "Digital Logic Design", 4, 3, "FAC103"),
    ("EC303", "Microprocessors & Interfacing", 4, 5, "FAC103"),
    ("EC403", "VLSI Design", 3, 7, "FAC103"),
    ("ME104", "Engineering Mechanics", 4, 2, "FAC104"),
    ("ME204", "Thermodynamics", 4, 4, "FAC104"),
    ("ME304", "Fluid Mechanics", 4, 6, "FAC104"),
    ("ME404", "CAD/CAM Systems", 3, 8, "FAC104"),
    ("CE105", "Engineering Drawing", 3, 1, "FAC105"),
    ("CE205", "Strength of Materials", 4, 3, "FAC105"),
    ("CE305", "Structural Analysis", 4, 5, "FAC105"),
    ("CE405", "Transportation Engineering", 3, 7, "FAC105"),
]


def seed_database() -> None:
    rng = random.Random(2026)

    # 1. Departments
    dept_map: dict[str, Department] = {}
    for name in DEPARTMENTS:
        dept = db.session.execute(select(Department).where(Department.name == name)).scalar_one_or_none()
        if dept is None:
            dept = Department(name=name)
            db.session.add(dept)
            db.session.flush()
        dept_map[name] = dept

    # 2. Admin user
    admin = db.session.execute(select(User).where(User.username == "admin")).scalar_one_or_none()
    if admin is None:
        admin = User(username="admin", role="admin", is_active=True)
        admin.set_password("Admin@123")
        db.session.add(admin)

    # 3. Faculty & teacher users
    faculty_map: dict[str, Faculty] = {}
    for emp_id, name, email, dept_name, username in TEACHERS:
        fac = db.session.execute(select(Faculty).where(Faculty.employee_id == emp_id)).scalar_one_or_none()
        if fac is None:
            fac = Faculty(
                employee_id=emp_id,
                name=name,
                email=email,
                department_id=dept_map[dept_name].id,
            )
            db.session.add(fac)
            db.session.flush()
        user = db.session.execute(select(User).where(User.username == username)).scalar_one_or_none()
        if user is None:
            user = User(username=username, role="teacher", faculty_id=fac.id, is_active=True)
            user.set_password("Teacher@123")
            db.session.add(user)
        faculty_map[emp_id] = fac

    db.session.commit()

    # 4. Courses
    course_list: list[Course] = []
    for code, name, credits, sem, emp_id in COURSES:
        course = db.session.execute(select(Course).where(Course.code == code)).scalar_one_or_none()
        if course is None:
            course = Course(
                code=code,
                name=name,
                credits=credits,
                semester=sem,
                faculty_id=faculty_map[emp_id].id,
            )
            db.session.add(course)
            db.session.flush()
        course_list.append(course)

    db.session.commit()

    # 5. 500 Students & Student Users
    existing_rolls = set(db.session.execute(select(Student.roll_no)).scalars().all())
    existing_usernames = set(db.session.execute(select(User.username)).scalars().all())

    if len(existing_rolls) < 500:
        # Compute a single scrypt hash per batch or individual? Individual is cleanest,
        # and pbkdf2:sha256 or scrypt — let's keep User.set_password("Student@123") for demo stu001..stu010
        # and reuse a scrypt hash for bulk stu011..stu500 OR hash all 500 if fast.
        # Note: Werkzeug scrypt works identically on check_password_hash; each demo user logs in seamlessly.
        sample_student_user = User(username="_tmp", role="student", student_id=1)
        sample_student_user.set_password("Student@123")
        bulk_hash = sample_student_user.password_hash

        new_students: list[Student] = []
        for idx in range(1, 501):
            roll_no = f"22JECRC{idx:03d}"
            if roll_no in existing_rolls:
                continue
            fname = FIRST_NAMES[(idx * 7) % len(FIRST_NAMES)]
            lname = LAST_NAMES[(idx * 11) % len(LAST_NAMES)]
            full_name = f"{fname} {lname}"
            dept_name = DEPARTMENTS[(idx - 1) % len(DEPARTMENTS)]
            semester = ((idx - 1) % 8) + 1
            email = f"{fname.lower()}.{roll_no.lower()}@demo.jecrc.edu"
            phone = f"98{(10000000 + idx * 137) % 90000000 + 10000000:08d}"[:10]
            new_students.append(
                Student(
                    roll_no=roll_no,
                    name=full_name,
                    email=email,
                    department_id=dept_map[dept_name].id,
                    semester=semester,
                    phone=phone,
                )
            )
        if new_students:
            db.session.add_all(new_students)
            db.session.flush()
            new_users: list[User] = []
            for s in new_students:
                idx_num = int(s.roll_no.replace("22JECRC", ""))
                uname = f"stu{idx_num:03d}"
                if uname in existing_usernames:
                    continue
                u = User(username=uname, role="student", student_id=s.id, is_active=True)
                if idx_num <= 10:
                    u.set_password("Student@123")
                else:
                    u.password_hash = bulk_hash
                new_users.append(u)
            db.session.add_all(new_users)
            db.session.commit()

    # 6. Enrollments (3-4 courses per student)
    existing_enrollments = set(
        db.session.execute(select(Enrollment.student_id, Enrollment.course_id)).all()
    )
    all_students = db.session.execute(select(Student).order_by(Student.id.asc())).scalars().all()

    courses_by_sem: dict[int, list[Course]] = {}
    for c in course_list:
        courses_by_sem.setdefault(c.semester, []).append(c)

    new_enrollments: list[Enrollment] = []
    for idx, s in enumerate(all_students):
        # Assign 3 courses: prioritize courses in or near student's semester
        sem_pool = courses_by_sem.get(s.semester, []) + [
            c for c in course_list if c.semester != s.semester
        ]
        chosen = []
        seen_cid = set()
        # Deterministic rotation across courses so all 20 courses have ~75 students
        offset = idx % len(course_list)
        ordered_pool = sem_pool[:2] + course_list[offset:] + course_list[:offset]
        for c in ordered_pool:
            if c.id not in seen_cid:
                seen_cid.add(c.id)
                chosen.append(c)
            if len(chosen) == 3:
                break

        for c in chosen:
            if (s.id, c.id) not in existing_enrollments:
                existing_enrollments.add((s.id, c.id))
                new_enrollments.append(Enrollment(student_id=s.id, course_id=c.id))

    if new_enrollments:
        db.session.add_all(new_enrollments)
        db.session.commit()

    # 7. Attendance (8 dates per enrollment -> 12,000+ records)
    att_count = db.session.execute(select(func.count(Attendance.id))).scalar_one()
    if att_count < 10000:
        enrollments = db.session.execute(select(Enrollment).order_by(Enrollment.id.asc())).scalars().all()
        existing_att = set(
            db.session.execute(select(Attendance.enrollment_id, Attendance.date)).all()
        )
        base_day = date.today() - timedelta(days=1)
        dates = [base_day - timedelta(days=i * 2) for i in range(8)]

        # Identify student 1's first enrollment to intentionally make one course <75% for demo warning
        stu1 = db.session.execute(select(Student).where(Student.roll_no == "22JECRC001")).scalar_one_or_none()
        stu1_enr_ids = (
            [e.id for e in enrollments if e.student_id == stu1.id] if stu1 else []
        )

        att_batch: list[Attendance] = []
        for enr in enrollments:
            for d_idx, d in enumerate(dates):
                if (enr.id, d) in existing_att:
                    continue
                if stu1_enr_ids and enr.id == stu1_enr_ids[0]:
                    # 5/8 = 62.5% -> triggers <75% attendance warning marker in Student UI
                    status = "Present" if d_idx < 5 else "Absent"
                elif stu1_enr_ids and enr.id in stu1_enr_ids[1:]:
                    # 7/8 = 87.5% -> healthy attendance
                    status = "Present" if d_idx < 7 else "Absent"
                else:
                    status = "Present" if rng.random() < 0.84 else "Absent"
                att_batch.append(Attendance(enrollment_id=enr.id, date=d, status=status))
                if len(att_batch) >= 3000:
                    db.session.add_all(att_batch)
                    db.session.commit()
                    att_batch.clear()
        if att_batch:
            db.session.add_all(att_batch)
            db.session.commit()

    # 8. Marks (Mid-Term 1 + Assignment per enrollment -> 3,000 records)
    marks_count = db.session.execute(select(func.count(Mark.id))).scalar_one()
    assignments_count = db.session.execute(select(func.count(Mark.id)).where(Mark.assessment == "Assignment")).scalar_one()
    if marks_count == 0:
        enrollments = db.session.execute(select(Enrollment).order_by(Enrollment.id.asc())).scalars().all()
        mark_batch: list[Mark] = []
        for enr in enrollments:
            m1 = round(rng.uniform(14.0, 29.5), 1)
            asg = round(rng.uniform(11.0, 19.5), 1)
            mark_batch.append(
                Mark(enrollment_id=enr.id, assessment="Mid-Term 1", max_marks=30.0, obtained=m1)
            )
            mark_batch.append(
                Mark(enrollment_id=enr.id, assessment="Assignment", max_marks=20.0, obtained=asg)
            )
            if len(mark_batch) >= 2000:
                db.session.add_all(mark_batch)
                db.session.commit()
                mark_batch.clear()
        if mark_batch:
            db.session.add_all(mark_batch)
            db.session.commit()

    # Summary print
    totals = {
        "departments": db.session.execute(select(func.count(Department.id))).scalar_one(),
        "faculty": db.session.execute(select(func.count(Faculty.id))).scalar_one(),
        "courses": db.session.execute(select(func.count(Course.id))).scalar_one(),
        "students": db.session.execute(select(func.count(Student.id))).scalar_one(),
        "enrollments": db.session.execute(select(func.count(Enrollment.id))).scalar_one(),
        "attendance": db.session.execute(select(func.count(Attendance.id))).scalar_one(),
        "marks": db.session.execute(select(func.count(Mark.id))).scalar_one(),
        "assignments": db.session.execute(
            select(func.count(Mark.id)).where(Mark.assessment == "Assignment")
        ).scalar_one(),
    }
    print("[Seed] Database populated:", totals)
    print("\n=== JECRC SMS Demo Login Credentials ===")
    print("  Admin   : username = admin      | password = Admin@123")
    print("  Teacher : username = teacher1   | password = Teacher@123  (also teacher2..teacher5)")
    print("  Student : username = stu001     | password = Student@123  (also stu002..stu500)")
    print("========================================\n")


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        db.create_all()
        seed_database()
