"""Create demo accounts (one per role) and a sample project so the deployed site can be demonstrated.

    python manage.py seed_demo                  # safe to run many times: existing demo data is left alone
    python manage.py seed_demo --reset-passwords  # also put the demo passwords back

On Render's free plan there is no shell, so the build script runs this automatically when the environment variable
SEED_DEMO_DATA is set to True.
"""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from projects.diffing import ADDITION, REVISION, calculate_points, compare
from projects.models import ChangeSubmission, ClassSection, Project, ProjectMembership

DEMO_PASSWORD = "Demo#Pass2026"
CLASS_NAME = "CSIT327 - G1 (Demo)"
CLASS_CODE = "DRAFT7"
PROJECT_NAME = "Sleep and Student Performance"

ACCOUNTS = [
    # username, role, first name, last name, approved
    ("demo_admin", User.Role.ADMIN, "Ada", "Admin", True),
    ("demo_instructor", User.Role.INSTRUCTOR, "Ivan", "Instructor", True),
    ("demo_student1", User.Role.STUDENT, "Sofia", "Reyes", True),
    ("demo_student2", User.Role.STUDENT, "Miguel", "Santos", True),
    ("demo_student3", User.Role.STUDENT, "Lea", "Cruz", True),
    ("demo_student4", User.Role.STUDENT, "Paolo", "Garcia", True),
    ("demo_pending_instructor", User.Role.INSTRUCTOR, "Pia", "Pending", False),  # shows the approval step
]

BASELINE = (
    "Sleep plays a central role in how well students learn and perform in school. "
    "This paper reviews recent research on sleep duration and academic performance among university students. "
    "We summarize the main findings and discuss what they mean for study habits and class schedules."
)

SENTENCE_STUDIES = " Studies consistently link fewer than six hours of sleep per night to lower exam scores."
PARAGRAPH_METHOD = (
    " Most of the studies we reviewed used sleep diaries or wearable trackers to measure sleep, "
    "and compared the results with semester grades or exam scores."
)
CITATION = " (Smith and Lee, 2023)"
SENTENCE_SCHEDULE = " Later class start times were associated with better attendance and alertness in several schools."
OFF_TOPIC = " Many students also enjoy playing video games after midnight with friends."
SENTENCE_NAPS = " Short afternoon naps of twenty minutes may also improve focus without hurting nighttime sleep."


class Command(BaseCommand):
    help = "Create demo accounts (admin, instructor, students), a class and a sample project with change history."

    def add_arguments(self, parser):
        parser.add_argument("--reset-passwords", action="store_true", help="Set every demo account back to the demo password.")

    @transaction.atomic
    def handle(self, *args, **options):
        users = {}
        for username, role, first, last, approved in ACCOUNTS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"email": f"{username.replace('_', '.')}@example.com", "role": role,
                          "first_name": first, "last_name": last, "is_approved": approved},
            )
            if created or options["reset_passwords"]:
                user.set_password(DEMO_PASSWORD)
                user.save()
            users[username] = user
            self.stdout.write(f"  account {username} ({role}) {'created' if created else 'already exists'}")

        section = ClassSection.objects.filter(code=CLASS_CODE).first()
        if section is None:
            section = ClassSection.objects.create(name=CLASS_NAME, code=CLASS_CODE, instructor=users["demo_instructor"])
            self.stdout.write(f"  class {CLASS_NAME} created with code {CLASS_CODE}")
        else:
            self.stdout.write(f"  class code {CLASS_CODE} already exists")

        if Project.objects.filter(name=PROJECT_NAME, section=section).exists():
            self.stdout.write("  sample project already exists - left unchanged")
        else:
            self.build_project(section, users)
            self.stdout.write("  sample project created with change history")

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready. All demo accounts use the password: {DEMO_PASSWORD} (class code {CLASS_CODE})"
        ))

    # ------------------------------------------------------------------ sample project
    def build_project(self, section, users):
        s1, s2, s3, s4 = (users[f"demo_student{i}"] for i in range(1, 5))
        project = Project.objects.create(
            name=PROJECT_NAME,
            description="Group research paper reviewing how sleep affects the grades of university students.",
            current_text=BASELINE, section=section, created_by=s1,
        )
        ProjectMembership.objects.create(project=project, user=s1, role=ProjectMembership.Role.LEADER)
        ProjectMembership.objects.create(project=project, user=s2, role=ProjectMembership.Role.LEADER)
        ProjectMembership.objects.create(project=project, user=s3, role=ProjectMembership.Role.MEMBER)
        ProjectMembership.objects.create(project=project, user=s4, role=ProjectMembership.Role.MEMBER)

        now = timezone.now()
        step = [10]  # days ago, counting down so the history reads in order

        def submit(author, new_text, tag, note, status=None, reviewer=None, review_note="", bonus=Decimal("0")):
            days = step[0]
            step[0] -= 1
            base = project.current_text
            change = ChangeSubmission.objects.create(
                project=project, author=author, base_text=base, proposed_text=new_text, tag=tag, note=note,
            )
            created_at = now - timedelta(days=days)
            updates = {"created_at": created_at}
            if status == ChangeSubmission.Status.APPROVED:
                words = compare(base, new_text)["added"]
                updates.update(status=status, reviewer=reviewer, review_note=review_note, bonus_points=bonus,
                               points=calculate_points(tag, words) + bonus, reviewed_at=created_at + timedelta(hours=5))
                project.current_text = new_text  # the merge
                project.save()
            elif status == ChangeSubmission.Status.REJECTED:
                updates.update(status=status, reviewer=reviewer, review_note=review_note, reviewed_at=created_at + timedelta(hours=5))
            ChangeSubmission.objects.filter(pk=change.pk).update(**updates)
            return change

        A, R = ChangeSubmission.Status.APPROVED, ChangeSubmission.Status.REJECTED
        # 1. Lea adds a sentence, approved by Sofia
        submit(s3, project.current_text + SENTENCE_STUDIES, ADDITION, "Added key finding", A, s1, "Good, clear claim.")
        # 2. Miguel revises two words, approved by Sofia
        submit(s2, project.current_text.replace("central", "critical").replace("recent", "peer-reviewed"), REVISION,
               "Sharper wording", A, s1)
        # 3. Paolo adds the methods sentence, approved by Miguel
        submit(s4, project.current_text + PARAGRAPH_METHOD, ADDITION, "Methods overview", A, s2, "Matches our sources.")
        # 4. Lea adds a citation: very few words but valuable, so Miguel gives a bonus
        submit(s3, project.current_text + CITATION, ADDITION, "Added the missing citation", A, s2,
               "Fixes an unsupported claim, so a bonus is justified.", Decimal("2.5"))
        # 5. Sofia adds the schedule finding, approved by Miguel
        submit(s1, project.current_text + SENTENCE_SCHEDULE, ADDITION, "Class schedule evidence", A, s2)
        # 6. Paolo's off-topic sentence is rejected
        submit(s4, project.current_text + OFF_TOPIC, ADDITION, "Extra detail", R, s2, "Off topic for this paper.")
        # 7-8. Still waiting for a review (so the approval queue can be demonstrated)
        submit(s3, project.current_text + SENTENCE_NAPS, ADDITION, "Nap research")
        submit(s4, project.current_text.replace("main findings", "most important findings"), REVISION, "Wording tweak")
