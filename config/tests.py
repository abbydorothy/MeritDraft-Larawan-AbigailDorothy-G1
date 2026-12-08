"""Checks that the production settings are wired correctly. Each case loads the settings in a fresh Python process
with the environment variables a host such as Render would provide."""
import json
import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

BASE_DIR = Path(__file__).resolve().parent.parent
PROBE = """
import json, os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
from django.conf import settings
print(json.dumps({
    "debug": settings.DEBUG, "hosts": settings.ALLOWED_HOSTS, "csrf": settings.CSRF_TRUSTED_ORIGINS,
    "session_secure": settings.SESSION_COOKIE_SECURE, "csrf_secure": settings.CSRF_COOKIE_SECURE,
    "ssl_redirect": settings.SECURE_SSL_REDIRECT, "proxy": settings.SECURE_PROXY_SSL_HEADER,
    "hsts": settings.SECURE_HSTS_SECONDS, "middleware": settings.MIDDLEWARE,
    "static_backend": settings.STORAGES["staticfiles"]["BACKEND"], "static_root": str(settings.STATIC_ROOT),
}))
"""


def load_settings(**env):
    """Return the settings seen by a fresh process, or the error text if the settings refuse to load."""
    clean = {k: v for k, v in os.environ.items() if k not in (
        "DEBUG", "SECRET_KEY", "ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS", "RENDER", "RENDER_EXTERNAL_HOSTNAME", "SECURE_SSL_REDIRECT",
        "DATABASE_URL",
    )}
    clean.update({"DATABASE_URL": "postgres://user:pw@db.example.com:5432/postgres", "SECRET_KEY": "x" * 50, "DEBUG": "False"})
    clean.update(env)
    result = subprocess.run([sys.executable, "-c", PROBE], cwd=BASE_DIR, env=clean, capture_output=True, text=True)
    if result.returncode != 0:
        return result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


class ProductionSettingsTests(SimpleTestCase):
    def test_debug_is_off_unless_explicitly_turned_on(self):
        self.assertIs(load_settings(DEBUG="False")["debug"], False)
        self.assertIs(load_settings(DEBUG="")["debug"], False)  # blank must never turn debug pages on

    def test_secure_cookies_and_proxy_header_when_debug_is_off(self):
        s = load_settings()
        self.assertTrue(s["session_secure"])
        self.assertTrue(s["csrf_secure"])
        self.assertEqual(s["proxy"], ["HTTP_X_FORWARDED_PROTO", "https"])
        self.assertGreater(s["hsts"], 0)

    def test_local_development_over_http_still_works(self):
        s = load_settings(DEBUG="True")
        self.assertFalse(s["session_secure"])
        self.assertFalse(s["ssl_redirect"])

    def test_render_hostname_is_trusted_automatically(self):
        s = load_settings(RENDER="true", RENDER_EXTERNAL_HOSTNAME="meritdraft-demo.onrender.com")
        self.assertIn("meritdraft-demo.onrender.com", s["hosts"])
        self.assertIn("https://meritdraft-demo.onrender.com", s["csrf"])
        self.assertTrue(s["ssl_redirect"])  # http is redirected to https on Render

    def test_custom_hosts_and_origins_come_from_the_environment(self):
        s = load_settings(ALLOWED_HOSTS="a.example.com, b.example.com", CSRF_TRUSTED_ORIGINS="https://a.example.com,https://b.example.com")
        self.assertEqual(s["hosts"], ["a.example.com", "b.example.com"])
        self.assertEqual(s["csrf"], ["https://a.example.com", "https://b.example.com"])

    def test_no_secret_key_means_the_site_refuses_to_start(self):
        self.assertIn("SECRET_KEY", load_settings(SECRET_KEY=""))

    def test_no_database_url_means_the_site_refuses_to_start(self):
        env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
        result = subprocess.run(
            [sys.executable, "-c", "import os;os.environ['DJANGO_SETTINGS_MODULE']='config.settings';import django.conf as c;c.settings.DEBUG"],
            cwd=BASE_DIR, env={**env, "SECRET_KEY": "x" * 50, "DEBUG": "False", "DATABASE_URL": ""}, capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)

    def test_whitenoise_is_only_needed_in_production(self):
        self.assertNotIn("whitenoise.middleware.WhiteNoiseMiddleware", load_settings(DEBUG="True")["middleware"])

    def test_whitenoise_serves_static_files_right_after_the_security_middleware(self):
        s = load_settings()
        self.assertEqual(s["middleware"][0], "django.middleware.security.SecurityMiddleware")
        self.assertEqual(s["middleware"][1], "whitenoise.middleware.WhiteNoiseMiddleware")
        self.assertEqual(s["static_backend"], "whitenoise.storage.CompressedStaticFilesStorage")
        self.assertTrue(s["static_root"].endswith("staticfiles"))

    def test_secrets_are_not_hard_coded_in_the_settings_file(self):
        source = (BASE_DIR / "config" / "settings.py").read_text()
        self.assertNotIn("supabase.co:5432", source)
        self.assertNotIn("postgres://", source)
        self.assertIn('os.getenv("SECRET_KEY")', source)
        self.assertIn('os.getenv("DATABASE_URL")', source)

    def test_build_script_collects_static_files_and_migrates(self):
        script = (BASE_DIR / "build.sh").read_text()
        for command in ("pip install -r requirements.txt", "collectstatic --noinput", "migrate --noinput"):
            self.assertIn(command, script)
