import os
import re
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session
from collections import deque
from datetime import datetime

app = Flask(__name__)

# Security: Read secret key from environment variables
app.secret_key = os.environ.get("SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("SECRET_KEY environment variable is not configured.")

SERVER_BOOT_ID = os.urandom(16).hex()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "hospital.db")

# ==============================================================================
# HELPER: Admin Login Security Check
# ==============================================================================
def is_authenticated():
    """Allows access only if the admin logged in during this active server session."""
    return (
        session.get("admin") is True
        and session.get("boot_id") == SERVER_BOOT_ID
    )

# ==============================================================================
# PART 1: DATABASE LAYER
# ==============================================================================
def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

# ==============================================================================
# INPUT VALIDATION HELPERS
# ==============================================================================
def valid_person_name(value):
    """Accept names containing letters, spaces, dots, apostrophes and hyphens."""
    return bool(value) and len(value) <= 80 and value[0].isalpha() and all(
        char.isalpha() or char in " .'-" for char in value
    )


def validate_patient_details(name, age, gender, phone, issue):
    if not valid_person_name(name):
        return "Enter a valid patient name (letters, spaces, dots, apostrophes or hyphens)."

    try:
        age_value = int(age)
    except (TypeError, ValueError):
        return "Age must be a whole number."

    if str(age_value) != str(age).strip() or age_value < 0 or age_value > 120:
        return "Age must be a whole number between 0 and 120."

    if gender not in ("Male", "Female", "Other"):
        return "Please select a valid gender."

    if not re.fullmatch(r"[6-9][0-9]{9}", phone or ""):
        return "Enter a valid 10-digit Indian mobile number starting with 6, 7, 8 or 9."

    if not issue or len(issue) > 200:
        return "Health issue / symptoms are required (maximum 200 characters)."

    return None


def validate_doctor_details(name, dept, timing, fee):
    if not valid_person_name(name):
        return "Enter a valid doctor name."

    if not dept or len(dept) > 80:
        return "Please select a valid department."

    if not timing or len(timing) > 80:
        return "Enter the doctor's available shift timing (maximum 80 characters)."

    try:
        fee_value = int(fee)
    except (TypeError, ValueError):
        return "Consultation fee must be a whole number."

    if str(fee_value) != str(fee).strip() or fee_value < 0 or fee_value > 100000:
        return "Consultation fee must be a whole number between ₹0 and ₹100000."

    return None


def parse_non_negative_amount(value, label):
    try:
        amount = int(value)
    except (TypeError, ValueError):
        return None, f"{label} must be a whole number."

    if str(amount) != str(value).strip() or amount < 0 or amount > 10000000:
        return None, f"{label} must be a whole number between ₹0 and ₹10000000."

    return amount, None

# ==============================================================================
# DATABASE INITIALIZATION
# ==============================================================================
def init_db():
    """Creates database tables and inserts default sample data."""

    conn = get_db()
    cur = conn.cursor()

    # Table 1: Patients
    cur.execute("""
        CREATE TABLE IF NOT EXISTS patients (
            p_id TEXT PRIMARY KEY,
            name TEXT,
            age INTEGER,
            gender TEXT,
            phone TEXT,
            issue TEXT,
            bed_no INTEGER
        )
    """)

    # Table 2: Departments
    cur.execute("""
        CREATE TABLE IF NOT EXISTS departments (
            dept_id TEXT PRIMARY KEY,
            dept_name TEXT UNIQUE,
            floor TEXT
        )
    """)

    # Table 3: Doctors
    cur.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            d_id TEXT PRIMARY KEY,
            name TEXT,
            dept TEXT,
            timing TEXT,
            fee INTEGER
        )
    """)

    # Table 4: Appointments
    cur.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            p_id TEXT,
            p_name TEXT,
            doc_name TEXT,
            dept TEXT,
            fee INTEGER,
            priority TEXT,
            status TEXT,
            date_time TEXT
        )
    """)

    # Table 5: Bills
    cur.execute("""
        CREATE TABLE IF NOT EXISTS bills (
            bill_id INTEGER PRIMARY KEY AUTOINCREMENT,
            p_id TEXT,
            p_name TEXT,
            doc_name TEXT,
            doc_fee INTEGER,
            medicine_fee INTEGER,
            room_fee INTEGER,
            total_amount INTEGER,
            date_time TEXT
        )
    """)

    # Table 6: Medical History
    cur.execute("""
        CREATE TABLE IF NOT EXISTS medical_history (
            history_id INTEGER PRIMARY KEY AUTOINCREMENT,
            p_id TEXT NOT NULL,
            visit_date TEXT NOT NULL,
            diagnosis TEXT NOT NULL,
            symptoms TEXT,
            medicines TEXT,
            treatment TEXT,
            doctor_name TEXT
        )
    """)

    # Add appointment columns to existing databases if necessary
    appointment_columns = {
        row[1] for row in cur.execute(
            "PRAGMA table_info(appointments)"
        ).fetchall()
    }

    if "appointment_date" not in appointment_columns:
        cur.execute("ALTER TABLE appointments ADD COLUMN appointment_date TEXT")

    if "appointment_time" not in appointment_columns:
        cur.execute("ALTER TABLE appointments ADD COLUMN appointment_time TEXT")

    if "checked_in_at" not in appointment_columns:
        cur.execute("ALTER TABLE appointments ADD COLUMN checked_in_at TEXT")

    if "notes" not in appointment_columns:
        cur.execute("ALTER TABLE appointments ADD COLUMN notes TEXT")

    history_columns = {
        row[1] for row in cur.execute(
            "PRAGMA table_info(medical_history)"
        ).fetchall()
    }

    if "appointment_id" not in history_columns:
        cur.execute("ALTER TABLE medical_history ADD COLUMN appointment_id INTEGER")

    # Table 7: Activity Logs
    cur.execute("""
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_type TEXT,
            ref_id TEXT,
            description TEXT
        )
    """)

    # Insert default departments
    cur.execute("SELECT COUNT(*) FROM departments")

    if cur.fetchone()[0] == 0:
        default_depts = [
            ("DEPT01", "Heart Care (Cardiology)", "1st Floor - Wing A"),
            ("DEPT02", "Brain & Nerves (Neurology)", "2nd Floor - Wing A"),
            ("DEPT03", "Bone & Joint (Orthopedics)", "1st Floor - Wing B"),
            ("DEPT04", "General Health", "Ground Floor"),
            ("DEPT05", "Child Care (Pediatrics)", "2nd Floor - Wing B"),
        ]

        cur.executemany(
            "INSERT INTO departments VALUES (?, ?, ?)",
            default_depts
        )

    # Insert default doctors
    cur.execute("SELECT COUNT(*) FROM doctors")

    if cur.fetchone()[0] == 0:
        default_doctors = [
            ("D01", "Dr. Arun Kumar", "Heart Care (Cardiology)", "09:00 AM - 01:00 PM", 600),
            ("D02", "Dr. Priya Nair", "Brain & Nerves (Neurology)", "10:30 AM - 03:30 PM", 700),
            ("D03", "Dr. Karthik Raja", "Bone & Joint (Orthopedics)", "02:00 PM - 06:00 PM", 500),
            ("D04", "Dr. Meera Devi", "General Health", "09:00 AM - 05:00 PM", 300),
        ]

        cur.executemany(
            "INSERT INTO doctors VALUES (?, ?, ?, ?, ?)",
            default_doctors
        )

    conn.commit()
    conn.close()

# ==============================================================================
# PART 2: DATA STRUCTURES ENGINE
# ==============================================================================

# 1. SINGLY LINKED LIST: Patient Records
class PatientNode:
    def __init__(self, row):
        self.p_id = row["p_id"]
        self.name = row["name"]
        self.age = row["age"]
        self.gender = row["gender"]
        self.phone = row["phone"]
        self.issue = row["issue"]
        self.bed_no = row["bed_no"]
        self.next = None


class PatientLinkedList:
    def __init__(self):
        self.head = None

    def load_from_db(self):
        self.head = None

        conn = get_db()
        rows = conn.execute("SELECT * FROM patients").fetchall()
        conn.close()

        for row in rows:
            new_node = PatientNode(row)

            if not self.head:
                self.head = new_node
            else:
                curr = self.head

                while curr.next:
                    curr = curr.next

                curr.next = new_node

    def search_by_id(self, p_id):
        """Traverses the linked list to find a patient."""
        curr = self.head

        while curr:
            if curr.p_id.lower() == p_id.lower():
                return curr

            curr = curr.next

        return None

    def get_all_nodes(self):
        patients = []
        curr = self.head

        while curr:
            patients.append(curr)
            curr = curr.next

        return patients


# 2. DOUBLY LINKED LIST: Doctor Roster
class DoctorNode:
    def __init__(self, row):
        self.d_id = row["d_id"]
        self.name = row["name"]
        self.dept = row["dept"]
        self.timing = row["timing"]
        self.fee = row["fee"]
        self.prev = None
        self.next = None


class DoctorDoublyLinkedList:
    def __init__(self):
        self.head = None

    def load_from_db(self):
        self.head = None

        conn = get_db()
        rows = conn.execute("SELECT * FROM doctors").fetchall()
        conn.close()

        for row in rows:
            new_node = DoctorNode(row)

            if not self.head:
                self.head = new_node
            else:
                curr = self.head

                while curr.next:
                    curr = curr.next

                curr.next = new_node
                new_node.prev = curr

    def search_doctor(self, keyword):
        """Searches the doubly linked list by doctor ID or name."""
        curr = self.head
        keyword = keyword.lower()

        while curr:
            if curr.d_id.lower() == keyword or keyword in curr.name.lower():
                return curr

            curr = curr.next

        return None

    def get_all_nodes(self):
        doctors = []
        curr = self.head

        while curr:
            doctors.append(curr)
            curr = curr.next

        return doctors


# 3. GENERAL TREE: Hospital -> Departments -> Doctors
class TreeNode:
    def __init__(self, name, subtitle="", node_id=""):
        self.name = name
        self.subtitle = subtitle
        self.node_id = node_id
        self.children = []


def build_hospital_tree():
    """Builds the hospital hierarchy dynamically."""

    root = TreeNode("Everwell Medical Centre", "Main Branch")

    dll = DoctorDoublyLinkedList()
    dll.load_from_db()
    all_doctors = dll.get_all_nodes()

    conn = get_db()
    dept_rows = conn.execute(
        "SELECT * FROM departments ORDER BY dept_id ASC"
    ).fetchall()
    conn.close()

    for d_row in dept_rows:
        dept_node = TreeNode(
            d_row["dept_name"],
            d_row["floor"],
            d_row["dept_id"]
        )

        for doc in all_doctors:
            if doc.dept.lower() == d_row["dept_name"].lower():
                dept_node.children.append(
                    TreeNode(
                        f"{doc.name} ({doc.d_id})",
                        f"{doc.timing} | Fee: ₹{doc.fee}",
                        doc.d_id
                    )
                )

        root.children.append(dept_node)

    return root


# 4. FIXED-SIZE ARRAY: Ward Bed Allocation
def get_ward_beds_array():
    beds = [None] * 8

    conn = get_db()
    rows = conn.execute(
        "SELECT p_id, name, bed_no FROM patients WHERE bed_no IS NOT NULL"
    ).fetchall()
    conn.close()

    for row in rows:
        idx = row["bed_no"] - 1

        if 0 <= idx < 8:
            beds[idx] = f"{row['name']} ({row['p_id']})"

    return beds


# 5A. DEQUE: Appointment Priority Queue
def get_appointment_queue():
    waiting_queue = deque()

    conn = get_db()
    rows = conn.execute("""
        SELECT * FROM appointments
        WHERE status='CHECKED_IN'
        ORDER BY checked_in_at ASC, id ASC
    """).fetchall()
    conn.close()

    for row in rows:
        if row["priority"] == "emergency":
            waiting_queue.appendleft(dict(row))
        else:
            waiting_queue.append(dict(row))

    return list(waiting_queue)


# 5B. STACK: Admin Activity Log and Undo
def get_admin_stack():
    stack = []

    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM activity_logs ORDER BY id ASC"
    ).fetchall()
    conn.close()

    for row in rows:
        stack.append(dict(row))

    return list(reversed(stack))


def push_to_stack(action_type, ref_id, description):
    conn = get_db()

    conn.execute(
        """INSERT INTO activity_logs
        (action_type, ref_id, description)
        VALUES (?, ?, ?)""",
        (action_type, ref_id, description)
    )

    conn.commit()
    conn.close()


# ==============================================================================
# PART 3: WEB PAGES AND ROUTES
# ==============================================================================

# ADMIN LOGIN
@app.route("/", methods=["GET", "POST"])
def login():
    if is_authenticated():
        return redirect(url_for("overview"))

    session.clear()
    error = None

    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")

        # Read admin credentials from environment variables
        admin_username = os.environ.get("ADMIN_USERNAME")
        admin_password = os.environ.get("ADMIN_PASSWORD")

        if (
            admin_username
            and admin_password
            and username == admin_username
            and password == admin_password
        ):
            session["admin"] = True
            session["boot_id"] = SERVER_BOOT_ID

            return redirect(url_for("overview"))

        error = "Invalid username or password."

    return render_template("login.html", error=error)


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# OVERVIEW DASHBOARD
@app.route("/overview")
def overview():
    if not is_authenticated():
        return redirect(url_for("login"))

    ll = PatientLinkedList()
    ll.load_from_db()

    dll = DoctorDoublyLinkedList()
    dll.load_from_db()

    beds = get_ward_beds_array()
    queue = get_appointment_queue()
    stack = get_admin_stack()

    return render_template(
        "overview.html",
        active="overview",
        total_patients=len(ll.get_all_nodes()),
        total_doctors=len(dll.get_all_nodes()),
        free_beds=beds.count(None),
        waiting_count=len(queue),
        beds=beds,
        stack=stack,
        msg=request.args.get("msg"),
        err=request.args.get("err"),
    )


# PATIENTS
@app.route("/patients", methods=["GET", "POST"])
def patients():
    if not is_authenticated():
        return redirect(url_for("login"))

    ll = PatientLinkedList()
    ll.load_from_db()

    search_result = None
    edit_patient = None

    if request.method == "POST" and "search_id" in request.form:
        found = ll.search_by_id(request.form.get("search_id", "").strip())
        search_result = found if found else "NOT_FOUND"

    edit_id = request.args.get("edit_id")

    if edit_id:
        edit_patient = ll.search_by_id(edit_id)

    return render_template(
        "patients.html",
        active="patients",
        patients=ll.get_all_nodes(),
        search_result=search_result,
        edit_patient=edit_patient,
        msg=request.args.get("msg"),
        err=request.args.get("err"),
    )


@app.route("/add_patient", methods=["POST"])
def add_patient():
    if not is_authenticated():
        return redirect(url_for("login"))

    p_id = request.form.get("p_id", "").strip().upper()
    name = request.form.get("name", "").strip()
    age = request.form.get("age", 0)
    gender = request.form.get("gender", "Male")
    phone = request.form.get("phone", "").strip()
    issue = request.form.get("issue", "General Checkup").strip()
    admit = request.form.get("admit", "no")

    validation_error = validate_patient_details(
        name, age, gender, phone, issue
    )

    if validation_error:
        return redirect(url_for("patients", err=validation_error))

    age = int(age)

    if admit not in ("yes", "no"):
        return redirect(
            url_for("patients", err="Invalid ward admission selection.")
        )

    ll = PatientLinkedList()
    ll.load_from_db()

    if not p_id:
        conn = get_db()

        latest = conn.execute("""
            SELECT p_id FROM patients
            WHERE p_id LIKE 'PAT%'
            ORDER BY p_id DESC LIMIT 1
        """).fetchone()

        conn.close()

        next_number = int(latest["p_id"][3:]) + 1 if latest else 1
        p_id = f"PAT{next_number:04d}"

    if ll.search_by_id(p_id):
        return redirect(
            url_for("patients", err=f"Patient ID {p_id} already exists!")
        )

    bed_no = None

    if admit == "yes":
        beds = get_ward_beds_array()

        for i in range(len(beds)):
            if beds[i] is None:
                bed_no = i + 1
                break

        if bed_no is None:
            return redirect(
                url_for("patients", err="All 8 Ward Beds are currently full!")
            )

    conn = get_db()

    conn.execute(
        "INSERT INTO patients VALUES (?, ?, ?, ?, ?, ?, ?)",
        (p_id, name, age, gender, phone, issue, bed_no)
    )

    conn.commit()
    conn.close()

    push_to_stack(
        "ADD_PATIENT",
        p_id,
        f"Added Patient {name} ({p_id})" +
        (f" -> Bed #{bed_no}" if bed_no else "")
    )

    return redirect(
        url_for(
            "patients",
            msg=f"Patient {name} ({p_id}) registered successfully!"
        )
    )


@app.route("/update_patient", methods=["POST"])
def update_patient():
    if not is_authenticated():
        return redirect(url_for("login"))

    p_id = request.form.get("p_id", "").strip().upper()
    name = request.form.get("name", "").strip()
    age = request.form.get("age", 0)
    gender = request.form.get("gender", "Male")
    phone = request.form.get("phone", "").strip()
    issue = request.form.get("issue", "").strip()
    admit = request.form.get("admit", "no")

    validation_error = validate_patient_details(
        name, age, gender, phone, issue
    )

    if validation_error:
        return redirect(url_for("patients", err=validation_error))

    age = int(age)

    if admit not in ("yes", "no"):
        return redirect(
            url_for("patients", err="Invalid ward admission selection.")
        )

    ll = PatientLinkedList()
    ll.load_from_db()

    existing = ll.search_by_id(p_id)

    if not existing:
        return redirect(
            url_for("patients", err=f"Patient {p_id} not found!")
        )

    bed_no = existing.bed_no

    if admit == "yes" and bed_no is None:
        beds = get_ward_beds_array()

        for i in range(len(beds)):
            if beds[i] is None:
                bed_no = i + 1
                break

        if bed_no is None:
            return redirect(
                url_for("patients", err="All 8 Ward Beds are full!")
            )

    elif admit == "no":
        bed_no = None

    conn = get_db()

    conn.execute(
        """UPDATE patients
        SET name=?, age=?, gender=?, phone=?, issue=?, bed_no=?
        WHERE p_id=?""",
        (name, age, gender, phone, issue, bed_no, p_id)
    )

    conn.commit()
    conn.close()

    push_to_stack(
        "UPDATE_PATIENT",
        p_id,
        f"Updated details for Patient {name} ({p_id})"
    )

    return redirect(
        url_for(
            "patients",
            msg=f"Patient {name} ({p_id}) updated successfully!"
        )
    )


@app.route("/discharge/<p_id>")
def discharge(p_id):
    if not is_authenticated():
        return redirect(url_for("login"))

    conn = get_db()

    patient = conn.execute(
        "SELECT p_id FROM patients WHERE p_id=?",
        (p_id,)
    ).fetchone()

    if not patient:
        conn.close()
        return redirect(
            url_for("patients", err=f"Patient {p_id} was not found.")
        )

    conn.execute("DELETE FROM patients WHERE p_id=?", (p_id,))

    conn.commit()
    conn.close()

    push_to_stack(
        "DISCHARGE",
        p_id,
        f"Discharged Patient {p_id} & freed Ward Bed"
    )

    return redirect(
        url_for(
            "patients",
            msg=f"Patient {p_id} discharged and bed is now free."
        )
    )


# DOCTORS
@app.route("/doctors", methods=["GET", "POST"])
def doctors():
    if not is_authenticated():
        return redirect(url_for("login"))

    dll = DoctorDoublyLinkedList()
    dll.load_from_db()

    search_result = None
    edit_doctor = None

    if request.method == "POST" and "search_doc" in request.form:
        found = dll.search_doctor(
            request.form.get("search_doc", "").strip()
        )
        search_result = found if found else "NOT_FOUND"

    edit_id = request.args.get("edit_id")

    if edit_id:
        edit_doctor = dll.search_doctor(edit_id)

    conn = get_db()

    departments_list = conn.execute(
        "SELECT * FROM departments ORDER BY dept_id ASC"
    ).fetchall()

    conn.close()

    return render_template(
        "doctors.html",
        active="doctors",
        doctors=dll.get_all_nodes(),
        departments=departments_list,
        search_result=search_result,
        edit_doctor=edit_doctor,
        msg=request.args.get("msg"),
        err=request.args.get("err"),
    )


@app.route("/add_doctor", methods=["POST"])
def add_doctor():
    if not is_authenticated():
        return redirect(url_for("login"))

    d_id = request.form.get("d_id", "").strip().upper()
    name = request.form.get("name", "").strip()
    dept = request.form.get("dept", "General Health")
    timing = request.form.get("timing", "").strip()
    fee = request.form.get("fee", 500)

    if not re.fullmatch(r"[A-Z0-9_-]{2,12}", d_id):
        return redirect(
            url_for(
                "doctors",
                err="Doctor ID must be 2–12 characters (letters, numbers, _ or -)."
            )
        )

    validation_error = validate_doctor_details(
        name, dept, timing, fee
    )

    if validation_error:
        return redirect(url_for("doctors", err=validation_error))

    fee = int(fee)

    conn = get_db()

    department_exists = conn.execute(
        "SELECT 1 FROM departments WHERE dept_name=?",
        (dept,)
    ).fetchone()

    conn.close()

    if not department_exists:
        return redirect(
            url_for("doctors", err="Select an existing hospital department.")
        )

    try:
        conn = get_db()

        conn.execute(
            "INSERT INTO doctors VALUES (?, ?, ?, ?, ?)",
            (d_id, name, dept, timing, fee)
        )

        conn.commit()
        conn.close()

        push_to_stack(
            "ADD_DOCTOR",
            d_id,
            f"Added {name} to {dept}"
        )

        return redirect(
            url_for("doctors", msg=f"Doctor {name} added successfully!")
        )

    except sqlite3.IntegrityError:
        return redirect(
            url_for("doctors", err=f"Doctor ID {d_id} already exists!")
        )


@app.route("/update_doctor", methods=["POST"])
def update_doctor():
    if not is_authenticated():
        return redirect(url_for("login"))

    d_id = request.form.get("d_id", "").strip().upper()
    name = request.form.get("name", "").strip()
    dept = request.form.get("dept", "")
    timing = request.form.get("timing", "").strip()
    fee = request.form.get("fee", 500)

    validation_error = validate_doctor_details(
        name, dept, timing, fee
    )

    if validation_error:
        return redirect(url_for("doctors", err=validation_error))

    fee = int(fee)

    conn = get_db()

    department_exists = conn.execute(
        "SELECT 1 FROM departments WHERE dept_name=?",
        (dept,)
    ).fetchone()

    doctor_exists = conn.execute(
        "SELECT 1 FROM doctors WHERE d_id=?",
        (d_id,)
    ).fetchone()

    if not department_exists or not doctor_exists:
        conn.close()
        return redirect(
            url_for("doctors", err="Select an existing doctor and department.")
        )

    conn.execute(
        """UPDATE doctors
        SET name=?, dept=?, timing=?, fee=?
        WHERE d_id=?""",
        (name, dept, timing, fee, d_id)
    )

    conn.commit()
    conn.close()

    push_to_stack(
        "UPDATE_DOCTOR",
        d_id,
        f"Updated Doctor {name} ({d_id}) schedule/details"
    )

    return redirect(
        url_for(
            "doctors",
            msg=f"Doctor {name} ({d_id}) updated successfully!"
        )
    )


@app.route("/delete_doctor/<d_id>")
def delete_doctor(d_id):
    if not is_authenticated():
        return redirect(url_for("login"))

    conn = get_db()

    conn.execute("DELETE FROM doctors WHERE d_id=?", (d_id,))

    conn.commit()
    conn.close()

    push_to_stack(
        "DELETE_DOCTOR",
        d_id,
        f"Removed Doctor {d_id} from roster"
    )

    return redirect(
        url_for("doctors", msg=f"Doctor {d_id} removed from roster.")
    )


# DEPARTMENTS
@app.route("/departments")
def departments():
    if not is_authenticated():
        return redirect(url_for("login"))

    return render_template(
        "departments.html",
        active="departments",
        tree=build_hospital_tree(),
        msg=request.args.get("msg"),
        err=request.args.get("err"),
    )


@app.route("/add_department", methods=["POST"])
def add_department():
    if not is_authenticated():
        return redirect(url_for("login"))

    dept_id = request.form.get("dept_id", "").strip().upper()
    dept_name = request.form.get("dept_name", "").strip()
    floor = request.form.get("floor", "").strip()

    if not re.fullmatch(r"[A-Z0-9_-]{2,12}", dept_id):
        return redirect(
            url_for(
                "departments",
                err="Department ID must be 2–12 characters (letters, numbers, _ or -)."
            )
        )

    if not dept_name or len(dept_name) > 80 or not any(
        ch.isalpha() for ch in dept_name
    ):
        return redirect(
            url_for(
                "departments",
                err="Enter a valid department name (maximum 80 characters)."
            )
        )

    if not floor or len(floor) > 80:
        return redirect(
            url_for(
                "departments",
                err="Floor/location is required (maximum 80 characters)."
            )
        )

    try:
        conn = get_db()

        conn.execute(
            "INSERT INTO departments VALUES (?, ?, ?)",
            (dept_id, dept_name, floor)
        )

        conn.commit()
        conn.close()

        push_to_stack(
            "ADD_DEPT",
            dept_id,
            f"Added Department: {dept_name} ({floor})"
        )

        return redirect(
            url_for(
                "departments",
                msg=f"Department '{dept_name}' added to Hospital Tree!"
            )
        )

    except sqlite3.IntegrityError:
        return redirect(
            url_for(
                "departments",
                err=f"Department ID or Name '{dept_name}' already exists!"
            )
        )


# APPOINTMENTS
@app.route("/appointments")
def appointments():
    if not is_authenticated():
        return redirect(url_for("login"))

    conn = get_db()

    patients_list = conn.execute(
        "SELECT p_id, name, phone FROM patients ORDER BY name"
    ).fetchall()

    doctors_list = conn.execute(
        "SELECT * FROM doctors ORDER BY name"
    ).fetchall()

    today = datetime.now().strftime("%Y-%m-%d")

    rows = conn.execute("""
        SELECT a.*, p.phone FROM appointments a
        LEFT JOIN patients p ON p.p_id=a.p_id
        ORDER BY
        CASE a.status
            WHEN 'CHECKED_IN' THEN 1
            WHEN 'WAITING' THEN 2
            WHEN 'IN_CONSULTATION' THEN 3
            ELSE 4
        END,
        a.appointment_date DESC,
        a.appointment_time ASC,
        a.id DESC
    """).fetchall()

    conn.close()

    return render_template(
        "appointments.html",
        active="appointments",
        patients=patients_list,
        doctors=doctors_list,
        appointments=rows,
        today=today,
        msg=request.args.get("msg"),
        err=request.args.get("err")
    )


@app.route("/book_appointment", methods=["POST"])
def book_appointment():
    if not is_authenticated():
        return redirect(url_for("login"))

    p_id = request.form.get("p_id", "").strip().upper()
    d_id = request.form.get("d_id", "")
    appt_date = request.form.get("appointment_date", "").strip()
    appt_time = request.form.get("appointment_time", "").strip()
    priority = request.form.get("priority", "normal")

    if priority not in ("normal", "emergency"):
        return redirect(
            url_for("appointments", err="Select a valid appointment priority.")
        )

    if not appt_date or not appt_time:
        return redirect(
            url_for(
                "appointments",
                err="Please select both appointment date and time."
            )
        )

    try:
        selected_slot = datetime.strptime(
            appt_date + " " + appt_time,
            "%Y-%m-%d %H:%M"
        )

        if selected_slot < datetime.now().replace(
            second=0, microsecond=0
        ):
            return redirect(
                url_for(
                    "appointments",
                    err="Appointment date and time cannot be in the past."
                )
            )

    except ValueError:
        return redirect(
            url_for("appointments", err="Invalid appointment date or time.")
        )

    conn = get_db()

    patient = conn.execute(
        "SELECT * FROM patients WHERE p_id=?",
        (p_id,)
    ).fetchone()

    doc = conn.execute(
        "SELECT * FROM doctors WHERE d_id=?",
        (d_id,)
    ).fetchone()

    if not patient or not doc:
        conn.close()
        return redirect(
            url_for(
                "appointments",
                err="Select a valid registered patient and doctor."
            )
        )

    clash = conn.execute("""
        SELECT id FROM appointments
        WHERE doc_name=?
        AND appointment_date=?
        AND appointment_time=?
        AND status!='CANCELLED'
    """, (doc["name"], appt_date, appt_time)).fetchone()

    if clash:
        conn.close()
        return redirect(
            url_for(
                "appointments",
                err="This doctor already has an appointment at that time. Please choose another slot."
            )
        )

    patient_clash = conn.execute("""
        SELECT id FROM appointments
        WHERE p_id=?
        AND appointment_date=?
        AND appointment_time=?
        AND status!='CANCELLED'
    """, (p_id, appt_date, appt_time)).fetchone()

    if patient_clash:
        conn.close()
        return redirect(
            url_for(
                "appointments",
                err="This patient already has an appointment at that date and time."
            )
        )

    display_dt = datetime.strptime(
        appt_date + " " + appt_time,
        "%Y-%m-%d %H:%M"
    ).strftime("%d-%b-%Y %I:%M %p")

    conn.execute("""
        INSERT INTO appointments (
            p_id, p_name, doc_name, dept, fee, priority,
            status, date_time, appointment_date, appointment_time
        )
        VALUES (?, ?, ?, ?, ?, ?, 'SCHEDULED', ?, ?, ?)
    """, (
        p_id,
        patient["name"],
        doc["name"],
        doc["dept"],
        doc["fee"],
        priority,
        display_dt,
        appt_date,
        appt_time
    ))

    conn.commit()
    conn.close()

    push_to_stack(
        "BOOK_APPT",
        p_id,
        f"Booked appointment for {patient['name']} with {doc['name']} on {display_dt}"
    )

    return redirect(
        url_for(
            "appointments",
            msg=f"Appointment confirmed for {patient['name']} on {display_dt}."
        )
    )


@app.route("/appointment/<int:appointment_id>/checkin", methods=["POST"])
def checkin_appointment(appointment_id):
    if not is_authenticated():
        return redirect(url_for("login"))

    conn = get_db()

    row = conn.execute(
        "SELECT * FROM appointments WHERE id=?",
        (appointment_id,)
    ).fetchone()

    if not row:
        conn.close()
        return redirect(
            url_for("appointments", err="Appointment not found.")
        )

    if row["status"] != "SCHEDULED":
        conn.close()
        return redirect(
            url_for(
                "appointments",
                err="Only scheduled appointments can be checked in."
            )
        )

    conn.execute(
        """UPDATE appointments
        SET status='CHECKED_IN', checked_in_at=?
        WHERE id=?""",
        (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            appointment_id
        )
    )

    conn.commit()
    conn.close()

    return redirect(
        url_for(
            "appointments",
            msg=f"{row['p_name']} checked in successfully."
        )
    )


@app.route("/appointment/<int:appointment_id>/consultation", methods=["GET", "POST"])
def consultation(appointment_id):
    if not is_authenticated():
        return redirect(url_for("login"))

    conn = get_db()

    appt = conn.execute(
        "SELECT * FROM appointments WHERE id=?",
        (appointment_id,)
    ).fetchone()

    if not appt:
        conn.close()
        return redirect(
            url_for("appointments", err="Appointment not found.")
        )

    if appt["status"] != "CHECKED_IN":
        conn.close()
        return redirect(
            url_for(
                "appointments",
                err="The patient must be checked in before consultation."
            )
        )

    if request.method == "POST":
        diagnosis = request.form.get("diagnosis", "").strip()
        symptoms = request.form.get("symptoms", "").strip()
        medicines = request.form.get("medicines", "").strip()
        treatment = request.form.get("treatment", "").strip()
        doctor_notes = request.form.get("doctor_notes", "").strip()

        if not diagnosis or len(diagnosis) > 500:
            conn.close()
            return redirect(
                url_for(
                    "consultation",
                    appointment_id=appointment_id,
                    err="Diagnosis is required (maximum 500 characters)."
                )
            )

        if any(
            len(value) > 2000
            for value in (symptoms, medicines, treatment, doctor_notes)
        ):
            conn.close()
            return redirect(
                url_for(
                    "consultation",
                    appointment_id=appointment_id,
                    err="Consultation text fields must be 2000 characters or fewer."
                )
            )

        visit_date = (
            appt["appointment_date"]
            or datetime.now().strftime("%Y-%m-%d")
        )

        conn.execute("""
            INSERT INTO medical_history (
                p_id, visit_date, diagnosis, symptoms,
                medicines, treatment, doctor_name, appointment_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            appt["p_id"],
            visit_date,
            diagnosis,
            symptoms,
            medicines,
            treatment,
            appt["doc_name"],
            appointment_id
        ))

        conn.execute(
            "UPDATE appointments SET status='COMPLETED', notes=? WHERE id=?",
            (doctor_notes, appointment_id)
        )

        conn.commit()
        conn.close()

        push_to_stack(
            "CONSULTATION",
            appt["p_id"],
            f"Consultation completed for {appt['p_name']} (Appointment #{appointment_id})"
        )

        return redirect(
            url_for(
                "medical_history",
                search=appt["p_id"],
                msg="Consultation saved. A new medical history visit was created automatically."
            )
        )

    patient = conn.execute(
        "SELECT * FROM patients WHERE p_id=?",
        (appt["p_id"],)
    ).fetchone()

    previous = conn.execute("""
        SELECT * FROM medical_history
        WHERE p_id=?
        ORDER BY visit_date DESC, history_id DESC
    """, (appt["p_id"],)).fetchall()

    conn.close()

    return render_template(
        "consultation.html",
        active="appointments",
        appointment=appt,
        patient=patient,
        previous=previous,
        msg=request.args.get("msg"),
        err=request.args.get("err")
    )


@app.route("/appointment/<int:appointment_id>/cancel", methods=["POST"])
def cancel_appointment(appointment_id):
    if not is_authenticated():
        return redirect(url_for("login"))

    conn = get_db()

    conn.execute(
        """UPDATE appointments
        SET status='CANCELLED'
        WHERE id=? AND status='SCHEDULED'""",
        (appointment_id,)
    )

    conn.commit()
    conn.close()

    return redirect(
        url_for(
            "appointments",
            msg="Appointment cancelled if it was still scheduled."
        )
    )


# BILLING
@app.route("/billing")
def billing():
    if not is_authenticated():
        return redirect(url_for("login"))

    dll = DoctorDoublyLinkedList()
    dll.load_from_db()

    conn = get_db()

    bills = conn.execute(
        "SELECT * FROM bills ORDER BY bill_id DESC"
    ).fetchall()

    conn.close()

    total_revenue = sum(b["total_amount"] for b in bills)

    return render_template(
        "billing.html",
        active="billing",
        doctors=dll.get_all_nodes(),
        bills=bills,
        total_revenue=total_revenue,
        msg=request.args.get("msg"),
        err=request.args.get("err")
    )


@app.route("/create_bill", methods=["POST"])
def create_bill():
    if not is_authenticated():
        return redirect(url_for("login"))

    p_id = request.form.get("p_id", "").strip().upper()
    d_id = request.form.get("d_id", "")

    med_fee, error = parse_non_negative_amount(
        request.form.get("medicine_fee", "0"),
        "Medicine charges"
    )

    if error:
        return redirect(url_for("billing", err=error))

    room_fee, error = parse_non_negative_amount(
        request.form.get("room_fee", "0"),
        "Room charges"
    )

    if error:
        return redirect(url_for("billing", err=error))

    ll = PatientLinkedList()
    ll.load_from_db()

    patient = ll.search_by_id(p_id)

    if not patient:
        return redirect(
            url_for(
                "billing",
                err=f"Patient ID {p_id} not found! Please register the patient first."
            )
        )

    conn = get_db()

    doc = conn.execute(
        "SELECT * FROM doctors WHERE d_id=?",
        (d_id,)
    ).fetchone()

    if not doc:
        conn.close()
        return redirect(
            url_for("billing", err="Please select a valid registered doctor.")
        )

    doc_fee = int(doc["fee"])
    total = doc_fee + med_fee + room_fee

    if total > 10000000:
        conn.close()
        return redirect(
            url_for("billing", err="Total bill exceeds the allowed limit.")
        )

    now_str = datetime.now().strftime("%d-%b-%Y %I:%M %p")

    conn.execute("""
        INSERT INTO bills (
            p_id, p_name, doc_name, doc_fee,
            medicine_fee, room_fee, total_amount, date_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        patient.p_id,
        patient.name,
        doc["name"],
        doc_fee,
        med_fee,
        room_fee,
        total,
        now_str
    ))

    conn.commit()
    conn.close()

    push_to_stack(
        "BILLING",
        p_id,
        f"Generated Bill of ₹{total} for {patient.name}"
    )

    return redirect(
        url_for(
            "billing",
            msg=f"Receipt generated and marked PAID (Total: ₹{total})!"
        )
    )


# MEDICAL HISTORY
@app.route("/medical_history")
def medical_history():
    if not is_authenticated():
        return redirect(url_for("login"))

    conn = get_db()

    search = request.args.get("search", "").strip()

    selected_patient = None
    records = []
    error = None

    if search:
        selected_patient = conn.execute("""
            SELECT * FROM patients
            WHERE UPPER(p_id)=? OR phone=?
        """, (search.upper(), search)).fetchone()

        if selected_patient:
            records = conn.execute("""
                SELECT h.*, a.appointment_time
                FROM medical_history h
                LEFT JOIN appointments a ON a.id=h.appointment_id
                WHERE h.p_id=?
                ORDER BY h.visit_date DESC, h.history_id DESC
            """, (selected_patient["p_id"],)).fetchall()
        else:
            error = "No registered patient found with that Patient ID or phone number."

    conn.close()

    return render_template(
        "medical_history.html",
        active="medical_history",
        selected_patient=selected_patient,
        records=records,
        search=search,
        msg=request.args.get("msg"),
        err=error or request.args.get("err")
    )


# UNDO LAST ACTION
@app.route("/undo")
def undo():
    if not is_authenticated():
        return redirect(url_for("login"))

    stack = get_admin_stack()

    if not stack:
        return redirect(
            url_for("overview", err="No recent actions to undo!")
        )

    top = stack[0]

    conn = get_db()

    if top["action_type"] == "ADD_PATIENT":
        conn.execute(
            "DELETE FROM patients WHERE p_id=?",
            (top["ref_id"],)
        )

    elif top["action_type"] == "ADD_DOCTOR":
        conn.execute(
            "DELETE FROM doctors WHERE d_id=?",
            (top["ref_id"],)
        )

    elif top["action_type"] == "ADD_DEPT":
        conn.execute(
            "DELETE FROM departments WHERE dept_id=?",
            (top["ref_id"],)
        )

    conn.execute(
        "DELETE FROM activity_logs WHERE id=?",
        (top["id"],)
    )

    conn.commit()
    conn.close()

    return redirect(
        url_for(
            "overview",
            msg=f"Undo Complete: Reverted '{top['description']}'"
        )
    )


# Initialize database when the application starts
# This also works when deployed with Gunicorn.
init_db()

# RUN LOCAL SERVER
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        use_reloader=False
    )
