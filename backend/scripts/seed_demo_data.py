#!/usr/bin/env python3
"""
Seed realistic, full-stack demo data for Iqra SMS across Standards 1-10.

Populates:
  - Default branch & academic years (2026-27 active, 2027-28 draft)
  - Classes for Standards 1 through 10 (Division A)
  - Demo accounts matching the Login role tabs (admin, teacher, parent)
  - 30 students (3 per standard across Std 1-10) + active enrollments
  - Subjects, Exams (Unit Test 1, Half-Yearly, Annual), and Marks
  - Recent 7-day Attendance records across all 10 standards
  - Fee Heads, Fee Structures, Student Fees, and Payments (paid / partial / due)
  - Published Homework assignments and Academic Calendar events
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import inspect, text

from app.core.database import Base, SessionLocal, engine
from app.core.security import get_password_hash
from app.models.base_models import (
    AcademicCalendar,
    AcademicYear,
    Attendance,
    Branch,
    CalendarEventTypeEnum,
    Class,
    Enrollment,
    EnrollmentStatusEnum,
    Exam,
    FeeHead,
    FeePayment,
    FeeStructure,
    GenderEnum,
    Homework,
    HomeworkCompletion,
    Mark,
    NotificationLog,
    Student,
    StudentFee,
    StudentStatusEnum,
    Subject,
    TeacherClassAssignment,
    User,
)
from app.services import fee_service

ADMIN_PASSWORD = os.getenv("DEMO_ADMIN_PASSWORD", "DemoAdmin@2026")
TEACHER_PASSWORD = os.getenv("DEMO_TEACHER_PASSWORD", "DemoTeacher@2026")
PARENT_PASSWORD = os.getenv("DEMO_PARENT_PASSWORD", "DemoParent@2026")

STUDENT_NAMES = [
    ("Aarav Patel", "આરવ પટેલ", GenderEnum.M, "Ramesh Patel", "Sunita Patel"),
    ("Zoya Sheikh", "ઝોયા શેખ", GenderEnum.F, "Imran Sheikh", "Fatima Sheikh"),
    ("Diya Sharma", "દિયા શર્મા", GenderEnum.F, "Vikram Sharma", "Priya Sharma"),
    ("Kabir Ansari", "કબીર અન્સારી", GenderEnum.M, "Salim Ansari", "Noor Ansari"),
    ("Riya Modi", "રિયા મોદી", GenderEnum.F, "Ajay Modi", "Kavita Modi"),
    ("Vivaan Desai", "વિવાન દેસાઈ", GenderEnum.M, "Kiran Desai", "Meena Desai"),
    ("Ananya Joshi", "અનન્યા જોશી", GenderEnum.F, "Harish Joshi", "Rekha Joshi"),
    ("Rehan Khan", "રેહાન ખાન", GenderEnum.M, "Tariq Khan", "Sana Khan"),
    ("Mahi Parmar", "માહી પરમાર", GenderEnum.F, "Nilesh Parmar", "Heena Parmar"),
    ("Yug Trivedi", "યુગ ત્રિવેદી", GenderEnum.M, "Chetan Trivedi", "Bhavna Trivedi"),
    ("Aisha Memon", "આયેશા મેમણ", GenderEnum.F, "Farhan Memon", "Rubina Memon"),
    ("Kunal Solanki", "કુણાલ સોલંકી", GenderEnum.M, "Bharat Solanki", "Geeta Solanki"),
    ("Naira Chauhan", "નાયરા ચૌહાણ", GenderEnum.F, "Mahesh Chauhan", "Jagruti Chauhan"),
    ("Devansh Pandya", "દેવાંશ પંડ્યા", GenderEnum.M, "Suresh Pandya", "Komal Pandya"),
    ("Sara Mansuri", "સારા મન્સૂરી", GenderEnum.F, "Iqbal Mansuri", "Nazma Mansuri"),
    ("Arjun Rathod", "અર્જુન રાઠોડ", GenderEnum.M, "Prakash Rathod", "Sejal Rathod"),
    ("Inaya Saiyed", "ઇનાયા સૈયદ", GenderEnum.F, "Javed Saiyed", "Shabnam Saiyed"),
    ("Krish Prajapati", "ક્રિશ પ્રજાપતિ", GenderEnum.M, "Dinesh Prajapati", "Usha Prajapati"),
    ("Meera Dave", "મીરા દવે", GenderEnum.F, "Paresh Dave", "Nisha Dave"),
    ("Zaid Shaikh", "ઝૈદ શેખ", GenderEnum.M, "Asif Shaikh", "Nasreen Shaikh"),
    ("Tanya Thakor", "તાન્યા ઠાકોર", GenderEnum.F, "Raju Thakor", "Kiran Thakor"),
    ("Harshil Mehta", "હર્ષિલ મહેતા", GenderEnum.M, "Vipul Mehta", "Priti Mehta"),
    ("Amina Qureshi", "અમીના કુરેશી", GenderEnum.F, "Rafiq Qureshi", "Shazia Qureshi"),
    ("Rohan Gohil", "રોહન ગોહિલ", GenderEnum.M, "Kishore Gohil", "Alka Gohil"),
    ("Prisha Patel", "પ્રિશા પટેલ", GenderEnum.F, "Manoj Patel", "Sonal Patel"),
    ("Ayaan Malek", "અયાન મલેક", GenderEnum.M, "Sohail Malek", "Farida Malek"),
    ("Kavya Bhatt", "કાવ્યા ભટ્ટ", GenderEnum.F, "Nitin Bhatt", "Dipti Bhatt"),
    ("Om Barot", "ઓમ બારોટ", GenderEnum.M, "Kamlesh Barot", "Hetal Barot"),
    ("Hiba Pathan", "હિબા પઠાણ", GenderEnum.F, "Irshad Pathan", "parveen Pathan"),
    ("Dhruv Panchal", "ધ્રુવ પંચાલ", GenderEnum.M, "Mukesh Panchal", "Rina Panchal"),
]


def reset_database() -> None:
    if not inspect(engine).has_table("users"):
        Base.metadata.create_all(bind=engine)
    table_names = [
        table.name
        for table in Base.metadata.sorted_tables
        if table.name != "alembic_version"
    ]
    if not table_names:
        return
    quoted = ", ".join(f'"{name}"' for name in table_names)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))


def _recent_school_days(count: int) -> list[date]:
    days: list[date] = []
    cursor = date.today()
    while len(days) < count:
        if cursor.weekday() != 6:  # skip Sunday
            days.append(cursor)
        cursor -= timedelta(days=1)
    days.reverse()
    return days


def seed() -> None:
    reset_database()
    db = SessionLocal()
    try:
        branch = Branch(
            name="Iqra English Medium School — Chadotar",
            address="Chadotar, Palanpur, Gujarat 385001",
            phone="+91-2742-250100",
            gseb_affiliation_no="GSEB-BK-2026-014",
            is_active=True,
        )
        db.add(branch)
        db.flush()

        # Insert academic_years with explicit PG enum cast if PostgreSQL.
        if engine.dialect.name == "postgresql":
            db.execute(
                text(
                    """
                    INSERT INTO academic_years
                        (label, start_date, end_date, is_current, is_upcoming, status, branch_id)
                    VALUES
                        ('2026-27', '2026-06-01', '2027-04-30', TRUE, FALSE, 'active'::yearsstatusenum, :branch_id),
                        ('2027-28', '2027-06-01', '2028-04-30', FALSE, TRUE, 'draft'::yearsstatusenum, :branch_id)
                    """
                ),
                {"branch_id": branch.id},
            )
            db.flush()
            current_year = db.query(AcademicYear).filter_by(label="2026-27").one()
            next_year = db.query(AcademicYear).filter_by(label="2027-28").one()
        else:
            from app.models.base_models import YearStatusEnum

            current_year = AcademicYear(
                label="2026-27",
                start_date=date(2026, 6, 1),
                end_date=date(2027, 4, 30),
                is_current=True,
                is_upcoming=False,
                status=YearStatusEnum.active,
                branch_id=branch.id,
            )
            next_year = AcademicYear(
                label="2027-28",
                start_date=date(2027, 6, 1),
                end_date=date(2028, 4, 30),
                is_current=False,
                is_upcoming=True,
                status=YearStatusEnum.draft,
                branch_id=branch.id,
            )
            db.add_all([current_year, next_year])
            db.flush()

        # Standards 1 through 10 in both active and upcoming academic years.
        classes: dict[int, Class] = {}
        for year in (current_year, next_year):
            for std in range(1, 11):
                cls = Class(
                    name=str(std),
                    division="A",
                    academic_year_id=year.id,
                    capacity=40,
                    medium="English",
                    promotion_status="not_started",
                    branch_id=branch.id,
                )
                db.add(cls)
                db.flush()
                if year.id == current_year.id:
                    classes[std] = cls

        # Demo users (only valid roles: admin, teacher, parent)
        admin = User(
            name="Principal Admin",
            email="admin@iqraschool.in",
            password_hash=get_password_hash(ADMIN_PASSWORD),
            role="admin",
            is_active=True,
            branch_id=branch.id,
        )
        teacher_primary = User(
            name="Meera Shah",
            email="teacher@iqraschool.in",
            password_hash=get_password_hash(TEACHER_PASSWORD),
            role="teacher",
            is_active=True,
            branch_id=branch.id,
        )
        teacher_math = User(
            name="Rohan Patel",
            email="math.teacher@iqraschool.in",
            password_hash=get_password_hash(TEACHER_PASSWORD),
            role="teacher",
            is_active=True,
            branch_id=branch.id,
        )
        teacher_science = User(
            name="Farhana Shaikh",
            email="science.teacher@iqraschool.in",
            password_hash=get_password_hash(TEACHER_PASSWORD),
            role="teacher",
            is_active=True,
            branch_id=branch.id,
        )
        teacher_english = User(
            name="Kiran Joshi",
            email="english.teacher@iqraschool.in",
            password_hash=get_password_hash(TEACHER_PASSWORD),
            role="teacher",
            is_active=True,
            branch_id=branch.id,
        )
        parent_demo = User(
            name="Ramesh Patel (Parent)",
            email="parent@iqraschool.in",
            password_hash=get_password_hash(PARENT_PASSWORD),
            role="parent",
            is_active=True,
            branch_id=branch.id,
        )
        parent_two = User(
            name="Imran Sheikh (Parent)",
            email="imran.parent@iqraschool.in",
            password_hash=get_password_hash(PARENT_PASSWORD),
            role="parent",
            is_active=True,
            branch_id=branch.id,
        )
        parent_three = User(
            name="Salim Ansari (Parent)",
            email="salim.parent@iqraschool.in",
            password_hash=get_password_hash(PARENT_PASSWORD),
            role="parent",
            is_active=True,
            branch_id=branch.id,
        )
        db.add_all([
            admin,
            teacher_primary,
            teacher_math,
            teacher_science,
            teacher_english,
            parent_demo,
            parent_two,
            parent_three,
        ])
        db.flush()

        # Subjects per standard
        primary_subjects = [
            ("English", "ENG", 80, 20),
            ("Gujarati", "GUJ", 80, 20),
            ("Mathematics", "MAT", 100, 0),
            ("Environmental Studies", "EVS", 80, 20),
        ]
        upper_subjects = [
            ("English", "ENG", 80, 20),
            ("Gujarati", "GUJ", 80, 20),
            ("Mathematics", "MAT", 100, 0),
            ("Science", "SCI", 80, 20),
            ("Social Studies", "SST", 100, 0),
        ]
        subjects_by_class: dict[int, list[Subject]] = {}
        for std, cls in classes.items():
            specs = primary_subjects if std <= 4 else upper_subjects
            subjects_by_class[cls.id] = []
            for name, code, theory, practical in specs:
                subj = Subject(
                    name=name,
                    code=f"{code}{std}",
                    class_id=cls.id,
                    max_theory=theory,
                    max_practical=practical,
                    passing_marks=33,
                    subject_type="Theory",
                    is_active=True,
                    is_exam_eligible=True,
                )
                db.add(subj)
                db.flush()
                subjects_by_class[cls.id].append(subj)

        # Assign primary demo teacher as class teacher to Std 1, 2, 5, 7, 10
        for std in (1, 2, 5, 7, 10):
            db.add(
                TeacherClassAssignment(
                    teacher_id=teacher_primary.id,
                    class_id=classes[std].id,
                    academic_year_id=current_year.id,
                    subject_id=None,
                )
            )
        # Assign math teacher to Mathematics in Std 6..10
        for std in range(6, 11):
            math_subj = next(s for s in subjects_by_class[classes[std].id] if s.name == "Mathematics")
            db.add(
                TeacherClassAssignment(
                    teacher_id=teacher_math.id,
                    class_id=classes[std].id,
                    academic_year_id=current_year.id,
                    subject_id=math_subj.id,
                )
            )
        # Assign science & english teachers across remaining classes
        for std in (5, 6, 8, 9):
            sci_subj = next(s for s in subjects_by_class[classes[std].id] if s.name == "Science")
            db.add(
                TeacherClassAssignment(
                    teacher_id=teacher_science.id,
                    class_id=classes[std].id,
                    academic_year_id=current_year.id,
                    subject_id=sci_subj.id,
                )
            )
        for std in (3, 4, 8, 9):
            eng_subj = next(s for s in subjects_by_class[classes[std].id] if s.name == "English")
            db.add(
                TeacherClassAssignment(
                    teacher_id=teacher_english.id,
                    class_id=classes[std].id,
                    academic_year_id=current_year.id,
                    subject_id=eng_subj.id,
                )
            )

        # Exams for every class
        exams_by_class: dict[int, list[Exam]] = {}
        for std, cls in classes.items():
            exams_by_class[cls.id] = []
            for exam_name, exam_date, weightage in (
                ("Unit Test 1", date(2026, 8, 18), Decimal("20.00")),
                ("Half-Yearly", date(2026, 11, 16), Decimal("40.00")),
                ("Annual", date(2027, 3, 15), Decimal("40.00")),
            ):
                ex = Exam(
                    name=exam_name,
                    class_id=cls.id,
                    exam_date=exam_date,
                    academic_year_id=current_year.id,
                    weightage=weightage,
                )
                db.add(ex)
                db.flush()
                exams_by_class[cls.id].append(ex)

        # Fee heads & structures for Std 1..10 (annual totals divisible by 12)
        fee_heads = [
            FeeHead(name="Tuition Fee", frequency="Monthly", description="Monthly tuition fee", is_active=True),
            FeeHead(name="Exam Fee", frequency="Term", description="Examination and assessment fee", is_active=True),
            FeeHead(name="Activity Fee", frequency="Annual", description="Sports, lab, and co-curricular fee", is_active=True),
        ]
        db.add_all(fee_heads)
        db.flush()

        fee_structures_by_class: dict[int, list[FeeStructure]] = {}
        for std, cls in classes.items():
            tuition = (700 + std * 100) * 12   # 9600 .. 20400
            exam_fee = 1200 + std * 120        # 1320 .. 2400
            activity = 600 + std * 120         # 720 .. 1800
            fee_structures_by_class[cls.id] = []
            for head, amt in zip(fee_heads, (tuition, exam_fee, activity), strict=True):
                fs = FeeStructure(
                    class_id=cls.id,
                    fee_head_id=head.id,
                    amount=Decimal(amt),
                    due_date=date(2026, 7, 15),
                    academic_year_id=current_year.id,
                )
                db.add(fs)
                db.flush()
                fee_structures_by_class[cls.id].append(fs)

        # Seed 30 students (3 per standard across Std 1..10)
        students_meta: list[tuple[Student, Enrollment, int, int]] = []
        school_days = _recent_school_days(7)
        receipt_seq = 1

        for idx, (name_en, name_gu, gender, father, mother) in enumerate(STUDENT_NAMES):
            std = (idx // 3) + 1
            roll = (idx % 3) + 1
            cls = classes[std]
            birth_year = 2021 - std
            dob = date(birth_year, ((idx * 3) % 12) + 1, ((idx * 5) % 27) + 1)
            phone = f"98765{40000 + idx:05d}"

            # Link children across primary & middle school to demo parents
            if std in (1, 4, 7) and roll == 1:
                linked_parent_id = parent_demo.id
                guardian_email = "parent@iqraschool.in"
            elif std in (2, 5) and roll == 2:
                linked_parent_id = parent_two.id
                guardian_email = "imran.parent@iqraschool.in"
            elif std in (8, 10) and roll == 1:
                linked_parent_id = parent_three.id
                guardian_email = "salim.parent@iqraschool.in"
            else:
                linked_parent_id = None
                guardian_email = f"parent.{std}.{roll}@iqraschool.in"

            student = Student(
                student_id=f"STU-2026-{std:02d}{roll:02d}",
                gr_number=f"GR26{std:02d}{roll:02d}",
                name_en=name_en,
                name_gu=name_gu,
                dob=dob,
                gender=gender,
                class_id=cls.id,
                roll_number=roll,
                father_name=father,
                mother_name=mother,
                contact=phone,
                student_phone=phone,
                guardian_email=guardian_email,
                guardian_phone=phone,
                address=f"{10 + idx} Station Road, Chadotar, Palanpur",
                category="GEN",
                aadhar_last4=f"{3100 + idx:04d}",
                admission_date=current_year.start_date,
                academic_year_id=current_year.id,
                branch_id=branch.id,
                parent_user_id=linked_parent_id,
                status=StudentStatusEnum.Active,
            )
            db.add(student)
            db.flush()

            enrollment = Enrollment(
                student_id=student.id,
                academic_year_id=current_year.id,
                class_id=cls.id,
                roll_number=str(roll),
                original_roll_number=str(roll),
                status=EnrollmentStatusEnum.active,
                enrolled_on=current_year.start_date,
            )
            db.add(enrollment)
            db.flush()
            students_meta.append((student, enrollment, std, roll))

            # Student fees + payments (roll 1: 12 months paid, roll 2: 6 months paid, roll 3: unpaid)
            annual_total = Decimal("0")
            for fs in fee_structures_by_class[cls.id]:
                sf = StudentFee(
                    enrollment_id=enrollment.id,
                    student_id=student.id,
                    fee_structure_id=fs.id,
                    concession=Decimal("0"),
                    net_amount=fs.amount,
                    academic_year_id=current_year.id,
                    invoice_type="regular",
                    months_paid=0,
                )
                db.add(sf)
                annual_total += fs.amount
            db.flush()

            if roll in (1, 2):
                months = 12 if roll == 1 else 6
                amount_to_pay = (annual_total * Decimal(months) / Decimal(12)).quantize(Decimal("0.01"))
                mode = "UPI" if roll == 1 else "Cash"
                fee_service.allocate_payment(
                    db=db,
                    student_id=student.id,
                    amount=amount_to_pay,
                    mode=mode,
                    payment_date=date(2026, 7, 10) if roll == 1 else date(2026, 9, 5),
                    collected_by="Principal Admin",
                    academic_year_id=current_year.id,
                    months_to_cover=months,
                )

            # Marks for Unit Test 1 and Half-Yearly
            ut1_exam, half_yearly_exam, _ = exams_by_class[cls.id]
            for s_idx, subj in enumerate(subjects_by_class[cls.id]):
                base_ut = 68 + ((idx * 7 + s_idx * 5) % 28)
                base_hy = 62 + ((idx * 11 + s_idx * 6) % 34)
                if roll == 3 and s_idx == 2 and std in (3, 8):
                    # Include realistic fail & absent samples for analytics/reports
                    hy_theory, hy_practical, hy_absent = Decimal("0"), Decimal("0"), True
                elif roll == 3 and s_idx == 1 and std in (5, 9):
                    hy_theory, hy_practical, hy_absent = Decimal("24"), Decimal("4"), False
                else:
                    hy_theory = Decimal(min(subj.max_theory, round(base_hy * subj.max_theory / 100)))
                    hy_practical = Decimal(min(subj.max_practical, round(base_hy * subj.max_practical / 100)))
                    hy_absent = False

                ut_theory = Decimal(min(subj.max_theory, round(base_ut * subj.max_theory / 100)))
                ut_practical = Decimal(min(subj.max_practical, round(base_ut * subj.max_practical / 100)))

                db.add_all([
                    Mark(
                        enrollment_id=enrollment.id,
                        student_id=student.id,
                        subject_id=subj.id,
                        exam_id=ut1_exam.id,
                        theory_marks=ut_theory,
                        practical_marks=ut_practical,
                        is_absent=False,
                    ),
                    Mark(
                        enrollment_id=enrollment.id,
                        student_id=student.id,
                        subject_id=subj.id,
                        exam_id=half_yearly_exam.id,
                        theory_marks=hy_theory,
                        practical_marks=hy_practical,
                        is_absent=hy_absent,
                    ),
                ])

            # 7 recent school days of attendance
            for d_idx, att_day in enumerate(school_days):
                status = "A" if (roll == 3 and (d_idx + std) % 3 == 0) or (roll == 2 and d_idx == 2) else "P"
                db.add(
                    Attendance(
                        enrollment_id=enrollment.id,
                        student_id=student.id,
                        class_id=cls.id,
                        date=att_day,
                        status=status,
                    )
                )

        # Published homework across Std 1..10 + student completions
        today = date.today()
        homework_specs = [
            (1, "English", "Phonics & Sight Words Practice", "Write 10 sight words neatly in your notebook.", today + timedelta(days=3), "normal", teacher_primary.id),
            (2, "Mathematics", "Two-Digit Addition & Carry-Over", "Solve problems 1 to 15 on page 28.", today + timedelta(days=2), "normal", teacher_primary.id),
            (3, "English", "Reading Comprehension — Short Story", "Read Chapter 3 and answer questions A & B.", today + timedelta(days=4), "normal", teacher_english.id),
            (4, "English", "Paragraph Writing: My School", "Write a 120-word paragraph in neat handwriting.", today + timedelta(days=3), "normal", teacher_english.id),
            (5, "Mathematics", "Fractions & Decimals Worksheet", "Solve Exercise 4.2 questions 1 to 10.", today + timedelta(days=4), "high", teacher_primary.id),
            (6, "Science", "Components of Food — Chart", "List 5 nutrients with two food sources each.", today + timedelta(days=5), "normal", teacher_science.id),
            (7, "Science", "Acids, Bases and Salts Lab Prep", "Prepare observations table from Chapter 5.", today + timedelta(days=2), "high", teacher_primary.id),
            (8, "Mathematics", "Linear Equations Practice", "Solve Exercise 2.4 odd-numbered questions.", today + timedelta(days=3), "high", teacher_math.id),
            (9, "Science", "Laws of Motion Numericals", "Complete numericals 1 to 8 from Chapter 9.", today + timedelta(days=4), "normal", teacher_science.id),
            (10, "Mathematics", "Quadratic Equations Board Prep", "Complete GSEB practice set papers 1 and 2.", today + timedelta(days=5), "high", teacher_primary.id),
        ]
        homework_by_std: dict[int, Homework] = {}
        for std, subj_name, title, desc, due, priority, t_id in homework_specs:
            cls = classes[std]
            subj = next(s for s in subjects_by_class[cls.id] if s.name == subj_name)
            hw = Homework(
                teacher_id=t_id,
                class_id=cls.id,
                subject_id=subj.id,
                academic_year_id=current_year.id,
                title=title,
                description=desc,
                instructions="Submit in class before the first period.",
                due_date=due,
                priority=priority,
                estimated_minutes=30,
                status="published",
            )
            db.add(hw)
            db.flush()
            homework_by_std[std] = hw

        # Mark sample homework completions for parent's Std 1 child
        std1_roll1 = next(st for st, _enr, std, roll in students_meta if std == 1 and roll == 1)
        db.add(
            HomeworkCompletion(
                homework_id=homework_by_std[1].id,
                student_id=std1_roll1.id,
                completed_by_user_id=parent_demo.id,
            )
        )

        # Sample notification logs for Notification History page
        db.add_all([
            NotificationLog(
                student_id=std1_roll1.id,
                sender_user_id=admin.id,
                sender_name="Principal Admin",
                notification_type="payment_confirmation",
                channel="whatsapp",
                recipient_phone=std1_roll1.contact,
                message_preview="Fee payment received for Aarav Patel (Std 1-A). Thank you!",
                sent_count=1,
                failed_count=0,
                status="sent",
            ),
            NotificationLog(
                sender_user_id=admin.id,
                sender_name="Principal Admin",
                notification_type="fee_due_reminder",
                channel="whatsapp",
                recipient_phone="9876540002",
                message_preview="Friendly reminder: Term 2 fees due for academic year 2026-27.",
                sent_count=10,
                failed_count=0,
                status="sent",
            ),
        ])

        # Academic calendar events
        db.add_all([
            AcademicCalendar(
                academic_year_id=current_year.id,
                event_type=CalendarEventTypeEnum.term_start,
                title="Academic Year 2026-27 Opening",
                start_date=date(2026, 6, 1),
                end_date=date(2026, 6, 1),
                affects_attendance=False,
            ),
            AcademicCalendar(
                academic_year_id=current_year.id,
                event_type=CalendarEventTypeEnum.holiday,
                title="Independence Day",
                start_date=date(2026, 8, 15),
                end_date=date(2026, 8, 15),
                affects_attendance=True,
            ),
            AcademicCalendar(
                academic_year_id=current_year.id,
                event_type=CalendarEventTypeEnum.exam_period,
                title="Half-Yearly Examinations",
                start_date=date(2026, 11, 16),
                end_date=date(2026, 11, 25),
                affects_attendance=False,
            ),
            AcademicCalendar(
                academic_year_id=current_year.id,
                event_type=CalendarEventTypeEnum.holiday,
                title="Republic Day",
                start_date=date(2027, 1, 26),
                end_date=date(2027, 1, 26),
                affects_attendance=True,
            ),
        ])

        db.commit()
        print("Seeded 2026-27 & 2027-28 academic years, Std 1-10 classes, 30 students, marks, attendance, fees, homework, and calendar.")
        print(f"Admin:   admin@iqraschool.in / {ADMIN_PASSWORD}")
        print(f"Teacher: teacher@iqraschool.in / {TEACHER_PASSWORD}")
        print(f"Parent:  parent@iqraschool.in / {PARENT_PASSWORD}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()
