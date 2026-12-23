"""Question-specific submission format and counting rules, without network I/O."""

import json
from pathlib import Path
from typing import Any

if __package__:
    from .count_essay_characters import COUNT_UNITS, answer_blocks, count_blocks, measure
    from .validate_essay_style import analyze, DECLARATIVE_SUMMARY_ENDING, SUMMARY, STRUCTURAL_TOTALS
else:
    from count_essay_characters import COUNT_UNITS, answer_blocks, count_blocks, measure
    from validate_essay_style import analyze, DECLARATIVE_SUMMARY_ENDING, SUMMARY, STRUCTURAL_TOTALS


DEFAULT = {"summary": "required", "body": "prose", "unit": "characters",
           "whitespace": "include", "line_endings": "lf"}
CHOICES = {"summary": {"required", "optional", "forbidden"},
           "body": {"prose", "list", "any"},
           "unit": set(COUNT_UNITS),
           "whitespace": {"include", "exclude"},
           "line_endings": {"lf", "crlf", "remove"}}


def validate_rules(rules: Any, identifiers: list[str]) -> dict[str, Any]:
    if not isinstance(rules, dict) or set(rules) - set(identifiers):
        raise ValueError("형식 규칙은 등록된 문항 ID만 사용하는 객체여야 합니다.")
    for identifier, rule in rules.items():
        if not isinstance(rule, dict) or set(rule) - (set(DEFAULT) | {"source", "min", "max", "preserve_terms"}):
            raise ValueError(f"{identifier}: 알 수 없는 형식 규칙입니다.")
        for key in ("min", "max"):
            value = rule.get(key)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
                raise ValueError(f"{identifier}: {key}는 0 이상의 정수여야 합니다.")
        if rule.get("min") is not None and rule.get("max") is not None and rule["min"] > rule["max"]:
            raise ValueError(f"{identifier}: min이 max보다 클 수 없습니다.")
        for key, options in CHOICES.items():
            if key in rule and (not isinstance(rule[key], str) or rule[key] not in options):
                raise ValueError(f"{identifier}: {key} 규칙이 올바르지 않습니다.")
        keep = rule.get("preserve_terms", [])
        if not isinstance(keep, list) or any(not isinstance(v, str) or not v.strip() for v in keep):
            raise ValueError(f"{identifier}: preserve_terms에는 유지할 원문 구절 목록이 필요합니다.")
        if keep or any(rule.get(key, default) != default for key, default in DEFAULT.items()):
            if not isinstance(rule.get("source"), str) or not rule["source"].strip():
                raise ValueError(f"{identifier}: 기본값과 다른 규칙에는 기업 안내 또는 사용자 요청의 출처가 필요합니다.")
    return rules


def load_rules(path: Path | None, identifiers: list[str]) -> dict[str, Any]:
    return validate_rules(json.loads(path.read_text(encoding="utf-8")) if path else {}, identifiers)


def split_heading(answer: str) -> tuple[str, str]:
    """Separate the optional first-line heading from the text a reader can cite."""
    answer = answer.strip()
    first, _, rest = answer.partition("\n")
    if SUMMARY.fullmatch(first.strip()):
        return first.strip(), rest.strip()
    return "", answer


def has_answer_text(value: Any) -> bool:
    return isinstance(value, str) and any(char.isalnum() for char in value)


def check_answers(source: str, questions: list[dict], limits: list[dict],
                  rules: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    blocks = answer_blocks(source)
    valid = [q for q in questions if q.get("answer_status") == "valid"]
    if not blocks:
        errors.append("자소서: text 코드 블록이 없습니다.")
    if len(blocks) != len(valid):
        errors.append(f"valid 답변 {len(valid)}개와 실제 답변 블록 {len(blocks)}개가 다릅니다.")
    tagged = any(b["id"] is not None for b in blocks)
    if tagged:
        ids = [b["id"] for b in blocks]
        if None in ids or len(ids) != len(set(ids)) or set(ids) != {q["id"] for q in valid}:
            errors.append("답변 블록 ID는 모든 valid 문항 ID와 중복 없이 정확히 일치해야 합니다.")
        mapped = {b["id"]: b["text"] for b in blocks}
    else:
        mapped = {q["id"]: b["text"] for q, b in zip(valid, blocks)}
    limits_by_id = {item["id"]: item for item in limits}
    validate_rules(rules, list(limits_by_id))
    counts = []
    style_blocks = []
    totals: dict[str, int] = {}
    for question in valid:
        identifier = question["id"]
        if identifier not in mapped or identifier not in limits_by_id:
            continue
        body = mapped[identifier]
        _, prose = split_heading(body)
        if not has_answer_text(prose):
            errors.append(f"자소서 {identifier}번: 소제목을 제외한 답변 본문에 글자나 숫자가 필요합니다.")
        rule = {**DEFAULT, **rules.get(identifier, {})}
        style = analyze(body, plain=True, require_summary=rule["summary"] == "required")
        style_blocks.append({**style["blocks"][0], "id": identifier})
        for key, value in style["totals"].items():
            totals[key] = totals.get(key, 0) + value
        structural = dict(style["totals"])
        if rule["body"] != "prose":
            structural["outline_lines"] = 0
        if any(structural[key] for key in STRUCTURAL_TOTALS):
            errors.append(f"자소서 {identifier}번: 대괄호 요약 또는 서술식 본문 구조 검사를 통과하지 못했습니다 "
                          f"(요약 누락 {structural['missing_summaries']}, 개조식 행 {structural['outline_lines']}).")
        if question.get("nominal_heading_required") is True:
            title = style["blocks"][0]["summary"]["first_line"]
            label = title[1:-1].strip()
            if rule["summary"] == "forbidden":
                errors.append(f"{identifier}: 금지된 소제목과 명사형 소제목 요구가 충돌합니다. 문항 근거를 확인하세요.")
            elif (not SUMMARY.fullmatch(title) or not label or DECLARATIVE_SUMMARY_ENDING.search(label)
                  or label.endswith(("한다", "된다", "했다", "겠다", "었다", "았다", ".", "!", "?"))):
                errors.append(f"{identifier}: 이 문항은 명사형 대괄호 소제목이 필요합니다.")
        if rule["summary"] == "forbidden" and any(SUMMARY.fullmatch(line.strip()) for line in body.splitlines()):
            errors.append(f"자소서 {identifier}번: 기업 또는 사용자가 금지한 대괄호 소제목이 있습니다.")
        if rule["body"] == "list" and not style["totals"]["outline_lines"]:
            errors.append(f"자소서 {identifier}번: 요구된 목록 형식이 없습니다.")
        measured = measure(body, rule["unit"], rule["whitespace"], rule["line_endings"])
        row = count_blocks([body])[0]
        row.update({"block": len(counts) + 1, "id": identifier, "measured": measured,
                    "unit": rule["unit"], "whitespace": rule["whitespace"], "line_endings": rule["line_endings"]})
        counts.append(row)
        limit = limits_by_id[identifier]
        if measured < limit["min"]:
            errors.append(f"자소서 {identifier}번: {measured} {rule['unit']}로 최소 {limit['min']}보다 짧습니다.")
        if limit["max"] is not None and measured > limit["max"]:
            errors.append(f"자소서 {identifier}번: {measured} {rule['unit']}로 최대 {limit['max']}를 초과했습니다.")
    return {"errors": errors, "counts": counts, "style_totals": totals,
            "style_blocks": style_blocks, "answers": mapped}
