import os
import sys
import subprocess
import webbrowser
from threading import Timer
from dotenv import load_dotenv
from flask_migrate import upgrade
from werkzeug.serving import make_server


def main():
    load_dotenv()
    if (
        os.getenv("PORTAL_ENV") == "production"
        or os.getenv("RENDER")
        or os.getenv("DATABASE_URL", "sqlite:///portal.db") != "sqlite:///portal.db"
    ):
        raise SystemExit("Setup.bat is for local SQLite only.")
    os.environ.update(
        REQUIRE_STAFF_GATES="1",
        BASE_URL="http://localhost:5000",
        TRUSTED_PROXY_HOPS="0",
    )
    from app import app, User

    with app.app_context():
        upgrade()
        first = User.query.filter_by(role="admin").first() is None
    if first:
        print("Create your placement office administrator.")
        subprocess.run(
            [sys.executable, "-m", "flask", "--app", "app", "create-admin"], check=True
        )
    with make_server("127.0.0.1", 5000, app) as server:
        print("Placement Portal · http://localhost:5000 · Ctrl+C to stop")
        Timer(1, webbrowser.open, args=("http://localhost:5000",)).start()
        server.serve_forever()


if __name__ == "__main__":
    main()
