from django.contrib import admin, messages
from django.utils import timezone

from .models import (
    AgriculturalAsset,
    AssetPhoto,
    ConversationThread,
    DirectMessage,
    EscrowPayment,
    ProjectMilestone,
    SiteVisitBooking,
    VentureBlueprint,
    VerificationRecord,
)


class VerificationRecordInline(admin.TabularInline):
    model = VerificationRecord
    extra = 0
    readonly_fields = ("tier", "checked_at")


class ProjectMilestoneInline(admin.TabularInline):
    model = ProjectMilestone
    extra = 1


class AssetPhotoInline(admin.TabularInline):
    model = AssetPhoto
    extra = 1


@admin.register(AgriculturalAsset)
class AgriculturalAssetAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "asset_type",
        "owner",
        "lease_price",
        "verification_tier",
        "is_verified",
        "is_published",
    )
    list_filter = ("asset_type", "is_verified", "is_published", "verification_tier")
    search_fields = ("title", "location_general", "viable_crops")
    inlines = [VerificationRecordInline, ProjectMilestoneInline, AssetPhotoInline]
    actions = ["publish_listings", "unpublish_listings", "mark_verified"]

    @admin.action(description="Publish selected listings")
    def publish_listings(self, request, queryset):
        updated = queryset.update(is_published=True)
        self.message_user(request, f"{updated} listing(s) published.")

    @admin.action(description="Unpublish selected listings")
    def unpublish_listings(self, request, queryset):
        updated = queryset.update(is_published=False)
        self.message_user(request, f"{updated} listing(s) unpublished.")

    @admin.action(description="Mark as verified and publish")
    def mark_verified(self, request, queryset):
        updated = queryset.update(is_verified=True, is_published=True, verification_tier=4)
        self.message_user(request, f"{updated} listing(s) marked verified.")


@admin.register(VentureBlueprint)
class VentureBlueprintAdmin(admin.ModelAdmin):
    list_display = (
        "input_name",
        "farming_type",
        "unit",
        "cost_per_unit",
        "rate_per_hectare",
        "is_active",
    )
    list_filter = ("farming_type", "is_active")


@admin.register(ProjectMilestone)
class ProjectMilestoneAdmin(admin.ModelAdmin):
    list_display = ("title", "asset", "order", "amount", "status", "escrow_release_flag")
    list_filter = ("status", "escrow_release_flag")
    actions = ["mark_completed"]

    @admin.action(description="Mark milestone as completed")
    def mark_completed(self, request, queryset):
        count = 0
        for m in queryset:
            m.status = ProjectMilestone.Status.COMPLETED
            m.completed_at = timezone.now()
            m.save(update_fields=["status", "completed_at"])
            count += 1
        self.message_user(request, f"{count} milestone(s) marked completed.")


@admin.register(VerificationRecord)
class VerificationRecordAdmin(admin.ModelAdmin):
    list_display = ("asset", "tier", "status", "checked_at")
    list_filter = ("tier", "status")
    actions = ["approve_tiers", "reject_tiers"]

    @admin.action(description="Approve selected verification tiers")
    def approve_tiers(self, request, queryset):
        for record in queryset:
            record.status = VerificationRecord.TierStatus.PASSED
            record.checked_at = timezone.now()
            record.notes = record.notes or "Approved by admin."
            record.save()
            asset = record.asset
            if record.tier > asset.verification_tier:
                asset.verification_tier = record.tier
                if record.tier >= 4:
                    asset.is_verified = True
                    asset.is_published = True
                asset.save()
        self.message_user(request, "Selected tiers approved.", level=messages.SUCCESS)

    @admin.action(description="Reject selected verification tiers")
    def reject_tiers(self, request, queryset):
        queryset.update(
            status=VerificationRecord.TierStatus.FAILED,
            checked_at=timezone.now(),
        )
        self.message_user(request, "Selected tiers rejected.", level=messages.WARNING)


@admin.register(SiteVisitBooking)
class SiteVisitBookingAdmin(admin.ModelAdmin):
    list_display = ("investor", "asset", "status", "scheduled_date", "gps_unlocked", "booked_at")
    list_filter = ("status", "gps_unlocked")


@admin.register(ConversationThread)
class ConversationThreadAdmin(admin.ModelAdmin):
    list_display = ("asset", "investor", "landowner", "updated_at")


@admin.register(DirectMessage)
class DirectMessageAdmin(admin.ModelAdmin):
    list_display = ("thread", "sender", "created_at", "read_at")


@admin.register(EscrowPayment)
class EscrowPaymentAdmin(admin.ModelAdmin):
    list_display = ("milestone", "investor", "amount", "status", "mpesa_receipt", "created_at")
    list_filter = ("status",)


class ChatMessageInline(admin.TabularInline):
    from .models import ChatMessage

    model = ChatMessage
    extra = 0
    readonly_fields = ("role", "content", "actions", "created_at")


from .models import ChatSession  # noqa: E402


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ("user", "updated_at", "created_at")
    inlines = [ChatMessageInline]
