from django.test import TestCase
from django.urls import reverse

from .models import User

GOOD = {
    "first_name": "Ana", "last_name": "Cruz", "username": "ana", "email": "Ana@Example.com",
    "role": "student", "password1": "Str0ng!Pass#99", "password2": "Str0ng!Pass#99",
}


class RegistrationTests(TestCase):
    def test_register_student_hashes_password(self):
        r = self.client.post(reverse("accounts:register"), GOOD, follow=True)
        self.assertRedirects(r, reverse("accounts:login"))
        u = User.objects.get(username="ana")
        self.assertTrue(u.password.startswith("pbkdf2_"))
        self.assertEqual((u.email, u.role), ("ana@example.com", "student"))
        self.assertContains(r, "Account created")

    def test_register_instructor(self):
        self.client.post(reverse("accounts:register"), {**GOOD, "role": "instructor"})
        user = User.objects.get(username="ana")
        self.assertEqual(user.role, "instructor")
        self.assertFalse(user.is_approved)  # waits for an admin

    def test_admin_role_not_selectable(self):
        r = self.client.post(reverse("accounts:register"), {**GOOD, "role": "admin"})
        self.assertEqual(User.objects.count(), 0)
        self.assertContains(r, "Registration failed")

    def test_role_required(self):
        data = {k: v for k, v in GOOD.items() if k != "role"}
        self.client.post(reverse("accounts:register"), data)
        self.assertEqual(User.objects.count(), 0)

    def test_password_mismatch(self):
        self.client.post(reverse("accounts:register"), {**GOOD, "password2": "nope"})
        self.assertEqual(User.objects.count(), 0)

    def test_invalid_email_and_required(self):
        self.client.post(reverse("accounts:register"), {**GOOD, "email": "bad"})
        self.client.post(reverse("accounts:register"), {**GOOD, "first_name": ""})
        self.assertEqual(User.objects.count(), 0)

    def test_duplicate_email_and_username(self):
        self.client.post(reverse("accounts:register"), GOOD)
        r = self.client.post(reverse("accounts:register"), {**GOOD, "username": "other"})
        self.assertContains(r, "already exists")
        r = self.client.post(reverse("accounts:register"), {**GOOD, "email": "x@y.com"})
        self.assertContains(r, "already")
        self.assertEqual(User.objects.count(), 1)


class AuthAndRoleTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("stu", "s@x.com", "Pass!12345", role="student")
        self.instructor = User.objects.create_user("ins", "i@x.com", "Pass!12345", role="instructor")
        self.admin = User.objects.create_user("adm", "a@x.com", "Pass!12345", role="admin")

    def test_login_redirects_by_role(self):
        for u in (self.student, self.instructor, self.admin):
            r = self.client.post(reverse("accounts:login"), {"username": u.username, "password": "Pass!12345"})
            self.assertRedirects(r, reverse(f"accounts:dashboard_{u.role}"))
            self.client.post(reverse("accounts:logout"))

    def test_invalid_login(self):
        r = self.client.post(reverse("accounts:login"), {"username": "stu", "password": "wrong"})
        self.assertContains(r, "Invalid username or password")

    def test_logout_ends_session(self):
        self.client.login(username="stu", password="Pass!12345")
        self.client.post(reverse("accounts:logout"))
        r = self.client.get(reverse("accounts:dashboard_student"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login/", r.url)

    def test_logged_out_redirected_from_protected_pages(self):
        for name in ["dashboard_student", "dashboard_instructor", "dashboard_admin", "profile", "profile_edit"]:
            r = self.client.get(reverse(f"accounts:{name}"))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/login/", r.url)

    def test_role_isolation(self):
        for user, own in (("stu", "student"), ("ins", "instructor"), ("adm", "admin")):
            self.client.login(username=user, password="Pass!12345")
            for role in ("student", "instructor", "admin"):
                code = self.client.get(reverse(f"accounts:dashboard_{role}")).status_code
                self.assertEqual(code, 200 if role == own else 403, f"{user} -> {role}")

    def test_superuser_is_admin_and_admin_role_gets_staff(self):
        su = User.objects.create_superuser("root", "root@x.com", "Pass!12345")
        self.assertEqual(su.role, "admin")
        self.assertTrue(self.admin.is_staff and self.admin.is_superuser)
        self.assertFalse(self.instructor.is_staff)

    def test_only_superuser_can_edit_role_in_admin_panel(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        ma = site._registry[User]
        req = RequestFactory().get("/")
        req.user = self.admin
        self.assertNotIn("role", ma.get_readonly_fields(req, self.student))
        staff = User.objects.create_user("st", "st@x.com", "Pass!12345", is_staff=True)
        req.user = staff
        self.assertIn("role", ma.get_readonly_fields(req, self.student))


class ProfileTests(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("a", "a@x.com", "Pass!12345", first_name="A", last_name="A")
        self.b = User.objects.create_user("b", "b@x.com", "Pass!12345", first_name="B", last_name="B")
        self.client.login(username="a", password="Pass!12345")

    def test_view_own_profile_only(self):
        r = self.client.get(reverse("accounts:profile"))
        self.assertContains(r, "a@x.com")
        self.assertNotContains(r, "b@x.com")

    def test_update_profile(self):
        r = self.client.post(reverse("accounts:profile_edit"), {
            "first_name": "New", "last_name": "Name", "email": "new@x.com", "contact_number": "+63 912 345 6789"})
        self.assertRedirects(r, reverse("accounts:profile"))
        self.a.refresh_from_db()
        self.assertEqual((self.a.first_name, self.a.email), ("New", "new@x.com"))

    def test_cannot_take_other_email(self):
        r = self.client.post(reverse("accounts:profile_edit"), {
            "first_name": "A", "last_name": "A", "email": "b@x.com", "contact_number": ""})
        self.assertContains(r, "already used")

    def test_edit_cannot_change_role(self):
        self.client.post(reverse("accounts:profile_edit"), {
            "first_name": "A", "last_name": "A", "email": "a@x.com", "contact_number": "", "role": "admin"})
        self.a.refresh_from_db()
        self.assertEqual(self.a.role, "student")


class MediaStorageTests(TestCase):
    ENV = {
        "SUPABASE_PROJECT_REF": "abcd",
        "SUPABASE_S3_REGION": "ap-southeast-1",
        "SUPABASE_S3_ACCESS_KEY": "key",
        "SUPABASE_S3_SECRET_KEY": "secret",
        "SUPABASE_S3_BUCKET": "profile-photos",
    }

    def test_local_storage_when_supabase_not_configured(self):
        from config.media_storage import build_storages

        backend = build_storages({})["default"]["BACKEND"]
        self.assertEqual(backend, "django.core.files.storage.FileSystemStorage")

    def test_incomplete_supabase_settings_fall_back_to_local(self):
        from config.media_storage import build_storages

        env = {**self.ENV, "SUPABASE_S3_SECRET_KEY": ""}
        self.assertEqual(build_storages(env)["default"]["BACKEND"], "django.core.files.storage.FileSystemStorage")

    def test_supabase_storage_when_configured(self):
        from config.media_storage import build_storages

        default = build_storages(self.ENV)["default"]
        self.assertEqual(default["BACKEND"], "storages.backends.s3.S3Storage")
        self.assertEqual(default["OPTIONS"]["bucket_name"], "profile-photos")
        self.assertEqual(
            default["OPTIONS"]["custom_domain"], "abcd.supabase.co/storage/v1/object/public/profile-photos"
        )


class InstructorApprovalTests(TestCase):
    """Instructors can see student work, so an admin must approve each instructor account first."""

    PW = "Pass!12345"

    def setUp(self):
        self.admin = User.objects.create_user("adm", "adm@x.com", self.PW, role="admin")
        self.pending = User.objects.create_user("pend", "pend@x.com", self.PW, role="instructor", is_approved=False)

    def login(self, username):
        return self.client.post(reverse("accounts:login"), {"username": username, "password": self.PW})

    def test_new_instructor_is_told_to_wait_for_approval(self):
        r = self.client.post(reverse("accounts:register"), {**GOOD, "role": "instructor"}, follow=True)
        self.assertRedirects(r, reverse("accounts:login"))
        self.assertContains(r, "An admin must approve your instructor account")
        self.assertFalse(User.objects.get(username="ana").is_approved)

    def test_students_and_admins_are_approved_automatically(self):
        self.client.post(reverse("accounts:register"), GOOD)
        self.assertTrue(User.objects.get(username="ana").is_approved)
        self.assertTrue(self.admin.is_approved)
        self.assertTrue(User.objects.create_superuser("root", "root@x.com", self.PW).is_approved)

    def test_existing_accounts_stay_approved_by_default(self):
        self.assertTrue(User.objects.create_user("old", "old@x.com", self.PW, role="instructor").is_approved)

    def test_pending_instructor_cannot_log_in(self):
        r = self.login("pend")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "waiting for admin approval")
        self.assertNotContains(r, "Login failed")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_wrong_password_does_not_reveal_that_the_account_is_pending(self):
        r = self.client.post(reverse("accounts:login"), {"username": "pend", "password": "wrong"})
        self.assertContains(r, "Invalid username or password")
        self.assertNotContains(r, "waiting for admin approval")

    def test_admin_can_approve_with_the_admin_action_and_then_the_instructor_can_log_in(self):
        self.client.force_login(self.admin)
        r = self.client.post(
            reverse("admin:accounts_user_changelist"),
            {"action": "approve_instructors", "_selected_action": [self.pending.pk]},
            follow=True,
        )
        self.assertContains(r, "1 instructor account(s) approved")
        self.pending.refresh_from_db()
        self.assertTrue(self.pending.is_approved)
        self.client.logout()
        self.assertRedirects(self.login("pend"), reverse("accounts:dashboard_instructor"))

    def test_approve_action_only_touches_pending_instructors(self):
        student = User.objects.create_user("stu", "stu@x.com", self.PW, role="student", is_approved=False)
        self.client.force_login(self.admin)
        self.client.post(
            reverse("admin:accounts_user_changelist"),
            {"action": "approve_instructors", "_selected_action": [student.pk]},
        )
        student.refresh_from_db()
        self.assertFalse(student.is_approved)

    def test_only_a_superuser_can_change_approval_in_the_admin_panel(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory

        ma = site._registry[User]
        req = RequestFactory().get("/")
        req.user = self.admin
        self.assertNotIn("is_approved", ma.get_readonly_fields(req, self.pending))
        req.user = User.objects.create_user("staff", "staff@x.com", self.PW, is_staff=True)
        self.assertIn("is_approved", ma.get_readonly_fields(req, self.pending))

    def test_revoked_instructor_with_an_open_session_loses_access(self):
        from projects.models import ClassSection, Project

        approved = User.objects.create_user("good", "good@x.com", self.PW, role="instructor")
        section = ClassSection.objects.create(name="IT317 G1", instructor=approved)
        project = Project.objects.create(name="Paper", current_text="one two three four five", section=section)
        self.client.force_login(approved)
        self.assertEqual(self.client.get(reverse("accounts:dashboard_instructor")).status_code, 200)
        self.assertEqual(self.client.get(reverse("projects:detail", args=[project.pk])).status_code, 200)
        approved.is_approved = False
        approved.save()
        self.assertFalse(User.objects.get(pk=approved.pk).can_view_project(project))
        self.assertEqual(self.client.get(reverse("accounts:dashboard_instructor")).status_code, 403)
        self.assertEqual(self.client.get(reverse("projects:detail", args=[project.pk])).status_code, 403)

    def test_pending_instructor_never_sees_projects(self):
        from projects.models import Project

        Project.objects.create(name="Secret Paper", current_text="one two three four five")
        self.client.force_login(self.pending)  # e.g. a session that existed before the rule
        self.assertNotContains(self.client.get(reverse("projects:list")), "Secret Paper")
        self.assertEqual(self.client.get(reverse("accounts:dashboard_instructor")).status_code, 403)

    def test_admin_dashboard_shows_the_instructors_waiting(self):
        User.objects.create_user("pend2", "pend2@x.com", self.PW, role="instructor", is_approved=False)
        self.client.force_login(self.admin)
        r = self.client.get(reverse("accounts:dashboard_admin"))
        self.assertEqual(r.context["counts"]["pending_instructors"], 2)
        self.assertContains(r, "waiting for approval")


class PasswordResetTests(TestCase):
    OLD = "Pass!12345"
    NEW = "Brand#New-Pass77"

    def setUp(self):
        self.user = User.objects.create_user("rita", "rita@example.com", self.OLD, role="student")

    def request_reset(self, email="rita@example.com"):
        from django.core import mail

        mail.outbox = []
        return self.client.post(reverse("accounts:password_reset"), {"email": email})

    def reset_link(self):
        import re
        from django.core import mail

        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r"https?://\S+/reset/\S+/", mail.outbox[0].body)
        self.assertIsNotNone(match, "the email must contain a reset link")
        return match.group(0)

    def open_link_and_get_form_url(self, link):
        response = self.client.get(link, follow=True)
        self.assertEqual(response.status_code, 200)
        return response.redirect_chain[-1][0], response

    def test_login_page_links_to_the_reset_page(self):
        self.assertContains(self.client.get(reverse("accounts:login")), reverse("accounts:password_reset"))

    def test_reset_page_is_public(self):
        self.assertContains(self.client.get(reverse("accounts:password_reset")), "Send reset link")

    def test_email_is_sent_to_a_registered_address_whatever_its_case(self):
        from django.core import mail

        r = self.request_reset("RITA@Example.com")
        self.assertRedirects(r, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["rita@example.com"])
        self.assertEqual(mail.outbox[0].subject, "Reset your MeritDraft password")
        self.assertIn("rita", mail.outbox[0].body)

    def test_unknown_address_gets_the_same_answer_and_no_email(self):
        from django.core import mail

        r = self.request_reset("nobody@example.com")
        self.assertRedirects(r, reverse("accounts:password_reset_done"))  # does not reveal who has an account
        self.assertEqual(len(mail.outbox), 0)

    def test_inactive_account_gets_no_email(self):
        from django.core import mail

        self.user.is_active = False
        self.user.save()
        self.request_reset()
        self.assertEqual(len(mail.outbox), 0)

    def test_full_flow_changes_the_password(self):
        self.request_reset()
        url, _ = self.open_link_and_get_form_url(self.reset_link())
        r = self.client.post(url, {"new_password1": self.NEW, "new_password2": self.NEW})
        self.assertRedirects(r, reverse("accounts:password_reset_complete"))
        self.assertFalse(self.client.login(username="rita", password=self.OLD))
        r = self.client.post(reverse("accounts:login"), {"username": "rita", "password": self.NEW})
        self.assertRedirects(r, reverse("accounts:dashboard_student"))
        self.assertTrue(User.objects.get(username="rita").password.startswith("pbkdf2_"))

    def test_a_link_works_only_once(self):
        self.request_reset()
        link = self.reset_link()
        url, _ = self.open_link_and_get_form_url(link)
        self.client.post(url, {"new_password1": self.NEW, "new_password2": self.NEW})
        again = self.client.get(link, follow=True)
        self.assertContains(again, "invalid or has expired")

    def test_a_tampered_link_is_refused(self):
        self.request_reset()
        link = self.reset_link()
        bad = link[:-2] + ("a" if link[-2] != "a" else "b") + "/"
        self.assertContains(self.client.get(bad, follow=True), "invalid or has expired")

    def test_weak_or_mismatched_passwords_are_refused(self):
        self.request_reset()
        url, _ = self.open_link_and_get_form_url(self.reset_link())
        for first, second in (("password123", "password123"), ("short1!", "short1!"), (self.NEW, "different#Pass88")):
            r = self.client.post(url, {"new_password1": first, "new_password2": second})
            self.assertEqual(r.status_code, 200, first)
        self.assertTrue(User.objects.get(username="rita").check_password(self.OLD))

    def test_links_expire_after_one_hour(self):
        from django.conf import settings

        self.assertEqual(settings.PASSWORD_RESET_TIMEOUT, 3600)

    def test_a_pending_instructor_can_reset_but_still_needs_approval_to_log_in(self):
        User.objects.create_user("prof", "prof@example.com", self.OLD, role="instructor", is_approved=False)
        self.request_reset("prof@example.com")
        url, _ = self.open_link_and_get_form_url(self.reset_link())
        self.client.post(url, {"new_password1": self.NEW, "new_password2": self.NEW})
        r = self.client.post(reverse("accounts:login"), {"username": "prof", "password": self.NEW})
        self.assertContains(r, "waiting for admin approval")
