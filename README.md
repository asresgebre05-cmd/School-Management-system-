# Beata School Management System — Local Pilot Build

A runnable Flask + SQLite web application for Beata School (KG 1–Grade 8). It is packaged for Windows with a one-click setup script.

## Start on Windows
1. Install Python 3.10 or newer and select **Add Python to PATH**.
2. Extract the ZIP.
3. Double-click `run_windows.bat`. The script creates a virtual environment and installs the listed Python packages.
4. Open `http://127.0.0.1:5000`.

**Initial administrator:** `admin`  
**Initial password:** `Admin@12345`  
Change it immediately after first login. Do not expose this local pilot to the public internet with the default credentials or secret key.

## Included functions
- New and existing student application submissions.
- Full name, sex, age, grade, parent phone, telecom provider, student photo, school-service selection, registration bank, transaction reference and receipt.
- KG 1 requires a birth-card upload. KG 2 through Grade 8 requires a previous-school transcript upload.
- Upload validation for file extensions and size; duplicate registration transaction and receipt-image hash checks.
- Admin application review: Pending, Approved, Rejected and delete.
- Separate open/close controls and Ethiopian-calendar deadlines for new and existing student registrations. The application converts the Ethiopian deadline to a Gregorian date internally for date comparison; the enrollment date is recorded in Ethiopian format.
- Teacher and administrator accounts, hashed passwords, and password change.
- Teacher result entry for KG 1–Grade 8; scores are limited to 0–100. Each result records the teacher's full name and goes to administrator review before it appears in the student portal. Teachers can correct a submitted score; correction returns it to Pending. Only administrators can approve, reject or delete results.
- Student portal lookup by full name, approved results, term averages and competition ranking. Equal averages share the same rank (for example, 95, 95, 95 are all rank 1; 94 is rank 4).
- Monthly school-service payment submissions for Meskerem through Nehase, bank, Ethiopian year, amount, transaction reference and receipt. Duplicate transaction references and identical receipt files are blocked. Admin can approve or reject submissions.
- Complaint submission and administrator reply.
- CSV and PDF student-register export.
- Responsive layout for desktop, tablet and mobile browsers.

## Important limitations — read before real-school use
This is a functional local pilot, **not a fully production-ready school ERP**. Some requirements from the project brief are not yet implemented or independently verified:
- The language selector is present, but every screen has not yet been fully translated and quality-checked in professional Amharic. Do not treat the bilingual requirement as complete.
- Bank payments are evidence submissions for manual administrator review. There is no live integration with Commercial Bank of Ethiopia, Amhara Bank, Ahadu Bank, Awash Bank, Safaricom or Ethio telecom payment APIs.
- Full parent accounts, SMS notifications, online hosting, cloud backups, multi-campus administration, and automated fee invoicing are not included.
- Student portal lookup uses full name as requested. This is not strong identity verification; two students can share a name, and personal information could be exposed. Before public deployment, add a private parent/student verification method (for example, a one-time code sent to the verified parent phone) without displaying a public student ID.
- The application has not been penetration-tested or load-tested. The default local secret key must be replaced, and stronger CSRF protection, account lockout, secure production hosting, private file storage, database backups and a privacy review are required before handling real student data.
- Ranking is calculated from the approved subject marks available for each student in the selected grade and term. The school must define the official subject set and rules for missing subjects before using rankings for official decisions.

## Data and privacy
The SQLite database is `beata_school.db`; uploaded documents are stored under `uploads/`. Keep the folder private, restrict access to authorized staff, back up the database and uploads together, and never share student documents publicly. Test with sample data first.

## Project structure
- `app.py` — Flask routes, database setup and business rules.
- `templates/` — HTML screens.
- `static/style.css` — responsive styling.
- `uploads/` — submitted documents and receipts.
- `run_windows.bat` — Windows environment setup and launcher.
