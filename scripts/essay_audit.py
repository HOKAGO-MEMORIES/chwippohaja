"""Build a separate, source-bound fact check without sending the writer's rationale."""
from __future__ import annotations

import hashlib
import json
import unicodedata


def require(ok, message):
    if not ok:
        raise ValueError(message)


def compact(value):
    return " ".join(unicodedata.normalize("NFC", value).split())


def text(value):
    return isinstance(value, str) and any(c.isalnum() for c in value)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def excerpt(path, source, quote):
    """Expand project notes locally so that nearby exceptions survive short plan quotes."""
    parts = [unicodedata.normalize("NFC", s) for s in path.parts]
    if "프로젝트" not in parts or "소재" not in parts or path.suffix != ".md":
        return quote
    at = source.find(quote)
    if at < 0:
        return quote
    return source[max(0, at - 420):at + len(quote) + 420].strip()


def packet(plan, data, answers, excerpts, version):
    """version binds the input to this plan and last reading, including a re-design."""
    questions = {}
    for q in data["questions"]:
        qid = q["id"]
        planned = next(item for item in plan["questions"] if item["id"] == qid)
        sources = {x["source"] for x in planned["evidence_map"]}
        claims = {}
        for n, link in enumerate(q.get("answer_evidence", []), 1):
            key, quote = link["source"], link["quote"]
            require(key in sources and text(quote) and quote in answers[qid],
                    f"{qid}: 원문 출처와 본문 인용을 확인하세요.")
            claims[str(n)] = {"claim": quote, "source": key, "excerpt": excerpts[key]}
        require(claims, f"{qid}: 사실 검증 전에 answer_evidence를 연결하세요.")
        questions[qid] = {"prompt": planned["prompt"], "answer": answers[qid], "claims": claims}
    require(questions and set(questions) == set(answers) and len(questions) == len(data["questions"]),
            "사실 검증 문항이나 본문이 누락되거나 중복됐습니다.")
    return {"packet": digest([version, questions]), "questions": questions}


def validate(batch, review, participants, *, historical=()):
    """Reject incomplete responses. Preserve substantive objections as blocking findings."""
    require(isinstance(review, dict) and review.get("packet") == batch["packet"],
            "현재 본문·출처와 사실 검증 입력이 다릅니다. fact-packet을 다시 만드세요.")
    who = review.get("reviewer")
    require(text(who) and compact(who).casefold() not in {compact(p).casefold() for p in participants}
            and review.get("context") == "independent",
            "작성자·독자와 다른 검증자가 독립된 맥락에서 사실을 확인해야 합니다.")
    results = review.get("results")
    require(isinstance(results, dict) and set(results) == set(batch["questions"]),
            "사실 검증 응답의 문항이 누락되거나 다릅니다.")
    issues = []
    for qid, q in batch["questions"].items():
        result = results[qid]
        require(isinstance(result, dict) and isinstance(result.get("checks"), dict)
                and set(result["checks"]) == set(q["claims"]) and isinstance(result.get("missing"), list),
                f"{qid}: 모든 주장과 근거가 빠진 문장을 검토하세요.")
        for cid, link in q["claims"].items():
            item = result["checks"][cid]
            require(isinstance(item, dict) and item.get("status") in ("supported", "mismatch", "uncertain")
                    and text(item.get("source_quote"))
                    and (link["source"] in historical or compact(item["source_quote"]) in compact(link["excerpt"]))
                    and text(item.get("counterexample")) and text(item.get("reason")),
                    f"{qid}-{cid}: 해당 출처의 실제 인용, 반례 점검, 판정과 이유가 필요합니다.")
            if item["status"] != "supported":
                issues.append({"question": qid, "claim": link["claim"], "source": link["source"],
                               "status": item["status"], "reason": item["reason"]})
        for missing in result["missing"]:
            require(isinstance(missing, dict) and text(missing.get("quote")) and missing["quote"] in q["answer"]
                    and text(missing.get("reason")), f"{qid}: 빠진 주장과 확인할 근거를 적으세요.")
            issues.append({"question": qid, "claim": missing["quote"], "status": "missing",
                           "reason": missing["reason"]})
    return issues


def require_clear(issues):
    if issues:
        raise ValueError("미해결 사실 검증: " + " / ".join(
            f"{item['question']}번 {item['claim']} — {item['reason']}" for item in issues))
