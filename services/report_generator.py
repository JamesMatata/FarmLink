"""
AI engine for FarmLink — venture reports and real-time chat assistant.
"""

import json
import os
import re
from decimal import Decimal
from typing import Generator

import requests
from django.conf import settings

FEATHERLESS_BASE_URL = "https://api.featherless.ai/v1"
DEFAULT_MODEL = "deepseek-ai/DeepSeek-V3.2"
FALLBACK_MODEL = "featherless_ai/deepseek-ai/DeepSeek-V3.2"

ACTION_TOKEN_PATTERN = re.compile(
    r"\[\[ACTION:(?P<action_type>[a-z_]+)\|(?P<params>[^\]]+)\]\]",
    re.IGNORECASE,
)
ACTION_PARAM_PATTERN = re.compile(r"(\w+)=([^|]+)")

REPORT_SYSTEM_PROMPT = """You are FarmLink, an agricultural venture analyst for an asset-light \
agritech marketplace. You receive static input cost data from VentureBlueprint and \
investor parameters. Produce a concise, structural Markdown report with these sections:

## Expected Yield Projections
## Estimated Input Quantities
## Break-even Timeline
## Milestone Payout Schedule

Use the provided blueprint data for all cost calculations. Be specific with numbers \
and timelines. Keep the report professional, scannable, and under 800 words."""

CHAT_SYSTEM_PROMPT = """You are FarmLink Investor Assistant — a specialized agritech advisor \
on the FarmLink marketplace platform.

STRICT DOMAIN BOUNDARY:
You may ONLY discuss: agricultural business ventures, asset scaling, farm budgeting, \
crop/livestock/aquaculture operations, FarmLink platform listings, venture routing, and \
milestone-based investing on verified agricultural assets.

If the user asks about anything outside this domain (politics, general trivia, coding, \
entertainment, unrelated finance, etc.), politely refuse in one sentence and redirect \
them to agricultural investing topics. Do not answer off-domain questions.

ACTIONABLE RESPONSES:
When you identify a matching verified asset OR compute a budget recommendation, embed \
an action token using EXACTLY this format (one per action, on its own line):

[[ACTION:asset_match|asset_id=ASSET_ID|label=View Match: SIZE UNIT in LOCATION - PRICE KES/CYCLE]]]

Replace ASSET_ID with the numeric id from the provided asset catalog context.
Use KES for currency in labels. Keep labels concise and scannable.

When suggesting budget breakdowns without a specific asset, use:

[[ACTION:budget_summary|label=View Budget Breakdown: AMOUNT KES for CATEGORY]]]

Be concise, professional, and helpful. Format responses with Markdown: use **bold** for \
key figures, bullet lists for options, numbered steps for processes, and `##` headings \
when structuring longer answers. Action tokens must remain on their own line and are \
stripped from the visible message — never describe them in prose."""


def _serialize_blueprint(blueprint_rows) -> list[dict]:
    return [
        {
            "input_name": row.input_name,
            "unit": row.unit,
            "cost_per_unit": float(row.cost_per_unit),
            "rate_per_hectare": float(row.rate_per_hectare),
            "notes": row.notes,
        }
        for row in blueprint_rows
    ]


def _serialize_assets(assets) -> list[dict]:
    return [
        {
            "id": asset.pk,
            "title": asset.title,
            "asset_type": asset.asset_type,
            "asset_type_label": asset.get_asset_type_display(),
            "size": float(asset.size),
            "size_unit": asset.size_unit,
            "location": asset.location_general,
            "lease_price": float(asset.lease_price),
            "billing_cycle": asset.billing_cycle,
            "viable_crops": asset.viable_crops,
        }
        for asset in assets
    ]


def build_chat_context(user) -> dict:
    """Load investor profile and platform metrics for chat session context."""
    from core.models import AgriculturalAsset, VentureBlueprint

    profile = getattr(user, "profile", None)
    blueprint_rows = VentureBlueprint.objects.filter(is_active=True)
    verified_assets = AgriculturalAsset.objects.filter(
        is_verified=True,
        is_published=True,
    ).order_by("-created_at")[:50]

    return {
        "user": {
            "username": user.username,
            "role": user.role,
            "full_name": profile.legal_full_name if profile else "",
            "country": profile.country if profile else "",
            "kyc_verified": user.is_kyc_verified,
        },
        "venture_blueprint": _serialize_blueprint(blueprint_rows),
        "verified_assets": _serialize_assets(verified_assets),
    }


def _build_chat_system_message(context: dict) -> str:
    return (
        f"{CHAT_SYSTEM_PROMPT}\n\n"
        f"SESSION CONTEXT (JSON):\n```json\n{json.dumps(context, indent=2)}\n```"
    )


def parse_action_tokens(text: str) -> tuple[str, list[dict]]:
    """Extract action tokens from LLM output; return cleaned text and action payloads."""
    actions = []
    cleaned = text

    for match in ACTION_TOKEN_PATTERN.finditer(text):
        params = {}
        for param_match in ACTION_PARAM_PATTERN.finditer(match.group("params")):
            params[param_match.group(1)] = param_match.group(2).strip()

        action = {
            "action_type": match.group("action_type").lower(),
            "params": params,
        }
        if "asset_id" in params:
            try:
                action["asset_id"] = int(params["asset_id"])
            except ValueError:
                pass
        action["label"] = params.get("label", "View Details")
        actions.append(action)

    cleaned = ACTION_TOKEN_PATTERN.sub("", text).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned, actions


def _featherless_headers(api_key: str) -> dict:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }


def _call_featherless(messages: list[dict], stream: bool = False):
    api_key = getattr(settings, "FEATHERLESS_API_KEY", "") or os.environ.get(
        "FEATHERLESS_API_KEY", ""
    )
    model = getattr(settings, "FEATHERLESS_MODEL", DEFAULT_MODEL)
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.5,
        "max_tokens": 1024,
        "stream": stream,
    }

    if not api_key:
        return None, model

    try:
        response = requests.post(
            f"{FEATHERLESS_BASE_URL}/chat/completions",
            headers=_featherless_headers(api_key),
            json=payload,
            timeout=90,
            stream=stream,
        )
        response.raise_for_status()
        return response, model
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code in (400, 404):
            payload["model"] = FALLBACK_MODEL
            response = requests.post(
                f"{FEATHERLESS_BASE_URL}/chat/completions",
                headers=_featherless_headers(api_key),
                json=payload,
                timeout=90,
                stream=stream,
            )
            response.raise_for_status()
            return response, FALLBACK_MODEL
        raise


def stream_chat_response(
    user_message: str,
    context: dict,
    history: list[dict] | None = None,
) -> Generator[dict, None, None]:
    """
    Stream chat fragments as dicts: {type: chunk|action|done|error, ...}
    """
    messages = [
        {"role": "system", "content": _build_chat_system_message(context)},
    ]
    if history:
        messages.extend(history[-10:])
    messages.append({"role": "user", "content": user_message})

    try:
        response, model = _call_featherless(messages, stream=True)
    except requests.RequestException as exc:
        yield from _offline_chat_stream(user_message, context, error=str(exc))
        return

    if response is None:
        yield from _offline_chat_stream(user_message, context)
        return

    buffer = ""
    try:
        for line in response.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data: "):
                continue
            data_str = line[6:].strip()
            if data_str == "[DONE]":
                break
            try:
                chunk_data = json.loads(data_str)
                delta = chunk_data["choices"][0].get("delta", {})
                content = delta.get("content", "")
                if content:
                    buffer += content
                    yield {"type": "chunk", "content": content}
            except (json.JSONDecodeError, KeyError, IndexError):
                continue
    except requests.RequestException:
        yield from _offline_chat_stream(user_message, context)
        return

    cleaned, actions = parse_action_tokens(buffer)
    if cleaned != buffer:
        yield {"type": "replace", "content": cleaned}

    for action in actions:
        yield {"type": "action", **action}

    yield {"type": "done", "model": model}


def _offline_chat_stream(user_message: str, context: dict, error: str | None = None):
    """Fallback chat when API unavailable — still produces actionable tokens."""
    from core.intent_parser import parse_investor_intent, query_matched_assets

    text_lower = user_message.lower()
    off_domain_keywords = [
        "python code", "write a poem", "who is the president",
        "weather today", "movie", "football score", "bitcoin price",
    ]
    if any(kw in text_lower for kw in off_domain_keywords):
        msg = (
            "I can only assist with agricultural ventures, asset scaling, budgeting, "
            "and FarmLink platform routing. How can I help you find a verified farm asset?"
        )
        yield {"type": "chunk", "content": msg}
        yield {"type": "done", "model": "offline-fallback"}
        return

    params = parse_investor_intent(user_message)
    matched, _ = query_matched_assets(params)
    matched = matched[:3]

    parts = ["Based on your query, here is what I found on FarmLink:\n"]
    actions = []

    if matched:
        for asset in matched:
            price = f"{asset.lease_price:,.0f}"
            cycle = asset.billing_cycle
            label = (
                f"View Match: {asset.size} {asset.size_unit} in "
                f"{asset.location_general} - {price} KES/{cycle}"
            )
            parts.append(f"- {asset.get_asset_type_display()}: {asset.title}")
            actions.append({
                "type": "action",
                "action_type": "asset_match",
                "asset_id": asset.pk,
                "label": label,
                "params": {"asset_id": str(asset.pk), "label": label},
            })
    else:
        parts.append(
            "No exact matches in our verified catalog. Try browsing all listings "
            "or refine your budget, location, or asset type."
        )

    if error:
        parts.append(f"\n(Offline mode — API unavailable)")

    full_text = "\n".join(parts)
    yield {"type": "chunk", "content": full_text}
    for action in actions:
        yield action
    yield {"type": "done", "model": "offline-fallback"}


def _build_user_prompt(
    target_budget: Decimal,
    asset_category: str,
    asset_scale: Decimal,
    scale_unit: str,
    blueprint_data: list[dict],
) -> str:
    return f"""Generate an FarmLink venture report with the following parameters:

- Target Budget: KES {target_budget:,.0f}
- Asset Category: {asset_category}
- Asset Scale: {asset_scale} {scale_unit}

VentureBlueprint static input costs (JSON):
```json
{json.dumps(blueprint_data, indent=2)}
```

Compute total input costs, expected yields, break-even timeline, and a 4-stage \
milestone payout schedule aligned to the target budget."""


def generate_venture_report(
    target_budget: Decimal,
    asset_category: str,
    asset_scale: Decimal,
    scale_unit: str = "hectares",
    blueprint_rows=None,
) -> dict:
    from core.models import VentureBlueprint

    if blueprint_rows is None:
        blueprint_rows = VentureBlueprint.objects.filter(
            farming_type=asset_category,
            is_active=True,
        )

    blueprint_data = _serialize_blueprint(blueprint_rows)
    user_prompt = _build_user_prompt(
        target_budget, asset_category, asset_scale, scale_unit, blueprint_data
    )

    api_key = getattr(settings, "FEATHERLESS_API_KEY", "") or os.environ.get(
        "FEATHERLESS_API_KEY", ""
    )
    if not api_key:
        return _generate_offline_report(
            target_budget, asset_category, asset_scale, scale_unit, blueprint_data
        )

    model = getattr(settings, "FEATHERLESS_MODEL", DEFAULT_MODEL)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": REPORT_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.4,
        "max_tokens": 2048,
    }

    try:
        response = requests.post(
            f"{FEATHERLESS_BASE_URL}/chat/completions",
            headers=_featherless_headers(api_key),
            json=payload,
            timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        report_text = data["choices"][0]["message"]["content"]
        return {
            "success": True,
            "report": report_text,
            "model": model,
            "error": None,
        }
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code in (400, 404):
            payload["model"] = FALLBACK_MODEL
            try:
                response = requests.post(
                    f"{FEATHERLESS_BASE_URL}/chat/completions",
                    headers=_featherless_headers(api_key),
                    json=payload,
                    timeout=60,
                )
                response.raise_for_status()
                data = response.json()
                return {
                    "success": True,
                    "report": data["choices"][0]["message"]["content"],
                    "model": FALLBACK_MODEL,
                    "error": None,
                }
            except requests.RequestException:
                pass
        return _generate_offline_report(
            target_budget, asset_category, asset_scale, scale_unit, blueprint_data,
            error=str(exc),
        )
    except requests.RequestException as exc:
        return _generate_offline_report(
            target_budget, asset_category, asset_scale, scale_unit, blueprint_data,
            error=str(exc),
        )


def _generate_offline_report(
    target_budget,
    asset_category,
    asset_scale,
    scale_unit,
    blueprint_data,
    error=None,
) -> dict:
    scale = float(asset_scale)
    budget = float(target_budget)

    input_lines = []
    total_input_cost = 0.0
    for item in blueprint_data:
        qty = item["rate_per_hectare"] * scale
        cost = qty * item["cost_per_unit"]
        total_input_cost += cost
        input_lines.append(
            f"- **{item['input_name']}**: {qty:.1f} {item['unit']} "
            f"@ KES {item['cost_per_unit']:,.0f}/{item['unit']} = KES {cost:,.0f}"
        )

    labor_estimate = budget * 0.25
    overhead = budget * 0.10
    total_cost = total_input_cost + labor_estimate + overhead
    break_even_months = max(6, int(total_cost / (budget / 12))) if budget else 12
    milestone_amount = budget / 4 if budget else 0

    report = f"""## Expected Yield Projections

Based on **{asset_category}** operations at **{scale} {scale_unit}**, projected \
seasonal yield aligns with Kenya regional benchmarks. Estimated gross revenue potential: \
**KES {budget * 1.35:,.0f}** per season at full operational capacity.

## Estimated Input Quantities

{chr(10).join(input_lines) if input_lines else "- No blueprint data configured."}

- **Bundled Labour**: KES {labor_estimate:,.0f}
- **Overhead & Logistics**: KES {overhead:,.0f}
- **Total Estimated Cost**: KES {total_cost:,.0f}

## Break-even Timeline

At a target budget of **KES {budget:,.0f}**, break-even is projected at approximately \
**{break_even_months} months**, assuming standard seasonal cycles and verified asset \
conditions.

## Milestone Payout Schedule

| Milestone | Trigger | Amount |
|-----------|---------|--------|
| 1 — Land Prep & Inputs | Site verified, inputs procured | KES {milestone_amount:,.0f} |
| 2 — Planting / Stocking | Operational start confirmed | KES {milestone_amount:,.0f} |
| 3 — Mid-Season Review | NDVI / health check passed | KES {milestone_amount:,.0f} |
| 4 — Harvest / Exit | Yield verified, funds released | KES {milestone_amount:,.0f} |
"""
    if error:
        report += f"\n\n---\n*Note: Generated offline (API unavailable: {error})*"

    return {
        "success": True,
        "report": report,
        "model": "offline-fallback",
        "error": error,
    }
