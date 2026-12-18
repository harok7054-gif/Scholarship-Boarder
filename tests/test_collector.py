import unittest
from datetime import date
from lxml import html
from collector.collect import parse_list,fields,dates,safe
BASE='https://school.ac.kr/notices'
NOW=date(2026,12,10)

class Capture(unittest.TestCase):
    def test_rollover(self):
        self.assertEqual(dates('학생 모집 (12. 1.~1. 5.(화) 17:30까지)','',NOW),{'start':'2026-12-01','end':'2027-01-05','time':'17:30'})
    def test_title(self):
        self.assertEqual(dates('장학생 모집 (~12월 20일(일))','',NOW),{'end':'2026-12-20'})
    def test_wrong_date(self):
        self.assertEqual(dates('장학생 모집','합격 발표 12. 22.\n대학에서 재단으로 서류 제출 ~1. 5.',NOW),{})
    def test_notices(self):
        raw='<table><tr><td><a href="?articleNo=9&mode=view">2027년 이공계 장학생 선발 안내</a></td><td>26.12.08</td></tr></table>'
        tree=html.fromstring(raw+'<a href="?articleNo=10">장학생 선발 결과 안내</a><a href="https://no.test/view.do">다른 장학생 모집</a>')
        self.assertEqual(list(parse_list(tree,BASE,NOW).values()),[('2027년 이공계 장학생 선발 안내',date(2026,12,8))])
    def test_safe(self):
        self.assertFalse(safe(BASE,'https://school.ac.kr@evil.example/article'))
        self.assertFalse(safe(BASE,'javascript:alert()'))
    def test_criteria(self):
        data=fields('이공계 장학금 신청','장학금액: 학기당 300만원\n성적 3.5/4.5 이상\n소득분위 8구간 이하',NOW)
        self.assertEqual([data['amount'],data['income'],data['gpa'],data['stem']],[300,8,{'4.5':3.5},True])
