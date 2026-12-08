# Portfolio — Prince Pandey

Personal portfolio web application built with **HTML, CSS, JavaScript, Python (Flask), and SQLite**.

## Features
- **Portfolio Pages:** Home, Skills, Experience, Projects, Education, About Me, and Contact Me.
- **Contact Form Backend:** Validates submissions, stores messages in `portfolio.db` (SQLite), and sends SMTP email notifications when configured.
- **Dynamic Projects:** Projects are loaded from SQLite and rendered on `/` (Featured) and `/projects`.
- **Admin Dashboard (`/admin`):** Password-protected page to view contact messages and add/delete projects.

## Local Setup

1. Create and activate the virtual environment (already created in `.venv` if running locally):
   ```powershell
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your `SECRET_KEY`, `ADMIN_PASSWORD`, and optional email (`MAIL_*`) settings.
3. Start the Flask server:
   ```powershell
   python app.py
   ```
4. Open `http://127.0.0.1:5000` in your browser.
