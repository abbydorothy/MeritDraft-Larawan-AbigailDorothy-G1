# MeritDraft — See who really wrote the paper

Full-stack Django (Django templates) + PostgreSQL/Supabase.
MeritDraft ties every unit of recognized contribution to an actual, reviewer-approved change made to a group's shared document.


## Live site
**Deployment link:** https://YOUR-APP-NAME.onrender.com  *(replace with the real link after deploying)*

The site runs on Render (free plan) with a Supabase PostgreSQL database, deployed from the `main` branch. Free hosting sleeps after 15 minutes without visitors, so the first page load can take about a minute. Test accounts are listed in [Test accounts](#test-accounts).

## Features
**Standard features (Project Development 1):** registration, login/logout, role-based dashboards, user profile.

**Core feature (Project Development 2): Project Change Submission & Review**
1. A student creates a project (a group paper) with a **class code** (given by the instructor) and a baseline text, and becomes its **Leader**.
2. Leaders add other students to the project as **Leader** or **Member** (roles are per project).
3. Any project member submits an edited version of the text and tags it **Addition** or **Revision**.
4. The system generates a word-level diff automatically.
5. Another Leader approves or rejects it. On approval the change is merged into the official text and the author earns points: **1 pt/word for additions, 0.5 pt/word for revisions**.
   When approving, the reviewer may also add a **capped bonus** (0 to 10 points, one decimal place, with a reason in the review note) for a high-value, low-word-count contribution. The bonus counts toward the member's total immediately.
6. Each project has its own leaderboard. Points never carry over between projects.
7. Texts are limited to **5,000 words** (baseline and every submitted version) so the word-level diff always renders in well under 10 seconds.

## Roles
| Account role | How created | Can do |
|---|---|---|
| Student | Register form | Create projects, take part in projects (per-project role: Leader or Member) |
| Instructor | Register form, then an admin must approve the account before it can log in | Create classes (each has a code); read-only view of the projects, changes and points **in their own classes only** |
| Admin | Only an existing admin, via the Django admin panel | Read-only view of every project + user management |

**Password reset:** the login page has a *Forgot your password?* link. The user enters their account email and gets a one-time link that expires after 1 hour. Without `EMAIL_HOST` in `.env`, the email is printed in the terminal that runs `python manage.py runserver` (copy the link from there); fill the `EMAIL_*` values in `.env` (see `.env.example`) to send real emails.

**Classes and class codes:** an approved instructor opens **My classes**, creates a class and shares its 6-character code. Students type the code when they create a project; the code (case, spaces and dashes are ignored) links the project to that class, and the class's instructor can then see it. An instructor cannot open projects from other instructors' classes. Projects created before class codes existed have no class, so only their members and admins can see them; an admin can assign one in the Django admin (**Projects** > the project > *Section*).

To approve an instructor: log in as an admin, open the admin dashboard (it lists the accounts waiting), go to the Django admin **Users** list, tick the instructor accounts and choose **Approve selected instructor accounts** (or untick *Approved* on a single user to revoke access). Instructors who registered before this rule existed stay approved.

To make someone an admin: log in to `/admin/` as an admin, open the user, set **Role = Admin**, save. (Only admins can edit roles there.)
To demote an admin: set the role to Student/Instructor **and** untick *Superuser status* and *Staff status*.

## Setup
```bash
python -m venv venv
venv\Scripts\activate            # Windows  (source venv/bin/activate on Mac/Linux)
pip install -r requirements.txt
cp .env.example .env             # then fill in DATABASE_URL (PostgreSQL or Supabase) and SECRET_KEY
python manage.py migrate
python manage.py createsuperuser # superusers are automatically Admins
python manage.py runserver
```
Open http://127.0.0.1:8000/

## Profile photo storage (optional)
By default, photos are saved in the local `media/` folder. To store them in Supabase so they show on every computer:
1. Supabase dashboard > **Storage** > create a **public** bucket (for example `profile-photos`).
2. **Storage > S3 Connection** > create an access key; copy the region too.
3. Fill the five `SUPABASE_*` values in `.env` (see `.env.example`) and restart the server.

## Tests
Run all tests (151 tests; the output should end with `OK`):
```bash
python manage.py test
```
Run only one app or one test class:
```bash
python manage.py test projects
python manage.py test accounts
python manage.py test projects.tests.ErrorPageTests
```
The test runner creates a temporary test database, so it needs a database user that can create databases. With Supabase, point `DATABASE_URL` at a local PostgreSQL while running the tests.

Test files: `projects/tests.py` (core feature: access control, validation, error pages, data integrity), `projects/test_success_criteria.py` (one test class per measurable success criterion in the Project Charter: diff speed and tags, zero incorrect merges, points accuracy, leaderboard speed) and `projects/test_seed_demo.py` (demo accounts and sample data), `config/tests.py` (production settings) and `accounts/tests.py` (registration, login, roles, profile, photo storage, approval, password reset).

## Test accounts
These are demo accounts for grading only. They are created by `python manage.py seed_demo` (it runs automatically on deploy when `SEED_DEMO_DATA=True`).

| Role | Username | Password | Notes |
|---|---|---|---|
| Admin | `demo_admin` | `Demo#Pass2026` | Admin dashboard, Django admin (`/admin/`), approves instructors |
| Instructor | `demo_instructor` | `Demo#Pass2026` | Owns the demo class; read-only view of its projects |
| Student (Leader) | `demo_student1` | `Demo#Pass2026` | Leader of the sample project |
| Student (Leader) | `demo_student2` | `Demo#Pass2026` | Second Leader, so changes can be reviewed |
| Student (Member) | `demo_student3`, `demo_student4` | `Demo#Pass2026` | Members with pending changes in the approval queue |
| Instructor (not approved) | `demo_pending_instructor` | `Demo#Pass2026` | Cannot log in until an admin approves it |

Demo class code: **`DRAFT7`**. The sample project is **Sleep and Student Performance**: 5 approved changes (one with a bonus), 1 rejected, 2 pending, and a ranked leaderboard.

## Deployment (Render + Supabase)
What was done to put the site online. Everything secret is an environment variable on the host, never in the code.

1. **Database (Supabase).** Create a project. Open **Connect** and copy the **Session pooler** connection string (`postgresql://postgres.<project-ref>:<password>@aws-...pooler.supabase.com:5432/postgres`). Render cannot reach Supabase's direct `db.<ref>.supabase.co` address because that one is IPv6-only, so the pooler string is required.
2. **Optional photo storage.** Create a public Storage bucket and an S3 access key (see *Profile photo storage*). Without it, uploaded photos are lost on every redeploy, because the host's disk is temporary.
3. **Code on `main`.** Work happens on `deploy/<task>` branches that are merged into `develop` by pull request. A final pull request merges `develop` into `main`, and Render deploys from `main`.
4. **Render web service.** Sign in at render.com, choose **New → Web Service**, connect this GitHub repository and set:
   - Branch: `main`; Language: Python 3; Instance type: Free
   - Build command: `./build.sh` (installs packages, runs `collectstatic`, applies all migrations, and creates the demo data when `SEED_DEMO_DATA=True`)
   - Start command: `gunicorn config.wsgi:application`
5. **Environment variables** (Render → Environment):

   | Variable | Value |
   |---|---|
   | `DEBUG` | `False` |
   | `SECRET_KEY` | a long random string: `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
   | `DATABASE_URL` | the Supabase **session pooler** string from step 1 |
   | `PYTHON_VERSION` | the same Python version used locally (`python --version`), e.g. `3.13.5` |
   | `SEED_DEMO_DATA` | `True` (creates the test accounts and sample project; safe to leave on) |
   | `SUPABASE_PROJECT_REF`, `SUPABASE_S3_REGION`, `SUPABASE_S3_ACCESS_KEY`, `SUPABASE_S3_SECRET_KEY`, `SUPABASE_S3_BUCKET` | optional, for profile photos |
   | `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | optional, to send real password-reset emails |

   `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` need no value on Render: the site's own `*.onrender.com` domain is trusted automatically. For a custom domain set `ALLOWED_HOSTS=your.domain` and `CSRF_TRUSTED_ORIGINS=https://your.domain`.
6. **Deploy and check.** Click **Create Web Service** and wait for *Your service is live*. In a private window open the link over HTTPS, log in with a test account, and open an invalid address such as `/nope/` to see the custom 404 page.
7. **Later updates.** Merge changes into `develop`, then `develop` into `main`. Render redeploys on every push to `main`.

Production settings (in `config/settings.py`): `DEBUG=False` by default, `SECRET_KEY` and `DATABASE_URL` required from the environment, WhiteNoise for static files, secure cookies, HTTPS-only redirect on Render, and gunicorn as the server.

## Git workflow
`main` (stable) ← `develop` (integration) ← work branches (`feature/<name>`, `fix/<issue>`, `hardening/<area>`, `test/<area>`), merged through Pull Requests.
