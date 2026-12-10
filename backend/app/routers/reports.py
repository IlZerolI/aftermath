"""Report generation and portable HTML export."""
from __future__ import annotations

import html
from datetime import datetime

from fastapi import APIRouter, Depends, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Report, SimulationRun
from ..schemas import ReportCreate
from ..services import NotFound, audit, build_report_content, get_workspace, iso

router = APIRouter(prefix="/api", tags=["reports"])


def _summary(report: Report) -> dict:
    return {
        "id": report.id,
        "title": report.title,
        "summary": report.summary,
        "simulation_id": report.simulation_id,
        "scenario_id": report.scenario_id,
        "created_at": iso(report.created_at),
        "report_type": (report.content or {}).get("report_type", "hypothetical_simulation"),
        "impact": ((report.content or {}).get("impact") or {}).get("classification"),
    }


@router.post("/reports", status_code=201)
def create_report(payload: ReportCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    run = db.get(SimulationRun, payload.simulation_id)
    if run is None or run.workspace_id != workspace.id:
        raise NotFound("Simulation not found.")
    content = build_report_content(db, run, include_resilience=payload.include_resilience)
    from ..engine.narrative import executive_summary

    title = payload.title or f"Impact investigation — {run.name}"
    report = Report(
        workspace_id=workspace.id,
        simulation_id=run.id,
        scenario_id=run.scenario_id,
        title=title,
        summary=executive_summary(run.result or {}, content["findings"]),
        content=content,
    )
    db.add(report)
    audit(db, workspace.id, "report.created", "report", report.id, {"simulation_id": run.id})
    db.commit()
    db.refresh(report)
    return {**_summary(report), "content": report.content}


@router.get("/reports")
def list_reports(db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    rows = db.scalars(
        select(Report).where(Report.workspace_id == workspace.id).order_by(Report.created_at.desc())
    ).all()
    return {"items": [_summary(r) for r in rows], "total": len(rows)}


@router.get("/reports/{report_id}")
def get_report(report_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    report = db.get(Report, report_id)
    if report is None or report.workspace_id != workspace.id:
        raise NotFound("Report not found.")
    return {**_summary(report), "content": report.content}


@router.delete("/reports/{report_id}", status_code=204)
def delete_report(report_id: str, db: Session = Depends(get_db)) -> Response:
    workspace = get_workspace(db)
    report = db.get(Report, report_id)
    if report is None or report.workspace_id != workspace.id:
        raise NotFound("Report not found.")
    db.delete(report)
    audit(db, workspace.id, "report.deleted", "report", report_id, {})
    db.commit()
    return Response(status_code=204)


@router.get("/reports/{report_id}/export", response_class=HTMLResponse)
def export_report(report_id: str, db: Session = Depends(get_db)) -> HTMLResponse:
    workspace = get_workspace(db)
    report = db.get(Report, report_id)
    if report is None or report.workspace_id != workspace.id:
        raise NotFound("Report not found.")
    content = report.content or {}
    created = datetime.fromisoformat(report.created_at.isoformat()).strftime("%d %b %Y %H:%M UTC")

    section_html = []
    for section in content.get("sections", []):
        body = html.escape(section.get("body", "")).replace("\n", "<br/>")
        section_html.append(
            f"<section><h2>{html.escape(section.get('heading', ''))}</h2><p>{body}</p></section>"
        )
    snapshot = content.get("graph_snapshot") or {}
    nodes = snapshot.get("nodes", [])
    deps = snapshot.get("dependencies", [])
    graph_html = (
        f"<p class=\"muted\">Graph version {html.escape(str(content.get('graph_version', '')))}: "
        f"{len(nodes)} components, {len(deps)} dependencies at simulation time.</p>"
        + "<table><thead><tr><th>Source</th><th>Relationship</th><th>Target</th><th>Policy</th></tr></thead><tbody>"
        + "".join(
            "<tr><td>{}</td><td>depends on</td><td>{}</td><td>{}</td></tr>".format(
                html.escape(d.get("source_name", "")),
                html.escape(d.get("target_name", "")),
                html.escape(d.get("policy", "")),
            )
            for d in deps
        )
        + "</tbody></table>"
    )
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{html.escape(report.title)} — AFTERMATH</title>
<style>
:root {{ color-scheme: dark; }}
body {{ margin:0; background:#0b0b12; color:#e7e7f0; font-family: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif; }}
main {{ max-width: 900px; margin: 0 auto; padding: 48px 32px 80px; }}
.badge {{ display:inline-block; border:1px solid #6d5cff55; background:#6d5cff18; color:#b9aeff; padding:4px 10px; border-radius:999px; font-size:12px; letter-spacing:.08em; text-transform:uppercase; }}
h1 {{ font-size: 30px; margin: 16px 0 6px; }}
h2 {{ font-size: 15px; text-transform: uppercase; letter-spacing: .1em; color:#a9a9c4; margin-top: 32px; }}
p {{ line-height: 1.7; color:#d6d6e4; }}
.muted {{ color:#8b8ba5; font-size: 13px; }}
section {{ border-top: 1px solid #24243a; padding-top: 4px; }}
table {{ width:100%; border-collapse: collapse; font-size: 13px; margin-top: 12px; }}
th, td {{ text-align:left; border-bottom:1px solid #24243a; padding:7px 8px; vertical-align: top; }}
th {{ color:#9a9ab5; font-weight:600; }}
.disclaimer {{ border:1px solid #8a5b1f; background:#2a1e0c; color:#f0c98a; padding:14px 16px; border-radius:10px; font-size:13px; margin-top:28px; }}
footer {{ margin-top: 40px; color:#6f6f88; font-size:12px; }}
@media print {{ body {{ background:#fff; color:#111; }} .disclaimer {{ background:#fff7e6; color:#6b4a12; }} th,td {{ border-color:#ddd; }} h2,.muted,footer {{ color:#555; }} }}
</style></head>
<body><main>
<span class="badge">AFTERMATH · hypothetical scenario report</span>
<h1>{html.escape(report.title)}</h1>
<p class="muted">Generated {created} · workspace {html.escape(str(content.get('workspace', '')))} · environment {html.escape(str(content.get('environment', '')))} · result hash {html.escape(str(content.get('result_hash', '')))}</p>
<p><strong>{html.escape(report.summary)}</strong></p>
<div class="disclaimer">{html.escape(str(content.get('disclaimer', 'Hypothetical scenario.')))}</div>
{''.join(section_html)}
<section><h2>Graph snapshot at simulation time</h2>{graph_html}</section>
<footer>AFTERMATH · Understand what breaks before it happens. Generated from stored simulation output; editing the infrastructure later does not change this report.</footer>
</main></body></html>"""
    return HTMLResponse(content=doc, headers={"Content-Disposition": f'inline; filename="aftermath-report-{report.id}.html"'})
