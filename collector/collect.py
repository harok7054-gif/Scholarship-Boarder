"""Collect public scholarship announcements. No applicant data or linked files."""
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, date
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit, urljoin, urlunsplit, parse_qsl, urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo
from lxml import html

KST = ZoneInfo('Asia/Seoul')
BOT = 'ScholarshipBoarder'
UA = BOT + '/1.0 (+https://github.com/harok7054-gif/Scholarship-Boarder)'
SOURCES = {
    '한국장학재단': 'https://www.kosaf.go.kr/ko/notice.do',
    '이화여대': 'https://www.ewha.ac.kr/ewha/bachelor/scholarship-notice.do',
    '서울대 농생대': 'https://cals.snu.ac.kr/board/scholarship',
    '연세대 미래': 'https://ycms.yonsei.ac.kr/wsw/notice/scholarship-board.do',
    '경희대': 'https://janghak.khu.ac.kr/janghak/user/bbs/BMSR00040/list.do?menuNo=12300032',
    '가천대': 'https://www.gachon.ac.kr/kor/1146/subview.do',
    '동아대': 'https://www.donga.ac.kr/academics/scholarship/notices',
    '전주대': 'https://engin.jj.ac.kr/jj/community/notice03.do',
    '국민대': 'https://www.kookmin.ac.kr/user/kmuNews/notice/7/index.do',
    '동국대': 'https://www.dongguk.edu/article/JANGHAKNOTICE/list',
}
IGNORE = re.compile(r'결과|합격자|선발자|명단|수여식|선발\s*완료|지급\s*안내|지급일|오리엔테이션|사전교육|설문|포기자|근로지\s*배정|부정수급|등록금\s*납부|선정자|공지사항|최종\s*선발|장학금\s*수령')
TARGET = re.compile(r'장학|장려금|학업지원금|학비지원|학자금지원')
ENTRY = re.compile(r'모집|선발|신청|추천|선정|접수|지원사업|추가\s*공고|지원\s*공고|공모')
FULL = re.compile(r'(?<!\d)(20\d\d|\d\d)[.\-/]\s*(\d{1,2})[.\-/]\s*(\d{1,2})(?!\d)')
DAY = re.compile(r'(?<!\d)(?:(20\d{2}|\d{2})\s*[년./-]\s*)?(\d{1,2})\s*[월./-]\s*(\d{1,2})(?!\d)\s*(?:일|\.)?\s*(?:\([월화수목금토일]\))?\s*(?:(\d{1,2})(?::(\d\d)|시(?:\s*(\d\d?)분)?))?')
DETAIL = re.compile(r'articleNo=|bbsidx=|boardId=|seqNo=|artclView|/detail/|/view\.do|/article/bbs-|wr_id=|mode=view|/view/|/notice/7/\d+', re.I)


def norm(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def text_of(el):
    return norm(' '.join(el.itertext()))


def day_value(m, base):
    year, month, day = m.groups()[:3]
    try:
        y = int(year) if year else base.year
        y += 2000 if y < 100 else 0
        if not year and base.month >= 10 and int(month) < 4:
            y += 1
        return date(y, int(month), int(day))
    except ValueError:
        return None


def dates(title, description, base):
    # Only read a deadline in an explicit application context or a tilde in a title.
    for line in [title] + description.splitlines():
        if line != title and (not re.search('접수|신청|제출기간|지원기간|서류 제출', line)
                              or re.search('추천기한|합격|발표|대학에서|재단으로|학교에서|면접|동의기간', line)):
            continue
        hits = list(DAY.finditer(line))
        if not hits:
            continue
        for j, m in enumerate(hits):
            pre = line[:m.start()].rstrip()
            if not (re.search(r'[~∼～]|(?:기한|마감|접수기간|신청기간)\s*[:：]?$', pre[-4:]) or
                    re.match(r'\s*(?:마감|까지)', line[m.end():])):
                continue
            if j + 1 < len(hits) and re.search('[~∼～]', line[m.end():hits[j+1].start()]):
                continue
            end = day_value(m, base)
            if not end or not -2 <= (end-base).days <= 190:
                continue
            result = {'end': str(end)}
            if m[4] and int(m[4]) <= 23 and int(m[5] or m[6] or 0) < 60:
                result['time'] = f'{int(m[4]):02d}:{int(m[5] or m[6] or 0):02d}'
            if j > 0 and re.fullmatch(r'[\s~∼～부터]+', line[hits[j-1].end():m.start()]):
                start = day_value(hits[j-1], base)
                if start and start <= end:
                    result['start'] = str(start)
                    if hits[j-1][4] and int(hits[j-1][4]) < 24 and int(hits[j-1][5] or hits[j-1][6] or 0)<60:
                        result['begin'] = f'{int(hits[j-1][4]):02d}:{int(hits[j-1][5] or hits[j-1][6] or 0):02d}'
            return result
    return {}


def fields(title, description, base):
    out = dates(title, description, base)
    data = title + '\n' + description
    if re.search('이공계|자연과학|공학계열|공과대학|공과대학생|이공학', title):
        out['stem'] = True
    for line in data.splitlines():
        if len(line) > 380 or re.search(r'총\s*지원|전체\s*예산|최대\s*\d+명|등록금\s*납부액|환수|수혜액|이하인|연소득|누적금액',line):
            continue
        match = re.search(r'(?:1인(?:당)?|인당|장학금액|지급금액|지원금액|장학금\s*[:：]|지원\s*내용|생활비성)[:：\s]*(연간?|학기당|학기별|월|최대)?\s*([\d,]+)\s*(만)?\s*원',line)
        if match and 'amount' not in out:
            won = int(match[2].replace(',','') or 0) * (10000 if match[3] else 1)
            if 10000 <= won <= 100000000:
                out.update(amount=won/10000, money=(match[1] or '') + ' ' + f'{won/10000:g}만 원')
        if not re.search(r'또는|혹은|우대|예외|택\s*1|제외|초과|이상인 경우|미만인 경우|미충족|계속지원',line):
            for score, scale in re.findall(r'([0-4]\.\d{1,2})\s*/\s*(4\.[35])\s*(?:점)?\s*이상',line):
                if float(score) <= float(scale):
                    out.setdefault('gpa',{})[scale] = float(score)
            bracket = re.search(r'(?:소득분위|학자금\s*지원\s*구간|소득구간)\s*[:：]?\s*(10|[1-9])\s*(?:구간|분위)\s*(?:이내|이하)',line)
            if bracket:
                out['income'] = int(bracket[1])
    if '생활비' in data or '학업장려금' in title:
        out['type'] = '생활비'
    elif '등록금' in title:
        out['type'] = '등록금'
    if '국가장학' in title or '국가근로' in title:
        out['sector'] = '국가'
    elif re.search('재단|장학회|교외',title):
        out['sector'] = '민간·재단' if '재단' in title or '장학회' in title else '교외'
    return out


def safe(base, url):
    a,b = urlsplit(base),urlsplit(url)
    return b.scheme=='https' and b.netloc==a.netloc and not b.username and not b.password


def detail_url(el, base):
    href = el.get('href','').strip()
    if not href or href.startswith(('#','javascript:')):
        code = el.get('onclick','')+' '+href
        if 'janghak.khu.ac.kr' in base and (m:=re.search(r"['\(]\s*(\d{5,8})\b",code)):
            href = 'view.do?boardId='+m[1]+'&menuNo=12300032'
        else:
            return
    u = urljoin(base,href)
    if not safe(base,u) or not DETAIL.search(u) or re.search('down(load)?|attachNo=|fileidx=',u,re.I):
        return
    p = urlsplit(u)
    q = [(a,b) for a,b in parse_qsl(p.query) if a not in ('page','article.offset','articleLimit','currentPageNo','from','searchStr')]
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(sorted(q)),''))


def parse_list(tree, base, today):
    found = {}
    for a in tree.xpath('//a[@href or @onclick]'):
        label = text_of(a)
        if not TARGET.search(label) or not ENTRY.search(label) or IGNORE.search(label):
            continue
        url = detail_url(a, base)
        if not url:
            continue
        row = a.xpath('ancestor::tr[1]') or a.xpath('ancestor::li[1]')
        context = text_of(row[0]) if row else label
        datestamps = [day_value(d,today) for d in FULL.finditer(context)]
        posted = next((t for t in reversed(datestamps) if t and t<=today),None)
        if posted and (today-posted).days>100:
            continue
        label = re.sub(r'^(?:\s*(?:공지|\d{1,5}\s+|NEW|UPDATED)\s*)+', '',label)
        label = re.sub(r'(?:UPDATED|학생과|장학팀|학생지원팀|\s+20\d\d[.-]\d\d[.-]\d\d(?:\.|\s|$)).*$', '', label).strip()
        if 7 < len(label) < 190 and TARGET.search(label):
            found[url] = (label,posted)
    return found


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Client:
    def __init__(self, root):
        self.base = root
        self.http = build_opener(NoRedirect)
        self.robot = RobotFileParser()
        self.delay = 1.5
        self.last = 0
        try:
            robots = self.read(urljoin(root,'/robots.txt'), robots=True)
            self.robot.parse(robots.splitlines())
            self.delay = max(self.delay, self.robot.crawl_delay(BOT) or 0)
        except HTTPError as exc:
            if exc.code not in [404,410]:
                raise
            self.robot.parse([])

    def read(self,url,robots=False):
        for _ in range(3):
            if not safe(self.base,url) or (not robots and not self.robot.can_fetch(BOT,url)):
                raise PermissionError('robots or scope')
            time.sleep(max(0, self.delay-(time.monotonic()-self.last)))
            self.last = time.monotonic()
            try:
                with self.http.open(Request(url,headers={'User-Agent':UA,'Accept':'text/html,text/plain'}),timeout=12) as res:
                    if res.headers.get_content_type() not in ('text/html','text/plain','application/xhtml+xml'):
                        raise ValueError('content type')
                    data = res.read(2500001)
                    if len(data)>2500000:
                        raise ValueError('oversize')
                    try:
                        return data.decode('utf-8-sig')
                    except UnicodeError:
                        return data.decode('cp949',errors='replace')
            except HTTPError as exc:
                if exc.code not in (301,302,303,307,308):
                    raise
                url = urljoin(url,exc.headers['Location'])
        raise ValueError('redirect')


def body(raw):
    tree = html.fromstring(raw)
    for elem in tree.xpath('//script|//style|//header|//footer|//nav|//aside|//noscript|//form[@role="search"]'):
        elem.drop_tree()
    for selector in ('//*[contains(@class,"fr-view") or contains(@class,"artclView") or contains(@class,"b-con-box") or contains(@class,"view-con") or contains(@class,"board-view-content")]', '//article','//main'):
        items = tree.xpath(selector)
        if items:
            block = max(items,key=lambda it:len(text_of(it)))
            for e in block.xpath('.//p|.//br|.//li|.//tr|.//div'):
                e.tail='\n'+(e.tail or '')
            return '\n'.join(norm(line) for line in block.text_content().splitlines() if norm(line))[:12000]
    return ''


def error_message(exc):
    if isinstance(exc,HTTPError):
        return 'HTTP '+str(exc.code)
    if isinstance(exc,PermissionError):
        return '수집 범위 제한'
    return type(exc).__name__


def scan(item, old, now):
    name,base = item
    state = {'source':name,'url':base,'count':0}
    results = []
    try:
        client = Client(base)
        found = parse_list(html.fromstring(client.read(base)),base,now.date())
        if not found:
            state['error']='대상 링크 미확인'
        budget = 6
        for url,(title,posted) in list(found.items())[:35]:
            uid = sha256(url.encode()).hexdigest()[:16]
            prior = old.get(uid,{})
            if prior and prior.get('title')==title and prior.get('detailAt') and now-datetime.fromisoformat(prior['detailAt']) < timedelta(hours=24):
                results.append(prior)
                continue
            row = dict(id=uid,title=title,source=name,url=url,first=prior.get('first',now.isoformat()),auto=True)
            if posted:
                row['posted']=str(posted)
            desc = ''
            if budget:
                budget-=1
                try:
                    desc=body(client.read(url))
                    row['detailAt']=now.isoformat()
                except Exception as exc:
                    state['partial'] = error_message(exc)
                    if prior and prior.get('title')==title:
                        results.append(prior)
                        continue
            elif prior and prior.get('title')==title:
                results.append(prior)
                continue
            row.update(fields(title, desc, posted or now.date()))
            results.append(row)
        state['count']=len(results)
    except Exception as exc:
        state['error']=error_message(exc)
    print(json.dumps(state,ensure_ascii=False),flush=True)
    return state,results


def main(dest):
    now=datetime.now(KST).replace(microsecond=0)
    previous=json.loads(dest.read_text()) if dest.exists() else {}
    active={x['id']:x for x in previous.get('items',[]) if x.get('source') in SOURCES and
            (now.date()-date.fromisoformat(x.get('end') or x.get('posted') or x['first'][:10])).days < 100}
    states=[]
    with ThreadPoolExecutor(max_workers=5) as pool:
        for state,rows in pool.map(lambda kv:scan(kv,active.copy(),now),SOURCES.items()):
            states.append(state)
            active.update({r['id']:r for r in rows})
    if not any(s['count'] for s in states):
        raise RuntimeError('No usable board. Keeping last published feed.')
    output={'version':1,'checked':now.isoformat(),'sources':states,'items':sorted(active.values(),key=lambda r:r['id'])}
    tmp=dest.with_suffix('.tmp')
    tmp.write_text(json.dumps(output,ensure_ascii=False,indent=1)+'\n')
    tmp.replace(dest)


if __name__=='__main__':
    main(Path(sys.argv[1]))
