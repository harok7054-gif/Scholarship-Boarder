"""Collect public scholarship announcements. No applicant data or linked files."""
import csv
import io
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
    'MBK장학재단': 'https://www.mbkscholars.org/kor/support/selection_list.html',
    '우양재단': 'https://www.wooyang.org/News/',
    '국립순천대': 'https://www.scnu.ac.kr/SCNU/na/ntt/selectNttList.do?bbsId=4489&mi=8692',
    '아주대': 'https://www.ajou.ac.kr/kr/ajou/notice_scholarship.do',
    '유원대': 'https://life.u1.ac.kr/u1/community/scholarship.do',
    '연세대 전기전자': 'https://yfl.yonsei.ac.kr/ee/community/academic_notice.do',
    '서울대 학부대학': 'https://snuc.snu.ac.kr/%EA%B3%B5%EC%A7%80%EC%82%AC%ED%95%AD/',
    '서울대 공대 산업공학': 'https://ie.snu.ac.kr/notice/',
    '한국장학재단': 'https://www.kosaf.go.kr/ko/notice.do?ctgrId1=0000000002',
    '이화여대': 'https://www.ewha.ac.kr/ewha/bachelor/scholarship-notice.do',
    '서울대 농생대': 'https://cals.snu.ac.kr/board/scholarship',
    '연세대 미래': 'https://ycms.yonsei.ac.kr/wsw/notice/scholarship-board.do',
    '경희대': 'https://janghak.khu.ac.kr/janghak/user/bbs/BMSR00040/list.do?menuNo=12300032',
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
DETAIL = re.compile(r'detail\.html\?id=|mod=document|nttSn=|articleNo=|bbsidx=|boardId=|seqNo=|artclView|/detail/|/view\.do|/article/bbs-|wr_id=|mode=view|/view/|/notice/7/\d+', re.I)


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
        if len(line)>480 or re.search('발표일|서류제출 및 가구원|이후 일자|연장 전',line):
            continue
        if line != title and (not re.search(r'접수|신청|제출\s*(?:기간|기한)|지원\s*기간|서류 제출', line)
                              or re.search('추천기한|합격|발표|대학에서|재단으로|학교에서|면접|동의기간|연수기간|활동기간', line)):
            continue
        hits = list(DAY.finditer(line))
        if not hits:
            continue
        for j, m in reversed(list(enumerate(hits))):
            pre = line[:m.start()].rstrip()
            if not (re.search(r'(?:[~∼～]\s*[‘’\x27]?|(?:기한|마감|접수기간|신청기간)\s*[:：]?)$', pre[-8:]) or
                    re.match(r'\s*(?:마감|까지)', line[m.end():])):
                continue
            if j + 1 < len(hits) and re.search('[~∼～]', line[m.end():hits[j+1].start()]):
                continue
            end = day_value(m, base)
            if not end or not -2 <= (end-base).days <= 190:
                continue
            if re.match(r'\s*(?:오전|오후)',line[m.end():]):
                continue
            result = {'end': str(end)}
            if m[4] and int(m[4]) <= 23 and int(m[5] or m[6] or 0) < 60:
                result['time'] = f'{int(m[4]):02d}:{int(m[5] or m[6] or 0):02d}'
            if j > 0 and re.fullmatch(r'[\s~∼～부터]+', line[hits[j-1].end():m.start()]):
                start = day_value(hits[j-1], base)
                if start and 0 <= (end-start).days <= 190:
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
    if re.search('온라인 신청|온라인 접수|홈페이지에서 신청|홈페이지를 통해 신청',description):
        out['method']='온라인 신청 절차와 제출 서류는 원문에서 확인하세요.'
    elif re.search('등기우편|등기 우편',description):
        out['method']='등기우편 관련 안내가 있습니다. 소인과 도착 기준을 구분해 확인하세요.'
    elif re.search('이메일.*제출|이메일.*접수|메일로 제출',description):
        out['method']='이메일 제출 관련 안내가 있습니다. 담당 부서와 서식은 원문을 확인하세요.'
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
        if 'dongguk.edu' in base and (m:=re.search(r'(?<!\d)(2\d{7})(?!\d)',code)):
            href = 'detail/'+m[1]
        elif 'kosaf.go.kr' in base and (m:=re.search(r'(?<!\d)(2\d{4})(?!\d)',code)):
            href = '?mode=view&seqNo='+m[1]
        elif 'janghak.khu.ac.kr' in base and (m:=re.search(r"['\(]\s*(\d{5,8})\b",code)):
            href = 'view.do?boardId='+m[1]+'&menuNo=12300032'
        else:
            return
    u = urljoin(base,href)
    if len(u)>700 or not safe(base,u) or not DETAIL.search(u) or re.search('down(load)?|attachNo=|fileidx=',u,re.I):
        return
    p = urlsplit(u)
    q = [(a,b) for a,b in parse_qsl(p.query) if a not in ('page','article.offset','articleLimit','currentPageNo','from','searchStr','q','t','pageid','currPage')]
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(sorted(q)),''))


def parse_list(tree, base, today):
    found = {}
    for a in tree.xpath('//a[@href or @onclick]'):
        label = text_of(a)
        if re.search('모집마감|마감완료|^종료|[가-힣]장학생 명단',label) or not TARGET.search(label) or not ENTRY.search(label) or IGNORE.search(label):
            continue
        url = detail_url(a, base)
        if not url or re.search(r'@|01[016789][- ]?\d{3,4}[- ]?\d{4}',label):
            continue
        row = a.xpath('ancestor::tr[1]') or a.xpath('ancestor::li[1]')
        context = text_of(row[0]) if row else label
        datestamps = [day_value(d,today) for d in FULL.finditer(context.replace(label,' '))]
        if not datestamps and (stamp:=re.search(r'\s(20\d\d[.-]\d\d[.-]\d\d)\.?\s*$',label)):
            datestamps = [day_value(FULL.search(stamp[1]),today)]
        posted = next((t for t in reversed(datestamps) if t and t<=today),None)
        if posted and (today-posted).days>100:
            continue
        label = re.sub(r'^(?:\s*(?:공지|진행|\d{1,4}\s+(?!년도|년|학년)|NEW|UPDATED)\s*)+', '',label)
        label = re.sub(r'(?:UPDATED|학생과|장학팀|학생지원팀|\s+20\d\d[.-]\d\d[.-]\d\d(?:\.|\s|$)).*$', '', label).strip()
        if 7 < len(label) < 190 and TARGET.search(label):
            found[url] = (label,posted)
    return found


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Client:
    def __init__(self, root, timeout=12, window=None):
        self.timeout=timeout
        self.until=time.monotonic()+window if window else None
        self.last_url=root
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

    def read(self,url,robots=False,public_data=False):
        for _ in range(3):
            if not safe(self.base,url) or (not robots and not self.robot.can_fetch(BOT,url)):
                raise PermissionError('robots or scope')
            wait=max(0, self.delay-(time.monotonic()-self.last))
            if self.until and time.monotonic()+wait>=self.until:
                raise TimeoutError()
            time.sleep(wait)
            self.last = time.monotonic()
            try:
                with self.http.open(Request(url,headers={'User-Agent':UA,'Accept':'text/html,text/plain'}),timeout=self.timeout) as res:
                    self.last_url=url
                    if not public_data and res.headers.get_content_type() not in ('text/html','text/plain','application/xhtml+xml'):
                        raise ValueError('content type')
                    limit = 12_000_000 if public_data else 6_000_000
                    data = res.read(limit+1)
                    if len(data)>limit:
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
    for elem in tree.xpath('//del|//s|//strike|//script|//style|//header|//footer|//nav|//aside|//noscript|//form[@role="search"]'):
        elem.drop_tree()
    for selector in ('//*[contains(@class,"fr-view") or contains(@class,"artclView") or contains(@class,"b-con-box") or contains(@class,"view-con") or contains(@class,"board-view-content") or contains(@class,"view_cont") or contains(@class,"b-content-box") or contains(@class,"board-view-contents") or contains(@class,"kboard-content") or contains(@class,"view-content") or contains(@class,"b-con")]', '//*[contains(@class,"view_content") or @id="bo_v_con" or @id="boardContent" or contains(@class,"board_txt") or contains(@class,"board_view") or contains(@class,"view_cont") or contains(@class,"board-view") or contains(@class,"se-main-container") or contains(@class,"board-contents") or contains(@class,"viewContent") or contains(@class,"view_tit_cont")]', '//article','//main'):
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
    if type(exc) is ValueError and str(exc) in ('content type','oversize','redirect','metadata','columns','no recent records'):
        return str(exc)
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
            if prior and prior.get('revision')==2 and prior.get('title')==title and prior.get('detailAt') and now-datetime.fromisoformat(prior['detailAt']) < timedelta(hours=24):
                results.append(prior)
                continue
            row = dict(revision=2,id=uid,title=title,source=name,url=url,first=prior.get('first',now.isoformat()),auto=True)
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


# Daily check of KOSAF's monthly open dataset (no API token or applicant data).
REGISTRY='한국장학재단 공공데이터'
REGISTRY_INFO='https://www.data.go.kr/data/15028252/fileData.do'
METADATA='https://www.data.go.kr/tcs/dss/selectFileDataDownload.do?fileDetailSn=1&publicDataPk=15028252'
DOWNLOAD='https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId={}&fileDetailSn=1'


def parse_csv(raw,now):
    # Keep the recent window used for the public boards. Never fetch applicant URLs.
    raw=raw.lstrip('\ufeff \n\r')
    reader=csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames or '상품명' not in reader.fieldnames or '모집종료일' not in reader.fieldnames:
        raise ValueError('columns')
    entries={}
    for row in reader:
        def get(key, size=125):
            txt=norm(row.get(key))
            if not txt or txt in ('해당없음','해당 없음','-','정보없음','없음'):
                return ''
            txt=re.sub(r'\S+@\S+|0\d{1,3}-\d{3,4}-\d{4}','',txt)
            return txt[:size]+('…' if len(txt)>size else '')
        def stamp(key):
            nums=re.sub(r'[^0-9]','',get(key))
            if len(nums)==8:
                try:
                    return datetime.strptime(nums,'%Y%m%d').date()
                except ValueError:
                    pass
        title,org=get('상품명'),get('운영기관명')
        end,start=stamp('모집종료일'),stamp('모집시작일')
        if not title or not org or '교통사고 생계지원금' in title or '장학' not in get('상품구분') or not end or not start or end<start:
            continue
        if (now.date()-end).days>=100 or start>now.date()+timedelta(days=366):
            continue
        homepage=get('홈페이지 주소',450).strip()
        if homepage.startswith('www.'):
            homepage='https://'+homepage
        try:
            v=urlsplit(homepage)
            if v.scheme not in ('http','https') or not v.netloc or v.username or ' ' in homepage:
                homepage=REGISTRY_INFO
        except ValueError:
            homepage=REGISTRY_INFO
        key='|'.join(('kosaf',org,title,str(start),get('학년구분'),get('학과구분')))
        uid=sha256(key.encode()).hexdigest()[:16]
        kind=get('운영기관구분')
        sector=('지자체' if '지방' in kind or '지자체' in kind else '민간·재단' if '민간' in kind or '재단' in kind else
                '대학' if '대학' in kind else '국가' if '정부' in kind or '공공' in kind else '교외')
        if '한국장학재단' in org:
            homepage=homepage.replace('.dopg=', '.do?pg=')
            sector='국가'
        if sector=='교외' and re.search('장학회|재단',org):
            sector='민간·재단'
        money=get('지원내역 상세내용',190)
        conditions=[get(c) for c in ['성적기준 상세내용','소득기준 상세내용','특정자격 상세내용','지역거주여부 상세내용','자격제한 상세내용']]
        condition=' · '.join(x for x in conditions if x)
        details=fields(title,'\n'.join(conditions[:2]+[money]),start)
        for attr in ('time','begin','start','end','sector'):
            details.pop(attr,None)
        if '등록금' in money and '생활비' not in money:
            details['type']='등록금'
        if '생활비' in money and '등록금' not in money:
            details['type']='생활비'
        simple=money.split('※')[0].lstrip('○●・ -').strip()
        if simple.count('원')>1 and len(re.findall(r'\d+\s*(?:만|백만)?\s*원',simple))>1:
            details.pop('money',None)
            details.pop('amount',None)
        elif (m:=re.fullmatch(r'(학기당|월|연|최대|1인당)?\s*([\d,]+(?:\.\d+)?)\s*(만)?\s*원',simple)):
            value=float(m[2].replace(',','')) / (1 if m[3] else 10000)
            if 0<value<=10000:
                details.update(money=(m[1] or '')+f'{value:g}만 원',amount=value)
        elif (m:=re.search(r'활동시급\s*([\d,]+)\s*원$',simple)):
            details.update(money='시급 '+format(int(m[1].replace(',','')),',')+'원',type='근로')
        elif not details.get('money') and len(simple)<=16 and simple:
            details['money']=simple
        if '이공계' in get('학과구분') and '인문' not in get('학과구분'):
            details['stem']=True
        obj=dict(id=uid,auto=True,registry=True,source=REGISTRY,title=title,org=org,url=homepage,
                 sector=sector,start=str(start),end=str(end),**details)
        if condition: obj['condition']=condition
        if money: obj['benefit']=money
        docs=get('제출서류 상세내용',170)
        if docs: obj['documents']=docs
        entries[uid]=obj
    return list(entries.values())


def organization_name(name):
    return re.sub(r'^(?:(?:\(재단법인\)|\(재\)|\(사\)|\(재단\)|재단법인|사단법인|사회복지법인|공익법인)\s*)+', '',norm(name))


def directory(raw,now,code):
    """Index annual scholarship operators, keeping them separate from direct checks."""
    orgs={}
    for row in csv.DictReader(io.StringIO(raw.lstrip('\ufeff \n\r'))):
        if '장학' not in norm(row.get('상품구분')):
            continue
        name=organization_name(row.get('운영기관명'))
        if len(name)<2 or '@' in name or len(name)>88:
            continue
        k=name.replace(' ','')
        kind=norm(row.get('운영기관구분'))
        record=orgs.setdefault(k,{'name':name,'kind':kind,'urls':[], 'examples':[]})
        site=norm(row.get('홈페이지 주소')).strip()
        if site.startswith('www.'):
            site='https://'+site
        try:
            u=urlsplit(site)
            if (u.scheme in ('http','https') and re.fullmatch(r'[a-zA-Z0-9.-]+\.[a-zA-Z]{2,9}',u.netloc)
                    and '..' not in u.netloc and u.netloc.lower() not in record['urls']):
                record['urls'].append(u.netloc.lower())
        except ValueError:
            pass
        product=norm(row.get('상품명'))
        if product and len(record['examples'])<4 and product not in record['examples'] and '@' not in product:
            record['examples'].append(product[:90])
    return {'checked':now.isoformat(),'file':code,'url':REGISTRY_INFO,'items':sorted(orgs.values(),key=lambda r:r['name'])}


def registry(old,now,previous,index_path):
    saved=[v for v in old.values() if v.get('registry')]
    old_info=next((s for s in previous.get('sources',[]) if s['source']==REGISTRY),{})
    if old_info.get('format')!=3 or not index_path.is_file():
        old_info={}
    if old_info.get('checked','')[:10]==str(now.date()) and not old_info.get('error') and saved:
        return dict(old_info,count=len(saved)),saved
    info={'format':3,'source':REGISTRY,'url':REGISTRY_INFO,'count':0,'checked':now.isoformat()}
    try:
        client=Client(REGISTRY_INFO)
        meta=json.loads(client.read(METADATA,public_data=True))
        code=meta.get('atchFileId','')
        if not re.fullmatch(r'FILE_[0-9]+',str(code)):
            raise ValueError('metadata')
        info['file']=code
        if saved and old_info.get('file')==code and not old_info.get('error'):
            rows=saved
        else:
            raw=client.read(DOWNLOAD.format(code),public_data=True)
            rows=parse_csv(raw,now)
            if rows:
                index=directory(raw,now,code)
                print('Directory:',len(index['items']),'operators',flush=True)
                index_path.write_text(json.dumps(index,ensure_ascii=False,indent=1)+'\n')
        if not rows:
            raise ValueError('no recent records')
        info['count']=len(rows)
    except Exception as exc:
        info['error']=error_message(exc)
        rows=saved
    print(json.dumps(info,ensure_ascii=False),flush=True)
    return info,rows


def main(dest):
    if __package__:
        from . import providers
    else:
        import providers
    extra=providers.load_providers()
    allowed=set(SOURCES)|{v[1] for v in extra}
    now=datetime.now(KST).replace(microsecond=0)
    previous=json.loads(dest.read_text()) if dest.exists() else {}
    active={x['id']:x for x in previous.get('items',[]) if (x.get('source') in allowed or x.get('registry')) and
            (now.date()-date.fromisoformat(x.get('end') or x.get('posted') or x['first'][:10])).days < 100}
    state,rows_registry=registry(active,now,previous,dest.with_name('directory.json'))
    active={k:v for k,v in active.items() if not v.get('registry')}
    # On rule migrations re-evaluate announcements from the previous pilot.
    legacy={s['source'] for s in previous.get('sources',[]) if s.get('home') and s.get('rule')!=providers.ARCHIVE}
    state['group']='공공데이터'
    states=[state]
    old=active.copy()
    with ThreadPoolExecutor(max_workers=5) as pool:
        for state,rows in pool.map(lambda kv:scan(kv,old,now),SOURCES.items()):
            state['checked']=now.isoformat()
            state['group']='민간·재단' if state['source'] in ('MBK장학재단','우양재단') else ('공공기관' if state['source']=='한국장학재단' else '대학')
            states.append(state)
            active.update({r['id']:r for r in rows})
    more,items=providers.collect(extra,old,previous.get('sources',[]),now,force='--refresh-providers' in sys.argv)
    states.extend(more)
    migrated=legacy & {s['source'] for s in more if not s.get('error') and not s.get('partial')}
    active={k:v for k,v in active.items() if not (v.get('provider') and v.get('source') in migrated)}
    active.update(items)
    active.update({r['id']:r for r in rows_registry})
    if not any(s['count'] and s['checked']==now.isoformat() for s in states if s['source']!=REGISTRY):
        raise RuntimeError('No usable board. Keeping last published feed.')
    output={'version':1,'checked':now.isoformat(),'sources':states,'items':sorted(active.values(),key=lambda r:r['id'])}
    print(f'Feed: {len(active)} records, {sum(bool(v.get("end")) for v in active.values())} with deadlines')
    tmp=dest.with_suffix('.tmp')
    tmp.write_text(json.dumps(output,ensure_ascii=False,indent=1)+'\n')
    tmp.replace(dest)


if __name__=='__main__':
    main(Path(sys.argv[1]))
