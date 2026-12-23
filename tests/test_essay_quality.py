"""Structural contracts for recorded explanations; not a prose quality scorer."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import essay_check
from validate_essay_checkpoint import validate
from essay_fixtures import pre_draft, draft_review, checkpoint


def brief():
    return {
        'direct_answer': '반납 시 악기 번호를 다시 입력하는 절차를 없앴다.',
        'context': '직원은 반납된 악기의 번호표를 보고 번호를 직접 입력했다.',
        'judgment_action': '악기 바코드로 대여 기록을 찾도록 바꿨다.',
        'outcome': '바코드를 읽으면 번호를 다시 입력하지 않고 반납할 수 있었다.',
    }


def plan_v2():
    plan = pre_draft()
    plan.update(schema_version=2, evidence_mapping_required=True)
    q = plan['questions'][0]
    q['writing_brief'] = brief()
    q['detail_selection'] = ['없어진 번호 입력 절차를 남기고 비교 기준 없는 처리 시간은 뺀다.']
    q['evidence_map'] = [{'subquestion': q['subquestions'][0],
                          'source': 'facts.md#F1', 'claim': brief()['outcome']}]
    return plan


def review_v2():
    review = draft_review()
    review['schema_version'] = 2
    q = review['questions'][0]
    q['reader_review'] = {'summary': brief(),
                          'question_fit': '이전의 불편과 직접 바꾼 구조, 없어진 작업으로 개선을 설명한다.',
                          'issues': []}
    q['answer_evidence'] = [{'source': 'facts.md#F1', 'quote': '악기 바코드로 대여 기록을 찾도록 바꿨습니다.'}]
    return review


class EssayQualityContractTest(unittest.TestCase):
    def test_v1_remains_readable_without_new_review(self):
        self.assertEqual(validate(pre_draft()), [])
        self.assertEqual(validate(draft_review()), [])

    def test_new_plan_requires_explanation_and_information_selection(self):
        for field in ('writing_brief', 'detail_selection'):
            with self.subTest(field=field):
                plan = plan_v2()
                del plan['questions'][0][field]
                self.assertTrue(any(field in error for error in validate(plan)))
        self.assertEqual(validate(plan_v2()), [])

    def test_experience_requires_context_action_and_outcome(self):
        for field in ('direct_answer', 'context', 'judgment_action', 'outcome'):
            with self.subTest(field=field):
                plan = plan_v2()
                plan['questions'][0]['writing_brief'][field] = ' '
                self.assertTrue(any(field in error for error in validate(plan)))
                review = review_v2()
                del review['questions'][0]['reader_review']['summary'][field]
                self.assertTrue(any(field in error for error in validate(review)))

    def test_personal_values_do_not_require_invented_experience(self):
        plan, review = plan_v2(), review_v2()
        p, q = plan['questions'][0], review['questions'][0]
        p.update(experience_question=False, question_type='직장 선택 기준',
                 subquestions=['선택 기준'], material_fit_reason='사용자가 확인한 선택 기준',
                 evidence_map=[{'subquestion':'선택 기준','source':'facts.md#F2','claim':'동료에게 피드백을 받을 수 있는 조직'}],
                 writing_brief={'direct_answer':'동료에게 피드백을 받을 수 있는 조직을 원한다.'})
        q['experience_question'] = False
        q['reader_review']['summary'] = {'direct_answer': '동료 피드백을 선택 기준으로 제시한다.'}
        q['reader_review']['question_fit'] = '직장 선택 기준을 직접 설명한다.'
        self.assertEqual(validate(plan), [])
        self.assertEqual(validate(review), [])

    def test_partial_plan_does_not_force_brief_for_missing_facts(self):
        plan = plan_v2()
        deferred = copy.deepcopy(plan['questions'][0])
        deferred.update(id='2', action='defer', material_fit='missing',
                        material_fit_reason='당시 추가 목표가 확인되지 않음',
                        missing_information=['당시 이미 가능한 수준과 추가 목표'],
                        follow_up_questions=['당시 이미 가능한 수준에서 무엇을 추가로 달성하려 했나요?'])
        del deferred['writing_brief']
        del deferred['detail_selection']
        plan['questions'].append(deferred)
        plan['document_status'] = 'ready_partial'
        self.assertEqual(validate(plan), [])

    def test_pending_facts_block_valid_answers_but_optional_questions_do_not(self):
        plan, review = plan_v2(), review_v2()
        review['document_status'] = 'final_candidate'
        for record in (plan, review):
            with self.subTest(phase=record['phase']):
                question = record['questions'][0]
                question['follow_up_questions'] = ['같은 의미의 다른 표현을 선호하나요?']
                self.assertEqual(validate(record), [])
                question['missing_information'] = ['해당 성과에 대한 본인 기여 미확인']
                self.assertIn('미확정', ' '.join(validate(record)))

    def test_non_experience_answer_needs_prose_and_quotes_from_that_prose(self):
        plan, review = plan_v2(), review_v2()
        review['document_status'] = 'final_candidate'
        p, q = plan['questions'][0], review['questions'][0]
        p['experience_question'] = q['experience_question'] = False
        p['writing_requirements'] = {'nominal_heading_required': False,
                                     'company_application_required': False,
                                     'basis': '기업 지정 형식에 따라 선택 기준을 답한다.'}
        with tempfile.TemporaryDirectory() as temp:
            plan_path, draft_path = Path(temp)/'plan.md', Path(temp)/'draft.md'
            plan_path.write_text(checkpoint(plan), encoding='utf-8')

            def check(answer, quote, rule=None):
                q['answer_evidence'][0]['quote'] = quote
                draft_path.write_text(f'```text question=1\n{answer}\n```\n' + checkpoint(review),
                                      encoding='utf-8')
                return essay_check.check_pair(plan_path, draft_path, rules=rule,
                                              require_final_candidate=True)['errors']

            for answer in ('[동료 피드백]', '[동료 피드백]\n…'):
                errors = ' '.join(check(answer, '동료 피드백'))
                self.assertIn('소제목을 제외한 답변 본문', errors)
                self.assertIn('인용 구절', errors)
                self.assertFalse(essay_check.check_body(plan_path, draft_path)['valid'])
            for quote in ('동료 피드백', '.'):
                self.assertIn('인용 구절', ' '.join(check('[동료 피드백]\n협업.', quote)))
            self.assertEqual(check('[동료 피드백]\n협업.', '협업'), [])
            self.assertEqual(check('0', '0', {'1': {'summary': 'forbidden', 'source': '공식 양식'}}), [])
            self.assertEqual(check('- 협업', '협업', {'1': {'summary': 'optional', 'body': 'list',
                                                        'source': '공식 양식'}}), [])

    def test_true_checkboxes_cannot_replace_reader_review(self):
        review = review_v2()
        del review['questions'][0]['reader_review']
        self.assertTrue(any('reader_review' in error for error in validate(review)))
        self.assertEqual(validate(review_v2()), [])

    def test_open_issue_and_unrecorded_resolution_block_valid(self):
        review = review_v2()
        issue = {'id': 'R1', 'quote': '반납 처리에 17초가 걸렸습니다.',
                 'problem': '이전 시간과 비교되지 않아 개선 효과를 알 수 없음',
                 'status': 'open'}
        review['questions'][0]['reader_review']['issues'] = [issue]
        self.assertTrue(any('미해결 독해' in error for error in validate(review)))
        issue['status'] = 'resolved'
        self.assertTrue(any('resolution' in error for error in validate(review)))
        issue['resolution'] = '시간을 빼고 없어졌던 반복 작업을 설명했다. 본문에서 전후 차이를 확인했다.'
        self.assertTrue(any('revision.issue_ids' in error for error in validate(review)))
        review['revision']['issue_ids'] = ['R1']
        review['revision']['resolved_issues'] = ['R1']
        self.assertEqual(validate(review), [])

    def test_reader_choices_require_a_decision_and_reasons_only_when_made(self):
        review = review_v2()
        reader = review['questions'][0]['reader_review']
        choice = {'suggestion': '시험한 시각 생략', 'decision': 'apply',
                  'reason': '시각을 덜어도 사라진 입력 절차가 읽힌다.',
                  'recheck_quote': '악기 바코드로 대여 기록을 찾도록 바꿨습니다.'}
        for value in ([], [choice], [dict(choice, decision='keep')]):
            reader['choices'] = value
            self.assertEqual(validate(review), [])
        for value in (None, {}, [None], [dict(choice, decision='pending')],
                      [dict(choice, suggestion=' ')], [dict(choice, decision=[])],
                      [dict(choice, reason='...')], [dict(choice, recheck_quote=None)]):
            with self.subTest(value=value):
                reader['choices'] = value
                self.assertIn('choices', ' '.join(validate(review)))

    def test_choices_must_cite_their_own_final_answer(self):
        plan, review = plan_v2(), review_v2()
        plan['questions'][0]['writing_requirements'] = {
            'nominal_heading_required': False, 'company_application_required': False,
            'basis': '문항은 업무 개선 사례만 묻는다.'}
        reader = review['questions'][0]['reader_review']
        action = reader['memorable_line'] = '악기 바코드로 대여 기록을 찾도록 바꿨습니다.'
        plan['questions'].append(dict(plan['questions'][0], id='2'))
        review['questions'].append(copy.deepcopy(review['questions'][0]))
        review['questions'][1]['id'] = '2'
        result = '직원은 반납된 악기의 번호를 다시 입력할 필요가 없어졌습니다.'
        other = '동료가 악기를 직접 등록할 수 있었습니다.'
        choice = {'suggestion': '변경 결과는 생략', 'decision': 'keep',
                  'reason': '덜면 번호를 직접 입력하지 않아도 된다는 결과가 사라진다.', 'recheck_quote': result}
        reader['choices'] = [choice, {'suggestion': '제목에 해결한 문제를 표시', 'decision': 'apply',
                                     'reason': '없앤 작업이 분명해졌다.', 'recheck_quote': '[번호 재입력 해소]'}]
        with tempfile.TemporaryDirectory() as temp:
            p, d = Path(temp)/'plan.md', Path(temp)/'draft.md'
            p.write_text(checkpoint(plan), encoding='utf-8')

            def check(strict):
                review['document_status'] = 'final_candidate' if strict else 'valid_draft'
                d.write_text(f'```text question=1\n[번호 재입력 해소]\n{action} {result}\n```\n'
                             f'```text question=2\n[직접 등록]\n{action} {other}\n```\n' +
                             checkpoint(review), encoding='utf-8')
                return essay_check.check_pair(p, d, require_final_candidate=strict)['errors']

            for strict in (False, True):
                choice['recheck_quote'] = result
                self.assertEqual(check(strict), [])
                for stale in (other, '[직접 등록]', '다시 입력', '이전 원고에서 삭제한 문장입니다.'):
                    choice['recheck_quote'] = stale
                    self.assertIn('choices[0].recheck_quote', ' '.join(check(strict)))

    def test_scope_of_factual_answer_is_checked_before_writing(self):
        plan = plan_v2()
        q = plan['questions'][0]
        q.update(question_type='경력 확인', experience_question=False,
                 subquestions=['정규직 경력', '인턴 및 계약직 경력'],
                 writing_brief={'direct_answer': '해당 사항 없음'},
                 writing_requirements={'nominal_heading_required': False,
                                       'company_application_required': False,
                                       'basis': '경력 유무만 묻는 문항'},
                 evidence_map=[{'subquestion': '정규직 경력', 'source': '경력 기록', 'claim': '정규직 없음'}])
        self.assertIn('하위 질문', ' '.join(validate(plan, for_writing=True)))
        q['subquestions'] = ['정규직 경력']
        self.assertEqual(validate(plan, for_writing=True), [])
        q['subquestions'].append('인턴 및 계약직 경력')
        q['missing_information'] = ['인턴 및 계약직 경력']
        q['follow_up_questions'] = ['다른 직무 관련 경력이 있나요?']
        q['evidence_map'].append({'subquestion': q['subquestions'][1], 'source': '추가 확인', 'claim': '확인 중'})
        self.assertIn('미확정', ' '.join(validate(plan, for_writing=True)))
        q['missing_information'] = []
        q['follow_up_questions'] = []
        q['evidence_map'][1].update(source='사용자 답변', claim='인턴 및 계약직 경력도 없음')
        self.assertEqual(validate(plan, for_writing=True), [])

    def test_malformed_review_is_rejected_without_crashing(self):
        for value in (None, [], True, {'summary': [], 'question_fit': True, 'issues': {}},
                      {'summary': brief(), 'question_fit': '근거', 'issues': [None]}):
            with self.subTest(value=value):
                review = review_v2()
                review['questions'][0]['reader_review'] = value
                self.assertTrue(validate(review))

    def test_v2_requires_evidence_even_if_toggle_is_removed(self):
        plan = plan_v2()
        del plan['evidence_mapping_required']
        self.assertTrue(any('evidence_mapping_required' in error for error in validate(plan)))
        review = review_v2()
        review['questions'][0]['answer_evidence'] = []
        self.assertTrue(any('answer_evidence' in error for error in validate(review)))

    def test_check_rejects_review_downgrade_and_checks_actual_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan_path, draft_path = root/'plan.md', root/'draft.md'
            plan_path.write_text(checkpoint(plan_v2()), encoding='utf-8')
            body = '[번호 재입력 제거]\n악기 바코드로 대여 기록을 찾도록 바꿨습니다.'
            def check(review):
                draft_path.write_text('```text question=1\n'+body+'\n```\n'+checkpoint(review), encoding='utf-8')
                return essay_check.check_pair(plan_path, draft_path)
            review = review_v2()
            self.assertTrue(check(review)['valid'])
            review['schema_version'] = 1
            self.assertTrue(any('schema_version' in error for error in check(review)['errors']))
            review['schema_version'] = 2
            review['questions'][0]['answer_evidence'][0]['quote'] = '본문에 없는 성과'
            self.assertTrue(any('인용 구절' in error for error in check(review)['errors']))

    def test_memorable_line_must_be_body_text_and_is_required_for_final(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan_path, draft_path = root/'plan.md', root/'draft.md'
            plan_path.write_text(checkpoint(plan_v2()), encoding='utf-8')
            body = '[번호 재입력 제거]\n악기 바코드로 대여 기록을 찾도록 바꿨습니다.'
            def check(review):
                draft_path.write_text('```text question=1\n'+body+'\n```\n'+checkpoint(review), encoding='utf-8')
                return essay_check.check_pair(plan_path, draft_path)
            review = review_v2()
            review['questions'][0]['reader_review']['memorable_line'] = '본문에 없는 문장'
            self.assertTrue(any('memorable_line' in error for error in check(review)['errors']))
            review['questions'][0]['reader_review']['memorable_line'] = '악기 바코드로 대여 기록을 찾도록 바꿨습니다.'
            self.assertTrue(check(review)['valid'])
            review['document_status'] = 'final_candidate'
            self.assertTrue(check(review)['valid'])
            del review['questions'][0]['reader_review']['memorable_line']
            self.assertTrue(check(review)['valid'], 'documents written before the rubric stay valid')
            review['reader_rubric_required'] = True
            self.assertTrue(any('final_candidate' in error for error in check(review)['errors']))
            review['questions'][0]['reader_review']['memorable_line'] = 3
            self.assertTrue(validate(review))

    def test_plan_rubric_requirement_cannot_be_disabled_in_final_draft(self):
        with tempfile.TemporaryDirectory() as temp:
            plan_path, draft_path = Path(temp)/'plan.md', Path(temp)/'draft.md'
            plan = plan_v2()
            plan['reader_rubric_required'] = True
            plan_path.write_text(checkpoint(plan), encoding='utf-8')
            review = review_v2()
            review['document_status'] = 'final_candidate'
            body = '[번호 재입력 제거]\n악기 바코드로 대여 기록을 찾도록 바꿨습니다.'
            for marker in (None, False):
                if marker is not None:
                    review['reader_rubric_required'] = marker
                draft_path.write_text('```text question=1\n'+body+'\n```\n'+checkpoint(review), encoding='utf-8')
                result = essay_check.check_pair(plan_path, draft_path)
                self.assertFalse(result['valid'])
                self.assertTrue(any('memorable_line' in e for e in result['errors']))
            review['questions'][0]['reader_review']['memorable_line'] = body.splitlines()[1]
            draft_path.write_text('```text question=1\n'+body+'\n```\n'+checkpoint(review), encoding='utf-8')
            self.assertTrue(essay_check.check_pair(plan_path, draft_path)['valid'])

    def test_rubric_marker_must_be_boolean(self):
        for value in ('false', 1, None, []):
            plan = plan_v2()
            plan['reader_rubric_required'] = value
            self.assertTrue(any('reader_rubric_required' in e for e in validate(plan)))

    def test_recommended_issue_allows_draft_but_blocks_final(self):
        review = review_v2()
        review['questions'][0]['recommended_issues'] = ['R1: 판단 근거의 설명 보완']
        self.assertEqual(validate(review), [])
        review['document_status'] = 'final_candidate'
        self.assertTrue(any('권장 이슈' in e for e in validate(review)))
        review['questions'][0]['recommended_issues'] = []
        self.assertEqual(validate(review), [])

    def test_delivery_mode_requires_reviewed_final_candidate(self):
        with tempfile.TemporaryDirectory() as temp:
            plan_path, draft_path = Path(temp) / 'plan.md', Path(temp) / 'draft.md'
            body = '악기 바코드로 대여 기록을 찾도록 바꿨습니다.'

            def run(plan, review):
                plan_path.write_text(checkpoint(plan), encoding='utf-8')
                draft_path.write_text('```text question=1\n[번호 재입력 제거]\n' + body +
                                      '\n```\n' + checkpoint(review), encoding='utf-8')
                proc = subprocess.run([sys.executable, essay_check.__file__, '--plan', str(plan_path),
                                       '--draft', str(draft_path), '--require-final-candidate'],
                                      capture_output=True, encoding='utf-8')
                return proc.returncode, json.loads(proc.stdout)['errors']

            plan, review = plan_v2(), review_v2()
            plan['questions'][0]['writing_requirements'] = {
                'nominal_heading_required': False, 'company_application_required': False,
                'basis': '이 문항은 개선 경험을 묻는다.'}
            self.assertIn('final_candidate', ' '.join(run(plan, review)[1]))
            review['document_status'] = 'final_candidate'
            self.assertIn('memorable_line', ' '.join(run(plan, review)[1]))
            review['questions'][0]['reader_review']['memorable_line'] = body
            self.assertIn("버전 3", " ".join(run(plan, review)[1]))
            self.assertTrue(essay_check.check_pair(plan_path, draft_path)["valid"])
            review['questions'][0]['recommended_issues'] = ['R1: 경험과 결말의 관계 보완']
            self.assertIn('권장 이슈', ' '.join(run(plan, review)[1]))
            legacy = draft_review()
            legacy['document_status'] = 'final_candidate'
            self.assertIn('schema_version', ' '.join(run(pre_draft(), legacy)[1]))

    def test_submission_checks_precommitted_writing_requirements(self):
        with tempfile.TemporaryDirectory() as temp:
            plan_path, draft_path = Path(temp) / 'plan.md', Path(temp) / 'draft.md'
            plan, review = plan_v2(), review_v2()
            q = plan['questions'][0]
            review['document_status'] = 'final_candidate'
            reader = review['questions'][0]['reader_review']
            evidence = '악기 바코드로 대여 기록을 찾도록 바꿨습니다.'
            application = '비품을 반납할 때도 번호를 입력하지 않고 기록을 찾을 수 있도록 하겠습니다.'
            reader['memorable_line'] = evidence

            def write(title, *, use=True, application_text=application):
                plan_path.write_text(checkpoint(plan), encoding='utf-8')
                prose = evidence + ('\n\n' + application_text if use else '')
                draft_path.write_text(f'```text question=1\n{title}\n{prose}\n```\n' + checkpoint(review),
                                      encoding='utf-8')

            def check(strict=True, rules=None):
                return essay_check.check_pair(plan_path, draft_path, rules=rules,
                                              require_final_candidate=strict)['errors']

            title = '[번호 재입력 제거]'
            write(title)
            self.assertEqual(check(strict=False), [], 'legacy saved candidates stay readable')
            self.assertIn('writing_requirements', ' '.join(check()))
            req = q['writing_requirements'] = {
                'nominal_heading_required': True, 'company_application_required': True,
                'basis': '강점 문항과 최신 명사형 소제목 선호'}
            write(title)
            self.assertIn('heading_noun', ' '.join(check()))
            self.assertIn('application_quote', ' '.join(check(strict=False)))
            reader.update(heading_noun='제거', application_quote=application)
            write(title)
            self.assertEqual(check(), [])
            write(title, use=False)
            self.assertIn('application_quote', ' '.join(check()))
            reader['application_quote'] = '번호 재입력 제거'
            write(title)
            self.assertIn('application_quote', ' '.join(check()), 'title alone cannot establish use at work')
            reader['application_quote'] = '수 있도록'
            write(title)
            self.assertIn('application_quote', ' '.join(check()), 'a fragment cannot stand in for the application')
            reader['application_quote'] = '.'
            write(title, application_text='.')
            self.assertIn('application_quote', ' '.join(check()), 'punctuation alone is not an application quote')
            reader['application_quote'] = application
            reader['memorable_line'] = title
            write(title)
            self.assertIn('memorable_line', ' '.join(check()), 'title alone cannot evidence an experience')
            reader['memorable_line'] = '.'
            write(title)
            self.assertIn('memorable_line', ' '.join(check()), 'punctuation alone cannot evidence an experience')
            reader['memorable_line'] = evidence
            write('[반납 절차 개편]')
            self.assertIn('heading_noun', ' '.join(check()))
            for bad_title in ('[반복 입력을 없앴습니다]', '[반복 입력을 줄인다.]', ''):
                write(bad_title)
                self.assertIn('명사형', ' '.join(essay_check.check_body(plan_path, draft_path)['errors']))
            req['company_application_required'] = False
            reader.pop('application_quote')
            write(title, use=False)
            self.assertEqual(check(), [], 'experience-only question needs no invented company ending')
            forbidden = {'1': {'summary': 'forbidden', 'source': '공식 입력 안내'}}
            write('', use=False)
            self.assertIn('충돌', ' '.join(check(rules=forbidden)))
            req['nominal_heading_required'] = False
            write('', use=False)
            self.assertEqual(check(rules=forbidden), [])

    def test_application_scope_uses_task_labels_and_sourced_exceptions(self):
        plan = plan_v2()
        q = plan['questions'][0]
        req = q['writing_requirements'] = {
            'nominal_heading_required': False, 'company_application_required': False,
            'basis': '다른 문항에서 입사 후 계획을 묻는다.'}
        exception = {'source': '공식 문항 2', 'quote': '당시 행동과 결과만 기술하세요.'}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'plan.md'

            def errors():
                path.write_text(checkpoint(plan), encoding='utf-8')
                return ' '.join(essay_check.check_plan(path)['errors'])

            for label in ('직무 강점', '직무 관련 강점', '직무 강점 및 관련 경험 (교육 등)'):
                q['question_type'] = label
                self.assertIn('application_exception', errors())
            req['application_exception'] = exception
            self.assertEqual(errors(), '')
            for bad in (None, {}, {'source': '문항 2'}, dict(exception, quote=' '),
                        dict(exception, source='...'), dict(exception, quote=1)):
                req['application_exception'] = bad
                self.assertIn('application_exception', errors())
            req['application_exception'] = exception
            req['company_application_required'] = True
            self.assertIn('application_exception', errors())
            del req['application_exception']
            self.assertEqual(errors(), '')
            req['company_application_required'] = False
            q['question_type'] = '경험에서 배운 점'
            req['basis'] = '당시의 경험만 묻는다.'
            self.assertEqual(errors(), '')
            req['application_exception'] = exception
            self.assertIn('application_exception', errors())
            del req['application_exception']
            del q['writing_requirements']
            self.assertIn('writing_requirements', errors())

    def test_limited_strength_with_forbidden_heading_survives_all_checks(self):
        plan, review = plan_v2(), review_v2()
        q = plan['questions'][0]
        q['question_type'] = '직무 강점'
        req = q['writing_requirements'] = {
            'nominal_heading_required': False, 'company_application_required': False,
            'basis': '소제목 금지, 과거 경험으로 범위 제한'}
        review['document_status'] = 'final_candidate'
        action = '악기 바코드로 대여 기록을 찾도록 바꿨습니다.'
        review['questions'][0]['reader_review']['memorable_line'] = action
        rules = {'1': {'summary': 'forbidden', 'source': '기업 공통 지침'}}
        with tempfile.TemporaryDirectory() as temp:
            p, d = Path(temp)/'plan.md', Path(temp)/'draft.md'
            d.write_text(f'```text question=1\n{action}\n```\n' + checkpoint(review), encoding='utf-8')
            for limited in (False, True):
                if limited:
                    req['application_exception'] = {'source': '문항 1', 'quote': '당시의 경험만 쓰세요.'}
                p.write_text(checkpoint(plan), encoding='utf-8')
                for result in (essay_check.check_plan(p), essay_check.check_body(p, d, rules=rules),
                               essay_check.check_pair(p, d, rules=rules, require_final_candidate=True)):
                    self.assertEqual(result['valid'], limited, result['errors'])
                    if not limited:
                        self.assertIn('application_exception', ' '.join(result['errors']))

    def test_compound_application_cannot_be_disabled_during_revision(self):
        plan, review = plan_v2(), review_v2()
        q = plan['questions'][0]
        q['question_type'] = '지원동기'
        req = q['writing_requirements'] = {
            'nominal_heading_required': False, 'company_application_required': False,
            'basis': '강점과 활용을 묻는다.'}
        q['subquestions'] = ['직무 강점', '직무 활용']
        q['evidence_map'] = [dict(q['evidence_map'][0], subquestion=s) for s in q['subquestions']]
        review['document_status'] = 'final_candidate'
        reader = review['questions'][0]['reader_review']
        body = reader['memorable_line'] = '악기 바코드로 대여 기록을 찾도록 바꿨습니다.'
        use = '장비를 반납할 때도 바코드로 대여 기록을 찾을 수 있게 하겠습니다.'
        with tempfile.TemporaryDirectory() as temp:
            p, d = Path(temp)/'plan.md', Path(temp)/'draft.md'

            def check(strict=True):
                p.write_text(checkpoint(plan), encoding='utf-8')
                d.write_text(f'```text question=1\n[반납 절차 개선]\n{body} {use}\n```\n' +
                             checkpoint(review), encoding='utf-8')
                return ' '.join(essay_check.check_pair(p, d, require_final_candidate=strict)['errors'])

            self.assertEqual(check(False), '', 'legacy pair remains readable')
            self.assertIn('직무 활용', check())
            self.assertIn('직무 활용', ' '.join(essay_check.check_body(p, d)['errors']))
            req['application_exception'] = {'source': '다른 문항', 'quote': '계획을 적으세요.'}
            self.assertIn('application_exception', check())
            del req['application_exception']
            req['company_application_required'] = True
            self.assertIn('application_quote', check())
            reader['application_quote'] = use
            self.assertEqual(check(), '')

    def test_first_draft_resolution_requires_quote_from_current_answer(self):
        plan, review = plan_v2(), review_v2()
        plan['questions'][0]['writing_requirements'] = {
            'nominal_heading_required': False, 'company_application_required': False,
            'basis': '당시의 개선 경험을 묻는다.'}
        review['document_status'] = 'final_candidate'
        reader = review['questions'][0]['reader_review']
        action = reader['memorable_line'] = '악기 바코드로 대여 기록을 찾도록 바꿨습니다.'
        result = '악기를 반납할 때마다 번호를 입력하던 일이 사라졌습니다.'
        issue = {'id': 'R1', 'quote': '속도가 좋아졌습니다.', 'problem': '비교 기준이 없다.',
                 'status': 'resolved', 'resolution': '속도 대신 사라진 작업을 확인했다.'}
        reader['issues'] = [issue]
        review['revision'].update(issue_ids=['R1'], resolved_issues=['R1'])
        with tempfile.TemporaryDirectory() as temp:
            p, d = Path(temp)/'plan.md', Path(temp)/'draft.md'
            p.write_text(checkpoint(plan), encoding='utf-8')

            def check(current=result, strict=True):
                d.write_text(f'```text question=1\n[반납 절차 개선]\n{action} {current}\n```\n' +
                             checkpoint(review), encoding='utf-8')
                return ' '.join(essay_check.check_pair(p, d, require_final_candidate=strict)['errors'])

            self.assertEqual(check(strict=False), '')
            self.assertIn('recheck_quote', check())
            for bad in (issue['quote'], '입력하던 일', '.', None, ['R1']):
                issue['recheck_quote'] = bad
                self.assertIn('recheck_quote', check())
            issue['recheck_quote'] = result
            self.assertEqual(check(), '')
            self.assertIn('recheck_quote', check('반영 여부를 확인했습니다.'))
            issue.update(quote='[개선]', problem='변경 내용을 알 수 없다.',
                         recheck_quote='[반납 절차 개선]', resolution='제목에서 바꾼 작업이 읽힌다.')
            self.assertEqual(check(), '')

    def test_invalid_writing_requirements_fail_before_drafting(self):
        for spec in (None, {}, {'nominal_heading_required': 'false', 'company_application_required': True,
                                'basis': '문항 원문'}, {'nominal_heading_required': True,
                                'company_application_required': False, 'basis': ' '}):
            with self.subTest(spec=spec):
                plan = plan_v2()
                plan['questions'][0]['writing_requirements'] = spec
                self.assertIn('writing_requirements', ' '.join(validate(plan)))

    def test_style_rules_malformed_questions_returns_error_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rules = root/'rules.json'
            rules.write_text('{}', encoding='utf-8')
            draft = root/'draft.md'
            for questions in ([None], [{}], [{'id': []}]):
                review = draft_review()
                review['questions'] = questions
                draft.write_text(checkpoint(review), encoding='utf-8')
                result = subprocess.run([sys.executable,
                    str(Path(essay_check.__file__).with_name('validate_essay_style.py')),
                    '--strict', '--rules', str(rules), str(draft)],
                    capture_output=True, encoding='utf-8')
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('Traceback', result.stderr)

    def test_cli_rejects_missing_reader_record(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'draft.md'
            review = review_v2()
            del review['questions'][0]['reader_review']
            path.write_text(checkpoint(review), encoding='utf-8')
            result = subprocess.run([sys.executable,str(Path(essay_check.__file__).with_name('validate_essay_checkpoint.py')),
                                     '--json',str(path)],capture_output=True,encoding="utf-8")
            self.assertEqual(result.returncode, 2)
            self.assertFalse(json.loads(result.stdout)['valid'])


if __name__ == '__main__':
    unittest.main()
