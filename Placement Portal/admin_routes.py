from flask import Blueprint, render_template, request, redirect, url_for, flash
from database import get_db
from utils import role_req

admin = Blueprint('admin', __name__, url_prefix='/admin')

@admin.route('/dashboard')
@role_req('admin')
def dashboard():
    db = get_db()
    stc  = db.execute('SELECT COUNT(*) as c FROM students').fetchone()['c']
    coc  = db.execute('SELECT COUNT(*) as c FROM companies').fetchone()['c']
    drc  = db.execute('SELECT COUNT(*) as c FROM drives').fetchone()['c']
    apc  = db.execute('SELECT COUNT(*) as c FROM applications').fetchone()['c']
    selc = db.execute("SELECT COUNT(*) as c FROM applications WHERE status = 'selected'").fetchone()['c']
    placement_rate = round((selc / stc * 100), 1) if stc > 0 else 0

    pending_companies = db.execute(
        "SELECT COUNT(*) as c FROM companies WHERE approval_status = 'pending'"
    ).fetchone()['c']
    pending_drives = db.execute(
        "SELECT COUNT(*) as c FROM drives WHERE status = 'pending'"
    ).fetchone()['c']

    recent_apps = db.execute('''
        SELECT a.application_date, a.status, u.name as student_name,
               d.job_title, c.company_name
        FROM applications a
        JOIN students s ON a.student_id = s.student_id
        JOIN users u ON s.user_id = u.id
        JOIN drives d ON a.drive_id = d.drive_id
        JOIN companies c ON d.company_id = c.company_id
        ORDER BY a.application_date DESC
        LIMIT 5
    ''').fetchall()

    return render_template('admin/dashboard.html',
                           stc=stc, coc=coc, drc=drc, apc=apc,
                           selc=selc, placement_rate=placement_rate,
                           pending_companies=pending_companies,
                           pending_drives=pending_drives,
                           recent_apps=recent_apps)

@admin.route('/companies')
@role_req('admin')
def companies():
    db = get_db()
    cos = db.execute(
        'SELECT c.*, u.email, u.name as hr_name, u.is_active FROM companies c JOIN users u ON c.user_id = u.id'
    ).fetchall()
    return render_template('admin/companies.html', cos=cos)

@admin.route('/companies/<int:cid>')
@role_req('admin')
def company_detail(cid):
    db = get_db()
    c = db.execute(
        'SELECT c.*, u.email, u.name as hr_name, u.is_active FROM companies c JOIN users u ON c.user_id = u.id WHERE c.company_id = ?',
        (cid,)
    ).fetchone()
    if not c:
        flash('Company not found.', 'danger')
        return redirect(url_for('admin.companies'))
    return render_template('admin/company_detail.html', c=c)

@admin.route('/companies/approve/<int:cid>', methods=['POST'])
@role_req('admin')
def approve_company(cid):
    db = get_db()
    c = db.execute('SELECT * FROM companies WHERE company_id = ?', (cid,)).fetchone()
    if not c['companyLogo']:
        flash('Cannot approve: company has not uploaded a logo.', 'danger')
        return redirect(url_for('admin.company_detail', cid=cid))
    if not c['industry'] or not c['headquarters'] or not c['address'] or not c['telephone'] or not c['email'] or not c['website']:
        flash('Cannot approve: company profile is incomplete. All fields must be filled.', 'danger')
        return redirect(url_for('admin.company_detail', cid=cid))
    db.execute("UPDATE companies SET approval_status = 'approved' WHERE company_id = ?", (cid,))
    db.commit()
    flash('Company approved.', 'success')
    return redirect(url_for('admin.company_detail', cid=cid))

@admin.route('/companies/reject/<int:cid>', methods=['POST'])
@role_req('admin')
def reject_company(cid):
    db = get_db()
    db.execute("UPDATE companies SET approval_status = 'rejected' WHERE company_id = ?", (cid,))
    db.commit()
    flash('Company rejected.', 'danger')
    return redirect(url_for('admin.company_detail', cid=cid))

@admin.route('/companies/delete/<int:cid>', methods=['POST'])
@role_req('admin')
def delete_company(cid):
    db = get_db()
    c = db.execute('SELECT user_id FROM companies WHERE company_id = ?', (cid,)).fetchone()
    if not c:
        flash('Company not found.', 'danger')
        return redirect(url_for('admin.companies'))
    db.execute('DELETE FROM drives WHERE company_id = ?', (cid,))
    db.execute('DELETE FROM companies WHERE company_id = ?', (cid,))
    db.execute('DELETE FROM users WHERE id = ?', (c['user_id'],))
    db.commit()
    flash('Company deleted permanently.', 'success')
    return redirect(url_for('admin.companies'))

@admin.route('/companies/blacklist/<int:cid>', methods=['POST'])
@role_req('admin')
def blacklist_company(cid):
    db = get_db()
    c = db.execute('SELECT user_id FROM companies WHERE company_id = ?', (cid,)).fetchone()
    if not c:
        flash('Company not found.', 'danger')
        return redirect(url_for('admin.companies'))
    db.execute('UPDATE companies SET is_blacklisted = 1 WHERE company_id = ?', (cid,))
    db.execute('UPDATE users SET is_active = 0 WHERE id = ?', (c['user_id'],))
    db.commit()
    flash('Company blacklisted.', 'warning')
    return redirect(url_for('admin.company_detail', cid=cid))

@admin.route('/companies/unblacklist/<int:cid>', methods=['POST'])
@role_req('admin')
def unblacklist_company(cid):
    db = get_db()
    c = db.execute('SELECT user_id FROM companies WHERE company_id = ?', (cid,)).fetchone()
    if not c:
        flash('Company not found.', 'danger')
        return redirect(url_for('admin.companies'))
    db.execute('UPDATE companies SET is_blacklisted = 0 WHERE company_id = ?', (cid,))
    db.execute('UPDATE users SET is_active = 1 WHERE id = ?', (c['user_id'],))
    db.commit()
    flash('Company removed from blacklist.', 'success')
    return redirect(url_for('admin.company_detail', cid=cid))

@admin.route('/students')
@role_req('admin')
def students():
    db = get_db()
    sts = db.execute(
        'SELECT s.*, u.name, u.email, u.is_active FROM students s JOIN users u ON s.user_id = u.id'
    ).fetchall()
    return render_template('admin/students.html', sts=sts)

@admin.route('/students/delete/<int:sid>', methods=['POST'])
@role_req('admin')
def delete_student(sid):
    db = get_db()
    s = db.execute('SELECT user_id FROM students WHERE student_id = ?', (sid,)).fetchone()
    if not s:
        flash('Student not found.', 'danger')
        return redirect(url_for('admin.students'))
    db.execute('DELETE FROM applications WHERE student_id = ?', (sid,))
    db.execute('DELETE FROM education_details WHERE student_id = ?', (sid,))
    db.execute('DELETE FROM students WHERE student_id = ?', (sid,))
    db.execute('DELETE FROM users WHERE id = ?', (s['user_id'],))
    db.commit()
    flash('Student deleted permanently.', 'success')
    return redirect(url_for('admin.students'))

@admin.route('/students/blacklist/<int:sid>', methods=['POST'])
@role_req('admin')
def blacklist_student(sid):
    db = get_db()
    s = db.execute('SELECT user_id FROM students WHERE student_id = ?', (sid,)).fetchone()
    if not s:
        flash('Student not found.', 'danger')
        return redirect(url_for('admin.students'))
    db.execute('UPDATE students SET is_blacklisted = 1 WHERE student_id = ?', (sid,))
    db.execute('UPDATE users SET is_active = 0 WHERE id = ?', (s['user_id'],))
    db.commit()
    flash('Student blacklisted.', 'warning')
    return redirect(url_for('admin.students'))

@admin.route('/students/unblacklist/<int:sid>', methods=['POST'])
@role_req('admin')
def unblacklist_student(sid):
    db = get_db()
    s = db.execute('SELECT user_id FROM students WHERE student_id = ?', (sid,)).fetchone()
    if not s:
        flash('Student not found.', 'danger')
        return redirect(url_for('admin.students'))
    db.execute('UPDATE students SET is_blacklisted = 0 WHERE student_id = ?', (sid,))
    db.execute('UPDATE users SET is_active = 1 WHERE id = ?', (s['user_id'],))
    db.commit()
    flash('Student removed from blacklist.', 'success')
    return redirect(url_for('admin.students'))

@admin.route('/drives')
@role_req('admin')
def drives():
    db = get_db()
    drs = db.execute(
        'SELECT d.*, c.company_name FROM drives d JOIN companies c ON d.company_id = c.company_id'
    ).fetchall()
    return render_template('admin/drives.html', drs=drs)

@admin.route('/drives/approve/<int:did>', methods=['POST'])
@role_req('admin')
def approve_drive(did):
    db = get_db()
    db.execute("UPDATE drives SET status = 'approved' WHERE drive_id = ?", (did,))
    db.commit()
    flash('Drive approved.', 'success')
    return redirect(url_for('admin.drives'))

@admin.route('/drives/reject/<int:did>', methods=['POST'])
@role_req('admin')
def reject_drive(did):
    db = get_db()
    db.execute("UPDATE drives SET status = 'rejected' WHERE drive_id = ?", (did,))
    db.commit()
    flash('Drive rejected.', 'danger')
    return redirect(url_for('admin.drives'))

@admin.route('/applications')
@role_req('admin')
def applications():
    db = get_db()
    aps = db.execute('''
        SELECT a.*, u.name as student_name, d.job_title, c.company_name
        FROM applications a
        JOIN students s ON a.student_id = s.student_id
        JOIN users u ON s.user_id = u.id
        JOIN drives d ON a.drive_id = d.drive_id
        JOIN companies c ON d.company_id = c.company_id
    ''').fetchall()
    return render_template('admin/applications.html', aps=aps)

@admin.route('/analytics')
@role_req('admin')
def analytics():
    db = get_db()
    status_rows = db.execute('SELECT status, COUNT(*) as c FROM applications GROUP BY status').fetchall()
    status_labels = [r['status'].capitalize() for r in status_rows]
    status_data   = [r['c'] for r in status_rows]

    top_companies = db.execute('''
        SELECT c.company_name, COUNT(a.application_id) as total
        FROM applications a
        JOIN drives d ON a.drive_id = d.drive_id
        JOIN companies c ON d.company_id = c.company_id
        GROUP BY c.company_id ORDER BY total DESC LIMIT 5
    ''').fetchall()
    company_labels = [r['company_name'] for r in top_companies]
    company_data   = [r['total'] for r in top_companies]

    drive_rows = db.execute('SELECT status, COUNT(*) as c FROM drives GROUP BY status').fetchall()
    drive_labels = [r['status'].capitalize() for r in drive_rows]
    drive_data   = [r['c'] for r in drive_rows]

    branch_rows = db.execute('''
        SELECT branch, COUNT(*) as c FROM students
        WHERE branch IS NOT NULL AND branch != ''
        GROUP BY branch ORDER BY c DESC LIMIT 8
    ''').fetchall()
    branch_labels = [r['branch'] for r in branch_rows]
    branch_data   = [r['c'] for r in branch_rows]

    total_students  = db.execute('SELECT COUNT(*) as c FROM students').fetchone()['c']
    total_companies = db.execute('SELECT COUNT(*) as c FROM companies').fetchone()['c']
    total_drives    = db.execute('SELECT COUNT(*) as c FROM drives').fetchone()['c']
    total_apps      = db.execute('SELECT COUNT(*) as c FROM applications').fetchone()['c']
    selected_count  = db.execute("SELECT COUNT(*) as c FROM applications WHERE status='selected'").fetchone()['c']
    placement_rate  = round((selected_count / total_students * 100), 1) if total_students > 0 else 0

    return render_template('admin/analytics.html',
                           status_labels=status_labels, status_data=status_data,
                           company_labels=company_labels, company_data=company_data,
                           drive_labels=drive_labels, drive_data=drive_data,
                           branch_labels=branch_labels, branch_data=branch_data,
                           total_students=total_students, total_companies=total_companies,
                           total_drives=total_drives, total_apps=total_apps,
                           selected_count=selected_count, placement_rate=placement_rate)

@admin.route('/blacklist')
@role_req('admin')
def blacklist():
    db = get_db()
    bl_students = db.execute('''
        SELECT s.student_id, s.branch, s.cgpa, s.is_blacklisted, u.name, u.email, u.is_active
        FROM students s JOIN users u ON s.user_id = u.id WHERE s.is_blacklisted = 1
    ''').fetchall()
    bl_companies = db.execute('''
        SELECT c.company_id, c.company_name, c.industry, c.is_blacklisted, u.email, u.is_active
        FROM companies c JOIN users u ON c.user_id = u.id WHERE c.is_blacklisted = 1
    ''').fetchall()
    return render_template('admin/blacklist.html', bl_students=bl_students, bl_companies=bl_companies)

@admin.route('/search_students')
@role_req('admin')
def search_students():
    db = get_db()
    sts = db.execute('SELECT s.*, u.name, u.email FROM students s JOIN users u ON s.user_id = u.id').fetchall()
    return render_template('admin/search_students.html', sts=sts)

@admin.route('/search_companies')
@role_req('admin')
def search_companies():
    db = get_db()
    cos = db.execute('SELECT c.*, u.email, u.name as hr_name FROM companies c JOIN users u ON c.user_id = u.id').fetchall()
    return render_template('admin/search_companies.html', cos=cos)