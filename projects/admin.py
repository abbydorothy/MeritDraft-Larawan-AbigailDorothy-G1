from django.contrib import admin

from .models import ChangeSubmission, ClassSection, Project, ProjectMembership


@admin.register(ClassSection)
class ClassSectionAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "instructor", "created_at")
    readonly_fields = ("code",)
    search_fields = ("name", "code")


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "section", "created_by", "created_at")
    list_filter = ("section",)


@admin.register(ProjectMembership)
class ProjectMembershipAdmin(admin.ModelAdmin):
    list_display = ("project", "user", "role", "joined_at")
    list_filter = ("role",)


@admin.register(ChangeSubmission)
class ChangeSubmissionAdmin(admin.ModelAdmin):
    list_display = ("id", "project", "author", "tag", "status", "points", "bonus_points", "created_at")
    list_filter = ("status", "tag")
