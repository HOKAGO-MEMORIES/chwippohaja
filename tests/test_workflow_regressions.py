from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import application_state as aps
import application_workspace as aw
import essay_check as ec
import workspace_setup as ws
from count_essay_characters import measure
from essay_rules import check_answers, validate_rules
from validate_essay_checkpoint import load_checkpoint, validate
from validate_essay_style import analyze
from validate_research_stage import validate_research_stage, validate_targets
from essay_fixtures import checkpoint, pre_draft, draft_review
import test_validate_research_stage as research_fixture


class WorkflowRegressions(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = (Path(self.temporary.name) / '취업').resolve()
        ws.apply_setup(self.root, 'local', '시즌', 'disabled', 'disabled', False)
        self.app = Path(aw.apply_application(self.root, '예시전자', '백엔드')['application'])
        self.plan = self.app / '02_작성중/01_설계.md'
        self.draft = self.app / '02_작성중/02_답변.md'
        self.plan.write_text(checkpoint(pre_draft()), encoding='utf-8')
        self.body = '[고객의 수요]\n문제를 확인하고 구조를 바꾼 뒤 결과를 검증했습니다.'
        self.write_draft()

    def write_draft(self, body=None, review=None, path=None):
        (path or self.draft).write_text('```text question=1\n' + (body or self.body) + '\n```\n' + checkpoint(review or draft_review()), encoding='utf-8')

    def run_check(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = ec.main([str(item) for item in args])
        return code, json.loads(output.getvalue())

    def check(self, *extra, plan=None, draft=None):
        return self.run_check('--plan', plan or self.plan, '--draft', draft or self.draft,
                              '--limit', '1:0:1500', *extra)

    def plan_check(self, *extra, plan=None):
        return self.run_check('--plan', plan or self.plan, '--limit', '1:0:1500', *extra)

    def test_precheck_runs_without_review_then_final_requires_review(self):
        self.draft.write_text('```text question=1\n'+self.body+'\n```', encoding='utf-8')
        code, result = self.check('--body-only')
        self.assertEqual(code, 0, result)
        self.assertEqual(result['check_scope'], 'body_only')
        self.assertFalse(result['content_review_verified'])
        self.assertTrue(result['counts'])
        self.assertEqual(self.check()[0], 2)
        self.write_draft()
        self.assertEqual(self.check()[0], 0)

    def test_unfinished_review_still_returns_actual_counts_and_style(self):
        review = draft_review()
        for key in review['style_review']:
            review['style_review'][key] = False
        self.write_draft(review=review)
        code, result = self.check('--limit', '1:0:5')
        self.assertEqual(code, 2)
        self.assertTrue(result['counts'])
        self.assertIsNotNone(result['style_totals'])
        self.assertTrue(result['style_blocks'])
        self.assertTrue(any('초과' in error for error in result['errors']))
        self.assertTrue(any('style_review' in error for error in result['errors']))

    def test_body_precheck_rejects_duplicate_missing_and_unknown_answers(self):
        for blocks in ('', '```text question=2\n'+self.body+'\n```',
                       ('```text question=1\n'+self.body+'\n```\n')*2):
            with self.subTest(blocks=blocks):
                self.draft.write_text(blocks, encoding='utf-8')
                self.assertEqual(self.check('--body-only')[0], 2)
        self.draft.write_text('```text\n'+self.body+'\n```', encoding='utf-8')
        self.assertEqual(self.check('--body-only')[0], 0)

    def test_body_only_requires_distinct_draft_file(self):
        self.assertEqual(self.run_check('--plan', self.plan, '--body-only')[0], 2)
        self.assertEqual(self.run_check('--plan', self.plan, '--draft', self.plan,
                                       '--body-only')[0], 2)

    def test_direct_api_and_cli_enforce_rule_limits(self):
        rules = {'1': {'max': 5}}
        rules_path = self.root/'rules.json'
        rules_path.write_text(json.dumps(rules), encoding='utf-8')
        for checker in (ec.check_pair, ec.check_body):
            self.assertFalse(checker(self.plan, self.draft, rules=rules)['valid'])
            self.assertTrue(checker(self.plan, self.draft,
                            limits=[{'id':'1','min':0,'max':1500}], rules=rules)['valid'])
        code, result = self.run_check('--plan', self.plan, '--draft', self.draft,
                                     '--body-only', '--rules', rules_path)
        self.assertEqual(code, 2)
        self.assertEqual(result['counts'], ec.check_body(self.plan, self.draft, rules=rules)['counts'])

    def test_draft_cannot_drop_planned_experience_requirement(self):
        review = draft_review()
        review['questions'][0]['experience_question'] = False
        self.write_draft(review=review)
        code, result = self.check()
        self.assertEqual(code, 2)
        self.assertTrue(any('experience_question' in error for error in result['errors']))

    def test_relative_sync_and_snapshot_match_absolute_paths(self):
        research_fixture.ValidateResearchStageTest().write_valid_documents(self.app)
        aps.sync(self.app, 'notion', 'verified', '외부 페이지 재조회 확인')
        expected = validate_targets([self.app], ['notion'])
        previous = Path.cwd()
        try:
            os.chdir(self.root)
            relative = self.app.relative_to(self.root)
            self.assertEqual(validate_targets([relative], ['notion']), expected)
            self.assertEqual(aps.snapshot(relative, 'research'), aps.snapshot(self.app, 'research'))
            self.assertTrue(aps.sync_verified(relative, 'notion'))
            with self.assertRaises(ValueError):
                validate_targets([relative, self.app])
        finally:
            os.chdir(previous)
        self.assertTrue(expected['complete'])

    def test_research_batch_keeps_corrupt_target_in_tally(self):
        research_fixture.ValidateResearchStageTest().write_valid_documents(self.app)
        broken = Path(aw.apply_application(self.root, '다른기업', '백엔드')['application'])
        (broken/'01_공고_JD/.application.json').write_bytes(b'\xff')
        result = validate_targets([broken, self.app], [])
        self.assertEqual(result['counts'], {'total':2, 'complete':1, 'incomplete':1})
        self.assertTrue(result['targets'][0]['validation']['errors'])
        with self.assertRaises(ValueError):
            validate_targets([])

    def test_registered_missing_question_blocks_plan_and_draft(self):
        code, result = self.plan_check('--limit', '2:0:1500')
        self.assertEqual(code, 2)
        self.assertFalse(result['valid'])
        self.assertEqual(self.check('--limit', '2:0:1500')[0], 2)

    def test_malformed_checkpoint_blocks_with_validation_result(self):
        self.assertEqual(self.check()[0], 0)
        broken = pre_draft()
        broken['questions'] = None
        self.plan.write_text(checkpoint(broken), encoding='utf-8')
        code, result = self.check()
        self.assertEqual(code, 2)
        self.assertFalse(result['valid'])

    def test_forbidden_summary_and_required_list_follow_employer_rules(self):
        rules = self.root/'rules.json'
        rules.write_text(json.dumps({'1': {'summary':'forbidden','body':'list','source':'기업의 공식 문항 안내'}}), encoding='utf-8')
        self.write_draft('- 요구사항을 확인했습니다.\n- 동료와 결과를 검증했습니다.')
        self.assertEqual(self.check('--rules', rules)[0], 0)
        self.write_draft('[요약]\n- 요구사항을 확인했습니다.')
        self.assertEqual(self.check('--rules', rules)[0], 2)

    def test_rule_change_without_source_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_rules({'1': {'summary':'forbidden'}}, ['1'])
        with self.assertRaises(ValueError):
            validate_rules({'2': {'summary':'required'}}, ['1'])

    def test_noun_and_sentence_summaries_are_not_blocked(self):
        self.assertTrue(analyze('[고객의 수요]\n본문입니다.', plain=True)['structural_valid'])
        self.assertTrue(analyze('[수요를 확인했습니다]\n본문입니다.', plain=True)['structural_valid'])

    def test_weighted_rules_enforce_actual_boundary(self):
        question = draft_review()['questions'][0]
        identifier = question['id']
        source = f'```text question={identifier}\n한글 A\n```'
        rules = {identifier: {'summary': 'optional', 'unit': 'non_ascii_double',
                              'source': '사용자 실측과 대조한 추정: 본문 한글 A = 6'}}
        limits = [{'id': identifier, 'min': 0, 'max': 6}]
        result = check_answers(source, [question], limits, rules)
        self.assertFalse(result['errors'])
        self.assertEqual(result['counts'][0]['measured'], 6)
        limits[0]['max'] = 5
        self.assertTrue(any('최대 5' in error for error in
                            check_answers(source, [question], limits, rules)['errors']))

    def test_tagged_blocks_bind_limits_by_id_even_when_reordered(self):
        q1 = draft_review()['questions'][0]
        q2 = copy.deepcopy(q1)
        q2['id'] = '2'
        source = '```text question=2\n[수요]\n길이가 긴 답변 본문입니다.\n```\n```text question=1\n[요약]\n짧음\n```'
        result = check_answers(source, [q1,q2], [{'id':'1','min':0,'max':9},{'id':'2','min':10,'max':100}], {})
        self.assertFalse(result['errors'])
        duplicate = source.replace('question=2','question=1')
        self.assertTrue(check_answers(duplicate,[q1,q2],[{'id':'1','min':0,'max':100},{'id':'2','min':0,'max':100}],{})['errors'])

    def test_counting_handles_korean_astral_unicode_spaces_and_newlines(self):
        text = '가 😀\n나'
        self.assertEqual(measure(text), 5)
        self.assertEqual(measure(text, 'utf16_units'), 6)
        self.assertEqual(measure(text, 'utf8_bytes'), 12)
        self.assertEqual(measure(text, whitespace='exclude'), 3)
        self.assertEqual(measure(text, line_endings='crlf'), 6)
        self.assertEqual(measure(text, line_endings='remove'), 4)

    def test_check_enforces_byte_limit_instead_of_character_limit(self):
        rules = self.root/'rules.json'
        rules.write_text(json.dumps({'1': {'summary':'forbidden','unit':'utf8_bytes','source':'공식 안내: UTF-8 바이트'}}), encoding='utf-8')
        self.write_draft('가나다')
        self.assertEqual(self.check('--limit','1:0:8','--rules',rules)[0], 2)
        self.write_draft('가나')
        self.assertEqual(self.check('--limit','1:0:8','--rules',rules)[0], 0)

    def test_invalid_limits_in_rules_are_rejected_even_for_plan_only_check(self):
        for bad in ({'max': True}, {'min': 10, 'max': 5}, {'min': '3'}):
            with self.assertRaises(ValueError):
                validate_rules({'1': bad}, ['1'])
        rules = self.root/'rules.json'
        rules.write_text(json.dumps({'1': {'min': 10, 'max': 5}}), encoding='utf-8')
        self.assertEqual(self.run_check('--plan', self.plan, '--rules', rules)[0], 2)
        rules.write_text(json.dumps({'1': {'min': None, 'max': 500}}), encoding='utf-8')
        self.assertEqual(self.run_check('--plan', self.plan, '--draft', self.draft, '--rules', rules)[0], 0)

    def test_duplicate_research_targets_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_targets([self.app, self.app / '.'])

    def test_claude_md_alone_does_not_make_a_folder_adoptable(self):
        folder = Path(self.temporary.name) / '다른프로젝트'
        folder.mkdir()
        (folder / 'CLAUDE.md').write_text('# 다른 프로젝트 지침\n', encoding='utf-8')
        self.assertEqual(ws.inspect_workspace(folder)['status'], 'nonempty')

    def test_rules_file_carries_question_limits(self):
        rules = self.root/'rules.json'
        rules.write_text(json.dumps({'1': {'max': 10}}), encoding='utf-8')
        self.assertEqual(self.run_check('--plan', self.plan, '--draft', self.draft, '--rules', rules)[0], 2)
        rules.write_text(json.dumps({'1': {'max': 500}}), encoding='utf-8')
        self.assertEqual(self.run_check('--plan', self.plan, '--draft', self.draft, '--rules', rules)[0], 0)
        with self.assertRaises(ValueError):
            validate_rules({'1': {'max': -1}}, ['1'])

    def test_parallel_applications_are_checked_independently(self):
        other = Path(aw.apply_application(self.root, '다른기업', '백엔드')['application'])
        other_plan = other / '02_작성중/01_설계.md'
        other_draft = other / '02_작성중/02_답변.md'
        other_plan.write_text(checkpoint(pre_draft()), encoding='utf-8')
        broken = draft_review()
        broken['document_status'] = 'needs_revision'
        self.write_draft(path=other_draft, review=broken)
        self.assertEqual(self.check()[0], 0)
        self.assertEqual(self.check(plan=other_plan, draft=other_draft)[0], 2)
        self.assertEqual(self.check()[0], 0)
        runs = self.root / '.chwippohaja' / 'runs'
        self.assertEqual(list(runs.glob('essay-*')) if runs.exists() else [], [])

    def test_current_research_ignores_preserved_old_incomplete_analysis(self):
        research_fixture.ValidateResearchStageTest().write_valid_documents(self.app)
        self.assertEqual(validate_research_stage(self.app)['status'],'complete')
        (self.app/'01_공고_JD/old_공고분석.md').write_text('# 이전 공고\n당시 접근 제한', encoding='utf-8')
        self.assertEqual(validate_research_stage(self.app)['status'],'partial')
        aps.select(self.app,'posting_analysis','01_공고_JD/예시전자_백엔드_공고분석.md','공식 공고 재확인 후 최신 분석 선택')
        self.assertEqual(validate_research_stage(self.app)['status'],'complete')

    def test_modified_selected_file_requires_explicit_reverification(self):
        research_fixture.ValidateResearchStageTest().write_valid_documents(self.app)
        path=self.app/'01_공고_JD/예시전자_백엔드_공고분석.md'
        aps.select(self.app,'posting_analysis',str(path),'현재 분석')
        path.write_text(path.read_text(encoding='utf-8')+'\n수정 사항',encoding='utf-8')
        self.assertEqual(validate_research_stage(self.app)['status'],'partial')
        aps.select(self.app,'posting_analysis',str(path),'수정 사항 재검증 완료')
        self.assertEqual(validate_research_stage(self.app)['status'],'complete')

    def test_older_adopted_draft_is_preserved_separately_from_submission(self):
        next_draft=self.draft.with_name('03_답변.md')
        self.write_draft(path=next_draft)
        aps.select(self.app,'essay',str(next_draft),'사용자 채택')
        aps.stage(self.app,'writing','valid_draft','문항과 사실 검사 통과')
        aps.stage(self.app,'submission','confirmed','사용자가 공식 제출 완료를 확인함')
        aps.select(self.app,'essay',str(self.draft),'사용자가 이전 버전을 다시 채택')
        state=aps.status_view(self.app)
        self.assertEqual(aps.current(self.app,'essay'),self.draft)
        self.assertNotIn('writing',state['stages'])
        self.assertEqual(state['stages']['submission']['status'],'confirmed')
        self.assertEqual(len(state['history']),4)

    def test_local_research_and_external_sync_recovery_are_independent(self):
        research_fixture.ValidateResearchStageTest().write_valid_documents(self.app)
        result=validate_targets([self.app],['notion'])
        self.assertTrue(result['targets'][0]['local_complete'])
        self.assertFalse(result['complete'])
        aps.sync(self.app,'notion','pending','권한이 부족하여 반영하지 못함')
        self.assertEqual(validate_targets([self.app],['notion'])['counts']['incomplete'],1)
        aps.sync(self.app,'notion','verified','페이지 재조회로 현재 링크와 속성 확인')
        self.assertTrue(validate_targets([self.app],['notion'])['complete'])
        path=self.app/'01_공고_JD/예시전자_기업리서치.md'
        path.write_text(path.read_text(encoding='utf-8')+'\n새 조사',encoding='utf-8')
        self.assertFalse(validate_targets([self.app],['notion'])['complete'])

    def test_multiple_research_targets_are_all_counted(self):
        research_fixture.ValidateResearchStageTest().write_valid_documents(self.app)
        empty = Path(aw.apply_application(self.root, '다른기업', '백엔드')['application'])
        result = validate_targets([self.app, empty])
        self.assertEqual(result['counts'], {'total': 2, 'complete': 1, 'incomplete': 1})
        self.assertFalse(result['complete'])

    def test_evidence_map_requires_all_subquestions_and_real_answer_excerpt(self):
        plan=pre_draft()
        plan['evidence_mapping_required']=True
        self.assertTrue(validate(plan))
        question=plan['questions'][0]
        question['evidence_map']=[{'subquestion':question['subquestions'][0], 'source':'공통자료/사례.md#F1', 'claim':'구조 변경과 결과 검증'}]
        self.assertFalse(validate(plan))
        self.plan.write_text(checkpoint(plan),encoding='utf-8')
        self.assertEqual(self.check()[0],2)
        review=draft_review()
        review['questions'][0]['answer_evidence']=[{'source':'공통자료/사례.md#F1','quote':'문제를 확인하고 구조를 바꾼 뒤 결과를 검증했습니다.'}]
        self.write_draft(review=review)
        self.assertEqual(self.check()[0],0)
        review['questions'][0]['answer_evidence'][0]['quote']='본문에 없는 말'
        self.write_draft(review=review)
        self.assertEqual(self.check()[0],2)

    def test_skill_templates_support_partial_then_complete_adopted_draft(self):
        self.body='[번호 재입력 제거]\n직원은 반납된 악기의 번호를 직접 입력해야 했습니다. 문제를 확인하고 구조를 바꾼 뒤 결과를 검증했습니다. 악기 바코드로 대여 기록을 찾게 해 직원이 번호를 다시 입력할 일이 사라졌습니다.'
        templates=Path(__file__).resolve().parents[1]/'assets/templates'
        plan_source=(templates/'자소서_작성설계.md').read_text(encoding='utf-8')
        draft_source=(templates/'자소서_작성본.md').read_text(encoding='utf-8')
        self.assertFalse((self.root/'작성템플릿').exists())
        profile=(self.root/'공통자료/경력_프로젝트_소재.md').read_text(encoding='utf-8')
        self.assertNotIn('- 연락처:',profile)
        self.assertNotIn('- 이메일:',profile)
        plan=load_checkpoint(plan_source)
        review=load_checkpoint(draft_source)
        self.assertTrue(validate(plan))
        self.assertTrue(validate(review))
        plan['document_status']='ready_partial'
        q1=plan['questions'][0]
        q1.update(pre_draft()['questions'][0])
        from test_essay_quality import brief
        q1['writing_brief']=brief()
        q1['writing_requirements'] = {'nominal_heading_required': True, 'company_application_required': False,
                                      'basis': '명사형 소제목을 쓰고 문항 1의 개선 과정과 결과를 설명한다.'}
        q1['detail_selection']=['문제와 변경 결과를 남기고 불필요한 구현 상세를 덜어냄']
        q1['evidence_map']=[{'subquestion':q1['subquestions'][0], 'source':'공통자료/사례.md#F1', 'claim':'문제 판단과 구조 개선 및 검증'}]
        plan['sources']={'공통자료/사례.md#F1': {'file':'material:사례.md', 'quote':'악기 바코드 조회'}}
        q1['prompt']='개선한 경험을 쓰세요.'
        q1['prompt_evidence']={q1['subquestions'][0]: {'quote':q1['prompt'], 'scope':'other'}}
        q1['selection']={'mode':'fixed','reason':'지정된 개선 경험','candidates':[
            {'event':'악기 바코드 조회','source':'공통자료/사례.md#F1'}]}
        q2=copy.deepcopy(q1)
        q2['prompt']='소통한 경험을 쓰세요.'
        q2.update({'id':'2','question_type':'소통','subquestions':['어떻게 의견을 조율했는가'],
                   'action':'defer','material_fit':'missing','material_fit_reason':'확인된 소통 경험이 없음',
                   'evidence':[],'evidence_map':[], 'missing_information':['실제 의견 조율 경험'],
                   'follow_up_questions':['다른 의견을 어떻게 조율했나요?']})
        plan['questions'].append(q2)
        review.update(draft_review())
        review.update(schema_version=3, reader_rubric_required=True)
        review['questions'][0]['reader_review']={'summary':brief(),'question_fit':'문제 판단과 구조 변경 및 결과를 설명함','issues':[]}
        review['document_status']='partial_draft'
        review['questions'][0]['answer_evidence']=[{'source':'공통자료/사례.md#F1','quote':'문제를 확인하고 구조를 바꾼 뒤 결과를 검증했습니다.'}]
        deferred={'id':'2','answer_status':'deferred','answer_present':False,
                  'experience_question':True,'reflection_required':False,'fatal_issues':[],
                  'recommended_issues':[],'missing_information':q2['missing_information'],
                  'follow_up_questions':q2['follow_up_questions']}
        review['questions'].append(deferred)
        from validate_essay_checkpoint import CHECKPOINT
        self.plan.write_text(CHECKPOINT.sub(lambda _:checkpoint(plan),plan_source),encoding='utf-8')
        self.draft.write_text(CHECKPOINT.sub(lambda _:checkpoint(review),draft_source)+'\n```text question=1\n'+self.body+'\n```\n',encoding='utf-8')
        self.assertEqual(self.check('--limit','2:0:1500')[0],0)
        original=self.draft.read_bytes()
        plan['document_status']='ready_full'
        q2.update({'action':'write','material_fit':'direct','material_fit_reason':'사용자가 대화와 합의 행동을 확인함',
                   'evidence':['사용자가 확인한 조율 사례'], 'missing_information':[], 'follow_up_questions':[],
                   'evidence_map':[{'subquestion':q2['subquestions'][0],'source':'공통자료/사례.md#F2','claim':'각자의 기준을 확인하고 합의안을 검증함'}]})
        plan['sources']['공통자료/사례.md#F2'] = {'file':'material:사례.md', 'quote':'기준 조율'}
        q2['selection']['candidates']=[{'event':'기준 조율','source':'공통자료/사례.md#F2'}]
        q2['writing_requirements']['basis'] = '명사형 소제목을 쓰고 문항 2의 실제 소통 경험을 설명한다.'
        q2['prompt_evidence']={q2['subquestions'][0]: {'quote':q2['prompt'], 'scope':'other'}}
        q2['writing_brief']={'direct_answer':'서로의 기준을 확인해 합의안을 함께 검증했다.',
                             'context':'팀원마다 합의 기준이 달랐다.',
                             'judgment_action':'각자의 기준을 묻고 합의안을 함께 확인했다.',
                             'outcome':'같은 기준으로 합의안을 검증할 수 있었다.'}
        next_plan=self.plan.with_name('03_설계.md')
        next_draft=self.draft.with_name('04_답변.md')
        next_plan.write_text(checkpoint(plan),encoding='utf-8')
        review['document_status']='valid_draft'
        q2_review=copy.deepcopy(review['questions'][0])
        q2_review['id']='2'
        q2_review['reader_review']={'summary':copy.deepcopy(q2['writing_brief']),
                                    'question_fit':'기준의 차이와 확인 행동, 공동 검증 결과를 설명함','issues':[]}
        q2_review['answer_evidence']=[{'source':'공통자료/사례.md#F2','quote':'서로의 기준을 확인하고 합의안을 함께 검증했습니다.'}]
        review['questions'][1]=q2_review
        review['revision']['previous_version']=self.draft.name
        self.assertEqual(self.plan_check('--limit','2:0:1500',plan=next_plan)[0],0)
        next_draft.write_text('```text question=1\n'+self.body+'\n```\n```text question=2\n[합의 기준의 확인]\n팀원마다 기준이 달랐습니다. 서로의 기준을 확인하고 합의안을 함께 검증했습니다. 같은 기준으로 결과를 확인할 수 있었습니다.\n```\n'+checkpoint(review),encoding='utf-8')
        self.assertEqual(self.check('--limit','2:0:1500',plan=next_plan,draft=next_draft)[0],0)
        self.assertEqual(self.draft.read_bytes(),original)
        aps.select(self.app,'essay',str(next_draft),'사용자가 완성본 채택')
        aps.stage(self.app,'writing','valid_draft','전체 문항 검토와 essay_check 통과')
        self.assertEqual(aps.status_view(self.app)['stages']['writing']['effective_status'],'valid_draft')

    def test_style_cli_uses_same_employer_rules_as_check(self):
        import subprocess
        rules=self.root/'rules.json'
        rules.write_text(json.dumps({'1':{'summary':'forbidden','body':'list','source':'공식 요구'}}),encoding='utf-8')
        self.write_draft('- 요구사항을 확인했습니다.')
        completed=subprocess.run([sys.executable,str(Path(ec.__file__).with_name('validate_essay_style.py')),
                                  '--strict','--rules',str(rules),str(self.draft)],capture_output=True,encoding='utf-8')
        self.assertEqual(completed.returncode,0,completed.stderr)
        self.assertTrue(json.loads(completed.stdout)['structural_valid'])


if __name__ == '__main__':
    unittest.main()
