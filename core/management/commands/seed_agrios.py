"""
Seed AgriOS with realistic Kenya marketplace data.

Usage:
  python manage.py seed_agrios          # upsert demo data
  python manage.py seed_agrios --fresh  # remove prior demo listings, then reseed
"""

from decimal import Decimal

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from accounts.models import User
from core.models import AgriculturalAsset, ProjectMilestone, VentureBlueprint
from core.verification import VerificationPipeline

# (farming_type, input_name, unit, cost_kes, rate_per_hectare, notes)
KENYA_BLUEPRINTS = [
    # Open-field crop (rates per hectare ≈ 2.47 acres)
    (
        "crop",
        "Hybrid Maize Seed (10kg bag)",
        "bags",
        5500,
        2.5,
        "25 kg/ha planting rate — Kenya Seed or equivalent hybrid",
    ),
    (
        "crop",
        "DAP Fertilizer (50kg bag)",
        "bags",
        5800,
        2.0,
        "100 kg DAP/ha at planting (standard NCPB retail band)",
    ),
    (
        "crop",
        "CAN Topdress (50kg bag)",
        "bags",
        3500,
        2.0,
        "100 kg CAN/ha at 6-week topdress",
    ),
    (
        "crop",
        "Herbicide — Glyphosate (1L)",
        "liters",
        1150,
        2.5,
        "Pre-emergence / fallow knockdown",
    ),
    (
        "crop",
        "Bean Seed (90kg bag)",
        "bags",
        8200,
        0.5,
        "Intercrop or pure stand — ~45 kg/ha",
    ),
    (
        "crop",
        "Land Ploughing & Harrowing",
        "acres",
        4000,
        2.47,
        "Tractor tillage per hectare (Rift / Central avg.)",
    ),
    (
        "crop",
        "Harvest Labour (per acre)",
        "acres",
        3500,
        2.47,
        "Casual picking / shelling labour per hectare",
    ),
    # Greenhouse / horticulture (mapped to crop type in blueprint)
    (
        "crop",
        "Tomato Seedlings (tray of 200)",
        "trays",
        1200,
        8,
        "Hybrid tomato — ~1,600 plants/ha in drip greenhouse",
    ),
    (
        "crop",
        "Drip Irrigation Kit (1-acre equiv.)",
        "kits",
        45000,
        2.47,
        "Mainline, laterals, emitters — per hectare",
    ),
    (
        "crop",
        "Greenhouse Shade Net (500 sqm roll)",
        "rolls",
        28000,
        4,
        "UV-treated net for 500 sqm tunnel section",
    ),
    (
        "crop",
        "Calcium Nitrate (25kg)",
        "bags",
        4200,
        6,
        "Horticulture fertigation — kg/ha over season",
    ),
    # Poultry (rates per 100 sqm floor space per cycle)
    (
        "poultry",
        "Broiler Starter Feed (50kg)",
        "bags",
        3200,
        12,
        "Feed per 100 sqm broiler unit — 6-week cycle",
    ),
    (
        "poultry",
        "Day-old Broiler Chicks",
        "birds",
        95,
        200,
        "200 birds stocked per 100 sqm standard deep-litter",
    ),
    (
        "poultry",
        "Newcastle + Gumboro Vaccines",
        "doses",
        18,
        200,
        "Full vaccination programme per bird",
    ),
    (
        "poultry",
        "Layer Mash (50kg)",
        "bags",
        3400,
        18,
        "Monthly feed per 100 sqm layer section",
    ),
    # Aquaculture (rates per 100 cubic metres pond volume)
    (
        "aquaculture",
        "Tilapia Fingerlings (50g avg.)",
        "fish",
        12,
        800,
        "800 fish stocked per 100 m³ semi-intensive pond",
    ),
    (
        "aquaculture",
        "Floating Fish Feed (25kg)",
        "bags",
        2800,
        24,
        "24 bags per 100 m³ over one grow-out cycle",
    ),
    (
        "aquaculture",
        "Pond Lime (50kg)",
        "bags",
        450,
        4,
        "pH correction — 4 bags per 100 m³",
    ),
    (
        "aquaculture",
        "Pond Guard / Salt Treatment",
        "kg",
        180,
        15,
        "Anti-parasitic dip per 100 m³",
    ),
]

DEMO_LANDOWNERS = [
    ("demo_landowner_central", "central@agrios.demo", "Central Kenya"),
    ("demo_landowner_nairobi", "nairobi@agrios.demo", "Nairobi Metro"),
    ("demo_landowner_rift", "rift@agrios.demo", "Rift Valley"),
    ("demo_landowner_lakeside", "lakeside@agrios.demo", "Lake Region"),
]

KENYA_LISTINGS = [
    {
        "owner_key": "demo_landowner_central",
        "title": "Kikuyu Red Soil Maize Shamba",
        "asset_type": AgriculturalAsset.AssetType.CROP_LAND,
        "size": 3.5,
        "location_general": "Kikuyu, Kiambu County",
        "location_gps_coordinates": "-1.2543,36.6628",
        "lease_price": 42000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "Maize, Beans, Potatoes",
        "water_source_type": AgriculturalAsset.WaterSource.RAIN_FED,
        "electricity_access": False,
        "ndvi_score": 0.681,
        "description": (
            "Gently sloping red volcanic soil with reliable long-rains maize history. "
            "Share of murram access road; neighbours run mixed maize–bean rotation."
        ),
    },
    {
        "owner_key": "demo_landowner_central",
        "title": "Nyeri Hills Tea Buffer Plot",
        "asset_type": AgriculturalAsset.AssetType.CROP_LAND,
        "size": 1.8,
        "location_general": "Othaya, Nyeri County",
        "location_gps_coordinates": "-0.5467,36.9534",
        "lease_price": 38000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "Potatoes, Snow Peas, Passion Fruit",
        "water_source_type": AgriculturalAsset.WaterSource.RAIN_FED,
        "electricity_access": True,
        "ndvi_score": 0.712,
        "description": (
            "Cool highland plot bordering smallholder tea. Suitable for horticulture "
            "with county extension support nearby."
        ),
    },
    {
        "owner_key": "demo_landowner_rift",
        "title": "Naivasha Lakeview Vegetable Acreage",
        "asset_type": AgriculturalAsset.AssetType.CROP_LAND,
        "size": 6.0,
        "location_general": "Naivasha, Nakuru County",
        "location_gps_coordinates": "-0.7178,36.4310",
        "lease_price": 95000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "French Beans, Baby Corn, Broccoli",
        "water_source_type": AgriculturalAsset.WaterSource.BOREHOLE,
        "electricity_access": True,
        "ndvi_score": 0.745,
        "description": (
            "Flat irrigated block with borehole permit and export-market proximity. "
            "Former flower-farm outgrower parcel."
        ),
    },
    {
        "owner_key": "demo_landowner_rift",
        "title": "Eldoret Plateau Maize Block",
        "asset_type": AgriculturalAsset.AssetType.CROP_LAND,
        "size": 8.5,
        "location_general": "Moiben, Uasin Gishu County",
        "location_gps_coordinates": "0.5201,35.2699",
        "lease_price": 72000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "Maize, Wheat, Barley",
        "water_source_type": AgriculturalAsset.WaterSource.RAIN_FED,
        "electricity_access": False,
        "ndvi_score": 0.698,
        "description": (
            "Deep black-cotton derived soils in Kenya's grain belt. Suitable for "
            "one-season maize or small-grain rotation with mechanised access."
        ),
    },
    {
        "owner_key": "demo_landowner_rift",
        "title": "Narok Savannah Grazing & Crop Plot",
        "asset_type": AgriculturalAsset.AssetType.CROP_LAND,
        "size": 12.0,
        "location_general": "Narok South, Narok County",
        "location_gps_coordinates": "-1.0789,35.8601",
        "lease_price": 55000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "Sorghum, Green Grams, Sunflower",
        "water_source_type": AgriculturalAsset.WaterSource.RAIN_FED,
        "electricity_access": False,
        "ndvi_score": 0.612,
        "description": (
            "Lower rainfall zone suited to drought-tolerant cereals and pulses. "
            "Wildlife-friendly fencing on two sides."
        ),
    },
    {
        "owner_key": "demo_landowner_lakeside",
        "title": "Kisumu Lakeshore Market Garden",
        "asset_type": AgriculturalAsset.AssetType.CROP_LAND,
        "size": 2.2,
        "location_general": "Kombewa, Kisumu County",
        "location_gps_coordinates": "-0.1523,34.5124",
        "lease_price": 28000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "Kales (Sukuma Wiki), Tomatoes, Onions",
        "water_source_type": AgriculturalAsset.WaterSource.RIVER,
        "electricity_access": True,
        "ndvi_score": 0.728,
        "description": (
            "All-weather murram road to Kisumu town. River pump allowance in lease; "
            "strong local vegetable offtake."
        ),
    },
    {
        "owner_key": "demo_landowner_nairobi",
        "title": "Machakos Terraced Dryland Farm",
        "asset_type": AgriculturalAsset.AssetType.CROP_LAND,
        "size": 2.5,
        "location_general": "Kangundo, Machakos County",
        "location_gps_coordinates": "-1.3034,37.3489",
        "lease_price": 22000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "Pigeon Peas, Green Grams, Mango (intercrop)",
        "water_source_type": AgriculturalAsset.WaterSource.RAIN_FED,
        "electricity_access": False,
        "ndvi_score": 0.589,
        "description": (
            "Stone terraces reduce erosion; short rains pigeon-pea tradition. "
            "45 minutes from Nairobi Eastern bypass."
        ),
    },
    {
        "owner_key": "demo_landowner_nairobi",
        "title": "Thika Riverine Capsicum Plot",
        "asset_type": AgriculturalAsset.AssetType.CROP_LAND,
        "size": 1.5,
        "location_general": "Thika, Kiambu County",
        "location_gps_coordinates": "-1.0332,37.0693",
        "lease_price": 48000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "Capsicum, Tomatoes, Coriander (Dhania)",
        "water_source_type": AgriculturalAsset.WaterSource.RIVER,
        "electricity_access": True,
        "ndvi_score": 0.701,
        "description": (
            "River-adjacent horticulture plot with existing furrow irrigation. "
            "Ideal for Thika–Nairobi fresh market supply."
        ),
    },
    {
        "owner_key": "demo_landowner_nairobi",
        "title": "Limuru Tomato Greenhouse Tunnel",
        "asset_type": AgriculturalAsset.AssetType.GREENHOUSE,
        "size": 1200,
        "location_general": "Limuru, Kiambu County",
        "location_gps_coordinates": "-1.1044,36.6421",
        "lease_price": 35000,
        "billing_cycle": AgriculturalAsset.BillingCycle.MONTHLY,
        "viable_crops": "Tomatoes, Capsicum, Cucumber",
        "water_source_type": AgriculturalAsset.WaterSource.BOREHOLE,
        "electricity_access": True,
        "ndvi_score": 0.778,
        "description": (
            "1200 sqm drip-irrigated tunnel with steel frame and UV shade net. "
            "Two seasons per year achievable at Limuru altitude."
        ),
    },
    {
        "owner_key": "demo_landowner_central",
        "title": "Nanyuki Strawberry Greenhouse",
        "asset_type": AgriculturalAsset.AssetType.GREENHOUSE,
        "size": 800,
        "location_general": "Nanyuki, Laikipia County",
        "location_gps_coordinates": "-0.0200,37.0740",
        "lease_price": 42000,
        "billing_cycle": AgriculturalAsset.BillingCycle.MONTHLY,
        "viable_crops": "Strawberries, Herbs, Cherry Tomatoes",
        "water_source_type": AgriculturalAsset.WaterSource.BOREHOLE,
        "electricity_access": True,
        "ndvi_score": 0.801,
        "description": (
            "Raised-bed strawberry setup with fertigation controller. "
            "Export-adjacent cold-chain within 30 km."
        ),
    },
    {
        "owner_key": "demo_landowner_rift",
        "title": "Naivasha Rose-Zone Hybrid Greenhouse",
        "asset_type": AgriculturalAsset.AssetType.GREENHOUSE,
        "size": 2000,
        "location_general": "South Lake Road, Naivasha",
        "location_gps_coordinates": "-0.7891,36.3567",
        "lease_price": 65000,
        "billing_cycle": AgriculturalAsset.BillingCycle.MONTHLY,
        "viable_crops": "Roses, Gypsophila, Herbs",
        "water_source_type": AgriculturalAsset.WaterSource.BOREHOLE,
        "electricity_access": True,
        "ndvi_score": 0.812,
        "description": (
            "Former floriculture block repurposed for lease. Hydroponic-ready gutter "
            "system and on-site water storage."
        ),
    },
    {
        "owner_key": "demo_landowner_nairobi",
        "title": "Ruiru Broiler Deep-Litter House",
        "asset_type": AgriculturalAsset.AssetType.POULTRY,
        "size": 450,
        "location_general": "Ruiru, Kiambu County",
        "location_gps_coordinates": "-1.1467,36.9601",
        "lease_price": 28000,
        "billing_cycle": AgriculturalAsset.BillingCycle.MONTHLY,
        "viable_crops": "Broilers (6-week cycles)",
        "water_source_type": AgriculturalAsset.WaterSource.BOREHOLE,
        "electricity_access": True,
        "ndvi_score": None,
        "description": (
            "450 sqm enclosed broiler unit — 4,000 bird capacity per cycle. "
            "Kenchic-aligned vaccination record available."
        ),
    },
    {
        "owner_key": "demo_landowner_central",
        "title": "Kikuyu Improved Kienyeji Unit",
        "asset_type": AgriculturalAsset.AssetType.POULTRY,
        "size": 320,
        "location_general": "Gikambura, Kiambu County",
        "location_gps_coordinates": "-1.1892,36.7012",
        "lease_price": 18000,
        "billing_cycle": AgriculturalAsset.BillingCycle.MONTHLY,
        "viable_crops": "Kienyeji Layers, Improved Dual-Purpose",
        "water_source_type": AgriculturalAsset.WaterSource.BOREHOLE,
        "electricity_access": True,
        "ndvi_score": None,
        "description": (
            "320 sqm semi-intensive kienyeji house with nest boxes and perimeter "
            "chain-link. Strong local egg demand."
        ),
    },
    {
        "owner_key": "demo_landowner_rift",
        "title": "Nakuru Layer Poultry House",
        "asset_type": AgriculturalAsset.AssetType.POULTRY,
        "size": 600,
        "location_general": "Bahati, Nakuru County",
        "location_gps_coordinates": "-0.2856,36.1423",
        "lease_price": 32000,
        "billing_cycle": AgriculturalAsset.BillingCycle.MONTHLY,
        "viable_crops": "Layers (80-week programme)",
        "water_source_type": AgriculturalAsset.WaterSource.BOREHOLE,
        "electricity_access": True,
        "ndvi_score": None,
        "description": (
            "600 sqm cage-free layer section with automated drinkers. "
            "Near Nakuru–Nairobi highway for feed delivery."
        ),
    },
    {
        "owner_key": "demo_landowner_lakeside",
        "title": "Sagana River Tilapia Ponds",
        "asset_type": AgriculturalAsset.AssetType.AQUACULTURE,
        "size": 2800,
        "location_general": "Sagana, Kirinyaga County",
        "location_gps_coordinates": "-0.6701,37.2512",
        "lease_price": 54000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "Tilapia (Oreochromis niloticus)",
        "water_source_type": AgriculturalAsset.WaterSource.RIVER,
        "electricity_access": True,
        "ndvi_score": None,
        "description": (
            "2,800 m³ earthen pond system with river top-up and paddlewheel aerator. "
            "Two ponds in parallel production."
        ),
    },
    {
        "owner_key": "demo_landowner_lakeside",
        "title": "Kisumu Bay Catfish Grow-Out Pond",
        "asset_type": AgriculturalAsset.AssetType.AQUACULTURE,
        "size": 1500,
        "location_general": "Kisumu West, Kisumu County",
        "location_gps_coordinates": "-0.0912,34.6845",
        "lease_price": 36000,
        "billing_cycle": AgriculturalAsset.BillingCycle.ANNUALLY,
        "viable_crops": "African Catfish (Clarias gariepinus)",
        "water_source_type": AgriculturalAsset.WaterSource.BOREHOLE,
        "electricity_access": True,
        "ndvi_score": None,
        "description": (
            "1,500 m³ lined pond optimised for high-density catfish. "
            "Strong Kisumu fillet market; fingerling suppliers nearby."
        ),
    },
]

MILESTONE_TITLES = [
    ("Land Prep & Input Procurement", 0.25),
    ("Planting / Stocking Phase", 0.25),
    ("Mid-Season Health Review", 0.25),
    ("Harvest & Exit Settlement", 0.25),
]


class Command(BaseCommand):
    help = "Seed AgriOS with realistic Kenya listings, blueprints, and demo users."

    def add_arguments(self, parser):
        parser.add_argument(
            "--fresh",
            action="store_true",
            help="Delete existing demo listings before reseeding.",
        )

    def handle(self, *args, **options):
        if options["fresh"]:
            removed = AgriculturalAsset.objects.filter(
                owner__username__startswith="demo_landowner",
            ).delete()
            self.stdout.write(f"Removed prior demo listings: {removed}")

        self._seed_blueprints()
        owners = self._seed_landowners()
        self._seed_investor()
        count = self._seed_listings(owners)
        self.stdout.write(
            self.style.SUCCESS(
                f"AgriOS seed complete — {count} verified listings, "
                f"{len(KENYA_BLUEPRINTS)} blueprint rows (KES pricing)."
            )
        )

    def _seed_blueprints(self):
        VentureBlueprint.objects.all().delete()
        for row in KENYA_BLUEPRINTS:
            farming_type, name, unit, cost, rate, notes = row
            VentureBlueprint.objects.create(
                farming_type=farming_type,
                input_name=name,
                unit=unit,
                cost_per_unit=Decimal(str(cost)),
                rate_per_hectare=Decimal(str(rate)),
                notes=notes,
                is_active=True,
            )

    def _seed_landowners(self):
        owners = {}
        for username, email, _label in DEMO_LANDOWNERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"email": email, "role": User.Role.LANDOWNER},
            )
            if created or not user.has_usable_password():
                user.set_password("demo1234")
                user.save()
            owners[username] = user
        return owners

    def _seed_investor(self):
        user, created = User.objects.get_or_create(
            username="demo_investor",
            defaults={"email": "investor@agrios.demo", "role": User.Role.INVESTOR},
        )
        if created or not user.has_usable_password():
            user.set_password("demo1234")
            user.save()

    def _seed_listings(self, owners):
        created_count = 0
        for data in KENYA_LISTINGS:
            owner = owners[data.pop("owner_key")]
            ndvi = data.pop("ndvi_score", None)
            title = data["title"]

            asset, created = AgriculturalAsset.objects.get_or_create(
                title=title,
                defaults={**data, "owner": owner},
            )
            if not created:
                for key, val in data.items():
                    setattr(asset, key, val)
                asset.owner = owner
                asset.save()
            else:
                created_count += 1

            asset.ndvi_score = ndvi
            asset.save(update_fields=["ndvi_score"])

            ProjectMilestone.objects.filter(asset=asset).delete()
            self._run_verification(asset)
            self._create_milestones(asset)

        return len(KENYA_LISTINGS)

    def _run_verification(self, asset):
        pipeline = VerificationPipeline(asset)
        pipeline.ensure_records()
        if asset.verification_tier >= 4 and asset.is_verified:
            return
        pipeline.run_tier_1_legal_registry(
            notes="Kenya Lands Registry search — no encumbrance on lease parcel.",
        )
        pipeline.run_tier_2_ndvi_check(
            ndvi_score=float(asset.ndvi_score) if asset.ndvi_score else 0.65,
        )
        pipeline.run_tier_3_chief_authorization(
            authorization_file=ContentFile(
                b"demo chief authorization stamp",
                name=f"chief_{asset.pk}.pdf",
            ),
            notes="Sub-location chief endorsement on file.",
        )
        pipeline.run_tier_4_peer_scout_checkin(
            gps_log=(
                f'{{"lat": {asset.parse_gps()[0] if asset.parse_gps() else -1.0}, '
                f'"lng": {asset.parse_gps()[1] if asset.parse_gps() else 36.8}, '
                f'"scout": "peer-scout-kenya-042"}}'
            ),
            notes="On-site GPS check-in matches listing coordinates.",
        )
        asset.refresh_from_db()

    def _create_milestones(self, asset):
        base = float(asset.lease_price)
        for i, (title, pct) in enumerate(MILESTONE_TITLES, 1):
            ProjectMilestone.objects.create(
                asset=asset,
                order=i,
                title=title,
                amount=Decimal(str(round(base * pct, 2))),
                escrow_release_flag=True,
            )
