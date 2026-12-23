# 자소서 체크포인트

자소서 작성 설계와 초안의 상태를 말로만 선언하지 않도록 기계 판독 가능한 체크포인트를 사용한다. 의미의 타당성을 자동 판정하는 도구가 아니라, 문항별 판정과 근거를 빠뜨린 채 다음 단계로 넘어가는 일을 차단하는 도구다.

## 공통 형식

작성 설계 또는 초안의 검토 기록에 다음 블록을 정확히 하나 둔다.

````markdown
<!-- chwippohaja:essay-checkpoint:start -->
```json
{
  "schema_version": 3,
  "sources": {},
  "reader_rubric_required": true,
  "evidence_mapping_required": true,
  "phase": "pre_draft",
  "document_status": "ready_full",
  "questions": []
}
```
<!-- chwippohaja:essay-checkpoint:end -->
````

자연어 판단 결론은 아래 writing_brief와 reader_review에 짧게 기록한다. 같은 설명을 별도 장문으로 반복하거나 내부 문답 전체를 저장하지 않는다. 체크포인트는 제출 본문에 포함하지 않는다.

## 버전과 실행 환경

새 제출 후보는 버전 3으로 [원본·판본·독자 검토를 연결](essay-delivery.md)한다. 버전 1과 2는 일반 검사와 열람이 가능하다. 기존 파일은 보존하고, 새 제출 후보를 만들 때만 새 판본을 작성한다.

버전 2부터는 작성 설계의 `evidence_mapping_required: true`, write 문항의 `writing_brief`와 `detail_selection`, valid 답변의 `reader_review`와 `answer_evidence`를 필수로 검사한다. 이전 템플릿을 사용했더라도 새 문서에서는 이 항목을 추가한다. 과거 버전 1 통과 결과를 새 독해 검토 통과로 보고하지 않는다.

스크립트 실행이 불가능한 환경에서는 같은 기준을 수동 대조하고 검토용 작업본으로 제공한다. 제출 후보 표시는 통합 검사를 통과한 뒤에 쓴다. 자동 검사·계산 미실행 항목을 명시하고 `validator_run` 등 실행 사실을 임의로 true로 바꾸지 않는다. 수동 내용 검토와 기계 검사 통과는 서로 다른 결과다.

## 짧은 작성 설명과 독해 검토

다음 예시는 해당 필드의 부분 예시다. 버전 3 설계의 sources·prompt·selection과 독자 의견 번호, 이전 판본의 regression은 [원고별 실행 절차](essay-delivery.md)를 함께 적용한다.

write 문항에는 다음 형태를 사용한다. 예시는 가상 사실이며 실제 문서에는 확인된 자료로 바꾼다. 상세 판단 기준은 [주장과 문맥](essay-composition.md)의 짧은 설명과 내용 검토를 따른다.

```json
"writing_brief": {
  "direct_answer": "악기 반납 시 직원이 악기 번호를 다시 입력하던 절차를 없앴다.",
  "context": "반납을 받는 직원은 악기의 번호표를 읽고 대여 대장에 번호를 입력했다.",
  "judgment_action": "악기에 붙어 있던 바코드를 스캔하면 해당 악기의 대여 기록이 열리게 했다.",
  "outcome": "직원이 악기 번호를 직접 입력하지 않고 반납을 처리할 수 있게 됐다."
},
"detail_selection": [
  "반복 작업의 전후 변화를 남긴다. 개선 문항의 직접 성과이기 때문이다.",
  "한 번 측정한 반납 처리 시간은 뺀다. 이전 시간과 비교되지 않아 속도 개선을 증명하지 못한다."
]
```

새 설계는 각 write 문항에 아래처럼 `writing_requirements`를 작성한다. 두 값은 기업 요구와 사용자 선호를 적용한 결론이며 `basis`에는 문항·선호의 출처와 적용 이유를 적는다. 기업이 소제목을 금지하면 형식 규칙에 금지를 기록하고 명사형 요구는 false로 둔다. 업무 연결의 범위는 [문항에 맞는 결말](essay-craft.md#문항에-맞는-결말)로 결정한다.

```json
"writing_requirements": {
  "nominal_heading_required": true,
  "company_application_required": true,
  "basis": "문항 1은 직무 강점과 활용을 요구하며 현재 작성 선호는 명사형 소제목을 지정한다."
}
```

문항 원문은 그대로 두고, `question_type`이나 복합 문항의 `subquestions`에 실제로 요구한 일을 짧게 적는다. 아래 유형을 쓸 때는 표기를 통일하고 `evidence_map.subquestion`에도 같은 하위 질문을 쓴다.

### 질문 원문과 요구 범위

새 버전 3 설계는 먼저 문항 원문을 읽고, 쓰기로 한 각 문항에 `subquestions`의 항목을 키로 하는 `prompt_evidence`를 둔다. 질문 유형을 정하기 전에 항목마다 해당 지시가 드러나는 연속 구절을 그대로 인용하고 범위를 고른다. 질문에서 묻지 않은 활용 계획을 하위 질문으로 만들지 않는다.

예를 들어 “본인의 강점을 사례로 설명하고 입사 후 어떻게 활용할지 쓰세요.”라면 다음처럼 나눈다.

```json
{
  "subquestions": ["개인 강점", "입사 후 활용"],
  "prompt_evidence": {
    "개인 강점": {"quote": "본인의 강점을 사례로 설명하고", "scope": "personal"},
    "입사 후 활용": {"quote": "입사 후 어떻게 활용할지", "scope": "application"}
  }
}
```

- 개인 경쟁력은 `personal`, 직무·기관과의 관련성은 `fit`, 업무에서의 활용·기여를 직접 물으면 `application`, 나머지 요구는 `other`다. 장기 목표나 준비 계획만 물으면 `other`에 둔다. 문항의 실제 요구만 필수로 두고 자발적으로 활용한 사례나 맺음말과 구별한다.
- 적합성과 활용을 필수로 두려면 각각 그 뜻이 드러나는 구절을 인용한다. 단어 하나만 떼어 분류하지 않는다. 검사기는 인용 유무와 일치, 명시한 하위 질문과 유형 간 모순, 업무 관련성이나 활용을 뒷받침할 표현을 검사한다. 부정·가정이나 암시된 요구는 메인이 문맥을 확인한다.
- 기업의 별도 지시나 사용자가 직접 추가한 요구는 별개 항목으로 두고 `source`에 기존 `sources`의 해당 ID를 적는다. `01_공고_JD`나 `03_검토기록`에 보존한 지시의 실제 인용에 `quote`가 있어야 한다. 원문에서 가져온 항목도 유지한다. 과거 선호를 모든 문항의 필수 요구로 바꾸지 않는다.
- 눈에 띄는 강점만 묻는데 분류가 직무 적합성이라면 분류와 업무 연결 설정부터 다시 본다. 복합 문항은 실제로 근거가 있는 범위 중 활용, 적합성, 개인 강점 순으로 필요한 연결을 정한다. 아래 직무 적합성 예외도 유지한다.

기존 필드 `company_application_required`는 **업무와의 연결을 본문에서 인용해야 하는지** 표시한다. true가 모두 입사 후 계획을 뜻하지는 않는다. 원문에서 무엇까지 요구했는지 `basis`에 남긴다.

| 실제 질문과 유형 | 필수 여부 | 본문에서 확인할 답 |
|---|---|---|
| 사례로 본인의 경쟁력과 이유를 설명하는 `개인 강점` | false | 강점을 보여 주는 선택과 결과. 업무 연결이나 예외 기록을 요구하지 않는다. |
| 지원 업무에 적합한 이유나 전문성을 묻는 `직무 적합성` | true | 경험에서 보인 판단이 업무와 어떻게 관련되는지. 기존 `직무 강점` 및 직무 강점 중심의 자유양식도 같다. 향후 계획이 없어도 된다. |
| 입사 후 적용 방법이나 기여를 묻는 `직무 활용` | true | 확인된 업무와 지원자가 할 구체적인 행동. 강점의 활용을 요구하면 그 기준도 잇는다. |

직무 적합성 문항에서 기업이나 사용자가 당시 경험으로 한정하는 등 직무 연결을 제외했다면 false로 두고 `writing_requirements`에 `"application_exception": {"source": "기업 문항 2", "quote": "당시 판단과 행동만 기술하세요."}`처럼 출처와 원문을 남긴다. 해당 문항에 없는 별도 지시라면 추가 요구와 같은 방식으로 `sources`에 연결한다. 별도 계획 문항의 존재는 예외 근거가 아니다.
- 복합 문항은 실제로 묻는 하위 질문을 모두 기록한다. 강점과 적합성을 함께 물으면 직무 연결이 필요하고, 활용·기여까지 요구하면 구체적인 행동도 필요하다. 사용자 지시로 추가한 요구는 그 출처를 밝힌다. 직무 활용을 직접 요구하면 범위 제한 예외로 생략할 수 없다.
- 장기 목표나 준비 계획만 묻고 업무에서의 활용·기여를 요구하지 않으면 false로 둔다. 계획 자체는 공고에 나온 일과 직접 할 행동으로 답한다. 문항이나 사용자 지시가 강점의 활용까지 요구하면 true로 둔다.
- 단순 경험·성과 문항에 강점이 드러났다는 이유로 유형을 바꾸지 않는다. 당시 경험만 묻는 일반 문항은 false로 두고 `basis`에 이유를 쓰면 충분하다. 그 밖의 유형도 실제 문항과 적용할 선호로 판단한다.

`direct_answer`는 모든 write 문항에 필요하다. 경험형(`experience_question: true`)에는 `context`, `judgment_action`, `outcome`도 필요하다. 경험형이 아닌 가치관·포부 문항에는 불필요한 과거 사건을 만들지 않고 나머지 필드를 생략할 수 있다. 개인 기준·기업 근거·계획은 해당 하위 질문별 evidence_map으로 구분한다. 보류 문항에는 완성된 설명을 강제하지 않는다.

valid 답변의 summary 필수 필드는 writing_brief와 같다. 다음은 기록 형식의 예시다. 실제 검토 순서·근거·이슈 등급은 [주장과 문맥](essay-composition.md)을 따른다.

```json
"reader_review": {
  "summary": {
    "direct_answer": "반납할 때 악기 번호를 다시 입력하던 절차를 없앴다.",
    "context": "직원은 악기를 반납받을 때마다 번호표를 읽고 번호를 입력했다.",
    "judgment_action": "지원자가 기존 바코드로 대여 기록을 조회할 수 있게 했다.",
    "outcome": "직원이 악기 번호를 다시 입력하지 않고도 반납을 처리할 수 있었다."
  },
  "question_fit": "본문의 ‘직원은 반납된 악기의 번호표를 보고 번호를 입력했습니다’와 ‘직원은 반납된 악기의 번호를 다시 입력할 필요가 없어졌습니다’가 개선 문항의 전후 작업 차이를 설명한다.",
  "memorable_line": "직원은 반납된 악기의 번호를 다시 입력할 필요가 없어졌습니다.",
  "outcome_quote": "직원은 반납된 악기의 번호를 다시 입력할 필요가 없어졌습니다.",
  "issues": [
    {
      "id": "R1",
      "quote": "반납 처리에 17초가 걸렸습니다.",
      "problem": "이전 소요 시간이 없어 개선 효과를 알 수 없다.",
      "status": "resolved",
      "recheck_quote": "직원은 반납된 악기의 번호를 다시 입력할 필요가 없어졌습니다.",
      "resolution": "비교할 수 없는 시간을 덜었다. 바코드를 도입한 뒤 어떤 작업이 사라졌는지 앞 문장과 이어 읽을 수 있다."
    }
  ]
}
```

`memorable_line`은 [본문 독자 검토](essay-reader-rubric.md) 이후 기록하는 핵심 판단이나 결과의 문장을 본문에서 그대로 옮긴 것이다. 적으면 `essay_check.py`가 실제 본문에 있는지 확인한다. 새 설계와 작성본은 문서 수준에 `"reader_rubric_required": true`를 두며, 이때 `final_candidate`의 경험형 답변에는 필수다. 설계에 이 표시가 있으면 작성본에서 누락해도 최종 후보 검사를 생략할 수 없다. 두 파일 모두 표시가 없는 이전 작성본은 기존 기준으로 검사한다. 적절한 구절이 없으면 비워 두고 핵심 답이 드러나지 않는 실제 문제를 검토한다. 최종 후보의 인용 요건과 의미 검토를 구분하며, 인용이 있다는 이유로 내용 통과를 판정하지 않는다.

이슈 등급과 완료 기준은 [본문 독자 검토의 판정과 검토 종료](essay-reader-rubric.md#판정과-검토-종료)를 따른다. 다음처럼 기록한다.

- `reader_review.issues`: 네 가지 내용 기준에서 발견한 실제 문제를 기록한다. `problem`에는 문항의 요구와 현재 본문이 보여주는 것의 차이 또는 빠진 연결을, `resolution`에는 수정 이유와 같은 기준으로 재독한 결과를 남긴다. 기존 판정을 바꾼 경우 그 이유도 여기에 짧게 적는다. 미해결 치명 문제는 `status: open`과 `fatal_issues`에 같은 이슈 번호로 연결하고 문항을 `needs_revision`으로 둔다. open이 남은 valid 답변은 거절된다.
- `recommended_issues`: 남은 권장 문제의 이슈 번호·실제 구절·부족한 이유·다음 조치를 기존 문자열 배열에 기록한다. 치명 문제가 없는 초안에는 남을 수 있지만 최종 후보 전 보완한다. 권장 문제만으로 `needs_revision`을 사용하지 않는다.
- `revision.changes`에는 실제로 고친 내용을, `remaining_issues`에는 작업본의 남은 문제를 적는다. 검토한 뒤 유지한 표현은 미해결 문제로 세지 않는다.

없는 이슈를 만들지 않으며 발견되지 않으면 빈 배열로 둔다. 해결한 이슈는 첫 초안 내부 수정부터 `quote`에 수정 전 구절, `recheck_quote`에 같은 문항의 수정 후 원고에서 재독한 한 문장이나 한 줄을 그대로 남긴다. 삭제했다면 남은 문맥에서 판단 근거가 되는 문장, 소제목을 고쳤다면 바뀐 제목 한 줄도 쓸 수 있다. `resolution`에는 처음의 문제가 어떻게 해소됐는지 앞뒤 내용으로 설명한다. 다른 수정을 거친 뒤에도 마지막 원고에서 인용과 판정이 유효한지 확인한다. 해결한 문제는 revision의 `issue_ids`, `resolved_issues`에도 같은 ID로 연결한다. 과거 해결 기록을 현재 검토의 증거로 복사하지 않는다.

이 검사는 설명·검토 기록이 비어 있거나 서로 모순되는 상태를 거절한다. 문장이 존재한다는 이유만으로 그 설명의 사실성이나 설득력을 자동 인정하지 않는다.

## 선택 의견 기록

메인은 독자의 [선택 의견을 비교](essay-workflow.md#선택-의견-처리)하고 실제 제안만 `reader_review.choices` 배열에 남긴다. 같은 구절의 중복 제안은 함께 판단하되 원래 독자 번호별로 처리 결과를 남긴다. 제안이 없으면 빈 배열로 두거나 생략한다. 선택 의견을 치명·권장으로 다시 분류했다면 기존 이슈 절차로만 처리한다.

```json
"choices": [
  {
    "suggestion": "표본을 나눈 시간대를 덜어 보기",
    "decision": "keep",
    "reason": "시간대를 빼면 동료가 지적한 야간 누락을 왜 별도로 확인했는지 설명되지 않는다.",
    "recheck_quote": "낮에만 시험했다는 동료의 지적을 듣고 야간 접수분을 따로 대조했습니다."
  }
]
```

`decision`은 반영한 경우 `apply`, 유지한 경우 `keep`이다. `reason`에는 전후의 차이를, `recheck_quote`에는 최종 답변에서 판단의 근거가 되는 한 문장 또는 한 줄을 적는다. 삭제한 경우 남은 문장을 쓴다. 선택 제안이 있다는 이유로 통과를 막지 않는다. 기록이 있으면 형식과 인용을 검사한다.

## 초안 전 체크포인트

`phase`는 `pre_draft`다. 문항별 객체에는 다음 필드를 기록한다.

```json
{
  "id": "1",
  "question_type": "학습",
  "subquestions": ["문항의 필수 하위 질문"],
  "experience_question": true,
  "reflection_required": false,
  "material_fit": "direct",
  "material_fit_reason": "부족했던 지식과 이를 익혀 적용한 과정이 직접 드러난다.",
  "evidence": ["확인된 사실과 출처"],
  "missing_information": [],
  "follow_up_questions": [],
  "action": "write"
}
```

- `question_type`: 문항의 핵심 동사를 기준으로 정한 유형이다. 예를 들어 학습, 원칙, 소통, 개선, 지원동기처럼 기록한다.
- `material_fit`: `direct`, `conditional_resolved`, `unsuitable`, `missing`
- `material_fit_reason`: 기술명이나 주제의 유사성이 아니라 해당 경험의 실제 행동이 문항 유형을 어떻게 증명하는지 적는다.
- `action`: `write`, `defer`
- `write`: 소재가 직접 적합하거나 조건부 적합이 확인된 보조 근거로 해소됐고, 직접 근거가 있으며 미확정 정보가 없을 때만 사용한다.
- `defer`: 소재가 부적합하거나 경험·경력 등 필수 사실의 일부가 확인되지 않았을 때 사용한다. 필요한 정보와 확인할 질문을 모두 기록한다. 사용자가 질문을 생략해 달라고 했다면 기록만 남기고 질문을 보내지 않는다.
- `reflection_required`: 문항이 배움, 느낀 점, 판단 변화나 경험의 의미를 직접 요구하는지 나타낸다.
- `experience_question`: 최종 후보에서 구체적인 경험의 의미를 확인해야 하는 문항인지 나타낸다. false인 사실형도 확인 범위를 점검한다. 예컨대 관련 경력 전체를 묻는다면 `subquestions`에 정규직과 그 밖의 관련 경력을 구분한다. 정규직만 파악했다면 미확인 부분을 보류 사유로 적는다. 한 번의 사용자 답변이 범위 전체를 확인하면 그 답변을 근거로 쓸 수 있다.

문서 상태는 질문별 행동에서 결정한다.

- 모두 `write`: `ready_full`
- `write`와 `defer`가 함께 있음: `ready_partial`
- 모두 `defer`: `blocked`

스크립트 실행이 가능한 환경에서는 다음 명령이 성공한 뒤 답변 본문을 작성한다.

```bash
python scripts/essay_check.py --plan 작성설계.md
```

## 초안 검토 체크포인트

초안 본문을 임시로 만든 뒤 내용 검토와 표현 검토를 수행하고 `phase`가 `draft_review`인 블록을 기록한다.

작성한 문항의 예시는 다음과 같다.

```json
{
  "id": "1",
  "answer_status": "valid",
  "answer_present": true,
  "experience_question": true,
  "reflection_required": false,
  "fatal_issues": [],
  "recommended_issues": [],
  "missing_information": [],
  "follow_up_questions": [],
  "content_checks": {
    "all_subquestions_answered": true,
    "question_type_fit_verified": true,
    "facts_verified": true,
    "role_verified": true,
    "material_fit_verified": true,
    "judgment_action_result_connected": true,
    "reader_effect_clear": true,
    "reflection_requirement_met": null,
    "experience_meaning_present": true
  }
}
```

필수 답변의 근거가 되는 개인 사실이 미확인이면 `missing_information`에 적고 해당 문항을 보류한다. 확인할 질문은 `follow_up_questions`에 둔다. 문안이 이미 충분하면 표현이나 강조를 고르기 위한 선택 질문만 남아 있어도 제출 후보로 검토할 수 있다.

보류한 문항에는 답변을 만들지 않는다.

```json
{
  "id": "2",
  "answer_status": "deferred",
  "answer_present": false,
  "experience_question": true,
  "reflection_required": true,
  "fatal_issues": [],
  "recommended_issues": [],
  "missing_information": ["의견 차이를 조율한 실제 경험"],
  "follow_up_questions": ["의견 차이가 있었고 본인이 조율한 경험을 알려주세요."]
}
```

문서 수준에는 표현과 글자 수 검토 상태를 함께 기록한다.

`content_checks`는 [주장과 문맥](essay-composition.md)의 네 가지 내용 기준과 사실 검토 결과를 기록한다. 소재 적합성은 `question_type_fit_verified`, `material_fit_verified`, 문장과 행동·결과의 연결은 `judgment_action_result_connected`, 처음 읽는 사람의 이해는 `reader_effect_clear`, 직접 요구한 성찰과 경험의 의미·강점·활용은 각각 `reflection_requirement_met`, `experience_meaning_present`에 대응한다. 업무 연결이 필수이면 `reader_review.application_quote`에 위 유형에 맞는 본문 한 문장 또는 한 줄을 그대로 인용한다. 인용은 본문 어디에 있어도 된다. 경험형의 `memorable_line`은 소제목 아래에서 선택한다. 명사형 소제목이 필수면 `reader_review.heading_noun`에 검토한 마지막 명사 어절을 그대로 기록한다. 의미와 명사 여부는 실제 문맥을 읽고 판정한다. 기존 필드의 true 값으로 내용 검토를 대신하지 않는다.

```json
"style_review": {
  "validator_run": true,
  "structural_passed": true,
  "candidates_reviewed": true,
  "character_count_checked": true
}
```

저장하는 모든 초안과 수정본에는 버전별 수정 기록도 넣는다. 첫 버전은 `previous_version`을 `null`로 두고, 이후 버전은 실제 이전 파일명을 기록한다.

```json
"revision": {
  "previous_version": null,
  "purpose": "문항에 맞는 첫 유효 초안 작성",
  "issue_ids": [],
  "changes": ["확인된 소재로 첫 답변 작성"],
  "resolved_issues": [],
  "remaining_issues": [],
  "remaining_fatal_issues": [],
  "character_count_impact": "첫 버전 850자",
  "all_identified_issues_reviewed": true
}
```

`changes`에는 문구 교체 목록만 쓰지 않고 판단, 정보 또는 구조가 실제로 어떻게 달라졌는지 적는다. 검토에서 발견한 전체 이슈를 확인하기 전에는 `all_identified_issues_reviewed`를 `true`로 두지 않는다. 우선순위가 높은 몇 건만 고친 채 남은 필수 문제를 생략해서는 안 되며, 미해결 치명 이슈가 하나라도 있으면 저장 가능한 초안으로 통과하지 않는다.

문서 상태는 다음과 같다.

- 모든 문항이 기본 요건을 충족해 `valid`: `valid_draft` (사용자 채택 전 초안이며 남은 권장 문제·선택은 별도 기록)
- `valid`와 `deferred`가 함께 있음: `partial_draft`
- 하나라도 `needs_revision`: `needs_revision`
- 모두 `deferred`: `blocked`
- 모든 문항이 `valid`이고 권장 문제 처리 및 최종 표현·제출 형식 검토까지 마침: `final_candidate` (기계 검사만으로 승격하지 않음)

`needs_revision`은 저장할 결과가 아니라 자동 수정과 재검사의 입력이다. 오류를 수정할 수 없고 새로운 사용자 사실이 필요하면 해당 문항을 `deferred`로 바꾸고 이유와 질문을 기록한다. `needs_revision`과 모든 문항이 보류된 `blocked`는 검사 실패로 반환한다.

첫 전체 제출 후보를 제시할 때는 [최종 검사](essay-delivery.md#4-최종-검사와-상태)를 실행한다. 버전 3은 기존 요건과 함께 실물 자료, 작성 설계, 독자 입력·지적, 이전 판본을 확인한다. 일반 검사는 이 검증을 대신하지 않는다.

버전 3의 설계 단독 검사, `--body-only`와 `--require-final-candidate`는 작성 문항의 필수 조건 및 선언한 유형과 활용 여부의 모순을 검사한다. 마지막 검사는 해결 이슈마다 `recheck_quote`도 해당 답변과 대조한다. 유형 분류나 예외 근거의 타당성, 문제 해소는 메인이 원문과 대조한다. 이전 기록을 일반 모드로 함께 읽을 때는 새 인용을 소급 요구하지 않는다.

초안 검토 블록의 형식만 확인할 때는 다음 명령을 쓴다.

```bash
python scripts/validate_essay_checkpoint.py 자소서.md
```

검사기를 실행했으나 종료 코드가 0이 아니면 오류를 고치기 전 기계 검사 완료로 보고하지 않는다. 실행 불가 환경의 수동 검토는 위 예외를 따른다.

일부 문항만 보류된 `partial_draft`는 통과할 수 있다. 이때는 유효한 답변만 본문에 싣고 보류 문항에는 답변을 만들지 않는다. 문항별 완료와 보류 수, 필요한 경험 조건과 사용자 질문을 기록해 번호가 붙은 `부분초안`으로 저장한다. 사용자 답변을 받은 다음에는 이전 파일을 덮어쓰지 않고 다음 번호의 새 버전에서 전체 문항을 다시 검사한다.

## 근거 연결

새 작성 설계는 문서 수준에 `evidence_mapping_required: true`를 둔다. 각 write 문항에는 하위 질문별 `evidence_map`을 작성한다.

```json
"evidence_map": [
  {
    "subquestion": "설계의 subquestions에 기록한 필수 하위 질문",
    "source": "공통자료/경력_프로젝트_소재.md#F1",
    "claim": "해당 원본에서 사용자에게 확인된 행동과 결과"
  }
]
```

작성본의 valid 문항에는 `answer_evidence`를 추가한다.

```json
"answer_evidence": [
  {
    "source": "공통자료/경력_프로젝트_소재.md#F1",
    "quote": "직원은 반납된 악기의 번호를 다시 입력할 필요가 없어졌습니다.",
    "scope": "번호 입력이 사라진 범위는 바코드가 있는 악기의 반납이다. 새 악기를 등록할 때는 번호를 입력해야 했다."
  }
]
```

검사기는 모든 하위 질문에 출처와 확인된 주장이 연결됐는지 확인한다. `essay_check.py`는 답변의 source가 작성 설계에 등록됐는지, quote가 실제 답변 본문에 존재하는지도 확인한다. source는 실제로 읽은 사실 원본의 위치 또는 사실 ID여야 한다. 이 검사는 출처 문서의 진위나 인용의 의미를 자동으로 판정하지 않는다.

기존 체크포인트에 evidence_mapping_required가 없으면 기존 형식으로 검사한다. 새 작성 설계와 주요 수정에서 근거 연결을 추가하며, 이전 파일을 일괄 수정하지 않는다.

### 결과와 원본 범위 확인

[새 제출 후보 검사](essay-delivery.md#4-최종-검사와-상태)에서 새 독자 응답을 등록한 경험형 문항에 적용한다. 검사를 이미 마친 판본에는 새 기록을 소급 요구하지 않는다. 순수 정보·계획 문항에 경험을 만들지 않는다.

- 설계가 시험 결과 자체만 묻는 경험형일 때만 `writing_requirements.result_only_quote`에 범위를 한정하는 문항 원문의 연속 구절을 넣고 `basis`에 이유를 적는다. 예를 들어 “동일 조건에서 재측정한 값만 기재하세요”가 해당한다. 일반적인 해결 과정·극복·성취 경험에서는 키를 생략한다. 실제 시험만 했다는 이유로 이 예외를 쓰지 않는다. 질문이 성찰·강점·직무 연결을 함께 요구하면 예외를 쓰지 않는다.
- [독자 응답](essay-reader-rubric.md#packet으로-받은-독자-검토)의 `ending.effect`는 마지막 문장이 하는 일, `ending.closure`는 이 자리에서 경험을 마쳐도 되는 근거다. 변화·이해는 본문 한 문장이나 한 줄로 뒷받침한다. 결과만 요구한 예외는 독자와 설계의 문항 인용 중 하나가 다른 하나를 포함해야 한다. 분류가 다르면 실제 문항부터 대조한다. `missing`은 해당 지적을 처리하고 재독하기 전까지 사실 검증·제출 후보 검사를 막는다. 독자 응답에만 쓰는 필드를 작성본에 복제하지 않는다.
- 메인은 인용한 변화·이해가 원자료와 본문에 있는지 독립적으로 판단하고, 실제 구절에 근거해 `reader_review.question_fit`을 적는다. 결과가 남는다는 이유만으로 `experience_meaning_present`를 참으로 두지 않는다. 결과 자체만 요구한 경우에는 질문 범위 안에서 의미를 판정한다.

- `reader_review.outcome_quote`는 앞서 제시한 문제나 문항에 답하는 결과·변화·배움이 읽히는 본문 한 문장 또는 한 줄이다. 위치는 자유롭다. 핵심 판단과 그 결과가 함께 읽히면 `memorable_line`과 같아도 된다. 반드시 마지막 줄을 쓰거나 새 문장을 붙일 필요는 없다.
- `selection`에서 고른 첫 사건과 출처가 같은 `answer_evidence` 중 적어도 한 항목에 `scope`를 둔다. 원본을 읽고 요약 뒤에도 남겨야 하는 조건이나 본인의 기여 범위를 짧게 적는다. 실제로 갈리는 조건이 없다면 확인한 행동과 대상을 적는다. 본문에 이 검토 문구를 옮기지 않는다.

새 제출 후보는 [독립 사실 검증](essay-delivery.md#독립-사실-검증)으로 각 인용을 해당 출처와 대조한다. 검증자 응답은 판본별 검증 기록에 보존한다. 작성자 판단과 검증자 결론을 같은 칸에 덮어쓰지 않는다.

## 판정의 한계

검사기는 [본문 독자 검토](essay-reader-rubric.md)의 의미 판단을 자동 수행하지 않는다. 검사 통과는 판정 기록의 형식이 완성됐다는 뜻이다. 문항 적합성·본인 역할·인과관계·경험의 의미·기업 연결은 실제 본문과 원본으로 검토해야 하며, 거짓 판정이나 빈약한 근거는 검사 통과로 정당화되지 않는다.
