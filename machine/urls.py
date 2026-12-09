from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("identities/", views.identity_list, name="identity_list"),
    path("identities/new/", views.identity_create, name="identity_create"),
    path("identities/<uuid:identity_id>/edit/", views.identity_update, name="identity_update"),
    path("duplicates/", views.duplicate_list, name="duplicate_list"),
    path("duplicates/<uuid:candidate_id>/review/", views.duplicate_review, name="duplicate_review"),
    path("duplicates/scan/", views.duplicate_scan, name="duplicate_scan"),
    path("verification/", views.verification, name="verification"),
    path("verification/sessions/", views.verification_list, name="verification_list"),
    path("cases/", views.case_list, name="case_list"),
    path("cases/from-candidate/<uuid:candidate_id>/", views.case_create_from_candidate, name="case_create_from_candidate"),
    path("cases/<uuid:case_id>/", views.case_resolve, name="case_resolve"),
    path("audit/", views.audit_list, name="audit_list"),
]
