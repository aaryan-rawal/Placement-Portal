import os, secrets, tempfile, webbrowser
from pathlib import Path
from threading import Timer
from flask_migrate import upgrade
from werkzeug.serving import make_server


def main():
    from dotenv import load_dotenv

    load_dotenv()
    if os.getenv("PORTAL_ENV") == "production" or os.getenv("RENDER"):
        raise SystemExit("Demo disabled in production.")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(
            DATABASE_URL="sqlite:///" + (Path(tmp) / "demo.db").as_posix(),
            REDIS_URL="",
            SECRET_KEY=secrets.token_hex(32),
            PORTAL_ENV="demo",
            BASE_URL="",
            SMTP_HOST="",
            CLAMD_HOST="",
            ADMIN_GATE_PIN=f"{secrets.randbelow(100000000):08d}",
            COMPANY_GATE_PIN=f"{secrets.randbelow(100000000):08d}",
            TRUSTED_PROXY_HOPS="0",
        )
        from app import app, db
        from demo import seed

        password = secrets.token_urlsafe(14)
        with app.app_context():
            upgrade()
            seed(password)
        with make_server("127.0.0.1", 0, app) as server:
            url = f"http://localhost:{server.server_port}/"
            print(
                f"Placement Portal demo | {url}\nStudent: student@example.org\nCompany: company@example.org\nPending company: team5@example.org\nAdmin: office@example.org\nShared demo password: {password}\n/admin PIN {os.environ['ADMIN_GATE_PIN']} · /company PIN {os.environ['COMPANY_GATE_PIN']}\nKeep this window open. Ctrl+C ends the demo and clears demo data."
            )
            Timer(1, webbrowser.open, args=(url,)).start()
            try:
                server.serve_forever()
            finally:
                with app.app_context():
                    db.engine.dispose()


if __name__ == "__main__":
    main()
