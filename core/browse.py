"""Browse catalog filter configuration."""

BROWSE_CATEGORY_FILTERS = [
    {"key": "", "label": "All", "icon": "grid"},
    {"key": "crop_land", "label": "Open Shamba", "icon": "sprout"},
    {"key": "greenhouse", "label": "Greenhouse", "icon": "warehouse"},
    {"key": "aquaculture", "label": "Aquaculture", "icon": "fish"},
    {"key": "poultry", "label": "Poultry", "icon": "bird"},
]


def get_browse_regions():
    """Distinct location regions from live verified listings."""
    from core.models import AgriculturalAsset

    locations = (
        AgriculturalAsset.objects.filter(is_verified=True, is_published=True)
        .values_list("location_general", flat=True)
        .distinct()
    )
    regions = set()
    for loc in locations:
        if not loc:
            continue
        primary = loc.split(",")[0].strip()
        if primary:
            regions.add(primary)
    return sorted(regions)


def filter_browse_assets(category: str = "", region: str = "", sort: str = "newest"):
    from django.db.models import Q

    from core.models import AgriculturalAsset

    qs = AgriculturalAsset.objects.filter(
        is_verified=True,
        is_published=True,
    )

    if category:
        qs = qs.filter(asset_type=category)

    if region:
        qs = qs.filter(Q(location_general__icontains=region))

    sort_map = {
        "newest": "-created_at",
        "price_asc": "lease_price",
        "price_desc": "-lease_price",
        "size_desc": "-size",
    }
    qs = qs.order_by(sort_map.get(sort, "-created_at"))
    return qs.prefetch_related("photos")


def serialize_browse_assets(assets) -> list[dict]:
    return [
        {
            "id": asset.pk,
            "title": asset.title,
            "asset_type": asset.asset_type,
            "asset_type_label": asset.get_asset_type_display(),
            "location": asset.location_general,
            "size": float(asset.size),
            "size_unit": asset.size_unit,
            "lease_price": float(asset.lease_price),
            "billing_cycle": asset.billing_cycle,
            "viable_crops": asset.viable_crops,
            "is_verified": asset.is_verified,
            "detail_url": f"/assets/{asset.pk}/",
            "photo_url": asset.primary_photo.image.url if asset.primary_photo else "",
        }
        for asset in assets
    ]
