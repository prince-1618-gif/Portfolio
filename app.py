"""Flask backend for Prince Pandey's portfolio with SQLite storage and email notifications."""

from contextlib import contextmanager
from email.message import EmailMessage
from functools import wraps
import hmac
import os
import re
import smtplib
import sqlite3
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DB_PATH = BASE_DIR / "portfolio.db"
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY") or "dev-only-insecure-secret-key"


@contextmanager
def get_db_connection():
    """Open and deterministically close a SQLite connection with dictionary-like rows."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    """Create database tables and seed a starter project if empty."""
    with get_db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT,
                subject TEXT NOT NULL,
                message TEXT NOT NULL,
                email_sent INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                tech_stack TEXT NOT NULL,
                github_url TEXT,
                live_url TEXT,
                featured INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        existing = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        if existing == 0:
            conn.execute(
                """
                INSERT INTO projects (title, description, tech_stack, github_url, live_url, featured)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    "Personal Portfolio Web App",
                    "Responsive personal portfolio built with HTML, CSS, JavaScript, Python, Flask, and SQLite. "
                    "Includes a contact form with database storage, SMTP email notifications, and a dynamic projects showcase.",
                    "Python, Flask, SQLite, HTML, CSS, JavaScript",
                    "https://github.com/",
                    "",
                    1,
                ),
            )
        conn.commit()


def validate_contact_form(form_data: dict) -> tuple[dict, list[str]]:
    """Validate and clean contact form inputs."""
    cleaned = {
        "full_name": (form_data.get("full_name") or "").strip(),
        "email": (form_data.get("email") or "").strip(),
        "phone": (form_data.get("phone") or "").strip(),
        "subject": (form_data.get("subject") or "").strip(),
        "message": (form_data.get("message") or "").strip(),
    }
    errors: list[str] = []

    if len(cleaned["full_name"]) < 2:
        errors.append("Please enter your full name (at least 2 characters).")
    if not EMAIL_REGEX.match(cleaned["email"]):
        errors.append("Please enter a valid email address.")
    if cleaned["phone"] and len(cleaned["phone"]) > 20:
        errors.append("Phone number is too long.")
    if len(cleaned["subject"]) < 2:
        errors.append("Please enter a subject.")
    if len(cleaned["message"]) < 5:
        errors.append("Please enter a message (at least 5 characters).")

    return cleaned, errors


def send_contact_email(data: dict) -> tuple[bool, str]:
    """Send an email notification for a contact submission using SMTP settings from .env."""
    mail_user = (os.getenv("MAIL_USERNAME") or "").strip()
    mail_password = (os.getenv("MAIL_PASSWORD") or "").strip()
    mail_recipient = (os.getenv("MAIL_RECIPIENT") or mail_user).strip()
    mail_server = (os.getenv("MAIL_SERVER") or "smtp.gmail.com").strip()
    mail_port = int(os.getenv("MAIL_PORT") or "587")

    if not mail_user or not mail_password or not mail_recipient:
        return False, "SMTP credentials not configured."

    msg = EmailMessage()
    msg["Subject"] = f"[Portfolio Contact] {data['subject']}"
    msg["From"] = mail_user
    msg["To"] = mail_recipient
    msg["Reply-To"] = data["email"]
    msg.set_content(
        f"New message from your portfolio contact form:\n\n"
        f"Name: {data['full_name']}\n"
        f"Email: {data['email']}\n"
        f"Phone: {data['phone'] or 'Not provided'}\n"
        f"Subject: {data['subject']}\n\n"
        f"Message:\n{data['message']}\n"
    )

    try:
        with smtplib.SMTP(mail_server, mail_port, timeout=10) as server:
            server.starttls()
            server.login(mail_user, mail_password)
            server.send_message(msg)
        return True, "Sent"
    except Exception as exc:  # noqa: BLE001 - log/return failure without losing DB submission
        app.logger.warning("Failed to send contact email: %s", exc)
        return False, str(exc)


def admin_required(view_func):
    """Require an authenticated admin session for management routes."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login"))
        return view_func(*args, **kwargs)

    return wrapped


@app.route("/")
def home():
    """Render the home page with featured projects."""
    with get_db_connection() as conn:
        featured_projects = conn.execute(
            "SELECT * FROM projects WHERE featured = 1 ORDER BY id DESC LIMIT 3"
        ).fetchall()
    return render_template(
        "index.html",
        active_page="home",
        featured_projects=featured_projects,
    )


@app.route("/about")
def about():
    """Render the About Me page."""
    return render_template("about.html", active_page="about")


@app.route("/skills")
def skills():
    """Render the Skills page."""
    return render_template("skill.html", active_page="skills")


@app.route("/experience")
def experience():
    """Render the Experience page."""
    return render_template("exp.html", active_page="experience")


@app.route("/projects")
def projects():
    """Render the dynamic Projects page from SQLite."""
    with get_db_connection() as conn:
        all_projects = conn.execute(
            "SELECT * FROM projects ORDER BY featured DESC, id DESC"
        ).fetchall()
    return render_template("projects.html", active_page="projects", projects=all_projects)


@app.route("/education")
def education():
    """Render the Education page."""
    return render_template("education.html", active_page="education")


@app.route("/contact", methods=["GET", "POST"])
def contact():
    """Display and process the contact form (SQLite + SMTP email notification)."""
    if request.method == "GET":
        return render_template("conta.html", active_page="contact", form_data={})

    # Honeypot anti-spam field: bots often fill hidden inputs.
    if (request.form.get("website") or "").strip():
        flash("Thank you! Your message has been received.", "success")
        return redirect(url_for("contact"))

    cleaned, errors = validate_contact_form(request.form)
    if errors:
        for err in errors:
            flash(err, "error")
        return render_template("conta.html", active_page="contact", form_data=cleaned), 400

    email_sent, _ = send_contact_email(cleaned)

    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO messages (full_name, email, phone, subject, message, email_sent)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                cleaned["full_name"],
                cleaned["email"],
                cleaned["phone"],
                cleaned["subject"],
                cleaned["message"],
                1 if email_sent else 0,
            ),
        )
        conn.commit()

    if email_sent:
        flash("Thank you! Your message was saved and emailed to Prince.", "success")
    else:
        flash("Thank you! Your message has been saved.", "success")
    return redirect(url_for("contact"))


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    """Authenticate the portfolio owner using ADMIN_PASSWORD from .env."""
    configured_password = (os.getenv("ADMIN_PASSWORD") or "").strip()
    if request.method == "POST":
        if not configured_password:
            flash("ADMIN_PASSWORD is not configured in .env yet.", "error")
            return render_template("admin_login.html", active_page="admin", configured=False), 500

        entered = request.form.get("password") or ""
        if hmac.compare_digest(entered, configured_password):
            session["is_admin"] = True
            flash("Logged in to portfolio admin.", "success")
            return redirect(url_for("admin_dashboard"))

        flash("Incorrect password.", "error")
        return render_template("admin_login.html", active_page="admin", configured=True), 401

    return render_template(
        "admin_login.html",
        active_page="admin",
        configured=bool(configured_password),
    )


@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    """Clear the admin session."""
    session.pop("is_admin", None)
    flash("Logged out.", "success")
    return redirect(url_for("home"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    """View contact messages and manage projects stored in SQLite."""
    with get_db_connection() as conn:
        messages = conn.execute("SELECT * FROM messages ORDER BY id DESC").fetchall()
        all_projects = conn.execute("SELECT * FROM projects ORDER BY id DESC").fetchall()
    return render_template(
        "admin.html",
        active_page="admin",
        messages=messages,
        projects=all_projects,
    )


@app.route("/admin/projects", methods=["POST"])
@admin_required
def add_project():
    """Add a new project to SQLite from the admin dashboard."""
    title = (request.form.get("title") or "").strip()
    description = (request.form.get("description") or "").strip()
    tech_stack = (request.form.get("tech_stack") or "").strip()
    github_url = (request.form.get("github_url") or "").strip()
    live_url = (request.form.get("live_url") or "").strip()
    featured = 1 if request.form.get("featured") == "on" else 0

    if not title or not description or not tech_stack:
        flash("Title, description, and tech stack are required.", "error")
        return redirect(url_for("admin_dashboard"))

    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO projects (title, description, tech_stack, github_url, live_url, featured)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (title, description, tech_stack, github_url, live_url, featured),
        )
        conn.commit()

    flash("Project added!", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/projects/<int:project_id>/delete", methods=["POST"])
@admin_required
def delete_project(project_id: int):
    """Delete a project by ID."""
    with get_db_connection() as conn:
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        conn.commit()
    flash("Project deleted.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/messages/<int:message_id>/delete", methods=["POST"])
@admin_required
def delete_message(message_id: int):
    """Delete a contact message by ID."""
    with get_db_connection() as conn:
        conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))
        conn.commit()
    flash("Message deleted.", "success")
    return redirect(url_for("admin_dashboard"))


# Legacy .html redirects so old bookmarks continue to work
@app.route("/index.html")
def legacy_index():
    return redirect(url_for("home"), code=301)


@app.route("/about.html")
def legacy_about():
    return redirect(url_for("about"), code=301)


@app.route("/skill.html")
def legacy_skill():
    return redirect(url_for("skills"), code=301)


@app.route("/exp.html")
def legacy_exp():
    return redirect(url_for("experience"), code=301)


@app.route("/education.html")
def legacy_education():
    return redirect(url_for("education"), code=301)


@app.route("/conta.html")
def legacy_contact():
    return redirect(url_for("contact"), code=301)


init_db()


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
