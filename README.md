# Academic Lifecycle Portal

A role-based academic information system that brings admissions, registration,
advising, and graduation workflows into one Flask application.

The portal follows a learner from application through enrollment and graduation,
while giving staff purpose-built tools for reviews, course scheduling, records,
reporting, and administration.

## Highlights

- End-to-end admissions workflow with recommendations, reviews, decisions,
  offer acceptance, deposits, and matriculation
- Course registration with prerequisite, capacity, hold, and schedule-conflict
  checks
- Academic planning, advisor review, transcripts, graduation review, and alumni
  records
- Role-based access for applicants, students, alumni, instructors, advisors,
  reviewers, admissions staff, registrars, and administrators
- Google and GitHub OAuth account linking alongside local authentication
- Internal support messaging, administrative audit logs, and filtered reports
- Internationalized interface with English, Arabic, French, Hindi, Italian, and
  Spanish catalogs
- Downloadable PDF transcripts and browsable Sphinx documentation
- Automated tests covering access control and key workflows

## Tech stack

- Python 3 and Flask
- MySQL with PyMySQL
- Jinja templates and server-rendered HTML/CSS
- Flask-Babel for localization
- Flask-Session and bcrypt-based password hashing
- pytest for automated tests
- Sphinx for developer documentation

## Architecture

Features are organized as Flask blueprints under `Modules/`. Each role exposes
smaller admissions (`APPS`), registration (`REGS`), and advising/degree-services
(`ADS`) route groups where applicable. Shared database, security, logging, and
authorization helpers live in `utils/`.

```text
Modules/       Role-oriented Flask blueprints
templates/     Jinja views grouped by role
translations/  Interface translation catalogs
utils/         Database, security, logging, and shared helpers
tests/         pytest test suite
docs/          Sphinx developer documentation
```

## Local setup

### 1. Create a virtual environment

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows, activate the environment with `.venv\Scripts\activate`.

### 2. Configure the environment

Copy the example configuration and replace the placeholder values:

```bash
cp .env.example .env
```

The MySQL settings are required. OAuth values are optional; their login buttons
remain visible but report that the provider is not configured when omitted.

### 3. Initialize the database

The initializer recreates and seeds the configured database. Do not run it
against a database containing data you need to keep.

```bash
python -m utils.create_db
```

Seeded demonstration accounts are listed on the login page.

### 4. Run the application

```bash
python run.py
```

Open `http://127.0.0.1:5000`.

## Tests

The suite mocks database access, so it does not require a running MySQL server:

```bash
pytest
```

## Documentation

Build the developer documentation with:

```bash
make -C docs html
```

The generated site is written to `docs/_build/html`.

## Security notes

- Keep `.env`, `secrets.sh`, database credentials, OAuth secrets, and production
  secret keys out of version control.
- Use a long random `SECRET_KEY` and `PASSWORD_PEPPER` outside local development.
- The included accounts and data are for demonstration only.
- Rotate credentials immediately if they have ever been committed or shared.

## Project status

This repository is a complete portfolio project. The core admissions,
registration, advising, and graduation flows are implemented and tested. Alumni
PhD readmission and transcript views are currently represented by placeholders.
