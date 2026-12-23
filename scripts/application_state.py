#!/usr/bin/env python3
"""Track selected artifacts separately from preparation, sync and submission state."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__:
    from .application_readiness import file_digest, form_review
else:
    from application_readiness import file_digest, form_review

STATE = Path("01_공고_JD") / ".application-state.json"
KINDS = {"posting_analysis": "01_공고_JD", "company_research": "01_공고_JD",
         "essay": "02_작성중", "application": "02_작성중"}
STAGES = {"materials": {"pending", "partial", "ready"},
          "writing": {"pending", "partial_draft", "valid_draft", "final_candidate"},
          "submission": {"not_submitted", "confirmed", "evidence_saved"}}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load(application: Path) -> dict[str, Any]:
    path = application / STATE
    if not path.exists():
        return {"schema_version": 1, "current_artifacts": {}, "stages": {}, "integrations": {}, "history": []}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise ValueError("지원 건 상태 형식이 올바르지 않습니다.")
    for key in ("current_artifacts", "stages", "integrations"):
        if not isinstance(value.get(key), dict):
            raise ValueError(f"지원 건 상태의 {key}는 객체여야 합니다.")
    if not isinstance(value.get("history"), list):
        raise ValueError("지원 건 상태의 history는 배열이어야 합니다.")
    return value


def save(application: Path, state: dict[str, Any]) -> None:
    if not (application / "01_공고_JD/.application.json").is_file():
        raise ValueError("지원 건 표식이 없습니다.")
    path = application / STATE
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".application-state-", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(state, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.replace(temporary, path)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()


def artifact_path(application: Path, kind: str, raw: str) -> Path:
    root = application.resolve()
    target = Path(raw)
    target = (target if target.is_absolute() else root / target).resolve()
    relative = target.relative_to(root)
    if not relative.parts or unicodedata.normalize("NFC", relative.parts[0]) != KINDS[kind] or target.suffix.lower() != ".md" or not target.is_file():
        raise ValueError("기준 파일은 해당 지원 건의 올바른 폴더에 있는 Markdown 파일이어야 합니다.")
    return target


def select(application: Path, kind: str, raw: str, note: str) -> dict[str, Any]:
    if kind not in KINDS or not note.strip():
        raise ValueError("파일 종류와 선택 근거가 필요합니다.")
    target = artifact_path(application, kind, raw)
    state = load(application)
    record = {"path": target.relative_to(application.resolve()).as_posix(),
              "sha256": file_digest(target), "selected_at": now(), "note": note.strip()}
    previous = state["current_artifacts"].get(kind)
    if previous and previous.get("path") == record["path"] and previous.get("sha256") == record["sha256"]:
        return previous
    state["history"].append({"kind": kind, "previous": previous, "selected": record})
    state["current_artifacts"][kind] = record
    if kind in {"essay", "application"}:
        writing = state["stages"].get("writing", {})
        independent = (
            (kind == "application" and writing.get("scope") == "essay")
            or (kind == "essay" and writing.get("scope") == "application"
                and "essay" not in writing.get("form_inputs", {})
                and writing.get("status") == "final_candidate")
        )
        if not independent:
            state["stages"].pop("writing", None)
    else:
        state["stages"].pop("materials", None)
    save(application, state)
    return record


def current(application: Path, kind: str, fallback: list[Path] | None = None) -> Path | None:
    record = load(application)["current_artifacts"].get(kind)
    if record is not None:
        if not isinstance(record, dict) or not isinstance(record.get("path"), str):
            raise ValueError(f"{kind}: 기준 파일 기록이 올바르지 않습니다.")
        target = artifact_path(application, kind, record["path"])
        if record.get("sha256") != file_digest(target):
            raise ValueError(f"{kind}: 선택 이후 내용이 변경됐습니다. 확인 후 기준 파일을 다시 선택하세요.")
        return target
    candidates = fallback or []
    if len(candidates) > 1:
        raise ValueError(f"{kind}: 문서가 여러 개입니다. application_state.py select로 최신 유효 문서를 지정하세요.")
    return candidates[0] if candidates else None


def snapshot(application: Path, scope: str) -> dict[str, str]:
    application = application.expanduser().resolve()
    patterns = {"posting_analysis": "*공고분석*.md", "company_research": "*기업리서치*.md"}
    kinds = {
        "research": tuple(patterns),
        "essay_writing": (*patterns, "essay"),
        "application_writing": (*patterns, "application"),
        "application": tuple(KINDS),
    }[scope]
    result = {}
    for kind in kinds:
        fallback = sorted((application / "01_공고_JD").glob(patterns[kind])) if kind in patterns else []
        path = current(application, kind, fallback)
        if path:
            result[path.relative_to(application.resolve()).as_posix()] = file_digest(path)
    if not result:
        raise ValueError("검증할 현재 기준 파일이 없습니다.")
    return result


def sync(application: Path, service: str, status: str, note: str, scope: str = "research") -> dict:
    if service not in {"google_drive", "notion"} or status not in {"pending", "verified"} or not note.strip():
        raise ValueError("서비스, 반영 상태와 실제 확인 근거가 필요합니다.")
    state = load(application)
    record = {"status": status, "scope": scope, "note": note.strip(), "checked_at": now(),
              "snapshot": snapshot(application, scope) if status == "verified" else {}}
    state["integrations"].setdefault(scope, {})[service] = record
    save(application, state)
    return record


def writing_inputs(application: Path) -> dict[str, str]:
    """Track the conventional rules file without changing external-sync scope."""
    directory = application / "01_공고_JD"
    paths = [p for p in directory.iterdir()
             if unicodedata.normalize("NFC", p.name) == "자소서_규칙.json"]
    if len(paths) > 1:
        raise ValueError("자소서 규칙 파일의 한글 표기가 중복됩니다.")
    return {"01_공고_JD/자소서_규칙.json": file_digest(paths[0])} if paths else {}


def sync_verified(application: Path, service: str, scope: str = "research") -> bool:
    record = load(application)["integrations"].get(scope, {}).get(service, {})
    if record.get("status") != "verified":
        return False
    try:
        return record.get("snapshot") == snapshot(application, scope)
    except (OSError, ValueError):
        return False


def check_form(application: Path, raw: str | None = None) -> dict:
    try:
        draft = artifact_path(application, "application", raw) if raw else current(application, "application")
    except (OSError, ValueError, RuntimeError):
        return {"status": "needs_review", "issues": ["지원서 작성본의 위치·선택 이후 변경을 확인하세요."],
                "manual": [], "inputs": {}}
    review = form_review(application, draft, lambda: current(application, "essay"))
    if "essay" in review["inputs"]:
        try:
            review["material_changes"] = []
            review["inputs"]["essay_receipt"] = essay_receipt(application, changes=review["material_changes"])
        except (OSError, ValueError, RuntimeError):
            review["issues"].append("채택 자소서 제출 후보 검사 대기")
            review["status"] = "needs_review"
    return review


def essay_receipt(application: Path, *, changes=None) -> str:
    if __package__:
        from .essay_flow import verified
    else:
        from essay_flow import verified
    essay = current(application, "essay")
    if essay is None:
        raise ValueError("채택 자소서가 없습니다.")
    return verified(essay, changes=changes)


def stage(application: Path, name: str, status: str, evidence: str, scope: str | None = None) -> dict:
    if name not in STAGES or status not in STAGES[name] or not evidence.strip():
        raise ValueError("단계에 맞는 상태와 확인 근거가 필요합니다.")
    state = load(application)
    record = {"status": status, "evidence": evidence.strip(), "checked_at": now()}
    if scope is not None and (name != "writing" or scope not in {"essay", "application"}):
        raise ValueError("작성 범위는 writing 단계에서만 지정할 수 있습니다.")
    if name == "materials":
        record["snapshot"] = snapshot(application, "research")
    if name == "writing":
        scope = scope or ("application" if "application" in state["current_artifacts"] else "essay")
        record["scope"] = scope
        if status in {"valid_draft", "final_candidate"} and not current(application, scope):
            raise ValueError("이 작성 범위의 기준 파일을 먼저 선택하세요.")
        if scope == "essay" and status == "final_candidate":
            record["essay_receipt"] = essay_receipt(application)
        if scope == "application":
            review = check_form(application)
            if status == "final_candidate" and review["status"] != "ready":
                reasons = review["issues"] + review["manual"]
                raise ValueError("지원서 제출 후보 보류: " + ", ".join(reasons))
            record["form_inputs"] = review["inputs"]
        record["snapshot"] = snapshot(application, scope + "_writing")
        uses_rules = scope == "essay" or "essay" in record.get("form_inputs", {})
        record["validation_inputs"] = writing_inputs(application) if uses_rules else {}
    state["history"].append({"stage": name, "previous": state["stages"].get(name), "recorded": record})
    state["stages"][name] = record
    save(application, state)
    return record


def submitted_pdf(application: Path, raw: str, source: str) -> dict:
    """Fingerprint a reviewed download or full printout, never a receipt flag."""
    if source not in ("download", "print") or not isinstance(raw, str):
        raise ValueError("공식 지원서 다운로드 또는 제출 전문 인쇄 파일을 지정하세요.")
    root = application.resolve()
    try:
        target = (root / raw).resolve(strict=True)
        relative = target.relative_to(root)
        if (len(relative.parts) < 2 or unicodedata.normalize("NFC", relative.parts[0]) != "99_최종제출"
                or target.suffix.lower() != ".pdf" or not target.is_file()):
            raise ValueError
        # A basic file sanity check only. Provenance and contents require PDF review.
        with target.open("rb") as stream:
            if not stream.read(8).startswith(b"%PDF-"):
                raise ValueError
            stream.seek(max(0, target.stat().st_size - 1024))
            if b"%%EOF" not in stream.read():
                raise ValueError
        return {"source": source, "path": relative.as_posix(), "sha256": file_digest(target)}
    except (ValueError, OSError, RuntimeError) as exc:
        raise ValueError("해당 지원 건의 99_최종제출 안에 보관한 지원서 PDF를 확인하세요.") from exc


def archive_submission(application: Path, raw: str, source: str, note: str) -> dict:
    state = load(application)
    submission = state["stages"].get("submission", {})
    if submission.get("status") not in {"confirmed", "evidence_saved"}:
        raise ValueError("실제 제출이 확인된 지원 건에만 제출 지원서를 등록할 수 있습니다.")
    if not note.strip():
        raise ValueError("제출 내역과 전문을 대조한 근거가 필요합니다.")
    pdf = submitted_pdf(application, raw, source)
    previous = submission.get("application_pdf")
    if isinstance(previous, dict) and all(previous.get(key) == value for key, value in pdf.items()):
        return previous
    pdf.update(note=note.strip(), checked_at=now())
    record = {**submission, "application_pdf": pdf}
    state["history"].append({"stage": "submission", "previous": submission, "recorded": record})
    state["stages"]["submission"] = record
    save(application, state)
    return pdf


def archive_status(application: Path, submission: dict) -> str:
    if submission.get("status") not in {"confirmed", "evidence_saved"}:
        return "not_submitted"
    if "application_pdf" not in submission:
        return "pending"
    pdf = submission["application_pdf"]
    if not isinstance(pdf, dict):
        return "needs_review"
    try:
        actual = submitted_pdf(application, pdf.get("path"), pdf.get("source"))
    except ValueError:
        return "needs_review"
    return "saved" if actual == {key: pdf.get(key) for key in actual} else "needs_review"


def status_view(application: Path) -> dict:
    state = load(application)
    state["form_readiness"] = check_form(application)
    state["submission_archive"] = archive_status(application, state["stages"].get("submission", {}))
    state["current_checks"] = {}
    for kind in state["current_artifacts"]:
        try:
            current(application, kind)
            state["current_checks"][kind] = "unchanged"
        except (OSError, ValueError) as exc:
            state["current_checks"][kind] = str(exc)
    for scope, services in state["integrations"].items():
        for service, record in services.items():
            record["effective_status"] = "verified" if sync_verified(application, service, scope) else "pending"
    for name, record in state["stages"].items():
        if name == "submission":
            continue
        try:
            scope = record.get("scope")
            snapshot_scope = "research" if name == "materials" else "application"
            if name == "writing" and scope in {"essay", "application"}:
                snapshot_scope = scope + "_writing"
            unchanged = record.get("snapshot") == snapshot(application, snapshot_scope)
            if name == "writing":
                uses_rules = scope != "application" or "essay" in record.get("form_inputs", {})
                rules = writing_inputs(application) if uses_rules else {}
                unchanged = unchanged and record.get("validation_inputs", {}) == rules
                if scope != "application" and record["status"] == "final_candidate":
                    record["material_changes"] = []
                    unchanged = unchanged and bool(record.get("essay_receipt")) and (
                        record["essay_receipt"] == essay_receipt(application, changes=record["material_changes"]))
                if scope == "application" or (not scope and "application" in state["current_artifacts"]):
                    review = state["form_readiness"]
                    unchanged = unchanged and record.get("form_inputs") == review["inputs"]
                    if record["status"] == "final_candidate":
                        unchanged = unchanged and review["status"] == "ready"
                elif not scope:
                    record["scope"] = "essay" if "essay" in state["current_artifacts"] else "unknown"
                    if record["scope"] == "unknown" and record["status"] == "final_candidate":
                        unchanged = False
        except (OSError, ValueError):
            unchanged = False
        record["effective_status"] = record["status"] if unchanged else "needs_review"
    return state


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if callable(getattr(stream, "reconfigure", None)):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("select", "sync", "stage", "status", "check-form", "archive-submission"):
        sub = commands.add_parser(name)
        sub.add_argument("--application", type=Path, required=True)
        if name == "select":
            sub.add_argument("--kind", choices=KINDS, required=True)
            sub.add_argument("--file", required=True)
            sub.add_argument("--note", required=True)
        elif name == "sync":
            sub.add_argument("--service", choices=("google_drive", "notion"), required=True)
            sub.add_argument("--status", choices=("pending", "verified"), required=True)
            sub.add_argument("--scope", choices=("research", "application"), default="research")
            sub.add_argument("--note", required=True)
        elif name == "archive-submission":
            sub.add_argument("--source", choices=("download", "print"), required=True)
            sub.add_argument("--file", required=True)
            sub.add_argument("--note", required=True)
        elif name == "check-form":
            sub.add_argument("--file", help="채택 전 검사할 회사별 지원서 작성본")
        elif name == "stage":
            sub.add_argument("--scope", choices=("essay", "application"))
            sub.add_argument("--stage", choices=STAGES, required=True)
            sub.add_argument("--status", required=True)
            sub.add_argument("--evidence", required=True)
    args = parser.parse_args(argv)
    application = args.application.expanduser().resolve()
    try:
        if args.command == "select":
            result = select(application, args.kind, args.file, args.note)
        elif args.command == "sync":
            result = sync(application, args.service, args.status, args.note, args.scope)
        elif args.command == "stage":
            result = stage(application, args.stage, args.status, args.evidence, args.scope)
        elif args.command == "archive-submission":
            result = archive_submission(application, args.file, args.source, args.note)
        elif args.command == "check-form":
            result = check_form(application, args.file)
        else:
            result = status_view(application)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(args.command == "check-form" and result["status"] != "ready")
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
