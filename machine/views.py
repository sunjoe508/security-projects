from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from .forms import IdentityRecordForm, VerificationForm, CaseResolutionForm
from .models import IdentityRecord, DuplicateCandidate, VerificationSession, InvestigationCase, AuditEvent
from .services import audit, scan_duplicates, simulate_verification


def staff_required(view):
    return login_required(user_passes_test(lambda user: user.is_staff)(view))


@staff_required
def dashboard(request):
    context = {
        "identity_count": IdentityRecord.objects.count(),
        "candidate_count": DuplicateCandidate.objects.filter(
            review_status__in=["open", "needs_more_info"]
        ).count(),
        "verification_count": VerificationSession.objects.count(),
        "open_case_count": InvestigationCase.objects.exclude(status="resolved").count(),
        "recent_audits": AuditEvent.objects.select_related("actor")[:8],
    }
    audit(request.user, "DASHBOARD_VIEWED", "Dashboard")
    return render(request, "machine/dashboard.html", context)


@staff_required
def identity_list(request):
    query = request.GET.get("q", "").strip()
    identities = IdentityRecord.objects.all()
    if query:
        identities = identities.filter(
            Q(reference_code__icontains=query) |
            Q(given_name__icontains=query) |
            Q(family_name__icontains=query)
        )
    audit(request.user, "IDENTITY_LIST_VIEWED", "IdentityRecord", details={"search_used": bool(query)})
    return render(request, "machine/identity_list.html", {"identities": identities[:200], "query": query})


@staff_required
def identity_create(request):
    if request.method == "POST":
        form = IdentityRecordForm(request.POST)
        if form.is_valid():
            identity = form.save(commit=False)
            identity.source_code = "SYNTHETIC_DEMO"
            identity.save()
            audit(request.user, "SYNTHETIC_IDENTITY_CREATED", "IdentityRecord", identity.id)
            messages.success(request, "Synthetic identity created.")
            return redirect("identity_list")
    else:
        form = IdentityRecordForm()
    return render(request, "machine/form.html", {"form": form, "title": "Create synthetic identity"})


@staff_required
def identity_update(request, identity_id):
    identity = get_object_or_404(IdentityRecord, id=identity_id)
    if request.method == "POST":
        form = IdentityRecordForm(request.POST, instance=identity)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.source_code = "SYNTHETIC_DEMO"
            updated.save()
            audit(request.user, "SYNTHETIC_IDENTITY_UPDATED", "IdentityRecord", updated.id,
                  details={"changed_fields": list(form.changed_data)})
            messages.success(request, "Synthetic identity updated.")
            return redirect("identity_list")
    else:
        form = IdentityRecordForm(instance=identity)
    return render(request, "machine/form.html", {"form": form, "title": "Edit synthetic identity"})


@staff_required
def duplicate_list(request):
    candidates = DuplicateCandidate.objects.select_related("identity_a", "identity_b", "reviewed_by")
    audit(request.user, "DUPLICATE_LIST_VIEWED", "DuplicateCandidate")
    return render(request, "machine/duplicate_list.html", {"candidates": candidates[:200]})


@staff_required
def duplicate_review(request, candidate_id):
    candidate = get_object_or_404(DuplicateCandidate, id=candidate_id)
    if request.method == "POST":
        status = request.POST.get("review_status")
        allowed = {"confirmed_duplicate", "not_duplicate", "needs_more_info", "open"}
        if status not in allowed:
            messages.error(request, "Choose a valid review outcome.")
        else:
            candidate.review_status = status
            candidate.reviewed_by = request.user
            candidate.resolved_at = (
                timezone.now() if status in {"confirmed_duplicate", "not_duplicate"} else None
            )
            candidate.save(update_fields=["review_status", "reviewed_by", "resolved_at"])
            audit(request.user, "DUPLICATE_CANDIDATE_REVIEWED", "DuplicateCandidate", candidate.id,
                  details={"review_status": status})
            messages.success(request, "Candidate review outcome saved.")
            return redirect("duplicate_list")
    return render(request, "machine/duplicate_review.html", {
        "candidate": candidate,
        "review_choices": DuplicateCandidate.STATUS_CHOICES,
    })


@staff_required
def duplicate_scan(request):
    if request.method == "POST":
        found = scan_duplicates(request.user)
        messages.success(request, f"Scan complete. {len(found)} new candidate pair(s) created.")
        return redirect("duplicate_list")
    return render(request, "machine/confirm_scan.html")


@staff_required
def verification(request):
    if request.method == "POST":
        form = VerificationForm(request.POST)
        if form.is_valid():
            session = simulate_verification(
                request.user, form.cleaned_data["identity"], form.cleaned_data["method"]
            )
            messages.info(request, f"Simulation completed: {session.get_result_display()}. This is not a real biometric check.")
            return redirect("verification_list")
    else:
        form = VerificationForm()
    return render(request, "machine/form.html", {"form": form, "title": "Verification simulator"})


@staff_required
def verification_list(request):
    sessions = VerificationSession.objects.select_related("identity", "created_by")[:100]
    audit(request.user, "VERIFICATION_LIST_VIEWED", "VerificationSession")
    return render(request, "machine/verification_list.html", {"sessions": sessions})


@staff_required
def case_list(request):
    cases = InvestigationCase.objects.select_related("candidate", "assigned_to", "created_by")[:200]
    audit(request.user, "CASE_LIST_VIEWED", "InvestigationCase")
    return render(request, "machine/case_list.html", {"cases": cases})


@staff_required
def case_create_from_candidate(request, candidate_id):
    candidate = get_object_or_404(DuplicateCandidate, id=candidate_id)
    if request.method == "POST":
        with transaction.atomic():
            case = InvestigationCase.objects.filter(candidate=candidate).exclude(status="resolved").first()
            created = case is None
            if created:
                case = InvestigationCase.objects.create(
                    case_reference=f"CASE-{timezone.now():%Y%m%d%H%M%S%f}",
                    candidate=candidate,
                    title=f"Review candidate pair: {candidate.identity_a.reference_code} / {candidate.identity_b.reference_code}",
                    created_by=request.user,
                    assigned_to=request.user,
                )
        audit(
            request.user,
            "CASE_CREATED" if created else "CASE_REUSED",
            "InvestigationCase",
            case.id,
            details={"candidate_id": str(candidate.id)},
        )
        messages.success(request, "Review case created." if created else "An open case already exists for this candidate.")
        return redirect("case_list")
    return render(request, "machine/confirm_case.html", {"candidate": candidate})


@staff_required
def case_resolve(request, case_id):
    case = get_object_or_404(InvestigationCase, id=case_id)
    if request.method == "POST":
        form = CaseResolutionForm(request.POST, instance=case)
        if form.is_valid():
            updated = form.save(commit=False)
            if updated.status == "resolved":
                updated.closed_at = timezone.now()
            else:
                updated.closed_at = None
            updated.save()
            audit(
                request.user,
                "CASE_UPDATED",
                "InvestigationCase",
                case.id,
                details={
                    "status": updated.status,
                    "resolution_code": updated.resolution_code,
                    "assigned_to_id": updated.assigned_to_id,
                },
            )
            messages.success(request, "Case updated. The original candidate record remains available for audit.")
            return redirect("case_list")
    else:
        form = CaseResolutionForm(instance=case)
    return render(request, "machine/form.html", {"form": form, "title": f"Review {case.case_reference}"})


@staff_required
def audit_list(request):
    events = AuditEvent.objects.select_related("actor")[:200]
    # AuditEvent has no edit/delete UI here; production requires external protected storage.
    return render(request, "machine/audit_list.html", {"events": events})
