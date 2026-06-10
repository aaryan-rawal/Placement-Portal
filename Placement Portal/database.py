import sqlite3
from flask import g
from config import Config
from werkzeug.security import generate_password_hash

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(Config.DATABASE)
        db.row_factory = sqlite3.Row
    return db

def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    db = get_db()

    db.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            is_active INTEGER DEFAULT 1
        )
    ''')

    db.execute('''
        CREATE TABLE IF NOT EXISTS students (
            student_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            collegeName TEXT,
            degree TEXT,
            branch TEXT,
            cgpa REAL,
            graduationYear INTEGER,
            skills TEXT,
            linkedin TEXT,
            github TEXT,
            phoneNumber TEXT,
            emailAddress TEXT,
            homeAddress TEXT,
            resumePath TEXT,
            profilePic TEXT,
            profile_complete INTEGER DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')

    db.execute('''
        CREATE TABLE IF NOT EXISTS companies (
            company_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            company_name TEXT NOT NULL,
            industry TEXT,
            companySize TEXT,
            headquarters TEXT,
            foundedYear INTEGER,
            address TEXT,
            telephone TEXT,
            email TEXT,
            website TEXT,
            hr_contact TEXT,
            description TEXT,
            companyLogo TEXT,
            approval_status TEXT DEFAULT 'pending',
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')

    db.execute('''
        CREATE TABLE IF NOT EXISTS drives (
            drive_id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER,
            job_title TEXT NOT NULL,
            job_description TEXT NOT NULL,
            salary TEXT,
            salaryAmount TEXT,
            salaryNegotiable BOOLEAN,
            location TEXT,
            cgpa_requirement REAL,
            eligible_branches TEXT,
            application_deadline DATE,
            status TEXT DEFAULT 'pending',
            FOREIGN KEY(company_id) REFERENCES companies(company_id)
        )
    ''')

    db.execute('''
        CREATE TABLE IF NOT EXISTS applications (
            application_id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER,
            drive_id INTEGER,
            application_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            status TEXT DEFAULT 'applied',
            UNIQUE(student_id, drive_id),
            FOREIGN KEY(student_id) REFERENCES students(student_id),
            FOREIGN KEY(drive_id) REFERENCES drives(drive_id)
        )
    ''')

    db.execute('''
        CREATE TABLE IF NOT EXISTS education_details (
            education_id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            education_level TEXT NOT NULL,
            institution_name TEXT,
            board_or_university TEXT,
            specialization TEXT,
            percentage_or_cgpa TEXT,
            start_year INTEGER,
            end_year INTEGER,
            FOREIGN KEY(student_id) REFERENCES students(student_id)
        )
    ''')

    for sql in [
        "ALTER TABLE students ADD COLUMN portfolio TEXT",
        "ALTER TABLE students ADD COLUMN projects TEXT",
        "ALTER TABLE students ADD COLUMN certifications TEXT",
        "ALTER TABLE students ADD COLUMN internships TEXT",
        "ALTER TABLE students ADD COLUMN achievements TEXT",
        "ALTER TABLE students ADD COLUMN is_blacklisted INTEGER DEFAULT 0",
        "ALTER TABLE students ADD COLUMN currentAddress TEXT",
        "ALTER TABLE students ADD COLUMN permanentAddress TEXT",
    ]:
        try:
            db.execute(sql)
        except Exception:
            pass

    for sql in [
        "ALTER TABLE companies ADD COLUMN city TEXT",
        "ALTER TABLE companies ADD COLUMN state TEXT",
        "ALTER TABLE companies ADD COLUMN country TEXT",
        "ALTER TABLE companies ADD COLUMN postalCode TEXT",
        "ALTER TABLE companies ADD COLUMN hrPhone TEXT",
        "ALTER TABLE companies ADD COLUMN mission TEXT",
        "ALTER TABLE companies ADD COLUMN workCulture TEXT",
        "ALTER TABLE companies ADD COLUMN hiringProcess TEXT",
        "ALTER TABLE companies ADD COLUMN linkedin TEXT",
        "ALTER TABLE companies ADD COLUMN glassdoor TEXT",
        "ALTER TABLE companies ADD COLUMN benefits TEXT",
        "ALTER TABLE companies ADD COLUMN internshipOpportunities TEXT",
        "ALTER TABLE companies ADD COLUMN remoteWork TEXT",
        "ALTER TABLE companies ADD COLUMN officeLocations TEXT",
        "ALTER TABLE companies ADD COLUMN is_blacklisted INTEGER DEFAULT 0",
        "ALTER TABLE companies ADD COLUMN branchAddress TEXT",
    ]:
        try:
            db.execute(sql)
        except Exception:
            pass

    for sql in [
        "ALTER TABLE drives ADD COLUMN employment_type TEXT",
        "ALTER TABLE drives ADD COLUMN required_skills TEXT",
        "ALTER TABLE drives ADD COLUMN graduation_year INTEGER",
    ]:
        try:
            db.execute(sql)
        except Exception:
            pass

    admin_email = 'admin@placement.com'
    admin_exists = db.execute('SELECT id FROM users WHERE email = ?', (admin_email,)).fetchone()
    if not admin_exists:
        hpwd = generate_password_hash('admin123')
        db.execute('INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)',
                   ('Admin', admin_email, hpwd, 'admin'))

    db.commit()