"""Plain-language explanations (ADR-020): templates by default; the local
model only on request (``llm=true``), one call at a time."""

from typing import Any, Literal

from fastapi import APIRouter

from alpha.api import schemas
from alpha.api.context import (
    DEFAULT_EFFORT,
    ApiContext,
    ContextDep,
    ParamsDep,
    WorkspaceDep,
    baseline_params,
    require_dataset,
)
from alpha.api.errors import ERROR_RESPONSES, invalid_params
from alpha.api.reports import (
    baseline_json,
    comparison_json,
    scenarios_json,
    stored_elevation_json,
)
from alpha.application.paths import (
    OsmDataMissingError,
    path_comparison,
    path_view,
)
from alpha.application.tracks import show_track, track_records
from alpha.dem import DEFAULT_DATASET
from alpha.domain.scenarios import din_assumptions
from alpha.explain import explain
from alpha.llm import OllamaRewriter, ollama_status
from alpha.report import (
    comparison_explanation_input,
    explanation_report,
    model_status_report,
    path_comparison_report,
    path_report,
    stored_track_ref,
    track_explanation_input,
)

router = APIRouter(tags=["explanations"])


@router.get(
    "/llm/status",
    response_model=schemas.ModelStatus,
    summary="Is the local Ollama server running with the model? (on request only)",
)
def model_status(context: ContextDep) -> dict[str, Any]:
    return model_status_report(ollama_status(context.llm_model))


def _explained(
    context: ApiContext, topic: str, report: dict[str, Any], llm: bool, language: str
) -> dict[str, Any]:
    try:
        if not llm:
            return explanation_report(explain(topic, report, language=language))
        rewriter = OllamaRewriter(context.llm_model)
        with context.llm_lock:
            result = explain(
                topic, report, rewriter, model=context.llm_model, language=language
            )
    except ValueError as exc:  # e.g. a language the checks do not cover
        raise invalid_params(str(exc)) from exc
    return explanation_report(result, rewriter.notes)


@router.get(
    "/tracks/{track_id}/explanation",
    response_model=schemas.Explanation,
    responses=ERROR_RESPONSES,
    summary="Plain-language explanation of a track, its scenarios, elevation "
    "check, or paths",
    description=(
        "Template text by default. llm=true asks the local Ollama model to "
        "reword it; its text is used only if every number matches the "
        "report, otherwise the template is returned with the reasons."
    ),
)
def track_explanation(
    track_id: int,
    context: ContextDep,
    ws: WorkspaceDep,
    params: ParamsDep,
    topic: Literal["track", "scenarios", "elevation", "paths"],
    llm: bool = False,
    language: str = "English",
    personal: bool = False,
    break_min: float = 0.0,
    dataset: str = DEFAULT_DATASET,
    effort: str = DEFAULT_EFFORT,
) -> dict[str, Any]:
    if topic == "track":
        report = track_explanation_input(show_track(ws, track_id, params))
    elif topic == "elevation":
        report = stored_elevation_json(ws, track_id, require_dataset(dataset), params)
    elif topic == "paths":
        view = path_view(ws, context.base_dir, track_id, params)
        r = view.record
        report = path_report(
            stored_track_ref(r.id, r.source_filename, r.planned_track_id), view
        )
    else:
        if break_min < 0:
            raise invalid_params("break_min must be >= 0")
        report = scenarios_json(
            ws,
            track_id,
            params,
            assumptions=None if personal else din_assumptions(break_s=break_min * 60),
            baseline=baseline_params(effort),
            multipliers=None,
            break_s=break_min * 60,
        )
    return _explained(context, topic, report, llm, language)


@router.get(
    "/baseline/explanation",
    response_model=schemas.Explanation,
    responses=ERROR_RESPONSES,
    summary="Plain-language explanation of the personal speed models",
)
def baseline_explanation(
    context: ContextDep,
    ws: WorkspaceDep,
    params: ParamsDep,
    llm: bool = False,
    language: str = "English",
    effort: str = DEFAULT_EFFORT,
) -> dict[str, Any]:
    report = baseline_json(ws, params, baseline_params(effort))
    return _explained(context, "baseline", report, llm, language)


@router.get(
    "/comparisons/explanation",
    response_model=schemas.Explanation,
    responses=ERROR_RESPONSES,
    summary="Plain-language explanation of track b against track a",
)
def comparison_explanation(
    a: int,
    b: int,
    context: ContextDep,
    ws: WorkspaceDep,
    params: ParamsDep,
    llm: bool = False,
    language: str = "English",
) -> dict[str, Any]:
    try:
        view = path_comparison(ws, context.base_dir, a, b, params)
        ra, rb = view.a.record, view.b.record
        paths: dict[str, Any] | None = path_comparison_report(
            stored_track_ref(ra.id, ra.source_filename, ra.planned_track_id),
            stored_track_ref(rb.id, rb.source_filename, rb.planned_track_id),
            view,
        )
    except OsmDataMissingError:
        paths = None  # explained without path type and surface
    ra, rb = track_records(ws, a, b)
    report = comparison_explanation_input(
        comparison_json(ws, a, b, params), paths, (ra, rb)
    )
    return _explained(context, "comparison", report, llm, language)
