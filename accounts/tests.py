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
        self.assertEqual(User.objects.get(username="ana").role, "instructor")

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
