# MeritDraft — See who really wrote the paper

Full-stack Django (Django templates) + PostgreSQL/Supabase.
MeritDraft ties every unit of recognized contribution to an actual, reviewer-approved change made to a group's shared document.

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
Run all tests (128 tests; the output should end with `OK`):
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

Test files: `projects/tests.py` (core feature: access control, validation, error pages, data integrity), `projects/test_success_criteria.py` (one test class per measurable success criterion in the Project Charter: diff speed and tags, zero incorrect merges, points accuracy, leaderboard speed) and `accounts/tests.py` (registration, login, roles, profile, photo storage).

## Git workflow
`main` (stable) ← `develop` (integration) ← work branches (`feature/<name>`, `fix/<issue>`, `hardening/<area>`, `test/<area>`), merged through Pull Requests.
