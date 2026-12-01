"""Where uploaded files (profile photos) are stored.

If the Supabase Storage variables are present in .env, photos go to a Supabase bucket
(so they appear on every computer). Otherwise they stay in the local media/ folder.
"""

SUPABASE_KEYS = (
    "SUPABASE_PROJECT_REF",
    "SUPABASE_S3_REGION",
    "SUPABASE_S3_ACCESS_KEY",
    "SUPABASE_S3_SECRET_KEY",
    "SUPABASE_S3_BUCKET",
)


def build_storages(env):
    storages = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    if all(env.get(key) for key in SUPABASE_KEYS):
        ref, bucket = env["SUPABASE_PROJECT_REF"], env["SUPABASE_S3_BUCKET"]
        storages["default"] = {
            "BACKEND": "storages.backends.s3.S3Storage",
            "OPTIONS": {
                "access_key": env["SUPABASE_S3_ACCESS_KEY"],
                "secret_key": env["SUPABASE_S3_SECRET_KEY"],
                "bucket_name": bucket,
                "region_name": env["SUPABASE_S3_REGION"],
                "endpoint_url": f"https://{ref}.storage.supabase.co/storage/v1/s3",
                "addressing_style": "path",
                "custom_domain": f"{ref}.supabase.co/storage/v1/object/public/{bucket}",
                "querystring_auth": False,
                "file_overwrite": False,
                "default_acl": None,
            },
        }
    return storages
