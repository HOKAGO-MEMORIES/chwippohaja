"""Check a company's saved field plan against its official field inventory."""

import hashlib
import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote


SCHEMA_COLUMNS = ("섹션·행", "필드", "필수 여부", "종류")
PLAN_COLUMNS = ("섹션·행", "필드", "입력값", "상태", "담당", "근거")


class FormError(ValueError):
    """A safe field or format diagnostic for the user."""


def file_digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def setting(text, label):
    entries = re.findall(r"^(?:- )?" + re.escape(label) + r":[ \t]*(.*)$", text, re.M)
    if len(entries) != 1:
        raise FormError(f"'{label}' 항목을 한 번 기록해야 합니다.")
    return entries[0].strip()


def local_link(text, label, draft, application, folder):
    value = setting(text, label)
    match = re.fullmatch(r"\[[^]\n]*\]\((?:<([^<>\n]+)>|([^<>\n]+))\)", value)
    if not match:
        raise FormError(f"'{label}'의 상대 Markdown 링크를 확인하세요.")
    relative = unquote(match[1] or match[2])
    if relative.startswith(("/", "\\")) or re.match(r"^[a-zA-Z][\w+.-]*:", relative):
        raise FormError(f"'{label}'에는 상대 경로가 필요합니다.")
    target = (draft.parent / relative).resolve()
    parts = target.relative_to(application.resolve()).parts
    if len(parts) < 2 or unicodedata.normalize("NFC", parts[0]) != folder or target.suffix.lower() != ".md":
        raise FormError(f"'{label}'에는 지원 건의 {folder} 안에 있는 Markdown 파일을 연결하세요.")
    return target


def field_table(text, title, columns):
    sections = re.split(r"(?m)^## " + re.escape(title) + r"[ \t]*$", text)
    if len(sections) != 2:
        raise FormError(f"'{title}' 표를 한 곳에 작성하세요.")
    section = re.split(r"(?m)^#{1,6} ", sections[1], maxsplit=1)[0]
    rows = []
    for line in section.splitlines():
        line = line.strip()
        if not line:
            continue
        if not line.startswith("|") or not line.endswith("|"):
            raise FormError(f"'{title}' 표의 행 형식을 확인하세요.")
        cells = [s.strip().replace(r"\|", "|") for s in re.split(r"(?<!\\)\|", line[1:-1])]
        if len(cells) != len(columns):
            raise FormError(f"'{title}' 표의 열 수를 확인하세요.")
        rows.append(cells)
    if (len(rows) < 2 or rows[0] != list(columns)
            or not all(re.fullmatch(r":?-{3,}:?", cell) for cell in rows[1])):
        raise FormError(f"'{title}' 표의 열은 {' / '.join(columns)} 순서여야 합니다.")
    fields = {}
    for section_name, field, *details in rows[2:]:
        key = (section_name, field)
        if not all(key) or key in fields:
            raise FormError(f"'{title}'에 빈 필드명 또는 중복 행이 있습니다.")
        fields[key] = details
    return fields


def known(value):
    return value.strip().casefold() not in {"", "-", "—", "tbd", "미확정", "미확인", "확인 필요", "사용자 직접 입력"}


def check_fields(fields, plan, draft, result):
    for key in sorted(plan.keys() - fields.keys()):
        result["issues"].append("공식 구조에 없는 행: " + " / ".join(key))
    for key, (required, kind) in fields.items():
        label = " / ".join(key)
        if required not in {"필수", "조건부", "선택"} or kind not in {"입력", "첨부"}:
            result["issues"].append(label + " (필수 여부·종류 확인)")
            continue
        if key not in plan:
            if required != "선택":
                result["issues"].append(label + " (작성 행 누락)")
            continue
        value, status, owner, evidence = plan[key]
        if status in {"사용자 직접 입력", "직접 입력 확인"}:
            if value or owner != "사용자" or (status == "직접 입력 확인" and not known(evidence)):
                result["issues"].append(label + " (직접 입력 값·담당·확인 근거 점검)")
            elif required != "선택" and status == "사용자 직접 입력":
                result["manual"].append(label)
        elif status == "해당 없음" and required != "필수" and not value and known(evidence):
            continue
        elif status == "TBD" and required == "선택" and not value:
            continue
        elif status != "확정" or not known(value) or not known(evidence) or owner not in {"사용자", "코덱스"}:
            result["issues"].append(label + " (값·상태·근거 확인)")
        elif kind == "첨부":
            path = draft.parent / value
            if not path.is_file() or path.stat().st_size == 0:
                result["issues"].append(label + " (첨부 파일 확인)")
            else:
                result["inputs"].setdefault("attachments", []).append(file_digest(path))


def form_review(application, draft, selected_essay):
    """Report only labels and fingerprints. Never return private input values."""
    result = {"status": "needs_review", "issues": [], "manual": [], "inputs": {}}
    if draft is None:
        result["status"] = "not_selected"
        return result
    try:
        text = draft.read_text(encoding="utf-8-sig")
        # Show the version pair even when a legacy draft has no machine-readable inventory.
        pair = None
        essay_link = re.search(r"(?m)^(?:- )?채택 자소서:", text)
        if essay_link:
            linked = local_link(text, "채택 자소서", draft, application, "02_작성중")
            essay = selected_essay()
            pair = {"linked": linked.name, "selected": essay.name if essay else None}
            result["essay_pair"] = pair
            if linked.is_file() and linked.samefile(draft):
                result["issues"].append("지원서와 자소서는 각각의 채택본을 연결하세요.")
            elif essay is None or not linked.is_file() or not linked.samefile(essay):
                result["issues"].append("지원서의 자소서 링크와 현재 채택본이 다릅니다.")
            else:
                result["inputs"]["essay"] = file_digest(essay)
        schema = local_link(text, "공식 구조", draft, application, "01_공고_JD")
        raw = schema.read_bytes()
        structure = "\n".join(raw.decode("utf-8-sig").splitlines())
        result["inputs"]["structure"] = hashlib.sha256(raw).hexdigest()
        if setting(structure, "구조 확인") != "완료":
            result["issues"].append("공식 구조 확인 대기")
        has_essay = setting(structure, "자소서 문항")
        if has_essay == "있음" and pair is None:
            result["issues"].append("공식 양식에 필요한 채택 자소서 링크를 확인하세요.")
        elif has_essay not in {"있음", "없음"}:
            raise FormError("공식 구조의 자소서 문항 유무를 확인하세요.")
        elif has_essay == "없음" and pair:
            result["issues"].append("자소서가 없는 양식에 자소서가 연결돼 있습니다.")
        fields = field_table(structure, "공식 필드", SCHEMA_COLUMNS)
        plan = field_table(text, "입력 계획", PLAN_COLUMNS)
        if not fields and has_essay == "없음":
            raise FormError("공식 필드 목록이 비어 있습니다.")
        check_fields(fields, plan, draft, result)
    except FormError as exc:
        result["issues"].append(str(exc))
    except (OSError, ValueError, RuntimeError):
        result["issues"].append("연결된 공식 구조·채택 자소서·첨부 파일을 다시 확인하세요.")
    if not result["issues"]:
        result["status"] = "awaiting_user" if result["manual"] else "ready"
    return result
