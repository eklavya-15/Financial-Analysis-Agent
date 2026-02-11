import json, asyncio
from pathlib import Path
from dataclasses import asdict, is_dataclass
from app.state.schema_report import ReportSchema

REPORT_DIR = Path("reports")
REPORT_DIR.mkdir(exist_ok=True)

def _serialize_report(report: ReportSchema):
    if is_dataclass(report):
        return asdict(report)
    return report

def _write_report(state_id: str, report: ReportSchema):
    with open(REPORT_DIR / f"{state_id}.json", "w") as f:
        json.dump(_serialize_report(report), f)

async def persist_report(state_id: str, report: ReportSchema):
    await asyncio.to_thread(_write_report, state_id, report)
