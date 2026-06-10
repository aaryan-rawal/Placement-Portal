import sqlite3
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from database import get_db
from utils import role_req
import os
from werkzeug.utils import secure_filename
from config import Config

student = Blueprint('student', __name__, url_prefix='/student')

EDUCATION_LEVELS = ['10th', '12th', 'Diploma', 'Undergrad', 'Postgrad', 'Other']

@student.route('/dashboard')
@role_req('student')
def dashboard():
    db = get_db()
    s = db.execute('SELECT * FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
    aps = db.execute('''
        SELECT a.*, d.job_title, c.company_name
        FROM applications a
        JOIN drives d ON a.drive_id = d.drive_id
        JOIN companies c ON d.company_id = c.company_id
        WHERE a.student_id = ?
    ''', (s['student_id'],)).fetchall()

    total       = len(aps)
    shortlisted = sum(1 for a in aps if a['status'] == 'shortlisted')
    selected    = sum(1 for a in aps if a['status'] == 'selected')
    rejected    = sum(1 for a in aps if a['status'] == 'rejected')
    recent      = aps[:5]

    return render_template('student/dashboard.html',
                           s=s, aps=aps, recent=recent,
                           total=total, shortlisted=shortlisted,
                           selected=selected, rejected=rejected)

@student.route('/profile')
@role_req('student')
def profile():
    db = get_db()
    s = db.execute(
        'SELECT s.*, u.name, u.email FROM students s JOIN users u ON s.user_id = u.id WHERE s.user_id = ?',
        (session['uid'],)
    ).fetchone()
    edu = db.execute(
        'SELECT * FROM education_details WHERE student_id = ? ORDER BY education_id',
        (s['student_id'],)
    ).fetchall()
    return render_template('student/profile.html', s=s, edu=edu)

@student.route('/editprofile', methods=['GET', 'POST'])
@role_req('student')
def editprofile():
    from utils import allowedResume, allowedImage
    db = get_db()
    if request.method == 'POST':
        cn  = request.form.get('collegeName')
        dg  = request.form.get('degree')
        br  = request.form.get('branch')
        cg  = request.form.get('cgpa')
        gy  = request.form.get('graduationYear')
        sk  = request.form.get('skills')
        li  = request.form.get('linkedin')
        gh  = request.form.get('github')
        pn  = request.form.get('phoneNumber')
        ea  = request.form.get('emailAddress')
        pma = request.form.get('permanentAddress')
        cua = request.form.get('currentAddress')
        pf  = request.form.get('portfolio')
        pr  = request.form.get('projects')
        ct  = request.form.get('certifications')
        it  = request.form.get('internships')
        ac  = request.form.get('achievements')

        resume_file = request.files.get('resume')
        pic_file    = request.files.get('profilePic')
        resume_path = None
        pic_path    = None

        if resume_file and allowedResume(resume_file.filename):
            filename   = secure_filename(resume_file.filename)
            resume_dir = os.path.join('static', 'resumes')
            os.makedirs(resume_dir, exist_ok=True)
            resume_file.save(os.path.join(resume_dir, filename))
            resume_path = f'resumes/{filename}'

        if pic_file and allowedImage(pic_file.filename):
            filename = secure_filename(pic_file.filename)
            pic_dir  = os.path.join('static', 'images', 'profilepics')
            os.makedirs(pic_dir, exist_ok=True)
            pic_file.save(os.path.join(pic_dir, filename))
            pic_path = f'images/profilepics/{filename}'

        s = db.execute('SELECT resumePath, profilePic FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
        final_resume = resume_path if resume_path else s['resumePath']
        final_pic    = pic_path    if pic_path    else s['profilePic']

        db.execute('''UPDATE students
                      SET collegeName=?, degree=?, branch=?, cgpa=?, graduationYear=?, skills=?,
                          linkedin=?, github=?, phoneNumber=?, emailAddress=?,
                          permanentAddress=?, currentAddress=?,
                          resumePath=?, profilePic=?, profile_complete=1,
                          portfolio=?, projects=?, certifications=?, internships=?, achievements=?
                      WHERE user_id=?''',
                   (cn, dg, br, cg, gy, sk, li, gh, pn, ea,
                    pma, cua, final_resume, final_pic,
                    pf, pr, ct, it, ac, session['uid']))
        db.commit()
        flash('Profile updated.', 'success')
        return redirect(url_for('student.profile'))

    s   = db.execute('SELECT * FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
    edu = db.execute(
        'SELECT * FROM education_details WHERE student_id = ? ORDER BY education_id',
        (s['student_id'],)
    ).fetchall()
    return render_template('student/editprofile.html', s=s, edu=edu, education_levels=EDUCATION_LEVELS)

@student.route('/education/add', methods=['POST'])
@role_req('student')
def add_education():
    db = get_db()
    s     = db.execute('SELECT student_id FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
    level = request.form.get('education_level')
    inst  = request.form.get('institution_name')
    board = request.form.get('board_or_university')
    spec  = request.form.get('specialization')
    pct   = request.form.get('percentage_or_cgpa')
    sy    = request.form.get('start_year') or None
    ey    = request.form.get('end_year') or None

    if not level or not inst:
        flash('Education level and institution name are required.', 'danger')
        return redirect(url_for('student.editprofile'))

    db.execute('''INSERT INTO education_details
                  (student_id, education_level, institution_name, board_or_university,
                   specialization, percentage_or_cgpa, start_year, end_year)
                  VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
               (s['student_id'], level, inst, board, spec, pct, sy, ey))
    db.commit()
    flash('Education entry added.', 'success')
    return redirect(url_for('student.editprofile'))

@student.route('/education/delete/<int:eid>', methods=['POST'])
@role_req('student')
def delete_education(eid):
    db = get_db()
    s     = db.execute('SELECT student_id FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
    entry = db.execute('SELECT * FROM education_details WHERE education_id = ? AND student_id = ?',
                       (eid, s['student_id'])).fetchone()
    if not entry:
        flash('Entry not found.', 'danger')
        return redirect(url_for('student.editprofile'))

    # Block deletion of last 10th, 12th, or Undergrad entry
    mandatory = ['10th', '12th', 'Undergrad']
    if entry['education_level'] in mandatory:
        count = db.execute(
            'SELECT COUNT(*) as c FROM education_details WHERE student_id = ? AND education_level = ?',
            (s['student_id'], entry['education_level'])
        ).fetchone()['c']
        if count <= 1:
            flash(f'{entry["education_level"]} is mandatory and cannot be removed.', 'danger')
            return redirect(url_for('student.editprofile'))

    db.execute('DELETE FROM education_details WHERE education_id = ? AND student_id = ?',
               (eid, s['student_id']))
    db.commit()
    flash('Education entry removed.', 'success')
    return redirect(url_for('student.editprofile'))

@student.route('/education/edit/<int:eid>', methods=['GET', 'POST'])
@role_req('student')
def edit_education(eid):
    db = get_db()
    s     = db.execute('SELECT * FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
    entry = db.execute('SELECT * FROM education_details WHERE education_id = ? AND student_id = ?',
                       (eid, s['student_id'])).fetchone()
    if not entry:
        flash('Education entry not found.', 'danger')
        return redirect(url_for('student.editprofile'))

    if request.method == 'POST':
        level = request.form.get('education_level')
        inst  = request.form.get('institution_name')
        board = request.form.get('board_or_university')
        spec  = request.form.get('specialization')
        pct   = request.form.get('percentage_or_cgpa')
        sy    = request.form.get('start_year') or None
        ey    = request.form.get('end_year') or None

        db.execute('''UPDATE education_details
                      SET education_level=?, institution_name=?, board_or_university=?,
                          specialization=?, percentage_or_cgpa=?, start_year=?, end_year=?
                      WHERE education_id=? AND student_id=?''',
                   (level, inst, board, spec, pct, sy, ey, eid, s['student_id']))
        db.commit()
        flash('Education entry updated.', 'success')
        return redirect(url_for('student.editprofile'))

    edu_all = db.execute(
        'SELECT * FROM education_details WHERE student_id = ? ORDER BY education_id',
        (s['student_id'],)
    ).fetchall()
    return render_template('student/editprofile.html', s=s, edu=edu_all,
                           education_levels=EDUCATION_LEVELS, edit_entry=entry)

@student.route('/drives')
@role_req('student')
def drives():
    db = get_db()
    drs = db.execute('''
        SELECT d.*, c.company_name FROM drives d
        JOIN companies c ON d.company_id = c.company_id
        WHERE d.status = 'approved'
    ''').fetchall()
    return render_template('student/drives.html', drs=drs)

@student.route('/drivedetails/<int:did>')
@role_req('student')
def drivedetails(did):
    db = get_db()
    dr = db.execute('''
        SELECT d.*, c.company_name, c.description FROM drives d
        JOIN companies c ON d.company_id = c.company_id
        WHERE d.drive_id = ? AND d.status = 'approved'
    ''', (did,)).fetchone()
    if not dr:
        flash('Drive not found.', 'danger')
        return redirect(url_for('student.drives'))
    s  = db.execute('SELECT student_id FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
    ap = db.execute('SELECT * FROM applications WHERE student_id = ? AND drive_id = ?',
                    (s['student_id'], did)).fetchone()
    return render_template('student/drivedetails.html', dr=dr, ap=ap)

@student.route('/apply/<int:did>', methods=['POST'])
@role_req('student')
def apply(did):
    db = get_db()
    s  = db.execute('SELECT * FROM students WHERE user_id = ?', (session['uid'],)).fetchone()

    if not s['profile_complete']:
        flash('Please complete your profile before applying.', 'warning')
        return redirect(url_for('student.editprofile'))

    dr = db.execute('SELECT * FROM drives WHERE drive_id = ?', (did,)).fetchone()
    if not dr or dr['status'] != 'approved':
        flash('Invalid drive.', 'danger')
        return redirect(url_for('student.drives'))

    if s['cgpa'] is None or s['cgpa'] < dr['cgpa_requirement']:
        flash('You do not meet the CGPA requirement.', 'danger')
        return redirect(url_for('student.drivedetails', did=did))

    try:
        db.execute('INSERT INTO applications (student_id, drive_id) VALUES (?, ?)', (s['student_id'], did))
        db.commit()
        flash('Applied successfully.', 'success')
    except sqlite3.IntegrityError:
        flash('You have already applied to this drive.', 'warning')

    return redirect(url_for('student.drivedetails', did=did))

@student.route('/applications')
@role_req('student')
def applications():
    db = get_db()
    s   = db.execute('SELECT student_id FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
    aps = db.execute('''
        SELECT a.*, d.job_title, c.company_name FROM applications a
        JOIN drives d ON a.drive_id = d.drive_id
        JOIN companies c ON d.company_id = c.company_id
        WHERE a.student_id = ?
    ''', (s['student_id'],)).fetchall()
    return render_template('student/applications.html', aps=aps)

@student.route('/placementhistory')
@role_req('student')
def placementhistory():
    db = get_db()
    s   = db.execute('SELECT * FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
    history = db.execute('''
        SELECT a.application_date, a.status,
               d.job_title, d.location, d.salaryAmount, d.salaryNegotiable,
               c.company_name, c.industry
        FROM applications a
        JOIN drives d ON a.drive_id = d.drive_id
        JOIN companies c ON d.company_id = c.company_id
        WHERE a.student_id = ?
        ORDER BY a.application_date DESC
    ''', (s['student_id'],)).fetchall()

    total       = len(history)
    shortlisted = sum(1 for h in history if h['status'] == 'shortlisted')
    selected    = sum(1 for h in history if h['status'] == 'selected')
    rejected    = sum(1 for h in history if h['status'] == 'rejected')

    return render_template('student/placementhistory.html',
                           history=history, s=s,
                           total=total, shortlisted=shortlisted,
                           selected=selected, rejected=rejected)

@student.route('/companysearch')
@role_req('student')
def companysearch():
    db = get_db()
    cos = db.execute("SELECT * FROM companies WHERE approval_status = 'approved'").fetchall()
    return render_template('student/companysearch.html', cos=cos)

@student.route('/recommendeddrives')
@role_req('student')
def recommendeddrives():
    db = get_db()
    s = db.execute('SELECT * FROM students WHERE user_id = ?', (session['uid'],)).fetchone()
    if not s['profile_complete']:
        flash('Please complete your profile to see recommended drives.', 'warning')
        return redirect(url_for('student.editprofile'))
    drs = db.execute('''
        SELECT d.*, c.company_name FROM drives d
        JOIN companies c ON d.company_id = c.company_id
        WHERE d.status = 'approved'
        AND d.cgpa_requirement <= ?
        AND (d.eligible_branches LIKE ? OR d.eligible_branches = 'All')
    ''', (s['cgpa'], f"%{s['branch']}%")).fetchall()
    return render_template('student/recommendeddrives.html', drs=drs)