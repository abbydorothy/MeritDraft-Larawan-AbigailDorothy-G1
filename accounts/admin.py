from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class MeritUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "is_approved", "is_staff", "date_joined")
    list_filter = ("role", "is_approved", "is_staff", "is_superuser")
    fieldsets = UserAdmin.fieldsets + (("MeritDraft", {"fields": ("role", "is_approved", "contact_number", "profile_photo")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("MeritDraft", {"fields": ("email", "role")}),)
    actions = ["approve_instructors"]

    def get_readonly_fields(self, request, obj=None):
        # Only an existing admin (superuser) may change anyone's role or approve accounts.
        readonly = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly += ["role", "is_approved"]
        return readonly

    @admin.action(description="Approve selected instructor accounts")
    def approve_instructors(self, request, queryset):
        if not request.user.is_superuser:
            self.message_user(request, "Only an admin can approve accounts.", level=messages.ERROR)
            return
        updated = queryset.filter(role=User.Role.INSTRUCTOR, is_approved=False).update(is_approved=True)
        self.message_user(request, f"{updated} instructor account(s) approved.", level=messages.SUCCESS)
