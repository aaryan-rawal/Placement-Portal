from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from database import get_db
from utils import role_req

company = Blueprint('company', __name__, url_prefix='/company')

@company.route('/dashboard')
@role_req('company')
def dashboard():
    db = get_db()
    c = db.execute('SELECT * FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
    if not c:
        return redirect(url_for('auth.login'))
    drs = db.execute('SELECT * FROM drives WHERE company_id = ?', (c['company_id'],)).fetchall()
    total_applicants = 0
    for d in drs:
        cnt = db.execute('SELECT COUNT(*) as c FROM applications WHERE drive_id = ?', (d['drive_id'],)).fetchone()['c']
        total_applicants += cnt
    return render_template('company/dashboard.html', c=c, drs=drs, total_applicants=total_applicants)

@company.route('/profile', methods=['GET', 'POST'])
@role_req('company')
def profile():
    from utils import allowedImage
    from werkzeug.utils import secure_filename
    import os
    db = get_db()
    if request.method == 'POST':
        wb   = request.form.get('website')
        hc   = request.form.get('hr_contact')
        ds   = request.form.get('description')
        ind  = request.form.get('industry')
        cs   = request.form.get('companySize')
        hq   = request.form.get('headquarters')
        fy   = request.form.get('foundedYear')
        addr = request.form.get('address')
        ba   = request.form.get('branchAddress')
        tel  = request.form.get('telephone')
        em   = request.form.get('email')

        logo_file = request.files.get('companyLogo')
        logo_path = None

        if logo_file and allowedImage(logo_file.filename):
            filename = secure_filename(logo_file.filename)
            logo_dir = os.path.join('static', 'logos')
            os.makedirs(logo_dir, exist_ok=True)
            logo_file.save(os.path.join(logo_dir, filename))
            logo_path = f'logos/{filename}'

        c = db.execute('SELECT companyLogo FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
        final_logo = logo_path if logo_path else c['companyLogo']

        if not final_logo:
            flash('Company logo is mandatory.', 'danger')
            return redirect(url_for('company.profile'))

        db.execute('''UPDATE companies
                      SET website=?, hr_contact=?, description=?, industry=?, companySize=?,
                          headquarters=?, foundedYear=?, address=?, branchAddress=?,
                          telephone=?, email=?, companyLogo=?
                      WHERE user_id=?''',
                   (wb, hc, ds, ind, cs, hq, fy, addr, ba, tel, em, final_logo, session['uid']))
        db.commit()
        flash('Profile updated.', 'success')
        return redirect(url_for('company.profile'))

    c = db.execute('SELECT * FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
    return render_template('company/profile.html', c=c)

@company.route('/createdrive', methods=['GET', 'POST'])
@role_req('company')
def createdrive():
    db = get_db()
    c = db.execute('SELECT company_id, approval_status FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
    if c['approval_status'] != 'approved':
        flash('Your company must be approved by admin to create drives.', 'warning')
        return redirect(url_for('company.dashboard'))

    if request.method == 'POST':
        jt = request.form.get('job_title')
        jd = request.form.get('job_description')
        sl = request.form.get('salary')
        sa = request.form.get('salaryAmount')
        sn = True if request.form.get('salaryNegotiable') == 'on' else False
        lc = request.form.get('location')
        cr = request.form.get('cgpa_requirement')
        eb = request.form.get('eligible_branches')
        ad = request.form.get('application_deadline')

        db.execute('''INSERT INTO drives
                      (company_id, job_title, job_description, salary, salaryAmount, salaryNegotiable,
                       location, cgpa_requirement, eligible_branches, application_deadline)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                   (c['company_id'], jt, jd, sl, sa, sn, lc, cr, eb, ad))
        db.commit()
        flash('Drive created and pending admin approval.', 'success')
        return redirect(url_for('company.drives'))

    return render_template('company/createdrive.html')

@company.route('/drives')
@role_req('company')
def drives():
    db = get_db()
    c = db.execute('SELECT company_id FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
    drs = db.execute('SELECT * FROM drives WHERE company_id = ?', (c['company_id'],)).fetchall()
    return render_template('company/drives.html', drs=drs)

@company.route('/editdrive/<int:did>', methods=['GET', 'POST'])
@role_req('company')
def editdrive(did):
    db = get_db()
    c  = db.execute('SELECT company_id FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
    dr = db.execute('SELECT * FROM drives WHERE drive_id = ? AND company_id = ?', (did, c['company_id'])).fetchone()

    if not dr:
        flash('Drive not found.', 'danger')
        return redirect(url_for('company.drives'))

    if request.method == 'POST':
        jt = request.form.get('job_title')
        jd = request.form.get('job_description')
        sl = request.form.get('salary')
        sa = request.form.get('salaryAmount')
        sn = True if request.form.get('salaryNegotiable') == 'on' else False
        lc = request.form.get('location')
        cr = request.form.get('cgpa_requirement')
        eb = request.form.get('eligible_branches')
        ad = request.form.get('application_deadline')

        db.execute('''UPDATE drives
                      SET job_title=?, job_description=?, salary=?, salaryAmount=?, salaryNegotiable=?,
                          location=?, cgpa_requirement=?, eligible_branches=?, application_deadline=?
                      WHERE drive_id=?''',
                   (jt, jd, sl, sa, sn, lc, cr, eb, ad, did))
        db.commit()
        flash('Drive updated.', 'success')
        return redirect(url_for('company.drives'))

    return render_template('company/editdrive.html', dr=dr)

@company.route('/closedrive/<int:did>', methods=['POST'])
@role_req('company')
def closedrive(did):
    db = get_db()
    c  = db.execute('SELECT company_id FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
    dr = db.execute('SELECT * FROM drives WHERE drive_id = ? AND company_id = ?', (did, c['company_id'])).fetchone()
    if not dr:
        flash('Drive not found.', 'danger')
        return redirect(url_for('company.drives'))
    db.execute("UPDATE drives SET status = 'closed' WHERE drive_id = ?", (did,))
    db.commit()
    flash('Drive closed.', 'success')
    return redirect(url_for('company.drives'))

@company.route('/deletedrive/<int:did>', methods=['POST'])
@role_req('company')
def deletedrive(did):
    db = get_db()
    c  = db.execute('SELECT company_id FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
    dr = db.execute('SELECT * FROM drives WHERE drive_id = ? AND company_id = ?', (did, c['company_id'])).fetchone()
    if not dr:
        flash('Drive not found.', 'danger')
        return redirect(url_for('company.drives'))
    db.execute('DELETE FROM applications WHERE drive_id = ?', (did,))
    db.execute('DELETE FROM drives WHERE drive_id = ?', (did,))
    db.commit()
    flash('Drive deleted.', 'success')
    return redirect(url_for('company.drives'))

@company.route('/drivedetails/<int:did>')
@role_req('company')
def drivedetails(did):
    db = get_db()
    c  = db.execute('SELECT company_id FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
    dr = db.execute('SELECT * FROM drives WHERE drive_id = ? AND company_id = ?', (did, c['company_id'])).fetchone()
    if not dr:
        flash('Drive not found.', 'danger')
        return redirect(url_for('company.drives'))
    return render_template('company/drivedetails.html', dr=dr)

@company.route('/applicants/<int:did>')
@role_req('company')
def applicants(did):
    db = get_db()
    c  = db.execute('SELECT company_id FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()
    dr = db.execute('SELECT * FROM drives WHERE drive_id = ? AND company_id = ?', (did, c['company_id'])).fetchone()
    if not dr:
        flash('Drive not found.', 'danger')
        return redirect(url_for('company.drives'))

    aps = db.execute('''
        SELECT a.application_id, a.status, a.application_date,
               s.student_id, s.branch, s.cgpa, s.resumePath, s.profilePic,
               u.name, u.email
        FROM applications a
        JOIN students s ON a.student_id = s.student_id
        JOIN users u ON s.user_id = u.id
        WHERE a.drive_id = ?
        ORDER BY a.application_date DESC
    ''', (did,)).fetchall()

    total       = len(aps)
    shortlisted = sum(1 for a in aps if a['status'] == 'shortlisted')
    selected    = sum(1 for a in aps if a['status'] == 'selected')
    rejected    = sum(1 for a in aps if a['status'] == 'rejected')

    return render_template('company/applicants.html',
                           dr=dr, aps=aps,
                           total=total, shortlisted=shortlisted,
                           selected=selected, rejected=rejected)

@company.route('/applicants/<int:did>/update_status/<int:aid>', methods=['POST'])
@role_req('company')
def update_applicant_status(did, aid):
    db = get_db()
    c  = db.execute('SELECT company_id FROM companies WHERE user_id = ?', (session['uid'],)).fetchone()

    owns = db.execute('''
        SELECT a.application_id FROM applications a
        JOIN drives d ON a.drive_id = d.drive_id
        WHERE a.application_id = ? AND a.drive_id = ? AND d.company_id = ?
    ''', (aid, did, c['company_id'])).fetchone()

    if not owns:
        flash('Application not found.', 'danger')
        return redirect(url_for('company.applicants', did=did))

    new_status = request.form.get('status')
    if new_status not in ['applied', 'shortlisted', 'selected', 'rejected']:
        flash('Invalid status.', 'danger')
        return redirect(url_for('company.applicants', did=did))

    db.execute('UPDATE applications SET status = ? WHERE application_id = ?', (new_status, aid))
    db.commit()
    flash(f'Status updated to {new_status}.', 'success')
    return redirect(url_for('company.applicants', did=did))

@company.route('/companyanalytics')
@role_req('company')
def companyanalytics():
    return render_template('company/companyanalytics.html')