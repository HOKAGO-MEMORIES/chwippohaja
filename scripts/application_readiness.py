"""Check a company's saved field plan against its official field inventory."""

from datetime import datetime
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


def mail_files(text, column):
    rows = field_table(text, "발송 파일", ("순번", column))
    files = {number: value for number, value in rows}
    if (not files or list(files) != [str(i + 1) for i in range(len(rows))]
            or not all(known(v) for v in files.values())):
        raise FormError("발송 파일의 순번과 빈칸을 확인하세요.")
    return files


def internal_file(path, application, draft, rule):
    """Reject working records even when the company leaves the filename open."""
    parts = [unicodedata.normalize("NFC", p) for p in path.relative_to(application.resolve()).parts]
    name = parts[-1].casefold()
    if (parts[0] in {"01_공고_JD", "03_검토기록"} or any(p.startswith(".") for p in parts)
            or path.samefile(draft) or name.startswith("~$") or name.endswith((".검증.json", ".tmp"))
            or name in {"자소서_규칙.json", "inventory.json"}):
        return True
    # An explicitly requested Markdown or JSON deliverable can be legitimate.
    if rule == "자유" and path.suffix.casefold() in {".md", ".markdown", ".json", ".jsonl"}:
        return True
    with path.open("rb") as stream:
        head = stream.read(65536)
    if b"\x00" in head:
        return False
    content = head.decode("utf-8-sig", errors="ignore")
    return ("chwippohaja:essay-checkpoint:start" in content
            or re.search(r"(?m)^## (?:공식 필드|입력 계획|발송 파일)[ \t]*\r?$", content) is not None
            or all(key in content for key in ('"snapshot"', '"rounds"', '"draft"')))


def check_mail(structure, text, application, draft, result):
    """Check the selected outgoing package, separately from its source evidence. Never send."""
    channel = re.compile(r"^(?:- )?제출 방식:[ \t]*(.*)$", re.M)
    methods = [m.strip().casefold() for doc in (structure, text) for m in channel.findall(doc)]
    mail = {"이메일", "메일", "email", "e-mail"}
    if not (mail & set(methods)
            or re.search(r"(?m)^## 발송 파일[ \t]*$", structure + "\n" + text)):
        return  # Non-mail and older records need no extra fields.
    for doc in (structure, text):
        if setting(doc, "제출 방식").casefold() not in mail:
            raise FormError("공식 구조와 작성본의 이메일 제출 방식을 대조하세요.")

    date = setting(text, "발송 예정일")
    try:
        if not re.fullmatch("[0-9]{8}", date):
            raise ValueError()
        datetime.strptime(date, "%Y%m%d")
    except ValueError:
        raise FormError("발송 예정일은 실제로 존재하는 YYYYMMDD 날짜여야 합니다.") from None

    def matches(rule, value):
        expected = rule.replace("{제출일}", date)
        return (known(rule) and known(value) and
                (rule == "자유" or unicodedata.normalize("NFC", expected) == unicodedata.normalize("NFC", value)))

    if not matches(setting(structure, "메일 제목 기준"), setting(text, "메일 제목")):
        result["issues"].append("메일 제목과 발송 예정일을 대조하세요.")
    names = mail_files(structure, "파일명 기준")
    files = mail_files(text, "파일 경로")
    if len(names) != len(files):
        raise FormError("발송 파일의 개수와 순번이 지정된 목록과 다릅니다.")
    sent = set()
    for number, rule in names.items():
        value = Path(files[number])
        path = (draft.parent / value).resolve()
        if (value.is_absolute() or not path.is_relative_to(application.resolve())
                or not path.is_file() or not path.stat().st_size or path in sent
                or not matches(rule, path.name) or (draft.parent / value).is_symlink()):
            raise FormError("발송 파일의 위치, 이름, 날짜, 중복, 내용 유무를 확인하세요.")
        if internal_file(path, application, draft, rule):
            raise FormError("내부 기록이나 작업용 파일은 발송할 수 없습니다. 제출용 완성 파일을 지정하세요.")
        sent.add(path)
        result["inputs"].setdefault("outgoing", []).append(file_digest(path))

    # Explicit observations, not inferred from an email address, file name or existence of a draft.
    observations = {
        "수신처 대조": {"개별 안내", "공식 양식", "사용자 지정"},
        "발신자 표시 이름": {"확인"},
        "증빙 구성": {"확인", "해당 없음"},
        "서명 시점": {"발송 전 완료", "면접 당일", "추후", "해당 없음"},
    }
    for label, accepted in observations.items():
        status = setting(text, label)
        if status == "확인 필요":
            result["manual"].append(label)
        elif status not in accepted:
            result["issues"].append(label + " 확인 근거를 점검하세요.")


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
        check_mail(structure, text, application, draft, result)
    except FormError as exc:
        result["issues"].append(str(exc))
    except (OSError, ValueError, RuntimeError):
        result["issues"].append("연결된 공식 구조·채택 자소서·첨부 파일을 다시 확인하세요.")
    if not result["issues"]:
        result["status"] = "awaiting_user" if result["manual"] else "ready"
    return result
