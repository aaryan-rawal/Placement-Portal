from flask import Flask, render_template, g
from config import Config
from database import close_connection, init_db
from auth import auth
from admin_routes import admin
from student_routes import student
from company_routes import company
import os

app = Flask(__name__)
app.config.from_object(Config)

app.register_blueprint(auth)
app.register_blueprint(admin)
app.register_blueprint(student)
app.register_blueprint(company)

@app.teardown_appcontext
def teardown_db(exception):
    close_connection(exception)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/search_companies')
def search_companies():
    return render_template('search_companies.html')

if __name__ == '__main__':
    with app.app_context():
        init_db()
    app.run(debug=True, host='0.0.0.0')
