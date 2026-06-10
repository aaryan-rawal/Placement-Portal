from functools import wraps
from flask import session, flash, redirect, url_for

def allowedResume(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() == 'pdf'

def allowedImage(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'jpg', 'jpeg', 'png'}

def role_req(role):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'uid' not in session:
                flash('Please log in to access this page.', 'warning')
                return redirect(url_for('auth.login'))
            if session.get('role') != role:
                flash('You do not have permission to access this page.', 'danger')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator
