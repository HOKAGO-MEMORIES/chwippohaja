#!/usr/bin/env python3
"""Find essay style candidates that require explicit human review."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

if __package__:
    from .count_essay_characters import extract_blocks
else:
    from count_essay_characters import extract_blocks


MIDDOT = "·"
CURLY_SINGLE_QUOTE = re.compile(r"[‘’]")
ENGLISH_TOKEN = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9_.+#/-]*(?![A-Za-z0-9_])")
CONNECTIVE_COMMA = re.compile(
    r"[가-힣A-Za-z0-9_)`]+(?:하고|했고|하며|했으며|지만|했지만|는데|했는데|면서|해서),"
)
SUMMARY = re.compile(r"^\[[^\[\]\n]+\]$")
# Summary endings and punctuation are descriptive metadata, not structure errors.
DECLARATIVE_SUMMARY_ENDING = re.compile(r"(?:습니다|ㅂ니다|합니다|입니다|됩니다|했습니다|해요|했어요|이에요|예요)[.!?]?$")
SUMMARY_TERMINAL_PUNCTUATION = re.compile(r"[.!?]$")
OUTLINE_LINE = re.compile(r"(?m)^[ \t]*(?:[-*+][ \t]+|\d+[.)][ \t]+)")
# Review candidates for prose that tends to read as boilerplate. Never structural errors.
STOCK_PHRASES = re.compile(
    r"(?:이|그) 경험(?:을 통해|으로|에서)[^.\n]{0,40}?(?:배웠습니다|느꼈습니다|깨달았습니다)"
    r"|점을 배웠습니다"
    r"|[가-힣]+(?:가|이) 되겠습니다"
    r"|성장하겠습니다"
    r"|기여하겠습니다"
    r"|경험입니다[.]?$"
    r"|적합한 이유입니다"
    r"|맞닿아"
    r"|단정하지 않"
    r"|과장하지 않",
    re.MULTILINE,
)
SENTENCE_END = re.compile(r"[^.!?\n]+[.!?]")
REPEATED_ENDING_RUN = 4
STRUCTURAL_TOTALS = (
    "missing_summaries",
    "outline_lines",
)


def configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8")


def location(content: str, offset: int) -> tuple[int, int]:
    line = content.count("\n", 0, offset) + 1
    last_newline = content.rfind("\n", 0, offset)
    column = offset + 1 if last_newline < 0 else offset - last_newline
    return line, column


def context_for(content: str, offset: int, length: int, radius: int = 28) -> str:
    start = max(0, offset - radius)
    end = min(len(content), offset + length + radius)
    return content[start:end].replace("\n", " ")


def occurrences(content: str, pattern: re.Pattern[str]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for match in pattern.finditer(content):
        line, column = location(content, match.start())
        results.append(
            {
                "value": match.group(0),
                "line": line,
                "column": column,
                "context": context_for(content, match.start(), len(match.group(0))),
            }
        )
    return results


def analyze_block(content: str, index: int, require_summary: bool) -> dict[str, Any]:
    middots: list[dict[str, Any]] = []
    for offset, character in enumerate(content):
        if character != MIDDOT:
            continue
        line, column = location(content, offset)
        middots.append(
            {
                "line": line,
                "column": column,
                "context": context_for(content, offset, 1),
            }
        )

    english = occurrences(content, ENGLISH_TOKEN)
    lines = content.splitlines()
    first_line = lines[0].strip() if lines else ""
    summary_ok = bool(SUMMARY.fullmatch(first_line)) if require_summary else None
    summary_text = first_line[1:-1].strip() if summary_ok else ""
    summary_declarative = (
        bool(DECLARATIVE_SUMMARY_ENDING.search(summary_text))
        if require_summary and summary_ok
        else None
    )
    summary_punctuated = (
        bool(SUMMARY_TERMINAL_PUNCTUATION.search(summary_text))
        if require_summary and summary_ok
        else None
    )
    endings = [match.group(0).strip() for match in SENTENCE_END.finditer(content)]
    run = longest = 1 if endings else 0
    for previous, current in zip(endings, endings[1:]):
        run = run + 1 if current.endswith("했습니다.") and previous.endswith("했습니다.") else 1
        longest = max(longest, run)
    outline_lines = occurrences(content, OUTLINE_LINE)
    if summary_ok:
        outline_lines = [item for item in outline_lines if item["line"] > 1]
    return {
        "block": index,
        "middots": middots,
        "curly_single_quotes": occurrences(content, CURLY_SINGLE_QUOTE),
        "english_candidates": english,
        "connective_commas": occurrences(content, CONNECTIVE_COMMA),
        "outline_lines": outline_lines,
        "stock_phrases": occurrences(content, STOCK_PHRASES),
        "repeated_ending_run": longest if longest >= REPEATED_ENDING_RUN else 0,
        "summary": {
            "required": require_summary,
            "present": summary_ok,
            "first_line": first_line,
            "style": (
                "declarative"
                if summary_declarative
                else "punctuated"
                if summary_punctuated
                else "nominal"
                if summary_declarative is False
                else "missing"
                if require_summary
                else "unchecked"
            ),
        },
    }


def analyze(source: str, plain: bool = False, require_summary: bool = True) -> dict[str, Any]:
    blocks = extract_blocks(source, plain)
    if not blocks:
        raise ValueError("text 코드 블록이 없습니다. 파일 전체는 --plain을 사용하세요.")
    results = [
        analyze_block(content, index, require_summary)
        for index, content in enumerate(blocks, start=1)
    ]
    result = {
        "mode": "plain" if plain else "text-blocks",
        "blocks": results,
        "totals": {
            "blocks": len(results),
            "middots": sum(len(item["middots"]) for item in results),
            "curly_single_quotes": sum(len(item["curly_single_quotes"]) for item in results),
            "english_candidates": sum(
                len(item["english_candidates"]) for item in results
            ),
            "connective_commas": sum(
                len(item["connective_commas"]) for item in results
            ),
            "missing_summaries": sum(
                1 for item in results if item["summary"]["present"] is False
            ),
            "declarative_summaries": sum(
                1 for item in results if item["summary"]["style"] == "declarative"
            ),
            "punctuated_summaries": sum(
                1 for item in results if item["summary"]["style"] == "punctuated"
            ),
            "outline_lines": sum(len(item["outline_lines"]) for item in results),
            "stock_phrases": sum(len(item["stock_phrases"]) for item in results),
            "repeated_ending_runs": sum(1 for item in results if item["repeated_ending_run"]),
        },
    }
    result["structural_valid"] = not any(
        result["totals"][name] for name in STRUCTURAL_TOTALS
    )
    return result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plain", action="store_true", help="파일 전체를 하나의 본문으로 검사")
    parser.add_argument("--json", action="store_true", help="JSON 형식으로 출력")
    parser.add_argument("--rules", type=Path, help="문항별 형식 규칙 JSON; draft_review 체크포인트가 있는 작성본에 사용")
    parser.add_argument(
        "--no-summary",
        action="store_true",
        help="대괄호 핵심 요약 검사를 생략",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="요약 또는 본문 구조 오류가 있으면 종료 코드 2를 반환",
    )
    parser.add_argument("file", type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = parse_args(argv)
    try:
        source = args.file.read_text(encoding="utf-8")
        if args.rules:
            if args.plain or args.no_summary:
                raise ValueError("--rules는 --plain 또는 --no-summary와 함께 사용할 수 없습니다.")
            if __package__:
                from .essay_rules import check_answers, load_rules
                from .validate_essay_checkpoint import load_checkpoint, validate_common
            else:
                from essay_rules import check_answers, load_rules
                from validate_essay_checkpoint import load_checkpoint, validate_common
            checkpoint = load_checkpoint(source)
            questions = checkpoint.get("questions")
            if checkpoint.get("phase") != "draft_review" or not isinstance(questions, list) or not questions:
                raise ValueError("--rules에는 문항이 있는 draft_review 체크포인트가 필요합니다.")
            errors = validate_common(checkpoint)
            if errors:
                raise ValueError("; ".join(errors))
            ids = [question["id"] for question in questions]
            limits = [{"id": identifier, "min": 0, "max": None} for identifier in ids]
            checked = check_answers(source, questions, limits, load_rules(args.rules, ids))
            result = {"file": str(args.file), "structural_valid": not checked["errors"],
                      "errors": checked["errors"], "totals": checked["style_totals"], "blocks": checked["style_blocks"]}
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 2 if args.strict and checked["errors"] else 0
        result = analyze(source, args.plain, not args.no_summary)
    except (OSError, UnicodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    result["file"] = str(args.file)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        totals = result["totals"]
        print(
            "blocks={blocks} middots={middots} curly_single_quotes={curly_single_quotes} "
            "english_candidates={english_candidates} "
            "connective_commas={connective_commas} missing_summaries={missing_summaries} "
            "declarative_summaries={declarative_summaries} "
            "punctuated_summaries={punctuated_summaries} outline_lines={outline_lines} "
            "stock_phrases={stock_phrases} repeated_ending_runs={repeated_ending_runs} "
            "structural_valid={structural_valid}".format(
                structural_valid=str(result["structural_valid"]).lower(), **totals
            )
        )
        for block in result["blocks"]:
            for name in (
                "middots",
                "curly_single_quotes",
                "english_candidates",
                "connective_commas",
                "outline_lines",
                "stock_phrases",
            ):
                for item in block[name]:
                    value = item.get("value", MIDDOT)
                    print(
                        f"block {block['block']} {name} line {item['line']} "
                        f"column {item['column']}: {value} | {item['context']}"
                    )
            if block["repeated_ending_run"]:
                print(f"block {block['block']} repeated_ending_run: "
                      f"'~했습니다.' 문장 {block['repeated_ending_run']}개 연속")
            if block["summary"]["present"] is False:
                print(
                    f"block {block['block']} missing_summary: "
                    f"{block['summary']['first_line']}"
                )
            elif block["summary"]["style"] == "declarative":
                print(
                    f"block {block['block']} declarative_summary: "
                    f"{block['summary']['first_line']}"
                )
            elif block["summary"]["style"] == "punctuated":
                print(
                    f"block {block['block']} punctuated_summary: "
                    f"{block['summary']['first_line']}"
                )
    return 2 if args.strict and not result["structural_valid"] else 0


if __name__ == "__main__":
    sys.exit(main())
