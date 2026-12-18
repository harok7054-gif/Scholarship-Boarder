import unittest
from datetime import datetime
from unittest.mock import patch
from lxml import html
from collector import providers as p

BASE='https://example.org/'
NOW=datetime(2026,12,18,17,0)
PROVIDER=('민간·재단','테스트재단',BASE)

def extract(markup):
    return p.parts(html.fromstring('<main>'+markup+'</main>'),BASE,BASE,NOW.date())

class SourceBoard(unittest.TestCase):
    def test_config(self):
        providers=p.load_providers()
        self.assertGreaterEqual(len(providers)+len(p.c.SOURCES),100)
        self.assertEqual(len(set(x[2] for x in providers)),len(providers))
    def test_readonly(self):
        for href in ('javascript:go(14)','/bbs?mode=delete&id=2','/admin/add','/download.pdf','//external.example.org/a','https://user@example.org','http://example.org/','mailto:a@b.org','/view?token=123'):
            self.assertIsNone(p.public_url(BASE,BASE,href),href)
        self.assertEqual(p.public_url(BASE,BASE,'board/?id=1&utm_campaign=q#start'),BASE+'board/?id=1')
    def test_date_and_notice(self):
        found,menus,board=extract('<a href="notices">공지사항</a><table><tr><td><a href="/notice/7">2027학년도 장학생 선발</a></td><td>2026-12-06</td></tr></table>')
        self.assertTrue(board)
        self.assertIn(BASE+'notices',menus)
        self.assertEqual(str(found[BASE+'notice/7'][1]),'2026-12-06')
    def test_bad_items(self):
        for title in ('2027년 재단 장학생 선발 결과','2027년 장학생 모집 합격자 발표','2027년 장학숙 입사생 선발 공고','2027년 고등학생 장학생 모집 공고','2027년 장학재단 직원 채용 공고','2027년 장학생 1차 면접','[마감]2027년도 제2기 장학생 모집 공고','완료 2026 장학생 모집','2026학년도 1학기 장학생 모집','2027년 후원자 장학금 전달식','2027년 장학연구재단 연구자 선발 공고','대학 장학생 선정 공고','2027년도 장학생 신청자격 및 선발현황','[대학원] 2027년 장학금 신청 안내'):
            self.assertFalse(extract('<a href="/notice/4">'+title+'</a>')[0],title)
    def test_recency(self):
        self.assertFalse(extract('<li><a href="/notice/4">2026년도 장학생 선발</a><time>26.05.01</time></li>')[0])
        self.assertTrue(extract('<li><a href="/notice/4">학부 장학생 모집 안내</a><time>26.12.07</time></li>')[0])
    def test_dedup_label(self):
        caption='2027학년도 대학 장학생 선발 공지'
        found=extract('<a href="/notice/9">'+caption+' '+caption+'</a>')[0]
        self.assertEqual(found[BASE+'notice/9'][0],caption)
    def test_cache_and_manual_refresh(self):
        state={'home':BASE,'rule':p.ARCHIVE,'checked':NOW.isoformat(),'count':1,'source':PROVIDER[1]}
        with patch.object(p.c,'Client',side_effect=TimeoutError()) as client:
            self.assertEqual(p.fetch(PROVIDER,{},NOW,state),(state,[]))
            client.assert_not_called()
            again,_=p.fetch(PROVIDER,{},NOW,state,True)
            self.assertEqual(again['error'],'응답 지연')
    def test_overlapping_links_are_counted_once(self):
        client_html={BASE:'<a href="/notice">테스트 장학사업 공지사항</a><span>한국 대학생을 위한 장학사업 안내</span>',
            BASE+'notice':'<h1>장학생 선발 안내</h1><ul><li><a href="/notice/1">2027년 장학생 선발 공고</a>2026-12-12</li><li><a href="/notice/2">2027년 장학생 선발 공고</a>2026-12-12</li></ul>',
            BASE+'notice/1':'<main>신청기한 2027. 1. 10.(일) 17:00까지</main>'}
        class MockClient:
            def __init__(self,*args,**kwargs):
                self.last_url=BASE
            def read(self,site):
                self.last_url=site
                return client_html[site]
        with patch.object(p.c,'Client',MockClient):
            state,rows=p.fetch(PROVIDER,{},NOW,{})
        self.assertEqual(state['count'],1)
        self.assertEqual(state['scope'],'board')
        self.assertEqual(rows[0]['time'],'17:00')
        self.assertEqual(rows[0]['sector'],'민간·재단')
