"""Discovery engine — intent parsing and asset matching."""

import re
from decimal import Decimal, InvalidOperation

from django.db.models import Q

CATEGORY_KEYWORDS = {
    "crop": [
        "crop", "maize", "vegetable", "farm", "plant", "harvest", "tomato",
        "rice", "shamba", "beans", "potato", "sukuma", "horticulture", "field",
    ],
    "poultry": ["poultry", "chicken", "broiler", "egg", "birds", "layer", "kienyeji"],
    "aquaculture": ["aquaculture", "fish", "pond", "tilapia", "catfish", "aquatic"],
}

ASSET_TYPE_KEYWORDS = {
    "greenhouse": ["greenhouse", "tunnel", "hydroponic", "shade net"],
    "crop_land": ["shamba", "acre", "hectare", "open land", "plot", "farm land"],
    "poultry": ["poultry", "broiler", "layer", "kienyeji", "chicken house"],
    "aquaculture": ["pond", "tilapia", "catfish", "fish farm", "aquaculture"],
}

KENYA_LOCATIONS = [
    "nairobi", "kiambu", "kisumu", "nakuru", "naivasha", "limuru", "thika",
    "ruiru", "machakos", "nyeri", "eldoret", "narok", "kikuyu", "sagana",
    "homabay", "nanyuki", "uasin gishu", "laikipia", "kirinyaga", "kombewa",
]

INTENT_EXAMPLES = [
    {
        "label": "Budget shamba near Nairobi",
        "text": "I have 80,000 KES for a 2-acre open shamba near Kiambu, verified only.",
    },
    {
        "label": "Greenhouse under 40k/month",
        "text": "Looking for a greenhouse under 40,000 KES per month around Limuru for tomatoes.",
    },
    {
        "label": "Poultry unit",
        "text": "I want a poultry house for broilers near Thika, budget 30,000 KES monthly.",
    },
    {
        "label": "Fish ponds",
        "text": "Show me aquaculture ponds near Kisumu under 60,000 KES per year.",
    },
]


def _parse_amount(raw: str, context: str) -> Decimal | None:
    amount_str = raw.replace(",", "").strip()
    try:
        amount = Decimal(amount_str)
    except InvalidOperation:
        return None
    ctx = context.lower()
    if amount < 500 and ("k" in ctx or "thousand" in ctx):
        amount *= 1000
    return amount


def parse_investor_intent(raw_intent: str) -> dict:
    text = raw_intent.lower().strip()
    params = {
        "category": None,
        "asset_type": None,
        "min_budget": None,
        "max_budget": None,
        "min_size": None,
        "max_size": None,
        "location": None,
        "billing_cycle": None,
        "verified_only": True,
        "raw_intent": raw_intent,
    }

    for asset_type, keywords in ASSET_TYPE_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            params["asset_type"] = asset_type
            break

    if not params["asset_type"]:
        for category, keywords in CATEGORY_KEYWORDS.items():
            if any(kw in text for kw in keywords):
                params["category"] = category
                break

    budget_patterns = [
        r"(?:budget|invest|spend|fund|afford|up to|under|around|about|have)\s*(?:of|around|about|up to|under|is|:)?\s*(?:kes|ksh|ksh\.|/=)?\s*([\d,]+(?:\.\d+)?)\s*(?:k|thousand|kes|ksh)?",
        r"(?:kes|ksh|ksh\.)\s*([\d,]+(?:\.\d+)?)\s*(?:k|thousand)?",
        r"([\d,]+(?:\.\d+)?)\s*(?:k|thousand)\s*(?:kes|ksh)",
        r"\$\s*([\d,]+(?:\.\d+)?)\s*(?:k|thousand)?",
    ]
    for pattern in budget_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            amount = _parse_amount(match.group(1), match.group(0))
            if amount is not None:
                params["max_budget"] = amount
            break

    size_match = re.search(
        r"([\d.]+)\s*(?:hectare|ha|hectares|acre|acres|sqm|sq m|square meter)",
        text,
    )
    if size_match:
        try:
            params["min_size"] = Decimal(size_match.group(1))
        except InvalidOperation:
            pass

    for loc in KENYA_LOCATIONS:
        if loc in text:
            params["location"] = loc.title()
            break

    if not params["location"]:
        location_match = re.search(
            r"(?:in|near|around|at|within)\s+([a-zA-Z\s,]{3,40}?)(?:\.|,|$|with|for|budget|under)",
            raw_intent,
            re.IGNORECASE,
        )
        if location_match:
            loc = location_match.group(1).strip().rstrip(",")
            if len(loc) > 2:
                params["location"] = loc.title()

    if any(w in text for w in ("monthly", "per month", "/month", "each month")):
        params["billing_cycle"] = "monthly"
    elif any(w in text for w in ("annually", "per year", "/year", "yearly")):
        params["billing_cycle"] = "annually"

    if any(w in text for w in ("unverified", "any listing", "include draft")):
        params["verified_only"] = False

    return params


def intent_display_chips(params: dict) -> list[dict]:
    chips = []
    if params.get("max_budget"):
        chips.append({"label": "Budget", "value": f"≤ {params['max_budget']:,.0f} KES"})
    if params.get("asset_type"):
        chips.append({"label": "Type", "value": params["asset_type"].replace("_", " ").title()})
    elif params.get("category"):
        chips.append({"label": "Category", "value": params["category"].title()})
    if params.get("min_size"):
        chips.append({"label": "Min size", "value": str(params["min_size"])})
    if params.get("location"):
        chips.append({"label": "Region", "value": params["location"]})
    if params.get("billing_cycle"):
        chips.append({"label": "Billing", "value": params["billing_cycle"].title()})
    if params.get("verified_only"):
        chips.append({"label": "Trust", "value": "Verified only"})
    return chips


def _apply_intent_filters(qs, params: dict, *, strict: bool = True):
    if params.get("asset_type"):
        qs = qs.filter(asset_type=params["asset_type"])
    elif params.get("category"):
        qs = qs.filter(category=params["category"])

    if params.get("max_budget"):
        qs = qs.filter(lease_price__lte=params["max_budget"])

    if params.get("min_budget"):
        qs = qs.filter(lease_price__gte=params["min_budget"])

    if params.get("min_size"):
        qs = qs.filter(size__gte=params["min_size"])

    if params.get("max_size"):
        qs = qs.filter(size__lte=params["max_size"])

    if strict and params.get("location"):
        qs = qs.filter(Q(location_general__icontains=params["location"]))

    if params.get("billing_cycle"):
        qs = qs.filter(billing_cycle=params["billing_cycle"])

    if params.get("verified_only"):
        qs = qs.filter(is_verified=True, is_published=True)
    else:
        qs = qs.filter(is_published=True)

    return qs.prefetch_related("photos").order_by("lease_price")


def query_matched_assets(params: dict, limit: int = 12):
    from core.models import AgriculturalAsset

    base = AgriculturalAsset.objects.filter(is_verified=True, is_published=True)
    matches = list(_apply_intent_filters(base, params, strict=True)[:limit])

    if len(matches) >= 3:
        return matches, []

    relaxed = params.copy()
    relaxed.pop("location", None)
    if params.get("max_budget"):
        relaxed["max_budget"] = params["max_budget"] * Decimal("1.5")

    seen_ids = {a.pk for a in matches}
    suggestions = [
        a for a in _apply_intent_filters(base, relaxed, strict=False)[: limit + 6]
        if a.pk not in seen_ids
    ][:6]

    return matches, suggestions


def report_defaults_from_params(params: dict) -> tuple[Decimal, str, Decimal, str]:
    budget = params.get("max_budget") or Decimal("80000")
    category = params.get("category") or "crop"
    if params.get("asset_type") == "poultry":
        category = "poultry"
    elif params.get("asset_type") == "aquaculture":
        category = "aquaculture"
    scale = params.get("min_size") or Decimal("2")
    scale_unit = "sq meters" if params.get("asset_type") in ("poultry", "greenhouse") else "hectares"
    if params.get("asset_type") == "aquaculture":
        scale_unit = "cubic meters"
    return budget, category, scale, scale_unit
