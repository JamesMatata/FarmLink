from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import KYCVerification, Profile, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "is_staff", "is_active")
    list_filter = ("role", "is_staff", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        ("FarmLink Role", {"fields": ("role",)}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("FarmLink Role", {"fields": ("role",)}),
    )


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "legal_full_name", "country", "kyc_submitted", "kyc_verified")
    list_filter = ("kyc_verified", "kyc_submitted", "country")
    search_fields = ("user__username", "legal_full_name")


@admin.register(KYCVerification)
class KYCVerificationAdmin(admin.ModelAdmin):
    list_display = ("user", "national_id_number", "id_status", "country_code", "verification_timestamp")
    list_filter = ("id_status", "country_code")
    readonly_fields = ("smile_response", "smile_job_id", "created_at")
