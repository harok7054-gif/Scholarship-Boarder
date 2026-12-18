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

class OfficialData(unittest.TestCase):
    def test_public_csv(self):
        from collector.collect import parse_csv
        from datetime import datetime
        data='운영기관명,상품명,상품구분,모집시작일,모집종료일,홈페이지 주소,운영기관구분\n'+\
             '학교,이공계 장학,장학금,2026-12-01,20270102,https://example.org,민간\n'+\
             '학교,은행 대출,대출,2026-12-01,20270102,,정부\n'
        rows=parse_csv(data,datetime(2026,12,18))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['end'],'2027-01-02')
        self.assertEqual(rows[0]['sector'],'민간·재단')
    def test_deadline_correction(self):
        self.assertEqual(dates('장학생 선발 ~12/18 17:00 변경 ~12/20 18:00', '',NOW)['time'],'18:00')
    def test_csv_amount_and_official_url(self):
        from collector.collect import parse_csv
        from datetime import datetime
        data='운영기관명,상품명,상품구분,모집시작일,모집종료일,홈페이지 주소,지원내역 상세내용\n'+\
             '한국장학재단,이공계 장학,장학금,2026-12-01,20270102,https://www.kosaf.go.kr/ko/scholar.dopg=x,○ 120만원※ 참고\n'
        r=parse_csv(data,datetime(2026,12,18))[0]
        self.assertEqual(r['url'],'https://www.kosaf.go.kr/ko/scholar.do?pg=x')
        self.assertEqual(r['sector'],'국가')
        self.assertEqual(r['amount'],120)
    def test_operator_index(self):
        from collector.collect import directory
        data='운영기관명,상품명,상품구분,홈페이지 주소\n'+\
             '(재)재단,신입 장학,장학금,https://www.example.org/board?id=10\n'+\
             '재단법인 재단,졸업 장학,장학금,https://fake@example.org/\n'+\
             '비대상,융자,대출,http://example1.org\n'
        idx=directory(data,NOW,'test')['items']
        self.assertEqual(len(idx),1)
        self.assertEqual(idx[0]['urls'],['www.example.org'])
        self.assertEqual(idx[0]['examples'],['신입 장학','졸업 장학'])
