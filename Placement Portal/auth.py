from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db

auth = Blueprint('auth', __name__)

@auth.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        em = request.form.get('email')
        pwd = request.form.get('password')
        
        db = get_db()
        u = db.execute('SELECT * FROM users WHERE email = ?', (em,)).fetchone()
        
        if u and check_password_hash(u['password'], pwd):
            if u['is_active'] == 0:
                flash('Your account is deactivated.', 'danger')
                return redirect(url_for('auth.login'))
                
            session['uid'] = u['id']
            session['role'] = u['role']
            session['name'] = u['name']
            
            if u['role'] == 'admin':
                return redirect(url_for('admin.dashboard'))
            elif u['role'] == 'company':
                return redirect(url_for('company.dashboard'))
            elif u['role'] == 'student':
                return redirect(url_for('student.dashboard'))
        else:
            flash('Invalid email or password.', 'danger')
            
    return render_template('login.html')

@auth.route('/register/student', methods=['GET', 'POST'])
def register_student():
    if request.method == 'POST':
        nm = request.form.get('name')
        em = request.form.get('email')
        pwd = request.form.get('password')
        
        db = get_db()
        u = db.execute('SELECT id FROM users WHERE email = ?', (em,)).fetchone()
        if u:
            flash('Email already registered.', 'danger')
            return redirect(url_for('auth.register_student'))
            
        hpwd = generate_password_hash(pwd)
        cur = db.execute('INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)',
                         (nm, em, hpwd, 'student'))
        uid = cur.lastrowid
        db.execute('INSERT INTO students (user_id) VALUES (?)', (uid,))
        db.commit()
        
        flash('Registration successful. Please log in.', 'success')
        return redirect(url_for('auth.login'))
        
    return render_template('registerstudent.html')

@auth.route('/register/company', methods=['GET', 'POST'])
def register_company():
    if request.method == 'POST':
        nm = request.form.get('name')
        em = request.form.get('email')
        pwd = request.form.get('password')
        cnm = request.form.get('company_name')
        
        db = get_db()
        u = db.execute('SELECT id FROM users WHERE email = ?', (em,)).fetchone()
        if u:
            flash('Email already registered.', 'danger')
            return redirect(url_for('auth.register_company'))
            
        hpwd = generate_password_hash(pwd)
        cur = db.execute('INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)',
                         (nm, em, hpwd, 'company'))
        uid = cur.lastrowid
        db.execute('INSERT INTO companies (user_id, company_name) VALUES (?, ?)', (uid, cnm))
        db.commit()
        
        flash('Registration successful. Wait for admin approval.', 'success')
        return redirect(url_for('auth.login'))
        
    return render_template('registercompany.html')

@auth.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully.', 'success')
    return redirect(url_for('index'))
