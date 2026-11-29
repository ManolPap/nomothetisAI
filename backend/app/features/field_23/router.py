from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import ValidationError

from app.core.config import settings
from app.features.field_23.schemas import (
    ArticleOut,
    AttributeLegislativeCommentsRequest,
    AttributeLegislativeCommentsResponse,
    CommentCountsRequest,
    CommentCountsResponse,
    CompareLawsRequest,
    CompareLawsResponse,
    GenerateConsultationReportRequest,
    GenerateConsultationReportResponse,
    SplitLawResponse,
    SuggestDeliberationsRequest,
    SuggestDeliberationsResponse,
)
from app.features.field_23.services.comments import (
    ConsultationReportValidationError,
    attribute_legislative_comments_llm,
    generate_consultation_report,
)
from app.features.field_23.services.comments.counts import build_comment_counts
from app.features.field_23.services.comments.loader import CommentsUnavailableError
from app.features.field_23.services.comparison import run_comparison_pipeline
from app.features.field_23.services.comparison.serialization import article_diff_to_out
from app.features.field_23.services.documents import split_uploaded_law
from app.features.field_23.services.opengov import suggest_deliberations_from_header

router = APIRouter()


@router.post(
    "/split-law",
    response_model=SplitLawResponse,
    summary="Διαχωρισμός νόμου σε άρθρα",
    description=(
        "Δέχεται νόμο σε μορφή PDF, διαχωρίζει το κείμενο σε άρθρα και "
        "εξάγει φορέα/τίτλο από την πρώτη σελίδα (για πρόταση διαβούλευσης)."
    ),
)
async def split_law_endpoint(
    law_pdf: Annotated[
        UploadFile,
        File(description="Νόμος σε μορφή PDF"),
    ],
) -> SplitLawResponse:
    if not law_pdf.filename or not law_pdf.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Το αρχείο πρέπει να είναι PDF.")
    result = await split_uploaded_law(law_pdf)
    return SplitLawResponse(
        articles=[ArticleOut(**a) for a in result.articles],
        organization_raw=result.header.organization_raw,
        title_raw=result.header.title_raw,
    )


@router.post(
    "/suggest-deliberations",
    response_model=SuggestDeliberationsResponse,
    summary="Πρόταση διαβούλευσης OpenGov",
    description=(
        "Δέχεται φορέα και τίτλο (από το split-law), ταιριάζει τον φορέα στο OpenGov "
        "και επιστρέφει υποψήφιες διαβουλεύσεις — χωρίς επαν-parse PDF."
    ),
)
async def suggest_deliberations_endpoint(
    body: SuggestDeliberationsRequest,
) -> SuggestDeliberationsResponse:
    if not (body.organization_raw or body.title_raw):
        raise HTTPException(
            status_code=400,
            detail="Απαιτείται τουλάχιστον ένα από organization_raw, title_raw.",
        )
    payload = suggest_deliberations_from_header(
        organization_raw=body.organization_raw,
        title_raw=body.title_raw,
    )
    return SuggestDeliberationsResponse.model_validate(payload)


@router.post(
    "/comment-counts",
    response_model=CommentCountsResponse,
    summary="Πλήθος σχολίων ανά άρθρο διαβούλευσης",
    description=(
        "Φορτώνει τα σχόλια της επιλεγμένης διαβούλευσης και επιστρέφει "
        "μοναδικά counts ανά `target_article_number` (αρίθμηση αρχικού σχεδίου)."
    ),
)
async def comment_counts_endpoint(body: CommentCountsRequest) -> CommentCountsResponse:
    try:
        return build_comment_counts(body.deliberation)
    except CommentsUnavailableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/compare-laws", 
    response_model=CompareLawsResponse,
    summary="Σύγκριση άρθρων μεταξύ δύο νόμων",
    description="Συγκρίνει άρθρα δύο νόμων και επιστρέφει τις διαφορές μεταξύ τους.",
)
def compare_laws_endpoint(body: CompareLawsRequest) -> CompareLawsResponse:
    initial_dicts = [a.model_dump() for a in body.initial_law_articles]
    final_dicts = [a.model_dump() for a in body.final_law_articles]
    diffs = run_comparison_pipeline(
        initial_dicts,
        final_dicts,
        normalize_before_diff=body.normalize_before_diff,
    )
    return CompareLawsResponse(diffs=[article_diff_to_out(d) for d in diffs])


@router.post(
    "/attribute-legislative-comments",
    response_model=AttributeLegislativeCommentsResponse,
    summary="Σχόλια που συνέβαλαν στην αλλαγή άρθρου",
    description=(
        "Για κάθε item: αρχικό και τελικό άρθρο. Τα σχόλια φορτώνονται από OpenGov "
        "(`deliberation.post_id`/`site_id`) ή, αν λείπει, από legacy JSON. "
        "Το Gemini εκτιμά αν κάθε σχόλιο μπορεί να συνέβαλε στη διαφορά. "
        "Απαιτείται FEATURE_FIELD_23_GOOGLE_API_KEY."
    ),
)
async def attribute_legislative_comments_endpoint(
    body: AttributeLegislativeCommentsRequest,
) -> AttributeLegislativeCommentsResponse:
    if settings.feature.field_23_google_api_key is None:
        raise HTTPException(
            status_code=503,
            detail="Ρυθμίστε FEATURE_FIELD_23_GOOGLE_API_KEY για κλήσεις στο Gemini.",
        )
    try:
        return await attribute_legislative_comments_llm(body)
    except CommentsUnavailableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/generate-consultation-report",
    response_model=GenerateConsultationReportResponse,
    summary="Παραγωγή αναφοράς διαβούλευσης ανά άρθρο",
    description=(
        "Δημιουργεί αναφορά μόνο για την ενότητα «επί των άρθρων» με σύνοψη "
        "υιοθετημένων/μη υιοθετημένων σχολίων ανά άρθρο και τελικό preview."
    ),
)
async def generate_consultation_report_endpoint(
    body: dict,
) -> GenerateConsultationReportResponse:
    try:
        request = GenerateConsultationReportRequest.model_validate(body)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=exc.errors()) from exc

    try:
        return await generate_consultation_report(request)
    except CommentsUnavailableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ConsultationReportValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc