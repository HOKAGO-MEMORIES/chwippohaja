#!/usr/bin/env python3
"""Validate machine-readable pre-draft and draft-review essay checkpoints."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


CHECKPOINT = re.compile(
    r"<!--\s*chwippohaja:essay-checkpoint:start\s*-->\s*"
    r"```json\s*(\{.*?\})\s*```\s*"
    r"<!--\s*chwippohaja:essay-checkpoint:end\s*-->",
    re.DOTALL,
)
PRE_DRAFT_STATUSES = {"ready_full", "ready_partial", "blocked"}
DRAFT_REVIEW_STATUSES = {
    "valid_draft",
    "partial_draft",
    "needs_revision",
    "blocked",
    "final_candidate",
}
MATERIAL_FITS = {"direct", "conditional_resolved", "unsuitable", "missing"}
ACTIONS = {"write", "defer"}
ANSWER_STATUSES = {"valid", "deferred", "needs_revision"}
REQUIRED_CONTENT_CHECKS = (
    "all_subquestions_answered",
    "question_type_fit_verified",
    "facts_verified",
    "role_verified",
    "material_fit_verified",
    "judgment_action_result_connected",
    "reader_effect_clear",
)
REQUIRED_STYLE_CHECKS = (
    "validator_run",
    "structural_passed",
    "candidates_reviewed",
    "character_count_checked",
)
REQUIRED_REVISION_CHECKS = (
    "all_identified_issues_reviewed",
)


def configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8")


def nonempty_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(item, str) and item.strip() for item in value
    )


def string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_explanation(value: Any, experience: bool, label: str) -> list[str]:
    """Check that a concise explanation was recorded, not that it is persuasive."""
    keys = ["direct_answer"]
    if experience:
        keys.extend(("context", "judgment_action", "outcome"))
    if not isinstance(value, dict):
        return [f"{label}: 문항에 대한 설명 객체가 필요합니다."]
    return [f"{label}.{key}: 구체적인 설명이 필요합니다."
            for key in keys if not nonempty_string(value.get(key))]


def validate_reader_review(question: dict[str, Any]) -> list[str]:
    identifier = question.get("id", "?")
    review = question.get("reader_review")
    if not isinstance(review, dict):
        return [f"{identifier}: reader_review가 필요합니다. 체크박스만으로 검토를 완료할 수 없습니다."]
    errors = validate_explanation(review.get("summary"), question.get("experience_question") is True,
                                  f"{identifier}: reader_review.summary")
    if not nonempty_string(review.get("question_fit")):
        errors.append(f"{identifier}: reader_review.question_fit에 본문과 문항의 연결 근거가 필요합니다.")
    if "memorable_line" in review and not isinstance(review["memorable_line"], str):
        errors.append(f"{identifier}: reader_review.memorable_line은 본문에서 옮긴 문장이어야 합니다.")
    choices = review.get("choices", [])
    if not isinstance(choices, list):
        errors.append(f"{identifier}: reader_review.choices는 배열이어야 합니다.")
    else:
        for index, choice in enumerate(choices):
            if (not isinstance(choice, dict) or choice.get("decision") not in ("keep", "apply")
                    or not all(nonempty_string(choice.get(key)) and any(c.isalnum() for c in choice[key])
                               for key in ("suggestion", "reason", "recheck_quote"))):
                errors.append(f"{identifier}: choices[{index}]에 suggestion, decision(keep/apply), "
                              "reason, recheck_quote가 필요합니다.")
    issues = review.get("issues")
    if not isinstance(issues, list):
        return errors + [f"{identifier}: reader_review.issues는 배열이어야 합니다."]
    ids = []
    for issue in issues:
        if not isinstance(issue, dict) or any(
            not nonempty_string(issue.get(key)) for key in ("id", "quote", "problem")
        ):
            errors.append(f"{identifier}: 독해 이슈에는 id, 실제 구절 quote와 problem이 필요합니다.")
            continue
        ids.append(issue["id"])
        if issue.get("status") == "resolved":
            if not nonempty_string(issue.get("resolution")):
                errors.append(f"{identifier}: 해결한 독해 이슈에는 실제 수정과 재검토 결과 resolution이 필요합니다.")
        elif issue.get("status") == "open":
            errors.append(f"{identifier}: 미해결 독해 이슈가 있는 답변은 valid가 될 수 없습니다.")
        else:
            errors.append(f"{identifier}: 독해 이슈 status는 open 또는 resolved여야 합니다.")
    if len(ids) != len(set(ids)):
        errors.append(f"{identifier}: 독해 이슈 id가 중복되었습니다.")
    return errors


def load_checkpoint(source: str) -> dict[str, Any]:
    matches = CHECKPOINT.findall(source)
    if len(matches) != 1:
        raise ValueError(
            "essay checkpoint 블록이 정확히 1개 필요합니다: "
            "chwippohaja:essay-checkpoint:start/end"
        )
    try:
        checkpoint = json.loads(matches[0])
    except json.JSONDecodeError as exc:
        raise ValueError(f"essay checkpoint JSON이 올바르지 않습니다: {exc}") from exc
    if not isinstance(checkpoint, dict):
        raise ValueError("essay checkpoint는 JSON 객체여야 합니다.")
    return checkpoint


def validate_common(checkpoint: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if "reader_rubric_required" in checkpoint and type(checkpoint["reader_rubric_required"]) is not bool:
        errors.append("reader_rubric_required는 boolean이어야 합니다.")
    if type(checkpoint.get("schema_version")) is not int or checkpoint["schema_version"] not in (1, 2, 3):
        errors.append("schema_version은 1, 2 또는 3이어야 합니다.")
    questions = checkpoint.get("questions")
    if not isinstance(questions, list) or not questions:
        errors.append("questions는 비어 있지 않은 배열이어야 합니다.")
        return errors
    identifiers: list[str] = []
    for index, question in enumerate(questions, start=1):
        if not isinstance(question, dict):
            errors.append(f"questions[{index}]는 객체여야 합니다.")
            continue
        identifier = question.get("id")
        if not isinstance(identifier, str) or not identifier.strip():
            errors.append(f"questions[{index}].id가 필요합니다.")
        else:
            identifiers.append(identifier)
    if len(identifiers) != len(set(identifiers)):
        errors.append("question id가 중복되었습니다.")
    return errors


def selection_errors(plan: dict) -> list[str]:
    """Check the material decision separately from selection of details within it."""
    errors = []
    if plan.get("reader_rubric_required") is not True:
        errors.append("새 설계에는 reader_rubric_required가 필요합니다.")
    sources = plan.get("sources")
    if not isinstance(sources, dict):
        return ["설계의 sources에 실제 출처와 원문 발췌를 연결하세요."]
    for name, ref in sources.items():
        if (not nonempty_string(name) or not isinstance(ref, dict)
                or not all(nonempty_string(ref.get(key)) for key in ("file", "quote"))):
            errors.append("sources에는 출처별 file과 quote가 필요합니다.")
    for q in plan["questions"]:
        if not isinstance(q, dict):
            continue
        label = str(q.get("id", "?"))
        if not nonempty_string(q.get("prompt")):
            errors.append(f"{label}: 문항 원문(prompt)이 필요합니다.")
        if q.get("action") != "write":
            continue
        links = q.get("evidence_map")
        evidence = {x["source"] for x in links if isinstance(x, dict)
                    and isinstance(x.get("source"), str)} if isinstance(links, list) else set()
        if not evidence.issubset(sources):
            errors.append(f"{label}: 근거에 사용한 원본을 sources에 등록하세요.")
        if not q.get("experience_question") and "selection" not in q:
            continue
        selection = q.get("selection")
        if not isinstance(selection, dict) or not nonempty_string(selection.get("reason")):
            errors.append(f"{label}: 경험 선택의 이유(selection.reason)가 필요합니다.")
            continue
        mode = selection.get("mode")
        items = selection.get("candidates")
        if mode not in ("compare", "single", "fixed", "retain"):
            errors.append(f"{label}: selection.mode를 확인하세요.")
        if (not isinstance(items, list) or not items
                or (mode == "compare" and len(items) < 2)
                or (mode != "compare" and len(items) != 1)):
            errors.append(f"{label}: 비교할 서로 다른 사건 또는 단일 선택의 근거가 필요합니다.")
            continue
        if mode in ("compare", "single") and not nonempty_string(selection.get("recent")):
            errors.append(f"{label}: 최근 사용 및 이번 묶음의 중복 판단을 recent에 적으세요.")
        seen = set()
        seen_sources = set()
        for item in items:
            if (not isinstance(item, dict) or not nonempty_string(item.get("event"))
                    or not nonempty_string(item.get("source")) or item["source"] not in sources):
                errors.append(f"{label}: 후보별 event와 등록된 source가 필요합니다.")
                continue
            name = "".join(item["event"].casefold().split())
            if name in seen or item["source"] in seen_sources:
                errors.append(f"{label}: 다른 사건과 그 사건의 원문 대목을 각각 연결하세요.")
            seen.add(name)
            seen_sources.add(item["source"])
        if not isinstance(items[0], dict) or not isinstance(items[0].get("source"), str) or items[0]["source"] not in evidence:
            errors.append(f"{label}: 채택한 첫 사건을 evidence_map에 연결하세요.")
    return errors



def validate_pre_draft(checkpoint: dict[str, Any]) -> list[str]:
    errors = validate_common(checkpoint)
    if not isinstance(checkpoint.get("questions"), list):
        return errors
    if checkpoint.get("schema_version") == 3:
        errors.extend(selection_errors(checkpoint))
    if checkpoint.get("phase") != "pre_draft":
        errors.append("phase는 pre_draft여야 합니다.")
    status = checkpoint.get("document_status")
    if status not in PRE_DRAFT_STATUSES:
        errors.append("pre_draft document_status가 올바르지 않습니다.")
    if checkpoint.get("schema_version") in (2, 3) and checkpoint.get("evidence_mapping_required") is not True:
        errors.append("schema_version 2 이상 작성 설계는 evidence_mapping_required가 true여야 합니다.")

    actions: list[str] = []
    for question in checkpoint.get("questions", []):
        if not isinstance(question, dict):
            continue
        identifier = question.get("id", "?")
        question_type = question.get("question_type")
        if not isinstance(question_type, str) or not question_type.strip():
            errors.append(f"{identifier}: question_type이 필요합니다.")
        if not nonempty_list(question.get("subquestions")):
            errors.append(f"{identifier}: subquestions에 한 개 이상의 하위 질문이 필요합니다.")
        if not isinstance(question.get("experience_question"), bool):
            errors.append(f"{identifier}: experience_question은 boolean이어야 합니다.")
        if not isinstance(question.get("reflection_required"), bool):
            errors.append(f"{identifier}: reflection_required는 boolean이어야 합니다.")
        fit = question.get("material_fit")
        if fit not in MATERIAL_FITS:
            errors.append(f"{identifier}: material_fit이 올바르지 않습니다.")
        fit_reason = question.get("material_fit_reason")
        if not isinstance(fit_reason, str) or not fit_reason.strip():
            errors.append(f"{identifier}: material_fit_reason이 필요합니다.")
        action = question.get("action")
        if action not in ACTIONS:
            errors.append(f"{identifier}: action은 write 또는 defer여야 합니다.")
            continue
        actions.append(action)
        evidence = question.get("evidence")
        missing = question.get("missing_information")
        if not string_list(missing):
            errors.append(f"{identifier}: missing_information은 문자열 배열이어야 합니다.")
            missing = []
        if action == "write":
            if "writing_requirements" in question:
                requirements = question["writing_requirements"]
                if (not isinstance(requirements, dict)
                        or set(requirements) - {"application_exception", "result_only_quote"} != {
                            "nominal_heading_required", "company_application_required", "basis"}
                        or type(requirements["nominal_heading_required"]) is not bool
                        or type(requirements["company_application_required"]) is not bool
                        or not nonempty_string(requirements["basis"])):
                    errors.append(f"{identifier}: writing_requirements에 두 필수 여부와 결정 근거(basis)가 필요합니다.")
                elif "application_exception" in requirements:
                    exception = requirements["application_exception"]
                    if (requirements["company_application_required"]
                            or not isinstance(exception, dict) or set(exception) != {"source", "quote"}
                            or not all(nonempty_string(value) and any(c.isalnum() for c in value)
                                       for value in exception.values())):
                        errors.append(f"{identifier}: application_exception은 활용 생략 시 제한 출처(source)와 원문(quote)이 필요합니다.")
            if checkpoint.get("schema_version") in (2, 3):
                errors.extend(validate_explanation(question.get("writing_brief"),
                              question.get("experience_question") is True, f"{identifier}: writing_brief"))
                if not nonempty_list(question.get("detail_selection")):
                    errors.append(f"{identifier}: detail_selection에 본문에 남기거나 덜어낼 정보와 이유가 필요합니다.")
            if fit not in {"direct", "conditional_resolved"}:
                errors.append(f"{identifier}: 부적합하거나 근거 없는 소재로 write할 수 없습니다.")
            if not nonempty_list(evidence):
                errors.append(f"{identifier}: write에는 직접 근거가 필요합니다.")
            if missing:
                errors.append(f"{identifier}: 미확정 정보가 있으면 write할 수 없습니다.")
            if checkpoint.get("evidence_mapping_required"):
                mapping = question.get("evidence_map")
                if not isinstance(mapping, list) or not mapping:
                    errors.append(f"{identifier}: 하위 질문별 evidence_map이 필요합니다.")
                else:
                    mapped = []
                    for item in mapping:
                        if not isinstance(item, dict) or any(
                            not isinstance(item.get(key), str) or not item[key].strip()
                            for key in ("subquestion", "source", "claim")
                        ):
                            errors.append(f"{identifier}: 근거 연결에는 하위 질문, 출처 위치와 확인된 주장이 필요합니다.")
                            continue
                        mapped.append(item["subquestion"])
                    if set(mapped) != set(question.get("subquestions", [])):
                        errors.append(f"{identifier}: 모든 하위 질문에 근거를 연결해야 합니다.")
        if action == "defer":
            if fit not in {"unsuitable", "missing"}:
                errors.append(f"{identifier}: 적합한 소재를 근거 없이 defer할 수 없습니다.")
            if not nonempty_list(missing):
                errors.append(f"{identifier}: defer에는 필요한 추가 정보가 있어야 합니다.")
            if not nonempty_list(question.get("follow_up_questions")):
                errors.append(f"{identifier}: defer에는 사용자 확인 질문이 필요합니다.")

    expected = None
    if actions and all(action == "write" for action in actions):
        expected = "ready_full"
    elif actions and all(action == "defer" for action in actions):
        expected = "blocked"
    elif actions:
        expected = "ready_partial"
    if expected and status != expected:
        errors.append(f"document_status는 질문별 action에 따라 {expected}여야 합니다.")
    if status == "blocked":
        errors.append("모든 문항이 보류되어 초안 작성 단계로 진행할 수 없습니다.")
    return errors


def validate_draft_review(checkpoint: dict[str, Any]) -> list[str]:
    errors = validate_common(checkpoint)
    if not isinstance(checkpoint.get("questions"), list):
        return errors
    if checkpoint.get("schema_version") == 3 and checkpoint.get("reader_rubric_required") is not True:
        errors.append("새 작성본에는 reader_rubric_required가 필요합니다.")
    if checkpoint.get("phase") != "draft_review":
        errors.append("phase는 draft_review여야 합니다.")
    status = checkpoint.get("document_status")
    if status not in DRAFT_REVIEW_STATUSES:
        errors.append("draft_review document_status가 올바르지 않습니다.")

    answer_statuses: list[str] = []
    for question in checkpoint.get("questions", []):
        if not isinstance(question, dict):
            continue
        identifier = question.get("id", "?")
        answer_status = question.get("answer_status")
        if answer_status not in ANSWER_STATUSES:
            errors.append(f"{identifier}: answer_status가 올바르지 않습니다.")
            continue
        answer_statuses.append(answer_status)
        fatal = question.get("fatal_issues")
        recommended = question.get("recommended_issues")
        if not string_list(fatal):
            errors.append(f"{identifier}: fatal_issues는 문자열 배열이어야 합니다.")
            fatal = []
        if not string_list(recommended):
            errors.append(f"{identifier}: recommended_issues는 문자열 배열이어야 합니다.")
        elif status == "final_candidate" and recommended:
            errors.append(f"{identifier}: 최종 후보에는 미해결 권장 이슈가 남아 있으면 안 됩니다.")
        if not isinstance(question.get("experience_question"), bool):
            errors.append(f"{identifier}: experience_question은 boolean이어야 합니다.")
        if not isinstance(question.get("reflection_required"), bool):
            errors.append(f"{identifier}: reflection_required는 boolean이어야 합니다.")

        if answer_status == "valid":
            if question.get("missing_information", []) != []:
                errors.append(f"{identifier}: valid 문항의 missing_information은 비어 있어야 합니다. 미확정 필수 사실을 확인하거나 문항을 보류하세요.")
            if checkpoint.get("schema_version") in (2, 3):
                errors.extend(validate_reader_review(question))
                links = question.get("answer_evidence")
                if not isinstance(links, list) or not links or any(
                    not isinstance(link, dict) or any(not nonempty_string(link.get(key))
                                                      for key in ("source", "quote"))
                    for link in links
                ):
                    errors.append(f"{identifier}: answer_evidence에 실제 본문 구절과 출처가 필요합니다.")
            if question.get("answer_present") is not True:
                errors.append(f"{identifier}: valid 문항에는 답변 본문이 있어야 합니다.")
            if fatal:
                errors.append(f"{identifier}: 치명 이슈가 있는 답변을 valid로 판정할 수 없습니다.")
            checks = question.get("content_checks")
            if not isinstance(checks, dict):
                errors.append(f"{identifier}: valid 답변에는 content_checks가 필요합니다.")
                continue
            for name in REQUIRED_CONTENT_CHECKS:
                if checks.get(name) is not True:
                    errors.append(f"{identifier}: {name} 검증을 통과해야 합니다.")
            if question.get("reflection_required") is True and checks.get(
                "reflection_requirement_met"
            ) is not True:
                errors.append(f"{identifier}: 문항이 요구한 성찰에 답해야 합니다.")
            if status == "final_candidate" and question.get("experience_question") is True:
                if checks.get("experience_meaning_present") is not True:
                    errors.append(f"{identifier}: 최종 후보에는 경험의 구체적인 의미가 필요합니다.")

        if answer_status == "deferred":
            if question.get("answer_present") is not False:
                errors.append(f"{identifier}: deferred 문항에는 답변 본문을 만들지 않습니다.")
            if not nonempty_list(question.get("missing_information")):
                errors.append(f"{identifier}: deferred 문항에는 필요한 추가 정보가 있어야 합니다.")
            if not nonempty_list(question.get("follow_up_questions")):
                errors.append(f"{identifier}: deferred 문항에는 사용자 확인 질문이 필요합니다.")

        if answer_status == "needs_revision" and not fatal:
            errors.append(f"{identifier}: needs_revision에는 수정할 치명 이슈가 있어야 합니다.")

    expected = None
    if answer_statuses and all(item == "valid" for item in answer_statuses):
        expected = {"valid_draft", "final_candidate"}
    elif "needs_revision" in answer_statuses:
        expected = {"needs_revision"}
    elif answer_statuses and all(item == "deferred" for item in answer_statuses):
        expected = {"blocked"}
    elif answer_statuses:
        expected = {"partial_draft"}
    if expected and status not in expected:
        expected_text = " 또는 ".join(sorted(expected))
        errors.append(f"document_status는 질문별 answer_status에 따라 {expected_text}여야 합니다.")

    if status == "needs_revision":
        errors.append("치명 이슈를 수정하고 다시 검사해야 합니다.")
    if status == "blocked":
        errors.append("작성된 유효 답변이 없어 번호가 붙은 초안으로 저장할 수 없습니다.")

    if status in {"valid_draft", "partial_draft", "final_candidate"}:
        style_review = checkpoint.get("style_review")
        if not isinstance(style_review, dict):
            errors.append("저장 가능한 초안에는 style_review가 필요합니다.")
        else:
            for name in REQUIRED_STYLE_CHECKS:
                if style_review.get(name) is not True:
                    errors.append(f"style_review.{name}가 true여야 합니다.")

        revision = checkpoint.get("revision")
        if not isinstance(revision, dict):
            errors.append("저장 가능한 초안에는 revision 기록이 필요합니다.")
        else:
            previous_version = revision.get("previous_version")
            if previous_version is not None and (
                not isinstance(previous_version, str) or not previous_version.strip()
            ):
                errors.append("revision.previous_version은 null 또는 비어 있지 않은 문자열이어야 합니다.")
            if not isinstance(revision.get("purpose"), str) or not revision["purpose"].strip():
                errors.append("revision.purpose가 필요합니다.")
            if not string_list(revision.get("issue_ids")):
                errors.append("revision.issue_ids는 문자열 배열이어야 합니다.")
            if not nonempty_list(revision.get("changes")):
                errors.append("revision.changes에 한 개 이상의 실제 변경 사항이 필요합니다.")
            if not string_list(revision.get("resolved_issues")):
                errors.append("revision.resolved_issues는 문자열 배열이어야 합니다.")
            if not string_list(revision.get("remaining_issues")):
                errors.append("revision.remaining_issues는 문자열 배열이어야 합니다.")
            remaining_fatal = revision.get("remaining_fatal_issues")
            if not string_list(remaining_fatal):
                errors.append("revision.remaining_fatal_issues는 문자열 배열이어야 합니다.")
            elif remaining_fatal:
                errors.append("저장 가능한 초안에는 미해결 치명 이슈가 남아 있으면 안 됩니다.")
            if not isinstance(revision.get("character_count_impact"), str) or not revision[
                "character_count_impact"
            ].strip():
                errors.append("revision.character_count_impact가 필요합니다.")
            for name in REQUIRED_REVISION_CHECKS:
                if revision.get(name) is not True:
                    errors.append(f"revision.{name}가 true여야 합니다.")
            if checkpoint.get("schema_version") in (2, 3):
                for question in checkpoint["questions"]:
                    if not isinstance(question, dict):
                        continue
                    review = question.get("reader_review")
                    issues = review.get("issues") if isinstance(review, dict) else None
                    if not isinstance(issues, list):
                        continue
                    for issue in issues:
                        if not isinstance(issue, dict) or issue.get("status") != "resolved":
                            continue
                        for field in ("issue_ids", "resolved_issues"):
                            values = revision.get(field)
                            if not string_list(values) or issue.get("id") not in values:
                                errors.append(f"독해 이슈 {issue.get('id')}: revision.{field}에 연결해야 합니다.")
    return errors


def answer_scope(question: dict[str, Any], *, legacy: bool = False) -> str | None:
    """Use the declared tasks, including compound prompts, never keywords in the prose."""
    evidence = question.get("prompt_evidence")
    if not legacy and isinstance(evidence, dict):
        scopes = [v.get("scope") for v in evidence.values() if isinstance(v, dict)]
        for code in ("application", "fit", "personal"):
            if code in scopes:
                return code
    # Older task labels sometimes end in a parenthetical list of examples.
    labels = {"".join(re.sub(r"\([^()]*\)\s*$", "", label).split())
              for label in [question["question_type"], *question["subquestions"]]}
    if "직무활용" in labels or (not legacy and labels & {"입사후활용", "입사후기여", "입사후활용·기여"}):
        return "application"
    if labels & {"직무강점", "직무관련강점", "직무강점및관련경험"}:
        return "fit"
    if legacy:
        return None
    if labels & {"직무적합성", "직무전문성", "직무적합성·전문성"}:
        return "fit"
    if labels & {"개인강점", "개인경쟁력", "차별화된경쟁력", "개인강점·경쟁력", "개인경쟁력·강점"}:
        return "personal"
    return None


# Only screen the quoted instructions. Do not score keywords in the essay.
_WORK = re.compile(
    r"직무|직종|직군|업무|직책|분야|실무|역할|적합|전문성|직업|사업|직원|조직|구성원|회사|기업|당사|귀사|기관|공사|은행|협회|"
    r"입사|입행|입직|일자리|커리어|인재상|직장|채용|직렬|직위|부서|포지션|우리원|우리사|지원동기|지원이유|지원한|"
    r"job|role|position|work|company|qualifications?|suitable", re.I)
_FUTURE = re.compile(
    r"입사|입행|입직|합류|채용후|임용|하고싶|싶은|기여|활용|적용|발휘|성장|포부|목표|계획|이루|장래|미래|앞으로|향후|"
    r"contribut|future|goals?|would|will|joining", re.I)


def _scope_label(label):
    return answer_scope({"question_type": label, "subquestions": []})


def _instruction(plan, row):
    source = row.get("source")
    ref = plan["sources"].get(source) if isinstance(source, str) else None
    return bool(ref and ref["file"].startswith(("01_공고_JD/", "03_검토기록/"))
                and row["quote"].strip() in ref["quote"])


def prompt_errors(plan, q):
    """Ground each required task before trusting editor-supplied labels."""
    qid = q["id"]
    prompt = q["prompt"]
    req = q["writing_requirements"]
    rows = q.get("prompt_evidence")
    errors = []
    exception = req.get("application_exception")
    if exception and exception["quote"].strip() not in prompt and not _instruction(plan, exception):
        errors.append(f"{qid}: 업무 연결 예외의 실제 문항 구절 또는 별도 지시를 연결하세요.")
    if not isinstance(rows, dict) or set(rows) != set(q["subquestions"]):
        errors.append(f"{qid}: prompt_evidence에 실제 하위 질문마다 원문 인용과 범위를 연결하세요.")
        rows = {}
    scopes = set()
    for task, row in rows.items():
        if not isinstance(row, dict) or not nonempty_string(row.get("quote")) or not any(
                c.isalnum() for c in row["quote"]):
            errors.append(f"{qid} {task}: 실제 요구 구절(quote)이 필요합니다.")
            continue
        quote = row["quote"].strip()
        scope = row.get("scope")
        if scope not in ("personal", "fit", "application", "other"):
            errors.append(f"{qid} {task}: 요구 범위(scope)를 확인하세요.")
            continue
        if "source" in row:
            # An explicit user/enterprise instruction may supplement the prompt.
            if not _instruction(plan, row):
                errors.append(f"{qid} {task}: 추가 지시의 출처와 실제 지시 원문을 연결하세요.")
                continue
        elif quote not in prompt:
            errors.append(f"{qid} {task}: 인용이 해당 문항 원문과 다릅니다.")
            continue
        if _scope_label(task) not in (None, scope):
            errors.append(f"{qid} {task}: 하위 질문의 분류와 인용한 요구 범위가 다릅니다.")
        compact = "".join(quote.split())
        if scope == "fit" and not _WORK.search(compact):
            errors.append(f"{qid} {task}: 직무나 업무와의 관련성을 요구한 원문 구절을 확인하세요.")
        if scope == "application" and not _FUTURE.search(compact):
            errors.append(f"{qid} {task}: 입사 후 활용·기여를 직접 요구한 구절을 확인하세요.")
        scopes.add(scope)

    if "result_only_quote" in req:
        limit = req["result_only_quote"]
        if (not nonempty_string(limit) or not any(c.isalnum() for c in limit) or limit not in prompt
                or not q.get("experience_question") or q.get("reflection_required")
                or req["company_application_required"] or scopes != {"other"}):
            errors.append(f"{qid}: result_only_quote는 성찰·강점·업무 연결 없이 결과 자체를 묻는 경험 문항의 실제 구절이어야 합니다.")
    if rows and all(isinstance(row, dict) and "source" in row for row in rows.values()):
        errors.append(f"{qid}: 문항 자체에서 요구한 내용도 직접 인용하세요.")
    label = _scope_label(q["question_type"])
    if label in ("fit", "application") and label not in scopes and not (
            label == "fit" and "application" in scopes):
        errors.append(f"{qid}: {q['question_type']} 분류를 뒷받침하는 문항 요구가 없습니다.")
    if req["company_application_required"] and not scopes.intersection({"personal", "fit", "application"}):
        errors.append(f"{qid}: 개인 강점이나 일반 문항에 업무 연결을 필수로 지정할 원문 근거가 없습니다.")
    return errors


def writing_plan_errors(plan: dict[str, Any], *, legacy_scope: bool = False, archived: bool = False) -> list[str]:
    """Check declared task labels, never infer the task from free-form prose."""
    errors = []
    if plan.get("schema_version") not in (2, 3):
        return errors
    for question in plan["questions"]:
        if question["action"] != "write":
            continue
        identifier = question["id"]
        requirements = question.get("writing_requirements")
        if requirements is None:
            errors.append(f"{identifier}: 작성 설계에 writing_requirements가 필요합니다.")
            continue
        if plan["schema_version"] == 3 and not (archived or legacy_scope):
            errors.extend(prompt_errors(plan, question))
        scope = answer_scope(question, legacy=legacy_scope)
        exception = "application_exception" in requirements
        if exception and scope != "fit":
            errors.append(f"{identifier}: application_exception은 직무 적합성 문항에서 업무 연결을 제한할 때만 씁니다.")
        if requirements["company_application_required"]:
            if scope == "personal":
                errors.append(f"{identifier}: 개인 강점만 묻는 문항은 company_application_required를 false로 두세요. "
                              "직무 적합성이나 직무 활용도 요구하면 해당 하위 질문을 기록하세요.")
            continue
        if scope == "application":
            errors.append(f"{identifier}: 직무 활용 요구는 company_application_required를 true로 두세요.")
        elif scope == "fit" and not exception:
            errors.append(f"{identifier}: 직무 적합성은 경험과 업무의 연결이 필요합니다. 입사 후 계획은 선택입니다. "
                          "범위 제한이 있으면 application_exception에 출처와 원문을 기록하세요.")
    return errors


def validate(checkpoint: dict[str, Any], *, for_writing: bool = False, legacy_scope: bool = False,
             archived: bool = False) -> list[str]:
    common_errors = validate_common(checkpoint)
    if common_errors:
        return common_errors
    phase = checkpoint.get("phase")
    if phase == "pre_draft":
        errors = validate_pre_draft(checkpoint)
        if for_writing and not errors:
            errors.extend(writing_plan_errors(checkpoint, legacy_scope=legacy_scope, archived=archived))
        return errors
    if phase == "draft_review":
        return validate_draft_review(checkpoint)
    return ["phase는 pre_draft 또는 draft_review여야 합니다."]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="JSON 형식으로 출력")
    parser.add_argument("file", type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = parse_args(argv)
    try:
        checkpoint = load_checkpoint(args.file.read_text(encoding="utf-8"))
        errors = validate(checkpoint, for_writing=True)
    except (OSError, UnicodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    result = {
        "file": str(args.file),
        "phase": checkpoint.get("phase"),
        "document_status": checkpoint.get("document_status"),
        "questions": len(checkpoint.get("questions", [])),
        "valid": not errors,
        "errors": errors,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"phase={result['phase']} status={result['document_status']} "
            f"questions={result['questions']} valid={str(result['valid']).lower()}"
        )
        for error in errors:
            print(f"error: {error}")
    return 0 if not errors else 2


if __name__ == "__main__":
    sys.exit(main())
