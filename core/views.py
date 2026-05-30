import json
from decimal import Decimal

from django.contrib import messages
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import kyc_required, login_required_register
from accounts.models import User
from services.mpesa import initiate_stk_push
from services.report_generator import generate_venture_report

from .browse import (
    BROWSE_CATEGORY_FILTERS,
    filter_browse_assets,
    get_browse_regions,
    serialize_browse_assets,
)
from .forms import (
    AgriculturalAssetForm,
    AssetPhotoForm,
    ChiefStampForm,
    DirectMessageForm,
    MpesaPaymentForm,
    ScheduleVisitForm,
    SiteVisitRequestForm,
)
from .discover import (
    INTENT_EXAMPLES,
    intent_display_chips,
    parse_investor_intent,
    query_matched_assets,
    report_defaults_from_params,
)
from .messaging import get_or_create_thread, mark_thread_read, post_message, unread_count_for
from .models import (
    ASSET_TYPE_UNITS,
    STRUCTURAL_ASSET_TYPES,
    AgriculturalAsset,
    AssetPhoto,
    ConversationThread,
    EscrowPayment,
    ProjectMilestone,
    SiteVisitBooking,
)
from .verification import VerificationPipeline


def index(request):
    return render(request, "index.html")


def _nav_context(user):
    if not user.is_authenticated:
        return {}
    return {"unread_messages": unread_count_for(user)}


@login_required_register
def investor_dashboard(request):
    if request.user.role != User.Role.INVESTOR:
        if request.user.role == User.Role.LANDOWNER:
            return redirect("landowner_dashboard")
        return redirect("browse")

    bookings = SiteVisitBooking.objects.filter(
        investor=request.user,
    ).select_related("asset").order_by("-booked_at")[:10]

    ctx = {
        "bookings": bookings,
        "kyc_verified": request.user.is_kyc_verified,
        "verified_asset_count": AgriculturalAsset.objects.filter(
            is_verified=True, is_published=True,
        ).count(),
        **_nav_context(request.user),
    }
    return render(request, "core/investor_dashboard.html", ctx)


@kyc_required
def landowner_dashboard(request):
    if request.user.role != User.Role.LANDOWNER:
        return redirect("investor_dashboard")

    assets = AgriculturalAsset.objects.filter(owner=request.user)
    pending_visits = SiteVisitBooking.objects.filter(
        asset__owner=request.user,
        status=SiteVisitBooking.Status.PENDING,
    ).select_related("asset", "investor").order_by("-booked_at")[:10]

    ctx = {
        "assets": assets,
        "pending_visits": pending_visits,
        "published_count": assets.filter(is_published=True).count(),
        "draft_count": assets.filter(is_published=False).count(),
        **_nav_context(request.user),
    }
    return render(request, "core/landowner_dashboard.html", ctx)


def browse(request):
    category = request.GET.get("category", "")
    region = request.GET.get("region", "")
    sort = request.GET.get("sort", "newest")
    assets = filter_browse_assets(category=category, region=region, sort=sort)
    regions = get_browse_regions()

    return render(request, "core/browse.html", {
        "assets": assets,
        "initial_assets": serialize_browse_assets(assets),
        "category_filters": BROWSE_CATEGORY_FILTERS,
        "regions": regions,
        "active_category": category,
        "active_region": region,
        "active_sort": sort,
    })


def browse_api(request):
    category = request.GET.get("category", "")
    region = request.GET.get("region", "")
    sort = request.GET.get("sort", "newest")
    assets = filter_browse_assets(category=category, region=region, sort=sort)

    return JsonResponse({
        "count": assets.count(),
        "assets": serialize_browse_assets(assets),
    })


@kyc_required
def chat(request):
    from core.chat_service import get_or_create_session, serialize_messages

    session = get_or_create_session(request.user)
    initial_messages = serialize_messages(session)
    return render(request, "core/chat.html", {
        "initial_messages": initial_messages,
        **_nav_context(request.user),
    })


@login_required_register
def wizard(request):
    params = None
    matched_assets = []
    suggested_assets = []
    report = None
    intent_chips = []
    report_meta = {}

    if request.method == "POST":
        intent = request.POST.get("intent", "").strip()
        if intent:
            params = parse_investor_intent(intent)
            matched_assets, suggested_assets = query_matched_assets(params)
            intent_chips = intent_display_chips(params)

            budget, category, scale, scale_unit = report_defaults_from_params(params)

            result = generate_venture_report(
                target_budget=budget,
                asset_category=category,
                asset_scale=scale,
                scale_unit=scale_unit,
            )
            report = result.get("report")
            report_meta = {
                "model": result.get("model", ""),
                "budget": budget,
                "scale": scale,
                "scale_unit": scale_unit,
            }

    return render(request, "core/wizard.html", {
        "params": params,
        "intent_chips": intent_chips,
        "intent_examples": INTENT_EXAMPLES,
        "matched_assets": matched_assets,
        "suggested_assets": suggested_assets,
        "report": report,
        "report_meta": report_meta,
        "has_results": params is not None,
    })


def asset_detail(request, pk):
    asset = get_object_or_404(
        AgriculturalAsset,
        pk=pk,
        is_verified=True,
        is_published=True,
    )
    pipeline = VerificationPipeline(asset)
    verification_summary = pipeline.status_summary()
    milestones = asset.milestones.all()
    photos = asset.photos.all()
    gps = asset.parse_gps()

    booking = None
    gps_unlocked = False
    visit_form = SiteVisitRequestForm()
    can_book = request.user.is_authenticated and request.user.is_kyc_verified
    user_payments = []

    if request.user.is_authenticated:
        booking = SiteVisitBooking.objects.filter(
            asset=asset, investor=request.user,
        ).first()
        gps_unlocked = bool(booking and booking.gps_unlocked)

        if can_book and request.user.role == User.Role.INVESTOR:
            paid = EscrowPayment.objects.filter(
                milestone__asset=asset,
                investor=request.user,
                status=EscrowPayment.Status.COMPLETED,
            ).values_list("milestone_id", flat=True)
            user_payments = list(paid)

    ctx = {
        "asset": asset,
        "photos": photos,
        "gps_lat": gps[0] if gps else None,
        "gps_lng": gps[1] if gps else None,
        "verification_summary": verification_summary,
        "gps_unlocked": gps_unlocked,
        "booking": booking,
        "visit_form": visit_form,
        "milestones": milestones,
        "user_payments": user_payments,
        "show_gps": gps_unlocked,
        "can_book": can_book and request.user.is_authenticated and request.user.role == User.Role.INVESTOR,
        "can_message": (
            request.user.is_authenticated
            and request.user.is_kyc_verified
            and request.user.role == User.Role.INVESTOR
            and asset.owner_id
        ),
        "can_pay": (
            request.user.is_authenticated
            and request.user.is_kyc_verified
            and request.user.role == User.Role.INVESTOR
        ),
    }
    if request.user.is_authenticated:
        ctx.update(_nav_context(request.user))
    return render(request, "core/asset_detail.html", ctx)


@kyc_required
def create_asset(request):
    if request.method == "POST":
        form = AgriculturalAssetForm(request.POST)
        photo_form = AssetPhotoForm(request.POST, request.FILES)
        if form.is_valid():
            asset = form.save(commit=False)
            asset.owner = request.user
            asset.is_verified = False
            asset.is_published = False
            asset.verification_tier = 1
            asset.save()

            pipeline = VerificationPipeline(asset)
            pipeline.ensure_records()

            if photo_form.is_valid() and photo_form.cleaned_data.get("image"):
                photo = photo_form.save(commit=False)
                photo.asset = asset
                photo.is_primary = True
                photo.save()

            messages.success(
                request,
                "Listing saved as draft. Complete verification to publish.",
            )
            return redirect("manage_listing", pk=asset.pk)
    else:
        form = AgriculturalAssetForm()
        photo_form = AssetPhotoForm()

    unit_map = {
        key: {"value": val[0], "label": val[1]}
        for key, val in ASSET_TYPE_UNITS.items()
    }

    return render(request, "core/create_asset.html", {
        "form": form,
        "photo_form": photo_form,
        "unit_map_json": json.dumps(unit_map),
        "structural_types_json": json.dumps(list(STRUCTURAL_ASSET_TYPES)),
        **_nav_context(request.user),
    })


@kyc_required
def list_assets(request):
    assets = AgriculturalAsset.objects.filter(owner=request.user).prefetch_related("photos")
    return render(request, "core/list_assets.html", {
        "assets": assets,
        **_nav_context(request.user),
    })


@kyc_required
def manage_listing(request, pk):
    asset = get_object_or_404(AgriculturalAsset, pk=pk, owner=request.user)
    pipeline = VerificationPipeline(asset)
    verification_summary = pipeline.status_summary()
    chief_form = ChiefStampForm()
    photo_form = AssetPhotoForm()
    pending_visits = asset.site_visits.filter(
        status=SiteVisitBooking.Status.PENDING,
    ).select_related("investor")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "chief_stamp":
            chief_form = ChiefStampForm(request.POST, request.FILES)
            if chief_form.is_valid():
                try:
                    pipeline.run_tier_3_chief_authorization(
                        chief_form.cleaned_data["chief_authorization_file"],
                    )
                    messages.success(request, "Chief authorization uploaded. Tier 3 passed.")
                except ValueError as exc:
                    messages.error(request, str(exc))
                return redirect("manage_listing", pk=pk)
        elif action == "add_photo":
            photo_form = AssetPhotoForm(request.POST, request.FILES)
            if photo_form.is_valid() and photo_form.cleaned_data.get("image"):
                photo = photo_form.save(commit=False)
                photo.asset = asset
                if not asset.photos.exists():
                    photo.is_primary = True
                photo.save()
                messages.success(request, "Photo added.")
                return redirect("manage_listing", pk=pk)

    show_chief_upload = any(
        t["tier"] == 3 and t["status"] != "passed" for t in verification_summary
    )

    return render(request, "core/manage_listing.html", {
        "asset": asset,
        "verification_summary": verification_summary,
        "show_chief_upload": show_chief_upload,
        "chief_form": chief_form,
        "photo_form": photo_form,
        "photos": asset.photos.all(),
        "pending_visits": pending_visits,
        "scheduled_visits": asset.site_visits.exclude(
            status=SiteVisitBooking.Status.CANCELLED,
        ).select_related("investor").order_by("-booked_at")[:10],
        **_nav_context(request.user),
    })


@kyc_required
@require_POST
def book_site_visit(request, pk):
    asset = get_object_or_404(
        AgriculturalAsset,
        pk=pk,
        is_verified=True,
        is_published=True,
    )
    form = SiteVisitRequestForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please check your visit request details.")
        return redirect("asset_detail", pk=pk)

    booking, created = SiteVisitBooking.objects.get_or_create(
        asset=asset,
        investor=request.user,
        defaults={
            "status": SiteVisitBooking.Status.PENDING,
            "preferred_date": form.cleaned_data.get("preferred_date"),
            "investor_note": form.cleaned_data.get("investor_note", ""),
            "gps_unlocked": False,
        },
    )
    if not created:
        if booking.status == SiteVisitBooking.Status.CANCELLED:
            booking.status = SiteVisitBooking.Status.PENDING
            booking.preferred_date = form.cleaned_data.get("preferred_date")
            booking.investor_note = form.cleaned_data.get("investor_note", "")
            booking.save()
            messages.success(request, "Visit request re-submitted.")
        else:
            messages.info(request, "You already have a visit request for this listing.")
    else:
        messages.success(request, "Visit request sent. The landowner will schedule a date.")

    return redirect("asset_detail", pk=pk)


@kyc_required
def site_visits(request):
    if request.user.role == User.Role.LANDOWNER:
        visits = SiteVisitBooking.objects.filter(
            asset__owner=request.user,
        ).select_related("asset", "investor").order_by("-booked_at")
    else:
        visits = SiteVisitBooking.objects.filter(
            investor=request.user,
        ).select_related("asset", "asset__owner").order_by("-booked_at")

    return render(request, "core/site_visits.html", {
        "visits": visits,
        "is_landowner": request.user.role == User.Role.LANDOWNER,
        **_nav_context(request.user),
    })


@kyc_required
def schedule_visit(request, pk):
    booking = get_object_or_404(SiteVisitBooking, pk=pk)
    if request.user.role != User.Role.LANDOWNER or booking.asset.owner_id != request.user.pk:
        messages.error(request, "You cannot schedule this visit.")
        return redirect("site_visits")

    if request.method == "POST":
        form = ScheduleVisitForm(request.POST)
        if form.is_valid():
            booking.scheduled_date = form.cleaned_data["scheduled_date"]
            booking.landowner_note = form.cleaned_data.get("landowner_note", "")
            booking.status = SiteVisitBooking.Status.SCHEDULED
            booking.save()
            messages.success(request, "Visit scheduled. GPS coordinates are now unlocked for the investor.")
            return redirect("site_visits")
    else:
        form = ScheduleVisitForm(
            initial={"scheduled_date": booking.preferred_date},
        )

    return render(request, "core/schedule_visit.html", {
        "booking": booking,
        "form": form,
        **_nav_context(request.user),
    })


def _get_user_threads(user):
    if user.role == User.Role.LANDOWNER:
        qs = ConversationThread.objects.filter(
            landowner=user,
        ).select_related("asset", "investor")
    else:
        qs = ConversationThread.objects.filter(
            investor=user,
        ).select_related("asset", "landowner")
    return qs.order_by("-updated_at")


def _build_thread_items(threads, user, is_landowner):
    items = []
    for thread in threads:
        last = thread.messages.order_by("-created_at").first()
        counterparty = thread.investor if is_landowner else thread.landowner
        unread = thread.messages.filter(
            read_at__isnull=True,
        ).exclude(sender=user).exists()
        items.append({
            "thread": thread,
            "last_message": last,
            "counterparty": counterparty,
            "unread": unread,
        })
    return items


def _render_messages(request, thread_pk=None):
    is_landowner = request.user.role == User.Role.LANDOWNER
    threads = _get_user_threads(request.user)
    thread_items = _build_thread_items(threads, request.user, is_landowner)

    active_thread = None
    messages_list = []
    counterparty = None
    form = DirectMessageForm()

    if thread_pk:
        active_thread = get_object_or_404(ConversationThread, pk=thread_pk)
        if request.user.pk not in (active_thread.investor_id, active_thread.landowner_id):
            messages.error(request, "Access denied.")
            return redirect("messages_inbox")

        mark_thread_read(active_thread, request.user)
        messages_list = active_thread.messages.select_related("sender")
        counterparty = (
            active_thread.landowner
            if request.user == active_thread.investor
            else active_thread.investor
        )

        if request.method == "POST":
            form = DirectMessageForm(request.POST)
            if form.is_valid():
                post_message(active_thread, request.user, form.cleaned_data["content"])
                return redirect("message_thread", thread_pk=active_thread.pk)

    ctx = {
        "thread_items": thread_items,
        "active_thread": active_thread,
        "messages_list": messages_list,
        "counterparty": counterparty,
        "form": form,
        "is_landowner": is_landowner,
        **_nav_context(request.user),
    }
    return render(request, "core/messages.html", ctx)


@kyc_required
def messages_inbox(request):
    return _render_messages(request)


@kyc_required
def message_thread(request, thread_pk):
    return _render_messages(request, thread_pk=thread_pk)


@kyc_required
@require_POST
def start_conversation(request, asset_pk):
    asset = get_object_or_404(
        AgriculturalAsset,
        pk=asset_pk,
        is_verified=True,
        is_published=True,
    )
    if request.user.role != User.Role.INVESTOR:
        messages.error(request, "Only investors can start conversations.")
        return redirect("asset_detail", pk=asset_pk)

    try:
        thread = get_or_create_thread(asset, request.user)
    except ValueError:
        messages.error(request, "This listing has no landowner assigned.")
        return redirect("asset_detail", pk=asset_pk)

    note = request.POST.get("message", "").strip()
    if note:
        post_message(thread, request.user, note)

    return redirect("message_thread", thread_pk=thread.pk)


@kyc_required
@require_POST
def pay_milestone(request, pk, milestone_pk):
    asset = get_object_or_404(AgriculturalAsset, pk=pk, is_verified=True, is_published=True)
    milestone = get_object_or_404(ProjectMilestone, pk=milestone_pk, asset=asset)

    if request.user.role != User.Role.INVESTOR:
        messages.error(request, "Only investors can fund milestones.")
        return redirect("asset_detail", pk=pk)

    if EscrowPayment.objects.filter(
        milestone=milestone,
        investor=request.user,
        status=EscrowPayment.Status.COMPLETED,
    ).exists():
        messages.info(request, "You have already funded this milestone.")
        return redirect("asset_detail", pk=pk)

    form = MpesaPaymentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a valid M-Pesa phone number.")
        return redirect("asset_detail", pk=pk)

    payment = EscrowPayment.objects.create(
        milestone=milestone,
        investor=request.user,
        amount=milestone.amount,
        phone_number=form.cleaned_data["phone_number"],
        status=EscrowPayment.Status.PROCESSING,
    )

    result = initiate_stk_push(
        phone=form.cleaned_data["phone_number"],
        amount=milestone.amount,
        account_reference=f"AGRI{milestone.pk}",
        description=f"Milestone {milestone.order}",
    )

    if result["success"]:
        payment.status = EscrowPayment.Status.COMPLETED
        payment.mpesa_receipt = result["receipt"]
        payment.save()
        if milestone.status == ProjectMilestone.Status.PENDING:
            milestone.status = ProjectMilestone.Status.IN_PROGRESS
            milestone.save(update_fields=["status"])
        messages.success(request, result["message"])
    else:
        payment.status = EscrowPayment.Status.FAILED
        payment.save()
        messages.error(request, result.get("error") or "Payment failed.")

    return redirect("asset_detail", pk=pk)


@kyc_required
@require_POST
def release_milestone(request, pk, milestone_pk):
    asset = get_object_or_404(AgriculturalAsset, pk=pk)
    milestone = get_object_or_404(ProjectMilestone, pk=milestone_pk, asset=asset)

    if request.user.role != User.Role.INVESTOR:
        messages.error(request, "Only investors can release milestone funds.")
        return redirect("asset_detail", pk=pk)

    if milestone.status != ProjectMilestone.Status.COMPLETED:
        messages.error(request, "Milestone must be marked complete before release.")
        return redirect("asset_detail", pk=pk)

    milestone.status = ProjectMilestone.Status.RELEASED
    milestone.save(update_fields=["status"])
    messages.success(request, f"Funds released for: {milestone.title}")
    return redirect("asset_detail", pk=pk)
