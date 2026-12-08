"""The demo data command must give the deployed site one working account per role and a project that shows the
core feature (change review, points, bonus, leaderboard)."""
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .diffing import calculate_points, compare
from .management.commands.seed_demo import CLASS_CODE, DEMO_PASSWORD, PROJECT_NAME
from .models import ChangeSubmission, ClassSection, Project


def seed(*args):
    out = StringIO()
    call_command("seed_demo", *args, stdout=out)
    return out.getvalue()


class SeedDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()
        cls.project = Project.objects.get(name=PROJECT_NAME)

    def login(self, username, password=DEMO_PASSWORD):
        self.client.logout()
        return self.client.post(reverse("accounts:login"), {"username": username, "password": password})

    def test_one_working_account_per_role(self):
        expected = {
            "demo_admin": "accounts:dashboard_admin",
            "demo_instructor": "accounts:dashboard_instructor",
            "demo_student1": "accounts:dashboard_student",
        }
        for username, dashboard in expected.items():
            with self.subTest(username=username):
                self.assertRedirects(self.login(username), reverse(dashboard))
        self.assertEqual({u.role for u in User.objects.filter(username__startswith="demo_")}, {"admin", "instructor", "student"})

    def test_admin_account_really_is_an_admin(self):
        admin = User.objects.get(username="demo_admin")
        self.assertTrue(admin.is_staff and admin.is_superuser)

    def test_pending_instructor_shows_the_approval_step(self):
        response = self.login("demo_pending_instructor")
        self.assertContains(response, "waiting for admin approval")

    def test_wrong_password_is_refused(self):
        self.assertContains(self.login("demo_student1", "not-the-password"), "Invalid username or password")

    def test_class_code_works_for_creating_a_project(self):
        self.login("demo_student1")
        self.client.post(reverse("projects:create"), {
            "class_code": CLASS_CODE, "name": "Second Paper", "description": "", "current_text": "one two three four five six",
        })
        self.assertEqual(Project.objects.get(name="Second Paper").section, ClassSection.objects.get(code=CLASS_CODE))

    def test_instructor_sees_the_demo_project_and_admin_sees_everything(self):
        self.login("demo_instructor")
        self.assertContains(self.client.get(reverse("projects:detail", args=[self.project.pk])), PROJECT_NAME)
        self.assertContains(self.client.get(reverse("accounts:dashboard_instructor")), PROJECT_NAME)
        self.login("demo_admin")
        self.assertContains(self.client.get(reverse("projects:list")), PROJECT_NAME)

    def test_sample_project_shows_every_part_of_the_core_feature(self):
        changes = self.project.changes
        self.assertGreaterEqual(changes.filter(status="approved").count(), 4)
        self.assertGreaterEqual(changes.filter(status="rejected").count(), 1)
        self.assertGreaterEqual(changes.filter(status="pending").count(), 2)
        self.assertTrue(changes.filter(tag="addition").exists() and changes.filter(tag="revision").exists())
        self.assertTrue(changes.filter(bonus_points__gt=0).exists())

    def test_points_in_the_sample_data_are_calculated_correctly(self):
        for change in self.project.changes.filter(status="approved"):
            words = compare(change.base_text, change.proposed_text)["added"]
            self.assertEqual(change.points, calculate_points(change.tag, words) + change.bonus_points, change)
            self.assertEqual(change.reviewer_id is not None and change.reviewer_id != change.author_id, True)

    def test_official_text_is_exactly_the_last_approved_version_and_pending_changes_are_not_stale(self):
        last = self.project.changes.filter(status="approved").order_by("created_at").last()
        self.assertEqual(self.project.current_text, last.proposed_text)
        for change in self.project.changes.filter(status="pending"):
            self.assertFalse(change.is_stale)
            self.assertEqual(change.points, Decimal("0"))

    def test_leaderboard_has_everyone_ranked_by_approved_points_only(self):
        rows = self.project.leaderboard()
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["rank"] for r in rows], [1, 2, 3, 4])
        self.assertEqual(sum(r["points"] for r in rows), sum(c.points for c in self.project.changes.filter(status="approved")))
        self.assertGreater(rows[0]["points"], rows[-1]["points"])

    def test_running_it_again_changes_nothing(self):
        before = (User.objects.count(), ClassSection.objects.count(), Project.objects.count(), ChangeSubmission.objects.count())
        output = seed()
        after = (User.objects.count(), ClassSection.objects.count(), Project.objects.count(), ChangeSubmission.objects.count())
        self.assertEqual(before, after)
        self.assertIn("already exists", output)

    def test_reset_passwords_restores_the_demo_password(self):
        user = User.objects.get(username="demo_student2")
        user.set_password("something-else-1!")
        user.save()
        seed()  # without the flag a changed password is left alone
        self.assertFalse(User.objects.get(username="demo_student2").check_password(DEMO_PASSWORD))
        seed("--reset-passwords")
        self.assertTrue(User.objects.get(username="demo_student2").check_password(DEMO_PASSWORD))
