"""SQLAlchemy 2.x ORM models in 3NF with explicit constraints and indexes."""

from __future__ import annotations

from datetime import date as dt_date

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


class Department(db.Model):
    """Academic department (e.g., CSE, CSE-AI, ECE, ME, CE)."""

    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)

    students: Mapped[list[Student]] = relationship(
        back_populates="department",
        passive_deletes=True,
    )
    faculty_members: Mapped[list[Faculty]] = relationship(
        back_populates="department",
        passive_deletes=True,
    )

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name}


class Student(db.Model):
    """Enrolled student record."""

    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint("semester >= 1 AND semester <= 8", name="ck_students_semester_range"),
        Index("ix_students_department_id", "department_id"),
        Index("ix_students_name_dept_sem", "name", "department_id", "semester"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    roll_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", name="fk_students_department_id", ondelete="RESTRICT"),
        nullable=False,
    )
    semester: Mapped[int] = mapped_column(Integer, nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)

    department: Mapped[Department] = relationship(back_populates="students")
    user: Mapped[User | None] = relationship(
        back_populates="student",
        uselist=False,
        passive_deletes=True,
    )
    enrollments: Mapped[list[Enrollment]] = relationship(
        back_populates="student",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "roll_no": self.roll_no,
            "name": self.name,
            "email": self.email,
            "department_id": self.department_id,
            "department_name": self.department.name if self.department else None,
            "semester": self.semester,
            "phone": self.phone,
        }


class Faculty(db.Model):
    """Faculty / teacher record."""

    __tablename__ = "faculty"
    __table_args__ = (
        Index("ix_faculty_department_id", "department_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", name="fk_faculty_department_id", ondelete="RESTRICT"),
        nullable=False,
    )

    department: Mapped[Department] = relationship(back_populates="faculty_members")
    user: Mapped[User | None] = relationship(
        back_populates="faculty",
        uselist=False,
        passive_deletes=True,
    )
    courses: Mapped[list[Course]] = relationship(
        back_populates="faculty",
        passive_deletes=True,
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "employee_id": self.employee_id,
            "name": self.name,
            "email": self.email,
            "department_id": self.department_id,
            "department_name": self.department.name if self.department else None,
        }


class User(db.Model):
    """Authentication account linked strictly to its role entity."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'teacher', 'student')", name="ck_users_role"),
        CheckConstraint(
            "(role = 'admin' AND student_id IS NULL AND faculty_id IS NULL) OR "
            "(role = 'teacher' AND student_id IS NULL AND faculty_id IS NOT NULL) OR "
            "(role = 'student' AND student_id IS NOT NULL AND faculty_id IS NULL)",
            name="ck_users_role_entity",
        ),
        Index("ix_users_student_id", "student_id"),
        Index("ix_users_faculty_id", "faculty_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", name="fk_users_student_id", ondelete="CASCADE"),
        unique=True,
        nullable=True,
    )
    faculty_id: Mapped[int | None] = mapped_column(
        ForeignKey("faculty.id", name="fk_users_faculty_id", ondelete="CASCADE"),
        unique=True,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")

    student: Mapped[Student | None] = relationship(back_populates="user")
    faculty: Mapped[Faculty | None] = relationship(back_populates="user")

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password, method="scrypt")

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "role": self.role,
            "student_id": self.student_id,
            "faculty_id": self.faculty_id,
            "is_active": self.is_active,
        }


class Course(db.Model):
    """Academic course assigned to a faculty member."""

    __tablename__ = "courses"
    __table_args__ = (
        CheckConstraint("credits > 0", name="ck_courses_credits_positive"),
        CheckConstraint("semester >= 1 AND semester <= 8", name="ck_courses_semester_range"),
        Index("ix_courses_faculty_id", "faculty_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    semester: Mapped[int] = mapped_column(Integer, nullable=False)
    faculty_id: Mapped[int] = mapped_column(
        ForeignKey("faculty.id", name="fk_courses_faculty_id", ondelete="RESTRICT"),
        nullable=False,
    )

    faculty: Mapped[Faculty] = relationship(back_populates="courses")
    enrollments: Mapped[list[Enrollment]] = relationship(
        back_populates="course",
        passive_deletes=True,
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "credits": self.credits,
            "semester": self.semester,
            "faculty_id": self.faculty_id,
            "faculty_name": self.faculty.name if self.faculty else None,
            "department_name": (
                self.faculty.department.name
                if self.faculty and self.faculty.department
                else None
            ),
        }


class Enrollment(db.Model):
    """Student-to-course enrollment junction table."""

    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "course_id", name="uq_enrollments_student_course"),
        Index("ix_enrollments_student_id", "student_id"),
        Index("ix_enrollments_course_id", "course_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", name="fk_enrollments_student_id", ondelete="CASCADE"),
        nullable=False,
    )
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", name="fk_enrollments_course_id", ondelete="RESTRICT"),
        nullable=False,
    )

    student: Mapped[Student] = relationship(back_populates="enrollments")
    course: Mapped[Course] = relationship(back_populates="enrollments")
    attendance_records: Mapped[list[Attendance]] = relationship(
        back_populates="enrollment",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    marks: Mapped[list[Mark]] = relationship(
        back_populates="enrollment",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "student_id": self.student_id,
            "course_id": self.course_id,
            "student_name": self.student.name if self.student else None,
            "student_roll_no": self.student.roll_no if self.student else None,
            "course_code": self.course.code if self.course else None,
            "course_name": self.course.name if self.course else None,
        }


class Attendance(db.Model):
    """Daily attendance status for an enrollment."""

    __tablename__ = "attendance"
    __table_args__ = (
        CheckConstraint("status IN ('Present', 'Absent')", name="ck_attendance_status"),
        UniqueConstraint("enrollment_id", "date", name="uq_attendance_enrollment_date"),
        Index("ix_attendance_enrollment_id", "enrollment_id"),
        Index("ix_attendance_enrollment_date", "enrollment_id", "date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("enrollments.id", name="fk_attendance_enrollment_id", ondelete="CASCADE"),
        nullable=False,
    )
    date: Mapped[dt_date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)

    enrollment: Mapped[Enrollment] = relationship(back_populates="attendance_records")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "enrollment_id": self.enrollment_id,
            "date": self.date.isoformat(),
            "status": self.status,
        }


class Mark(db.Model):
    """Assessment marks for an enrollment."""

    __tablename__ = "marks"
    __table_args__ = (
        CheckConstraint("max_marks > 0", name="ck_marks_max_positive"),
        CheckConstraint("obtained >= 0 AND obtained <= max_marks", name="ck_marks_obtained_range"),
        UniqueConstraint("enrollment_id", "assessment", name="uq_marks_enrollment_assessment"),
        Index("ix_marks_enrollment_id", "enrollment_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("enrollments.id", name="fk_marks_enrollment_id", ondelete="CASCADE"),
        nullable=False,
    )
    assessment: Mapped[str] = mapped_column(String(50), nullable=False)
    max_marks: Mapped[float] = mapped_column(Float, nullable=False)
    obtained: Mapped[float] = mapped_column(Float, nullable=False)

    enrollment: Mapped[Enrollment] = relationship(back_populates="marks")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "enrollment_id": self.enrollment_id,
            "assessment": self.assessment,
            "max_marks": self.max_marks,
            "obtained": self.obtained,
        }
