# LayerCare Follow-up Assessment Update

## Implemented

- Added a consolidated follow-up question bank (24 questions).
- Shared questions are linked to multiple diseases and returned only once.
- Every displayed follow-up question accepts `yes`, `no`, or `not_sure`.
- `not_sure` is stored as its own answer and is never treated as `yes`.
- Preliminary priority is calculated from the droppings-model top prediction and the configured age-suitability bands.
- Low-priority diseases receive only their configured one or two screening questions. If a question is shared with a High/Highest disease, it is displayed once for that disease set.
- Follow-up answers are evaluated against the provisional symptom combinations for Newcastle Disease, Salmonellosis, Fowl Cholera, and Coccidiosis.
- Gumboro questions are available, but Gumboro suspicion is intentionally returned as `rules_pending_veterinary_review` because its symptom combinations have not yet been agreed with the poultry doctor.
- The follow-up page displays the preliminary priority and screening outcome for each disease.

## Main changed files

- `backend/database.py`
- `backend/services/question_service.py`
- `backend/services/assessment_workflow_service.py`
- `backend/services/disease_evaluation_service.py`
- `backend/services/follow_up_evaluation_service.py` (new)
- `backend/routes/assessment_workflow_routes.py`
- `frontend/User interface/pages/disease-continuation.html`

## Important clinical and design limitations

1. The age-suitability bands and symptom combinations remain provisional and must be reviewed by the poultry doctor.
2. The current Gumboro symptom combinations are not enabled. The application must not label Gumboro suspicious until the doctor approves a combination rule.
3. A disease marked `not_currently_supported` is not declared absent. It only means that none of the currently configured combinations was satisfied.
4. The rules are screening logic, not veterinary diagnosis or laboratory confirmation.
5. If chicken age is `unknown`, the current implementation assigns High priority to avoid treating unknown age as outside the disease age range. This is a conservative software fallback and can be changed after review.
6. The existing feather model remains general Healthy/Unhealthy appearance evidence and is not used as a disease-specific diagnosis.

## Verification performed

- Python syntax compilation passed for all changed backend modules.
- Frontend inline JavaScript syntax check passed.
- SQLite initialization and repeat initialization passed on an isolated test database.
- Verified 24 active follow-up questions with unique codes and all three answer options.
- Verified shared question deduplication.
- Verified the age/model priority combinations and Low-priority question filtering.
- Verified Yes/No/Not sure answer validation.
- Verified sample NCD and Salmonellosis combinations and that Gumboro remains pending review.

A full Flask/browser integration run was not possible in the execution environment because Flask and TensorFlow are not installed here. Run the application locally using the project's `backend/requirements.txt`, then test a complete assessment in the browser.
