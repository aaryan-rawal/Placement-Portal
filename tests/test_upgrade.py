from flask_migrate import downgrade, upgrade
from app import app
from models import db, Application, Slot, History
from sqlalchemy import text


def test_preserves_preexisting_booking():
    with app.app_context():
        downgrade(revision="f6a4d0e3c852")
        for statement in [
            "INSERT INTO users(id,name,email,password,role,active,version,verified,created) VALUES (42,'a','a@example.org','x','student',true,1,true,CURRENT_TIMESTAMP),(43,'b','b@example.org','x','company',true,1,true,CURRENT_TIMESTAMP)",
            "INSERT INTO student(id,details) VALUES(42,'{}')",
            "INSERT INTO company(id,name,status,details) VALUES (43,'ABC','approved','{}')",
            "INSERT INTO drive(id,company_id,title,description,location,kind,cgpa,status,deadline) VALUES (9,43,'Engineer','Python','Mumbai','Job',7,'approved','2030-01-01')",
            "INSERT INTO application(id,student_id,drive_id,created,status) VALUES (10,42,9,CURRENT_TIMESTAMP,'shortlisted')",
            "INSERT INTO round(id,\"driveId\",name) VALUES (11,9,'Test')",
            'INSERT INTO slot(id,"roundId","applicationId","studentId","startsAt","endsAt",venue) VALUES(12,11,10,42,\'2030-01-02 10:00:00\',\'2030-01-02 11:00:00\',\'Hall\')',
        ]:
            db.session.execute(text(statement))
        db.session.commit()
        db.session.remove()
        upgrade()
        assert db.session.get(Slot, 12).applicationId == 10
        assert db.session.get(Application, 10).student_id == 42
        assert History.query.filter_by(application_id=10).count() == 2
