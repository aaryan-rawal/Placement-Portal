import os, tempfile, secrets, statistics, time, math
from pathlib import Path
from datetime import timedelta
from flask_migrate import upgrade


def run():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(
            DATABASE_URL="sqlite:///" + (Path(tmp) / "bench.db").as_posix(),
            REDIS_URL="",
            SECRET_KEY=secrets.token_hex(32),
            PORTAL_ENV="benchmark",
        )
        from app import app, db
        from demo import seed
        from models import User, Drive, today

        with app.app_context():
            upgrade()
            seed(secrets.token_hex(16))
            student = User.query.filter_by(role="student").one()
            company = User.query.filter_by(email="company@example.org").one()
            db.session.execute(
                db.insert(Drive),
                [
                    dict(
                        company_id=company.id,
                        title=f"Engineering intern {i}",
                        kind="Internship",
                        location="Pune",
                        description="Sample",
                        year=2028,
                        branches="CSE,IT",
                        cgpa=7,
                        deadline=today() + timedelta(days=i % 90),
                        status="approved",
                    )
                    for i in range(10000)
                ],
            )
            db.session.commit()
            uid, version = student.id, student.version
        c = app.test_client()
        with c.session_transaction() as session:
            session.update(uid=uid, version=version)
        times = []
        for i in range(105):
            start = time.perf_counter()
            r = c.get(f"/drives?status=eligible&page={i % 10 + 1}")
            elapsed = (time.perf_counter() - start) * 1000
            assert r.status_code == 200 and b"Engineering intern" in r.data
            if i >= 5:
                times.append(elapsed)
        print(
            f"10,005 synthetic drives | 100 local requests | p50 {statistics.median(times):.2f} ms | p95 {sorted(times)[math.ceil(0.95 * len(times)) - 1]:.2f} ms"
        )
        with app.app_context():
            db.engine.dispose()


if __name__ == "__main__":
    run()
