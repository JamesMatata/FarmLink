from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


ASSET_TYPE_UNITS = {
    "crop_land": ("acres", "Acres"),
    "greenhouse": ("sq_meters", "Square Meters"),
    "aquaculture": ("cubic_meters", "Cubic Meters"),
    "poultry": ("sq_meters", "Square Meters"),
}

STRUCTURAL_ASSET_TYPES = {"greenhouse", "aquaculture", "poultry"}


class AgriculturalAsset(models.Model):
    class AssetType(models.TextChoices):
        CROP_LAND = "crop_land", "Crop Land / Open Shamba"
        GREENHOUSE = "greenhouse", "Greenhouse Structures"
        AQUACULTURE = "aquaculture", "Aquaculture / Fish Ponds"
        POULTRY = "poultry", "Poultry Housing"

    class BillingCycle(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        ANNUALLY = "annually", "Annually"

    class WaterSource(models.TextChoices):
        BOREHOLE = "borehole", "Borehole"
        RIVER = "river", "River"
        RAIN_FED = "rain_fed", "Rain-fed"

    # Legacy category kept for discovery engine compatibility
    class Category(models.TextChoices):
        CROP = "crop", "Crop"
        POULTRY = "poultry", "Poultry"
        AQUACULTURE = "aquaculture", "Aquaculture"

    title = models.CharField(max_length=200)
    asset_type = models.CharField(
        max_length=20,
        choices=AssetType.choices,
        default=AssetType.CROP_LAND,
    )
    category = models.CharField(max_length=20, choices=Category.choices, blank=True)
    size = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Size in the unit determined by asset type",
    )
    size_unit = models.CharField(max_length=20, default="acres")
    location_general = models.CharField(max_length=255)
    location_gps_coordinates = models.CharField(
        max_length=100,
        blank=True,
        help_text="Lat,Long — gated until site visit is booked",
    )
    lease_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    billing_cycle = models.CharField(
        max_length=10,
        choices=BillingCycle.choices,
        default=BillingCycle.ANNUALLY,
    )
    pricing_per_season = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Legacy field — derived from lease_price when annually billed",
    )
    viable_crops = models.CharField(
        max_length=500,
        blank=True,
        help_text="Comma-separated crops or produce (e.g. Maize, Beans, Tomatoes)",
    )
    water_source_type = models.CharField(
        max_length=20,
        choices=WaterSource.choices,
        blank=True,
    )
    electricity_access = models.BooleanField(null=True, blank=True)
    verification_tier = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(4)],
    )
    is_verified = models.BooleanField(default=False)
    is_published = models.BooleanField(
        default=False,
        help_text="Visible in public discovery once verification completes",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="assets",
        null=True,
        blank=True,
    )
    description = models.TextField(blank=True)
    ndvi_score = models.DecimalField(
        max_digits=5,
        decimal_places=3,
        null=True,
        blank=True,
        help_text="Historical NDVI vegetation index (Tier 2)",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} — {self.get_asset_type_display()}"

    @classmethod
    def default_unit_for_type(cls, asset_type: str) -> str:
        return ASSET_TYPE_UNITS.get(asset_type, ("acres", "Acres"))[0]

    @classmethod
    def unit_label_for_type(cls, asset_type: str) -> str:
        return ASSET_TYPE_UNITS.get(asset_type, ("acres", "Acres"))[1]

    @property
    def is_structural(self) -> bool:
        return self.asset_type in STRUCTURAL_ASSET_TYPES

    @property
    def display_price(self):
        return self.lease_price

    def save(self, *args, **kwargs):
        self.size_unit = self.default_unit_for_type(self.asset_type)
        self.category = self._map_asset_type_to_category()
        if self.billing_cycle == self.BillingCycle.ANNUALLY:
            self.pricing_per_season = self.lease_price
        super().save(*args, **kwargs)

    def _map_asset_type_to_category(self) -> str:
        mapping = {
            self.AssetType.CROP_LAND: self.Category.CROP,
            self.AssetType.GREENHOUSE: self.Category.CROP,
            self.AssetType.AQUACULTURE: self.Category.AQUACULTURE,
            self.AssetType.POULTRY: self.Category.POULTRY,
        }
        return mapping.get(self.asset_type, self.Category.CROP)

    def parse_gps(self) -> tuple[float, float] | None:
        if not self.location_gps_coordinates:
            return None
        try:
            parts = [p.strip() for p in self.location_gps_coordinates.split(",")]
            if len(parts) >= 2:
                return float(parts[0]), float(parts[1])
        except (ValueError, TypeError):
            pass
        return None

    @property
    def primary_photo(self):
        return self.photos.filter(is_primary=True).first() or self.photos.first()


class VerificationRecord(models.Model):
    """Audit log for each tier in the 4-tier verification pipeline."""

    class TierStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In Progress"
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"

    asset = models.ForeignKey(
        AgriculturalAsset,
        on_delete=models.CASCADE,
        related_name="verification_records",
    )
    tier = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(4)],
    )
    status = models.CharField(
        max_length=20,
        choices=TierStatus.choices,
        default=TierStatus.PENDING,
    )
    notes = models.TextField(blank=True)
    chief_authorization_file = models.FileField(
        upload_to="verification/chief_stamps/",
        blank=True,
        null=True,
        help_text="Tier 3: Local Chief authorization stamp",
    )
    peer_scout_gps_log = models.TextField(
        blank=True,
        help_text="Tier 4: Peer Scout GPS check-in log (JSON)",
    )
    checked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ["asset", "tier"]
        ordering = ["tier"]

    def __str__(self):
        return f"Tier {self.tier} — {self.asset.title} [{self.status}]"


class AssetPhoto(models.Model):
    asset = models.ForeignKey(
        AgriculturalAsset,
        on_delete=models.CASCADE,
        related_name="photos",
    )
    image = models.ImageField(upload_to="assets/photos/")
    caption = models.CharField(max_length=200, blank=True)
    is_primary = models.BooleanField(default=False)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_primary", "uploaded_at"]

    def __str__(self):
        return f"Photo — {self.asset.title}"


class SiteVisitBooking(models.Model):
    """Site visit request flow — GPS unlocks once landowner schedules a date."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SCHEDULED = "scheduled", "Scheduled"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    asset = models.ForeignKey(
        AgriculturalAsset,
        on_delete=models.CASCADE,
        related_name="site_visits",
    )
    investor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="site_visits",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    preferred_date = models.DateField(null=True, blank=True)
    scheduled_date = models.DateField(null=True, blank=True)
    investor_note = models.TextField(blank=True)
    landowner_note = models.TextField(blank=True)
    booked_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    gps_unlocked = models.BooleanField(default=False)

    class Meta:
        unique_together = ["asset", "investor"]

    def save(self, *args, **kwargs):
        self.gps_unlocked = self.status in (
            self.Status.SCHEDULED,
            self.Status.COMPLETED,
        )
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.investor.username} → {self.asset.title} [{self.status}]"


class ConversationThread(models.Model):
    """Direct messaging between an investor and landowner about a listing."""

    asset = models.ForeignKey(
        AgriculturalAsset,
        on_delete=models.CASCADE,
        related_name="conversation_threads",
    )
    investor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="investor_threads",
    )
    landowner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="landowner_threads",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ["asset", "investor"]
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Thread: {self.investor.username} ↔ {self.asset.title}"


class DirectMessage(models.Model):
    thread = models.ForeignKey(
        ConversationThread,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="direct_messages",
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.sender.username}: {self.content[:40]}"


class EscrowPayment(models.Model):
    """M-Pesa escrow payment record for milestone funding."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    milestone = models.ForeignKey(
        "ProjectMilestone",
        on_delete=models.CASCADE,
        related_name="escrow_payments",
    )
    investor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="escrow_payments",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    phone_number = models.CharField(max_length=20)
    mpesa_receipt = models.CharField(max_length=50, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Escrow {self.amount} KES — {self.milestone.title}"


class VentureBlueprint(models.Model):
    """Global lookup table for input cost configurations by farming type."""

    class FarmingType(models.TextChoices):
        CROP = "crop", "Crop"
        POULTRY = "poultry", "Poultry"
        AQUACULTURE = "aquaculture", "Aquaculture"

    farming_type = models.CharField(max_length=20, choices=FarmingType.choices)
    input_name = models.CharField(max_length=100)
    unit = models.CharField(max_length=30, help_text="e.g. kg, bags, liters")
    cost_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
    rate_per_hectare = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Quantity needed per hectare (or equivalent scale unit)",
    )
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["farming_type", "input_name"]

    def __str__(self):
        return f"{self.input_name} ({self.get_farming_type_display()})"


class ProjectMilestone(models.Model):
    """Trackable task tranches for multi-party escrow fund release."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        RELEASED = "released", "Funds Released"

    asset = models.ForeignKey(
        AgriculturalAsset,
        on_delete=models.CASCADE,
        related_name="milestones",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    order = models.PositiveSmallIntegerField(default=1)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    escrow_release_flag = models.BooleanField(
        default=False,
        help_text="When True, escrow funds may be released upon completion",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["asset", "order"]

    def __str__(self):
        return f"{self.title} — {self.asset.title}"


class ChatSession(models.Model):
    """One persistent chat thread per user."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_session",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Chat — {self.user.username}"


class ChatMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    content = models.TextField()
    actions = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.role}: {self.content[:40]}"
