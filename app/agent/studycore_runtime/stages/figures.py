"""Ask for cleaned crops of the few source figures that cannot be redrawn."""

import logging

from studycore_runtime.models.ledger import figures_by_id

logger = logging.getLogger(__name__)
# Diagrams, charts and tables are redrawn from their description instead.
NOT_REDRAWABLE = {"photo", "illustration"}
MAX_PER_GUIDE = 4
MAX_CANDIDATES = 8


def candidates(plan, figures):
    """Section by section, up to two choices each in case the first is too blurry."""
    chosen = {}
    for section in plan.sections:
        usable = [
            i for i in section.figure_ids
            if i in figures and figures[i][1].kind in NOT_REDRAWABLE and i not in chosen
        ]
        chosen.update(dict.fromkeys(usable[:2], section.id))
    return dict(list(chosen.items())[:MAX_CANDIDATES])


def clean_figures(gateway, plan, extraction) -> dict[str, str]:
    """Return {section ID: figure ID} for the crops that came out well."""
    figures = figures_by_id(extraction)
    wanted = candidates(plan, figures)
    if not wanted:
        return {}
    versions = {source["source_id"]: source for source in gateway.sources}
    requests = []
    for figure_id in wanted:
        page, figure = figures[figure_id]
        source = versions[page.source_id]
        requests.append({
            "figure_id": figure_id,
            "source_id": page.source_id,
            "file_name": page.file_name,
            "etag": source["etag"],
            "version_id": source.get("version_id", ""),
            "page": page.page,
            "box": figure.box.model_dump(),
        })
    try:
        results = gateway.call("clean_figures", figures=requests)["figures"]
        accepted = {item["figure_id"] for item in results if item["accepted"] is True}
    except (RuntimeError, KeyError, TypeError) as exc:
        # A guide without its photographs is still a good guide.
        logger.warning("figure_cleanup_failed error_type=%s", type(exc).__name__)
        return {}
    chosen = {}
    for figure_id, section_id in wanted.items():
        if figure_id in accepted and section_id not in chosen and len(chosen) < MAX_PER_GUIDE:
            chosen[section_id] = figure_id
    logger.info("figures_cleaned asked=%s accepted=%s used=%s", len(wanted), len(accepted), len(chosen))
    return chosen
