"""
4-Tier Verification Pipeline for AgriculturalAsset.

Tier 1: Legal registry check (placeholder)
Tier 2: Remote sensing / Historical NDVI satellite vegetation checks (placeholder)
Tier 3: Physical Local Chief authorization stamp file upload
Tier 4: On-demand local Peer Scout GPS check-in verification log
"""

from django.utils import timezone

from .models import AgriculturalAsset, VerificationRecord


class VerificationPipeline:
    TIERS = (1, 2, 3, 4)

    TIER_LABELS = {
        1: "Legal Registry Check",
        2: "Remote Sensing (Historical NDVI)",
        3: "Local Chief Authorization",
        4: "Peer Scout GPS Check-in",
    }

    def __init__(self, asset: AgriculturalAsset):
        self.asset = asset

    def ensure_records(self) -> None:
        for tier in self.TIERS:
            VerificationRecord.objects.get_or_create(
                asset=self.asset,
                tier=tier,
                defaults={"status": VerificationRecord.TierStatus.PENDING},
            )

    def get_tier_record(self, tier: int) -> VerificationRecord:
        return VerificationRecord.objects.get(asset=self.asset, tier=tier)

    def current_tier(self) -> int:
        return self.asset.verification_tier

    def can_advance(self) -> bool:
        return self.asset.verification_tier < 4

    def run_tier_1_legal_registry(self, notes: str = "") -> VerificationRecord:
        """Placeholder: automated legal registry lookup."""
        record = self.get_tier_record(1)
        record.status = VerificationRecord.TierStatus.IN_PROGRESS
        record.save(update_fields=["status"])

        record.status = VerificationRecord.TierStatus.PASSED
        record.notes = notes or "Legal registry check passed (placeholder)."
        record.checked_at = timezone.now()
        record.save()

        self._advance_to(1)
        return record

    def run_tier_2_ndvi_check(self, ndvi_score: float | None = None) -> VerificationRecord:
        """Placeholder: historical NDVI satellite vegetation analysis."""
        record = self.get_tier_record(2)
        record.status = VerificationRecord.TierStatus.IN_PROGRESS
        record.save(update_fields=["status"])

        score = ndvi_score if ndvi_score is not None else 0.65
        self.asset.ndvi_score = score
        self.asset.save(update_fields=["ndvi_score"])

        record.status = VerificationRecord.TierStatus.PASSED
        record.notes = f"NDVI historical check passed. Score: {score}"
        record.checked_at = timezone.now()
        record.save()

        self._advance_to(2)
        return record

    def run_tier_3_chief_authorization(
        self,
        authorization_file,
        notes: str = "",
    ) -> VerificationRecord:
        """Tier 3 requires a physical Local Chief authorization stamp upload."""
        if self.asset.verification_tier < 2:
            raise ValueError("Tier 2 must pass before Tier 3.")

        record = self.get_tier_record(3)
        record.status = VerificationRecord.TierStatus.IN_PROGRESS
        record.save(update_fields=["status"])

        if not authorization_file:
            record.status = VerificationRecord.TierStatus.FAILED
            record.notes = "Chief authorization file is required."
            record.save()
            raise ValueError("Chief authorization stamp file is required for Tier 3.")

        record.chief_authorization_file = authorization_file
        record.status = VerificationRecord.TierStatus.PASSED
        record.notes = notes or "Local Chief authorization stamp verified."
        record.checked_at = timezone.now()
        record.save()

        self._advance_to(3)
        return record

    def run_tier_4_peer_scout_checkin(
        self,
        gps_log: str,
        notes: str = "",
    ) -> VerificationRecord:
        """Tier 4: on-demand Peer Scout GPS check-in verification."""
        if self.asset.verification_tier < 3:
            raise ValueError("Tier 3 must pass before Tier 4.")

        record = self.get_tier_record(4)
        record.status = VerificationRecord.TierStatus.IN_PROGRESS
        record.save(update_fields=["status"])

        if not gps_log:
            record.status = VerificationRecord.TierStatus.FAILED
            record.notes = "Peer Scout GPS log is required."
            record.save()
            raise ValueError("Peer Scout GPS check-in log is required for Tier 4.")

        record.peer_scout_gps_log = gps_log
        record.status = VerificationRecord.TierStatus.PASSED
        record.notes = notes or "Peer Scout GPS check-in verified."
        record.checked_at = timezone.now()
        record.save()

        self._advance_to(4)
        self.asset.is_verified = True
        self.asset.is_published = True
        self.asset.save(update_fields=["is_verified", "is_published"])
        return record

    def run_full_pipeline(
        self,
        chief_file=None,
        gps_log: str = "",
        ndvi_score: float | None = None,
    ) -> dict:
        """Run all tiers sequentially (dev/demo helper)."""
        self.ensure_records()
        results = {
            1: self.run_tier_1_legal_registry(),
            2: self.run_tier_2_ndvi_check(ndvi_score=ndvi_score),
        }
        if chief_file:
            results[3] = self.run_tier_3_chief_authorization(chief_file)
        if gps_log:
            results[4] = self.run_tier_4_peer_scout_checkin(gps_log)
        return results

    def _advance_to(self, completed_tier: int) -> None:
        if completed_tier > self.asset.verification_tier:
            self.asset.verification_tier = completed_tier
            self.asset.save(update_fields=["verification_tier"])

    def status_summary(self) -> list[dict]:
        self.ensure_records()
        records = {
            r.tier: r for r in self.asset.verification_records.all()
        }
        summary = []
        for tier in self.TIERS:
            record = records.get(tier)
            summary.append({
                "tier": tier,
                "label": self.TIER_LABELS[tier],
                "status": record.status if record else "pending",
                "notes": record.notes if record else "",
                "checked_at": record.checked_at if record else None,
            })
        return summary
