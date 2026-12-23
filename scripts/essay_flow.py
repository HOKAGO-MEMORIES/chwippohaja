#!/usr/bin/env python3
"""Bind one application draft to its source documents and actual reader rounds."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

if __package__:
    from . import essay_audit as audit
    from . import essay_check as checks, essay_scratch as scratch, workspace_setup as workspace
    from .application_readiness import file_digest
    from .count_essay_characters import ANSWER_BLOCK, answer_blocks
else:
    import essay_audit as audit
    import essay_check as checks
    import essay_scratch as scratch
    import workspace_setup as workspace
    from application_readiness import file_digest
    from count_essay_characters import ANSWER_BLOCK, answer_blocks


require = audit.require
compact = audit.compact
digest = audit.digest


def text(value):
    return isinstance(value, str) and bool(value.strip())


def normalize(value):
    return unicodedata.normalize("NFC", value)


def read(path):
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(obj, dict), "JSON 객체가 필요합니다.")
    return obj


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(obj, out, ensure_ascii=False, indent=2)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def location(draft):
    draft = draft.resolve()
    app = draft.parent.parent
    require(normalize(draft.parent.name) == "02_작성중" and draft.suffix == ".md"
            and (app / "01_공고_JD").is_dir(), "지원 건의 02_작성중 안에 작성본을 지정하세요.")
    folder = app / "03_검토기록"
    path = folder / (draft.name + ".검증.json")
    require(folder.resolve().parent == app and not folder.is_symlink() and not path.is_symlink(), "검토 기록 위치를 확인하세요.")
    return app, path


def working_directory(draft, run):
    folder = scratch.ensure(draft, run)
    if "prior_traces" not in run:
        run["prior_traces"] = sorted(scratch.traces(draft.resolve().parent.parent))
    return folder


def workdir(draft, *, clean=False):
    _, path = location(draft)
    run = read(path) if path.exists() else {"draft": draft.name}
    require("seal" not in run, "완료 판본에는 진행 중인 작업이 없습니다.")
    if clean:
        scratch.remove(draft, run)
        if path.exists():
            write(path, run)
        return {"cleaned": True}
    folder = working_directory(draft, run)
    write(path, run)
    return {"workdir": str(folder)}


def local(app, filename, folders):
    file = (app / filename).resolve()
    rel = file.relative_to(app)
    require(len(rel.parts) >= 2 and normalize(rel.parts[0]) in folders and file.is_file(),
            f"파일의 위치와 존재 여부를 확인하세요. {filename}")
    return file


PERSONAL = ("material:", "knowledge:")


def personal_source(root, name):
    require(root, "개인 자료의 워크스페이스를 확인하세요.")
    if name.startswith("material:"):
        return Path(workspace.resolve_material(root, name[9:])["path"])
    base = Path(workspace.knowledge_locations(root, workspace.read_marker(root))["root"])
    target = (base / name[10:]).resolve()
    require(target.is_relative_to(base), "개인 자료 경로가 자료 루트를 벗어났습니다.")
    return target


def source_text(target, key):
    require(target.is_file() and target.suffix.lower() in (".md", ".txt", ".csv", ".json"),
            f"{key}: 읽을 수 있는 문자 자료를 지정하세요.")
    return target.read_text(encoding="utf-8-sig")


def verify_sources(app, plan, *, full=False, sealed=False):
    root = None if sealed else workspace.find_workspace(app)
    excluded = set() if sealed else workspace.essay_policy(root)[0]
    excerpts = {}
    for key, ref in plan["sources"].items():
        name = ref["file"]
        if name.startswith(PERSONAL):
            if sealed:
                # The original plan digest binds the excerpt. Compare the live Wiki separately.
                excerpts[key] = ref["quote"]
                continue
            target = personal_source(root, name)
        else:
            target = local(app, name, {"01_공고_JD", "03_검토기록"})
        require(target.resolve() not in excluded,
                f"{key}: 과거 기록 대조용 문서는 새 자소서의 근거에서 제외하세요.")
        content = source_text(target, key)
        require(compact(ref["quote"]) in compact(content),
                f"{key}: 원본에서 발췌를 다시 확인하세요.")
        excerpts[key] = content if full else audit.excerpt(target, content, ref["quote"])
    return excerpts


def material_changes(app, plan, data, run):
    """Compare the two kinds of original quotations. Return only IDs, never personal text."""
    quotes = {k: {ref["quote"]} for k, ref in plan["sources"].items()
              if ref["file"].startswith(PERSONAL)}
    questions = {key: [] for key in quotes}
    reviewed = run["fact_reviews"][-1]["review"]["results"] if run.get("fact_reviews") else {}
    for q in data["questions"]:
        qid = q["id"]
        for i, link in enumerate(q.get("answer_evidence", []), 1):
            key = link["source"]
            if key in quotes:
                if qid not in questions[key]:
                    questions[key].append(qid)
                if reviewed:
                    quotes[key].add(reviewed[qid]["checks"][str(i)]["source_quote"])
    changes = []
    for key, passages in quotes.items():
        try:
            root = workspace.find_workspace(app)
            target = personal_source(root, plan["sources"][key]["file"])
            live = compact(source_text(target, key))
            if all(compact(s) in live for s in passages):
                continue
            status = "quote_changed"
        except (OSError, ValueError, RuntimeError):
            status = "unavailable"
        changes.append({"source": key, "questions": questions[key], "status": status})
    return changes


def rules_file(app):
    matches = [p for p in (app / "01_공고_JD").iterdir()
               if normalize(p.name) == "자소서_규칙.json"]
    require(len(matches) <= 1, "규칙 파일이 중복되었습니다.")
    return local(app, matches[0], {"01_공고_JD"}) if matches else None


def inputs(app, paths, limits, *, legacy_scope=False, archived=False, sealed=False):
    plan_path = local(app, paths["plan"], {"02_작성중", "03_검토기록"})
    prompts = local(app, paths["questions"], {"01_공고_JD"})
    previous = local(app, paths["previous"], {"02_작성중"}) if paths["previous"] else None
    plan, errors = checks.validate_checkpoint_file(plan_path, "pre_draft", for_writing=True,
                                                   legacy_scope=legacy_scope, archived=archived)
    require(not errors, " / ".join(errors))
    require(plan["schema_version"] == 3, "제출용 설계에는 버전 3이 필요합니다.")
    ids = checks.question_ids(plan)
    rule_path = rules_file(app)
    rules = checks.load_rules(rule_path, ids)
    declared = [entry["id"] for entry in limits]
    require(len(set(declared)) == len(declared) and set(declared) <= set(ids),
            "분량을 지정한 문항 ID를 확인하세요.")
    require(not (set(declared) & {v["id"] for v in checks.limits_from_rules(rules)}),
            "규칙 파일과 --limit에 같은 문항의 분량을 중복 지정했습니다.")
    options = checks.resolve_limits(plan, limits, rules)
    source = compact(prompts.read_text(encoding="utf-8-sig"))
    for q, limit in zip(plan["questions"], options):
        require(compact(q["prompt"]) in source, f"{q['id']}: 문항 원문 불일치")
        require(limit["max"] is not None or text(q.get("limit_basis")),
                f"{q['id']}: 상한 또는 상한을 확인할 수 없는 근거(limit_basis)가 필요합니다.")
        if q["action"] == "write" and q.get("selection", {}).get("mode") == "retain":
            require(previous, "기존 소재 유지에는 기준 판본이 필요합니다.")
    verify_sources(app, plan, sealed=sealed)
    files = {"plan": plan_path, "questions": prompts, "previous": previous, "rules": rule_path}
    snapshot = {k: file_digest(v) if v else None for k, v in files.items()}
    snapshot["application"] = digest([normalize(app.parent.name), normalize(app.name)])
    return snapshot, plan, options, rules


def previous_answers(path):
    if not path:
        return {}, {}
    raw = path.read_text(encoding="utf-8")
    old = {}
    if "chwippohaja:essay-checkpoint:start" in raw:
        old = {q["id"]: q for q in checks.load_checkpoint(raw)["questions"]}
    ids = [i for i, q in old.items() if q.get("answer_status") == "valid"]
    blocks = answer_blocks(raw)
    answers = {b["id"] or (ids[i] if i < len(ids) else str(i + 1)): b["text"]
               for i, b in enumerate(blocks)}
    return answers, old


def prepare(draft, plan, questions, previous=None, limits=None, reason=None):
    app, path = location(draft)
    files = {"plan": plan, "questions": questions, "previous": previous}
    paths = {k: v.resolve().relative_to(app).as_posix() if v else None for k, v in files.items()}
    require(draft.resolve() not in [f.resolve() for f in files.values() if f],
            "원본·설계·기준 판본과 다른 새 작성본을 지정하세요.")
    snapshot, data, _, _ = inputs(app, paths, limits or [])
    require(data["document_status"] == "ready_full", "부분초안은 보류 절차와 기본 검사를 사용하세요.")
    old_answers, _ = previous_answers(previous)
    for q in data["questions"]:
        if q.get("selection", {}).get("mode") == "retain":
            require(q["id"] in old_answers, f"{q['id']}: 유지할 이전 답변이 없습니다.")
    run = {"draft": draft.name, "inputs": paths, "limits": limits or [], "snapshot": snapshot,
           "rounds": [], "plans": []}
    prior = read(path) if path.exists() else {}
    if any(q.get("selection", {}).get("mode") in ("compare", "single") for q in data["questions"]):
        require(prior.get("inventory"), "자유 선택 전에 inventory로 새 자료와 최근 설계를 확인하세요.")
    run["inventory"] = prior.get("inventory")
    for key in ("scratch", "prior_traces", "fact_reviews"):
        if key in prior:
            run[key] = prior[key]
    if previous and text(reason):
        run["revalidation"] = reason
    if "inputs" in prior:
        require("seal" not in prior, "검사 완료 판본은 보존하고 새 번호를 사용하세요.")
        if all(prior[k] == run[k] for k in ("inputs", "limits", "snapshot")):
            if previous and text(reason) and not prior.get("revalidation"):
                prior["revalidation"] = reason
            folder = working_directory(draft, prior)
            write(path, prior)
            return {"prepared": True, "rounds": len(prior["rounds"]), "workdir": str(folder)}
        require(text(reason) and prior["inputs"]["previous"] == paths["previous"],
                "재설계 사유를 --reason에 적고 기준 판본을 유지하세요.")
        run["plans"] = prior["plans"] + [{"snapshot": prior["snapshot"], "reason": reason}]
        run["rounds"] = prior["rounds"]
        require(not run["rounds"] or "review" in run["rounds"][-1],
                "진행 중인 독자 의견을 먼저 보존하세요.")
    folder = working_directory(draft, run)
    write(path, run)
    return {"prepared": True, "questions": checks.question_ids(data), "workdir": str(folder)}


def archived_scope(run):
    """Only completed records from before reader disclosures use the original task labels."""
    return "seal" in run and not any("context" in entry for entry in run["rounds"])


def archive_options(run):
    """New gates apply before sealing. Unchanged receipts keep their original validation rules."""
    return {"legacy_scope": archived_scope(run), "archived": "seal" in run and "fact_reviews" not in run}


def current(draft, run):
    app, _ = location(draft)
    require("inputs" in run, "prepare로 확정된 설계를 먼저 연결하세요.")
    require(normalize(draft.name) == normalize(run["draft"]), "작성본 파일명이 다릅니다.")
    snapshot, plan, limits, rules = inputs(app, run["inputs"], run["limits"], sealed="seal" in run,
                                            **archive_options(run))
    if any(q.get("selection", {}).get("mode") in ("compare", "single") for q in plan["questions"]):
        require(run.get("inventory"), "소재 탐색 기록이 없습니다.")
    require(snapshot == run["snapshot"], "문항·설계·규칙·기준 판본이 변경됐습니다. 다시 설계하세요.")
    return plan, limits, rules


def bodies(draft, plan):
    raw = draft.read_text(encoding="utf-8")
    blocks = answer_blocks(raw)
    end = 0
    for match, question in zip(ANSWER_BLOCK.finditer(raw), plan["questions"]):
        require(compact(question["prompt"]) in compact(raw[end:match.start()]),
                f"{question['id']}: 실제 답변 앞에 문항 원문을 확인하세요.")
        end = match.end()
    require([b["id"] for b in blocks] == checks.question_ids(plan)
            and all(text(b["text"]) for b in blocks), "문항 ID와 실제 본문의 순서·누락을 확인하세요.")
    return {b["id"]: b["text"] for b in blocks}


REVIEW_VERSION = 3


def experience_prompts(plan):
    """Keep the author's classification out of the blind reader's packet."""
    return {q["id"]: q["writing_requirements"].get("result_only_quote")
            for q in plan["questions"] if q["experience_question"]}


def contextual_terms(body, groups):
    """Match a label next to its named program or project, not anywhere in the answer."""
    def literal(s):
        return r"\s*".join(re.escape(word) for word in normalize(s).split())

    # Only bridge grammatical connectors and course labels. A different noun breaks the match.
    before = (r"\s*(?:의|에서|에서는|인|은|는|이|가|로|으로|중)?\s*"
              r"(?:(?:진행한|진행했던|참여한|수행한|기업\s*연계|\d+\s*(?:기|학기|차))\s*)*")
    after = r"\s*(?:인|으로|로|에서|이었던|였던)?\s*['\"(]?\s*"
    for group in groups:
        anchor = r"(?<![A-Za-z0-9])(?:" + "|".join(map(literal, group["anchors"])) + r")(?![A-Za-z])"
        for term, replacement in group["avoid"].items():
            label = literal(term)
            if (re.search(anchor + before + label, body, re.I)
                    or re.search(label + after + anchor, body, re.I)):
                yield term, replacement


def check_terms(app, answers, rules):
    """Check editable answer text only. An exception preserves the exact expression, not a rule."""
    _, avoid, scoped = workspace.essay_policy_details(workspace.find_workspace(app))
    terms = {"‘": "'", "’": "'", **avoid}
    errors = []
    for qid, raw in answers.items():
        body = normalize(raw)
        for phrase in rules.get(qid, {}).get("preserve_terms", []):
            phrase = normalize(phrase)
            require(phrase in body, f"{qid}: preserve_terms에 본문과 다른 구절이 있습니다.")
            body = body.replace(phrase, " ")
        for term, replacement in terms.items():
            if term in body:
                errors.append(f"{qid}: {term!r} 표기를 확인하세요. 권장 표기 {replacement!r}")
        for term, replacement in contextual_terms(body, scoped):
            errors.append(f"{qid}: {term!r} 표기를 확인하세요. 권장 표기 {replacement!r}")
    require(not errors, " / ".join(errors))


def packet(draft, writer, fallback=None):
    _, path = location(draft)
    require(path.is_file(), "prepare로 원문과 설계를 먼저 연결하세요.")
    run = read(path)
    require("seal" not in run and text(writer), "작성자와 검토 가능한 판본을 확인하세요.")
    require(fallback is None or text(fallback), "--fallback에 같은 맥락으로 읽는 사유를 적으세요.")
    plan, limits, rules = current(draft, run)
    answers = bodies(draft, plan)
    check_terms(draft.resolve().parent.parent, answers, rules)
    questions = [{"id": q["id"], "prompt": q["prompt"], "answer": answers[q["id"]],
                  "format": {**{k: v for k, v in rules.get(q["id"], {}).items() if k not in {"source", "preserve_terms"}},
                             **limit}} for q, limit in zip(plan["questions"], limits)]
    rounds = run["rounds"]
    pending = bool(rounds and "review" not in rounds[-1])
    number = len(rounds) if pending else len(rounds) + 1
    version = [run["snapshot"], run["limits"], len(run["plans"])]
    payload = {"questions": questions, "packet": digest([version, questions, number, draft.name])}
    entry = {"input": payload, "writer": writer, "fallback": fallback, "plan": len(run["plans"])}
    # A completed pre-upgrade review needs one fresh read even for unchanged prose.
    if (rounds and not pending and rounds[-1]["plan"] == entry["plan"]
            and rounds[-1].get("review_version") == REVIEW_VERSION):
        last = rounds[-1]
        if last["input"]["questions"] == questions:
            require(any(r["verdict"] == "revise" for r in last["review"]["results"].values()),
                    "같은 본문의 검토가 끝났습니다. 선택 의견만 처리하고 마치세요.")
            require(len(rounds) == 1 or rounds[-2].get("review_version") != REVIEW_VERSION
                    or rounds[-2]["plan"] != entry["plan"]
                    or rounds[-2]["input"]["questions"] != questions,
                    "같은 문제와 본문이 반복됩니다. 설계·근거를 다시 보거나 쟁점을 남기세요.")
    if pending:
        prior = rounds[-1]
        require(all(prior.get(key) == value for key, value in entry.items()),
                "초독 입력과 다른 본문입니다. 먼저 기존 독자 의견을 기록하세요.")
    else:
        rounds.append(entry)
    # Preserve the original scope even if the editor starts revising the plan mid-review.
    rounds[-1]["experiences"] = experience_prompts(plan)
    folder = working_directory(draft, run)
    write(path, run)
    write(folder / f"packet{number}.json", payload)
    return payload


def reading_context(entry, review):
    """Combine the reader's disclosure with any limitation already known to the editor."""
    context = review.get("context")
    require(context in ("packet_only", "shared"),
            "독자 응답에 context를 packet_only 또는 shared로 명시하세요.")
    reason = review.get("context_reason")
    if reason is not None:
        require(context == "shared" and text(reason), "context_reason은 shared의 재독 사유만 기록하세요.")
    fallback = entry.get("fallback") or reason
    if context == "shared":
        require(text(fallback), "같은 맥락에서 읽은 이유를 독자 응답의 context_reason에 적으세요.")
    return ("shared" if text(fallback) else "packet_only"), fallback


def check_ending(qid, result, answer):
    """Require a reading of the actual ending without grading prose by keywords."""
    _, prose = checks.split_heading(answer)
    ending = result.get("ending")
    require(isinstance(ending, dict) and "finding" in ending
            and checks.has_answer_text(ending.get("effect")) and checks.has_answer_text(ending.get("quote")),
            f"{qid}: ending에 마지막 문장, 덜었을 때의 의미 차이와 지적 여부를 기록하세요.")
    tail = ending["quote"].strip()
    line = prose.strip().splitlines()[-1].strip() if prose.strip() else ""
    require(tail in (line, re.split(r"(?<=[.!?。！？])\s+", line)[-1]),
            f"{qid}: ending.quote는 해당 본문의 마지막 문장이나 마지막 줄이어야 합니다.")
    if ending["finding"] is not None:
        require(any(item["id"] == ending["finding"] for item in result["findings"]),
                f"{qid}: 결말 지적을 같은 문항의 findings에 연결하세요.")


def check_closure(question, result, experiences):
    """Separate the value of keeping the last sentence from the sufficiency of the ending."""
    qid = question["id"]
    ending = result["ending"]
    closure = ending.get("closure")
    if qid not in experiences and closure is None:
        return
    require(isinstance(closure, dict) and "quote" in closure and text(closure.get("reason")),
            f"{qid}: ending.closure에 경험을 여기서 마쳐도 되는지 종류(kind), 근거(quote), 이유(reason)를 적으세요.")
    kind, quote = closure.get("kind"), closure["quote"]
    require(kind in ("impact", "insight", "requested", "missing"),
            f"{qid}: 경험 결말은 impact, insight, requested, missing 중 하나로 판정하세요.")
    reason = compact(closure["reason"])
    require(reason != compact(ending["effect"]),
            f"{qid}: 끝 문장을 가린 효과와 별도로 경험의 의미가 읽히는지 판단하세요.")
    if kind == "missing":
        blocking = {item["id"] for item in result["findings"] if item["level"] in ("recommended", "fatal")}
        require(quote is None and text(ending["finding"]) and ending["finding"] in blocking,
                f"{qid}: 의미가 빠진 결말은 quote를 null로 두고 권장 또는 치명 지적과 연결하세요.")
        return
    require(text(quote) and reason != compact(quote),
            f"{qid}: 결말 판정의 실제 인용과 그 구절을 고른 이유를 구분하세요.")
    if kind == "requested":
        # Only a narrow request agreed on independently by planner and reader qualifies.
        scope = experiences.get(qid)
        require(scope and quote in question["prompt"] and (scope in quote or quote in scope),
                f"{qid}: 결과만으로 마칠 수 있는 요구를 문항에서 인용하고 설계의 result_only_quote와 대조하세요.")
    else:
        _, prose = checks.split_heading(question["answer"])
        require(quote in checks.quote_units(prose),
                f"{qid}: 경험의 의미가 드러나는 본문 한 문장이나 한 줄을 그대로 인용하세요.")


def observations(entry, review):
    payload = entry["input"]
    require(review.get("packet") == payload["packet"], "검토한 독자 입력 번호가 다릅니다.")
    # Archived rounds without either field predate context declarations.
    if "context" in entry or "context" in review:
        require(reading_context(entry, review) == (entry.get("context"), entry.get("fallback")),
                "독자 응답과 재독 기록이 일치하지 않습니다.")
    reader = review.get("reader")
    require(text(reader) and (compact(reader) != compact(entry["writer"]) or text(entry.get("fallback"))),
            "작성자와 다른 독자 또는 같은 맥락에서 재독한 사유가 필요합니다.")
    questions = {q["id"]: q for q in payload["questions"]}
    results = review.get("results")
    require(isinstance(results, dict) and set(results) == set(questions), "독자 검토 문항 누락 또는 불일치")
    found = {}
    for qid, result in results.items():
        question = questions[qid]
        answer = question["answer"]
        require(isinstance(result, dict) and text(result.get("answer")) and text(result.get("quote"))
                and result["quote"] in answer and isinstance(result.get("findings"), list),
                f"{qid}: 독자가 읽은 답과 본문 인용, 발견한 문제가 필요합니다.")
        needs_work = False
        for item in result["findings"]:
            require(isinstance(item, dict) and all(text(item.get(k)) for k in ("id", "problem", "quote"))
                    and item["quote"] in answer and item["id"].startswith("D-") and item["id"] not in found
                    and item.get("level") in ("fatal", "recommended", "optional")
                    and item.get("route") in ("design", "facts", "writing", "edit", "format"),
                    f"{qid}: 독자 지적의 고유 ID, 원문, 중요도, 수정 단계를 확인하세요.")
            needs_work |= item["level"] != "optional"
            found[item["id"]] = (qid, item, answer, entry["plan"])
        if entry.get("review_version") in (2, REVIEW_VERSION):
            check_ending(qid, result, answer)
        if entry.get("review_version") == REVIEW_VERSION:
            require(isinstance(entry.get("experiences"), dict), "경험형 검토 범위가 없습니다.")
            check_closure(question, result, entry["experiences"])
        require(result.get("verdict") == ("revise" if needs_work else "pass"),
                f"{qid}: 독자 판정과 미해결 문제의 등급이 일치하지 않습니다.")
    return found


def history(run):
    findings = {}
    participants = set()
    for entry in run["rounds"]:
        require("review" in entry, "독자 검토가 끝나지 않았습니다.")
        batch = observations(entry, entry["review"])
        reader = compact(entry["review"]["reader"])
        if entry.get("context") == "packet_only":
            require(reader not in participants, "이전 작성자나 독자가 다시 읽으면 context를 shared로 기록하세요.")
        participants.update((compact(entry["writer"]), reader))
        require(not findings.keys() & batch.keys(), "다른 독해 회차의 지적과 ID가 겹칩니다.")
        findings.update(batch)
    return findings


def record(draft, review):
    _, path = location(draft)
    run = read(path)
    require("seal" not in run and run.get("rounds") and "review" not in run["rounds"][-1],
            "먼저 packet으로 새 독자 입력을 만드세요.")
    last = run["rounds"][-1]
    last["context"], last["fallback"] = reading_context(last, review)
    if "experiences" not in last:  # A packet issued before this review format.
        plan, _, _ = current(draft, run)
        last["experiences"] = experience_prompts(plan)
    last["review_version"] = REVIEW_VERSION
    last["review"] = review
    findings = history(run)
    write(path, run)
    return {"recorded": len(run["rounds"]), "context": last["context"],
            "revise": [k for k, v in review["results"].items() if v["verdict"] == "revise"],
            "routes": {k: v[1]["route"] for k, v in findings.items()}}


def fact_participants(run):
    names = {r["writer"] for r in run["rounds"]}
    names.update(r["review"]["reader"] for r in run["rounds"] if "review" in r)
    return names


def require_current_review(run, plan):
    if "seal" in run:
        return
    last = run["rounds"][-1]
    require(last.get("review_version") == REVIEW_VERSION
            and last.get("experiences") == experience_prompts(plan),
            "현재 기준의 경험 결말 검토가 필요합니다. packet으로 다시 읽히세요.")
    for qid, result in last["review"]["results"].items():
        require(result["verdict"] == "pass", f"{qid}: 독자의 필수·권장 지적 처리 후 재독이 필요합니다.")


def fact_batch(draft, run, plan, data, answers, *, archived=False):
    require(run["rounds"], "사실 검증 전에 본문 독자 응답을 먼저 등록하세요.")
    last = run["rounds"][-1]
    require("review" in last and last["plan"] == len(run["plans"])
            and {q["id"]: q["answer"] for q in last["input"]["questions"]} == answers,
            "사실 검증 전에 현재 설계와 본문을 다시 읽히세요.")
    require_current_review(run, plan)
    if "seal" not in run:
        observations(last, last["review"])
    errors = checks.evidence_errors(plan, data, answers)
    require(not errors, " / ".join(errors))
    sources = verify_sources(draft.resolve().parent.parent, plan, full=archived, sealed="seal" in run)
    return audit.packet(plan, data, answers, sources,
                        [run["snapshot"], len(run["plans"]), len(run["rounds"])])


def facts(draft, filename=None):
    """Issue a separate input or record the original independent response including failures."""
    _, path = location(draft)
    run = read(path)
    require("seal" not in run, "완료한 판본은 보존하세요.")
    plan, _, _ = current(draft, run)
    data = checks.load_checkpoint(draft.read_text(encoding="utf-8"))
    batch = fact_batch(draft, run, plan, data, bodies(draft, plan))
    past = run.get("fact_reviews", [])
    require(not any(r["review"]["packet"] == batch["packet"] for r in past),
            "이미 검증한 입력입니다. 지적된 본문이나 근거를 먼저 재검토하세요.")
    if filename is None:
        folder = working_directory(draft, run)
        run["pending_fact"] = batch["packet"]
        write(folder / f"fact-packet{len(past) + 1}.json", batch)
        write(path, run)
        return batch
    require(run.get("pending_fact") == batch["packet"], "현재 입력으로 fact-packet을 먼저 실행하세요.")
    reply = read(scratch.reader_file(draft, run, filename))
    participants = fact_participants(run) | {r["review"]["reviewer"] for r in past}
    issues = audit.validate(batch, reply, participants)
    run.setdefault("fact_reviews", []).append({"review": reply, "issues": issues})
    run.pop("pending_fact")
    write(path, run)
    return {"recorded": len(run["fact_reviews"]), "clear": not issues, "issues": issues}


def check_facts(draft, run, plan, data, answers):
    if archive_options(run)["archived"]:
        return
    require(run.get("fact_reviews") and "pending_fact" not in run,
            "독립 사실 검증(fact-packet, fact-review)을 완료하세요.")
    entry = run["fact_reviews"][-1]
    batch = fact_batch(draft, run, plan, data, answers, archived="seal" in run)
    historical = set()
    if "seal" in run:
        # The receipt covers the independent review, including quotes from surrounding context.
        batch["packet"] = entry["review"]["packet"]
        historical = {k for k, ref in plan["sources"].items() if ref["file"].startswith(PERSONAL)}
    issues = audit.validate(batch, entry["review"], fact_participants(run), historical=historical)
    require(issues == entry["issues"], "사실 검증 원응답과 처리 결과가 다릅니다.")
    audit.require_clear(issues)


def check_decisions(run, draft_data, answers):
    pending = history(run)
    require(run["rounds"], "본문 독자 검토가 필요합니다.")
    last = run["rounds"][-1]
    require(last["plan"] == len(run["plans"]) and
            {q["id"]: q["answer"] for q in last["input"]["questions"]} == answers,
            "재설계 또는 본문 변경 후 해당 원고를 재독하세요.")
    for q in draft_data["questions"]:
        qid = q["id"]
        final = last["review"]["results"][qid]
        rr = q["reader_review"]
        require(final["verdict"] == "pass", f"{qid}: 독자의 필수·권장 지적 처리 후 재독이 필요합니다.")
        require(rr["summary"]["direct_answer"] == final["answer"],
                f"{qid}: 재독에서 실제로 읽힌 답을 그대로 기록하세요.")
        for field in ("issues", "choices"):
            for item in rr.get(field, []):
                label = item.get("id")
                if not label or label not in pending:
                    require(not label or not label.startswith("D-"), f"{qid}: 독자 의견 ID를 확인하세요.")
                    continue  # additional issues discovered by the main editor
                owner, issue, before, version = pending.pop(label)
                require(owner == qid, f"{label}: 해당 문항에 처리 결과를 기록하세요.")
                if field == "choices":
                    require(issue["level"] == "optional" and item["suggestion"] == issue["problem"],
                            f"{label}: 원래의 권장·치명 지적은 선택 사항으로 옮길 수 없습니다.")
                    changed = item["decision"] == "apply"
                else:
                    require(item["problem"] == issue["problem"] and item["quote"] == issue["quote"]
                            and item.get("decision") in ("fix", "disagree"),
                            f"{label}: 원래 지적과 처리 결정(fix/disagree)을 연결하세요.")
                    changed = item["decision"] == "fix"
                if changed:
                    require(before != answers[qid] or version < len(run["plans"]),
                            f"{label}: 해결 처리한 구절이나 설계에 변경이 없습니다.")
                    if issue["route"] == "design":
                        require(version < len(run["plans"]), f"{label}: 설계로 돌아가 근거를 갱신하세요.")
    require(not pending, "처리 결과가 빠진 독자 의견 " + ", ".join(pending))


def check_revision(app, run, data, answers):
    before = run["inputs"]["previous"]
    rev = data["revision"]
    expected = Path(before).name if before else ""
    require(normalize(rev.get("previous_version") or "") == normalize(expected),
            "실제 기준 판본과 revision.previous_version이 다릅니다.")
    require(not rev.get("remaining_issues"), "미해결 문제를 확인하세요. 취향 차이는 선택 의견으로 구분합니다.")
    require(set(rev["issue_ids"]) == set(rev["resolved_issues"]),
            "해결되지 않은 수정 이슈 번호가 있습니다.")
    if not before:
        return
    old, questions = previous_answers(app / before)
    require(answers != old or text(run.get("revalidation")),
            "답변이 바뀌지 않았습니다. 검증 기준이 변경된 경우 외에는 기존 판본을 유지하세요.")
    for q in data["questions"]:
        qid = q["id"]
        if qid not in old or old[qid] == answers[qid]:
            continue
        earlier = questions.get(qid, {}).get("reader_review", {})
        ids = {i["id"] for i in earlier.get("issues", []) if i.get("status") == "resolved"}
        item = q.get("regression")
        require(isinstance(item, dict) and text(item.get("reason"))
                and text(item.get("quote")) and item["quote"] in answers[qid]
                and isinstance(item.get("checked"), list) and set(item["checked"]) == ids,
                f"{qid}: 바뀐 답변에서 이전에 해결한 문제와 유지한 근거를 다시 확인하세요.")


def delivery_check(plan_path, draft, rules_path, explicit_limits, *, body_only):
    if explicit_limits:
        raise ValueError("분량은 prepare에서 확정한 규칙과 한도를 사용합니다.")
    app, path = location(draft)
    require(path.is_file(), "검토 기록이 없습니다. essay_flow.py prepare부터 진행하세요.")
    run = read(path)
    plan, limits, rules = current(draft, run)
    require(plan_path.resolve() == (app / run["inputs"]["plan"]).resolve(), "검토한 설계 판본이 다릅니다.")
    require(rules_path is None or rules_path.resolve() == rules_file(app), "검토한 규칙 파일이 다릅니다.")
    options = archive_options(run)
    result = (checks.check_body(plan_path, draft, limits, rules, **options) if body_only else
              checks.check_pair(plan_path, draft, limits, rules, require_final_candidate=True, **options))
    if result["valid"]:
        if body_only and "seal" not in run:
            answers = bodies(draft, plan)
            check_terms(app, answers, rules)
            run["body_check"] = digest([run["snapshot"], answers])
            write(path, run)
        if not body_only:
            changes = []
            result["receipt"] = verify(draft, seal=True, plan_path=plan_path, changes=changes)
            result["material_changes"] = changes
    return result


def verify(draft, *, seal=False, plan_path=None, changes=None):
    """Verify a receipt or check all live sources before issuing a new one."""
    draft = draft.resolve()
    app, path = location(draft)
    require(path.is_file(), "준비·독자 검토 기록이 없습니다. essay_flow.py prepare부터 진행하세요.")
    run = read(path)
    require(seal or "seal" in run, "완료된 제출 후보 검사 기록이 없습니다.")
    original = file_digest(draft)
    if "seal" in run:
        require(run["seal"] == digest([original, {k: v for k, v in run.items() if k != "seal"}]),
                "최종 검사 후 작성본이나 검토 기록이 변경됐습니다.")
    plan, limits, rules = current(draft, run)
    if "seal" not in run:
        check_terms(app, bodies(draft, plan), rules)
    planned = app / run["inputs"]["plan"]
    require(plan_path is None or plan_path.resolve() == planned.resolve(), "검토한 설계 판본이 다릅니다.")
    checked = checks.check_pair(planned, draft, limits, rules, require_final_candidate=True,
                                **archive_options(run))
    require(checked["valid"], " / ".join(checked["errors"]))
    data = checks.load_checkpoint(draft.read_text(encoding="utf-8"))
    answers = bodies(draft, plan)
    require(run.get("body_check") == digest([run["snapshot"], answers]),
            "현재 본문으로 --body-only를 다시 실행하세요.")
    check_decisions(run, data, answers)
    require_current_review(run, plan)
    for q, answer in zip(plan["questions"], data["questions"]):
        if "selection" in q:
            selected = q["selection"]["candidates"][0]["source"]
            links = [x for x in answer["answer_evidence"] if x["source"] == selected]
            require(links, f"{q['id']}: 선택한 경험을 작성본 근거에 연결하세요.")
            if run["rounds"][-1].get("review_version") in (2, REVIEW_VERSION) and q["experience_question"]:
                _, prose = checks.split_heading(answers[q["id"]])
                outcome = answer["reader_review"].get("outcome_quote")
                require(checks.has_answer_text(outcome) and outcome.strip() in checks.quote_units(prose),
                        f"{q['id']}: outcome_quote에 문항에 답하는 결과나 배움이 있는 본문 한 문장 또는 한 줄을 옮기세요.")
                require(any(checks.has_answer_text(link.get("scope")) for link in links),
                        f"{q['id']}: 선택한 사건의 answer_evidence에 원문과 비교한 조건이나 기여 범위(scope)를 기록하세요.")
    check_revision(app, run, data, answers)
    check_facts(draft, run, plan, data, answers)
    if "seal" not in run:
        scratch.check_traces(app, run, plan)
        scratch.owned(draft, run)
    require(file_digest(draft) == original and read(path) == run, "검사 중 파일이 변경됐습니다.")
    final = {k: v for k, v in run.items() if k != "seal"}
    if "seal" not in run:
        final.pop("scratch", None)
        final.pop("prior_traces", None)
    receipt = digest([original, final])
    if "seal" in run:
        require(receipt == run["seal"], "최종 검사 후 작성본이나 검토 기록이 변경됐습니다.")
        if changes is not None:
            changes.extend(material_changes(app, plan, data, run))
    else:
        final["seal"] = receipt
        write(path, final)
        try:
            scratch.remove(draft, run)
        except (OSError, ValueError):
            # Keep the workdir reference for a safe retry if cleanup was interrupted.
            if read(path) == final:
                write(path, run)
            raise
    return receipt


def verified(draft, *, changes=None):
    try:
        return verify(draft, changes=changes)
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, IndexError, AttributeError) as exc:
        raise ValueError("채택 자소서의 제출 후보 검사를 확인하세요.") from exc


def inventory(draft):
    """Show personal material headings and recently planned events without reading other answers."""
    app, path = location(draft)
    root = workspace.find_workspace(app)
    excluded, avoid, scoped = workspace.essay_policy_details(root)
    titles = {}
    if root:
        locations = workspace.knowledge_locations(root, workspace.read_marker(root))
        index = locations["index"]
        base = Path(locations["root"])
        files = (read(Path(index))["materials"] if index else
                 {f.name: str(f.relative_to(base)) for f in (base / "공통자료").glob("*.md")})
        seen = set()
        for name, rel in files.items():
            target = (base / rel).resolve()
            if not target.is_relative_to(base) or not target.is_file() or target.suffix != ".md":
                continue
            if target in excluded:
                continue
            titles[name] = []
            if "소재" in normalize(name) and target not in seen:
                seen.add(target)
                titles[name] = [s.strip("# ") for s in target.read_text(encoding="utf-8-sig").splitlines()
                                if s.startswith(("# ", "## ", "### "))]
    recent = []
    # Look only in the current season, and skip company folders without an application marker.
    plans = []
    for marker in app.parent.glob("*/01_공고_JD/.application.json"):
        for folder in ("02_작성중", "03_검토기록"):
            plans.extend(p for p in (marker.parent.parent / folder).glob("*.md")
                         if ("작성설계" in normalize(p.name) or normalize(p.name) == "작성방향.md")
                         and not p.is_symlink())
    for file in sorted(plans, key=lambda f: f.stat().st_mtime_ns, reverse=True)[:20]:
        try:
            plan = checks.load_checkpoint(file.read_text(encoding="utf-8"))
            if plan.get("phase") != "pre_draft":
                continue
            for q in plan["questions"]:
                if q.get("action") != "write":
                    continue
                items = q.get("selection", {}).get("candidates", [])
                event = items[0]["event"] if items else q["writing_brief"]["direct_answer"]
                recent.append([file.parent.parent.name, file.name, q["id"], event])
        except (ValueError, KeyError, TypeError, AttributeError, UnicodeError):
            continue
    status = "ready" if titles else ("empty" if root else "no_workspace")
    result = {"materials": titles, "recent_plans": recent, "material_status": status,
              "excluded_count": len(excluded), "avoid": avoid, "contextual": scoped}
    if not titles:
        reason = "개인 자료 색인이 비어 있습니다." if root else "지원 건의 상위 워크스페이스가 없습니다."
        result["note"] = reason + " 지정된 원본을 직접 확인하세요. 최근 설계는 중복 확인용입니다."
    run = read(path) if path.exists() else {"draft": draft.name}
    if "inputs" not in run or (not run.get("inventory") and "seal" not in run):
        run["inventory"] = digest(result)
    if "seal" not in run:
        folder = working_directory(draft, run)
        write(path, run)
        write(folder / "inventory.json", result)
        return dict(result, workdir=str(folder))
    return result


def main(argv=None):
    checks.configure_utf8_stdio()
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="command", required=True)
    for name in ("workdir", "clean", "inventory", "prepare", "packet", "review", "fact-packet", "fact-review",
                 "source-status"):
        sub = actions.add_parser(name)
        sub.add_argument("--draft", type=Path, required=True)
        if name == "prepare":
            sub.add_argument("--plan", type=Path, required=True)
            sub.add_argument("--questions", type=Path, required=True)
            sub.add_argument("--previous", type=Path)
            sub.add_argument("--limit", type=checks.parse_limit, action="append")
            sub.add_argument("--reason")
        elif name == "packet":
            sub.add_argument("--writer", required=True)
            sub.add_argument("--fallback", help="새 독자 맥락을 제공할 수 없는 이유")
        elif name in ("review", "fact-review"):
            sub.add_argument("--input", type=Path, required=True)
    args = vars(p.parse_args(argv))
    command = args.pop("command")
    try:
        if command == "source-status":
            changes = []
            verify(args["draft"], changes=changes)
            result = {"receipt_valid": True, "material_changes": changes}
        elif command == "inventory":
            result = inventory(**args)
        elif command == "prepare":
            result = prepare(limits=args.pop("limit"), **args)
        elif command == "packet":
            result = packet(**args)
        elif command in ("workdir", "clean"):
            result = workdir(args["draft"], clean=command == "clean")
        elif command in ("fact-packet", "fact-review"):
            result = facts(args["draft"], args.get("input"))
        else:
            draft = args["draft"]
            run = read(location(draft)[1])
            result = record(draft, read(scratch.reader_file(draft, run, args["input"])))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, IndexError, AttributeError) as exc:
        print(json.dumps({"valid": False, "errors": [str(exc)]}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if command == "fact-review" and not result["clear"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
