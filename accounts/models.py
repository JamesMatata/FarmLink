from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    class Role(models.TextChoices):
        INVESTOR = "investor", "Investor"
        LANDOWNER = "landowner", "Landowner"
        FARM_WORKER = "farm_worker", "Farm Worker/Manager"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.LANDOWNER,
    )

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"

    @property
    def is_kyc_verified(self) -> bool:
        return self.kyc_verifications.filter(
            id_status=KYCVerification.IdStatus.VERIFIED
        ).exists()


class Profile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    legal_full_name = models.CharField(
        max_length=200,
        blank=True,
        help_text="Full legal name as on National ID",
    )
    phone = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=100, default="Kenya")
    kyc_submitted = models.BooleanField(default=False)
    kyc_verified = models.BooleanField(default=False)
    kyc_document = models.FileField(upload_to="kyc/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        status = "verified" if self.kyc_verified else "pending"
        return f"Profile: {self.user.username} [{status}]"


class KYCVerification(models.Model):
    class IdStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="kyc_verifications",
    )
    national_id_number = models.CharField(max_length=20)
    id_status = models.CharField(
        max_length=20,
        choices=IdStatus.choices,
        default=IdStatus.PENDING,
    )
    verification_timestamp = models.DateTimeField(null=True, blank=True)
    country_code = models.CharField(max_length=2, default="KE")
    smile_job_id = models.CharField(max_length=100, blank=True)
    smile_response = models.JSONField(default=dict, blank=True)
    rejection_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"KYC {self.national_id_number} — {self.get_id_status_display()}"

    def mark_verified(self, response_data: dict | None = None) -> None:
        self.id_status = self.IdStatus.VERIFIED
        self.verification_timestamp = timezone.now()
        if response_data:
            self.smile_response = response_data
        self.save()
        profile = self.user.profile
        profile.kyc_verified = True
        profile.kyc_submitted = True
        profile.save(update_fields=["kyc_verified", "kyc_submitted"])

    def mark_rejected(self, reason: str, response_data: dict | None = None) -> None:
        self.id_status = self.IdStatus.REJECTED
        self.verification_timestamp = timezone.now()
        self.rejection_reason = reason
        if response_data:
            self.smile_response = response_data
        self.save()
        profile = self.user.profile
        profile.kyc_verified = False
        profile.kyc_submitted = True
        profile.save(update_fields=["kyc_verified", "kyc_submitted"])
