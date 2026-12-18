"""Read-only checks of the curated public scholarship providers in providers.tsv.

Never visit URLs taken directly from the operator directory. Only follow public
navigation/notice links within each configured HTTPS origin and its robots rules.
"""
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlunsplit, quote, parse_qsl, urlencode, unquote
from urllib.error import HTTPError, URLError
from lxml import html

if __package__:
    from . import collect as c
else:
    import collect as c

KINDS={'민간·재단':'민간·재단','지역재단':'지자체','공공기관':'국가','대학':'대학'}
HIDDEN=re.compile(r'login|logout|[?&]token=|sessionid|boardwrite|password|download|filedown|attach|fileidx|del(?:ete)?\.|confirm|/edit/|modify|register|\.pdf|\.xlsx?|\.hwp|\.docx?|\.zip|\.gif|\.jpe?g|\.png|^mailto:|javascript:|^(?:tel|data):|/admin/',re.I)
NEWS=re.compile(r'공지사항|공지게시판|장학공지|장학소식|선발공고|모집공고|장학생모집|장학생선발|알림사항|공지·공고|재단소식|알림마당|새소식|공지및공고|공지/공고|^공지$|^notice[s]?$',re.I)
OTHER=re.compile(r'장학사업|장학안내|장학금안내|사업공고|사업안내|장학지원|장학정보|장학생안내|재단공지|장학게시판|알림방|장학공고')
PAGE=re.compile(r'장학|학비지원|학업지원|육영|학자금|학업장려|scholarship|장려금',re.I)
EXCLUDE=re.compile(r'초등학생|중학생|고등학생|고교생|고교장학생|중고생|고등학교|초중고|중고등학생|수여|전달식|소감문|장학증서|장학금기탁|장학금기부|홍보대사|졸업생선발|결과|합격|수혜후기|지원후기|초중등|동문회|임원|장학금전달|장학금수여|선정공고|선발완료|면접|장학퀴즈|채용|수기공모|연수단|수료식|선발명단|기부금|멘토링후기|감사편지|접수마감안내|기금모금|모집종료')
BAD_SITE=re.compile(r'도메인.{0,8}(?:판매|만료|파킹)|도박사이트|카지노사이트|실시간바카라|domain for sale|buy this domain|웹호스팅 서비스가 만료',re.I)
STRIP=re.compile(r'[\s·•ㆍ_.,()\-·\[\]【】/]+')
STAMP=re.compile(r'(?<!\d)(20\d\d|\d\d)[./년-]\s*(\d{1,2})[./월-]\s*(\d{1,2})(?!\d)')
ARCHIVE='2026-12-v3'

def load_providers(path=None):
    rows=[]
    hosts=set()
    names=set(c.SOURCES)
    for line in (path or Path(__file__).with_name('providers.tsv')).read_text().splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        kind,name,site=line.split('\t')
        host=urlsplit(site).netloc
        key=host.removeprefix('www.')
        if (kind not in KINDS or not re.fullmatch(r'https://[a-z0-9.-]+\.[a-z]{2,9}/[^\s]*',site)
                or '..' in host or key in hosts or name in names):
            raise ValueError('duplicate or invalid provider: '+name)
        rows.append((kind,name,site))
        hosts.add(key)
        names.add(name)
    return rows

def public_url(root,base,href):
    if not href or len(href)>620 or href.startswith('#'):
        return
    try:
        u=urlsplit(urljoin(base,href.strip()))
        if not c.safe(root,u.geturl()) or HIDDEN.search(unquote(u.path+'?'+u.query)) or '\\' in href:
            return
        if any(q in unquote(href) for q in ('@','\r','\n')):
            return
        args=[(k,v) for k,v in parse_qsl(u.query) if not k.startswith(('utm_','PHPSESSID','fbclid','jsessionid','returnUrl'))]
        if any(k.lower() in ('action','act','mode','do','cmd','task') and re.search('write|post|edit|remove|delete|update|insert|send|apply|submit|report',v,re.I) for k,v in args):
            return
        path=quote(u.path,safe='/:;,+@~%-_.!()')
        return urlunsplit((u.scheme,u.netloc,path,urlencode(args),''))
    except ValueError:
        return

def notice_date(a,label,today):
    row=a.xpath('ancestor::tr[1]') or a.xpath('ancestor::li[1]') or a.xpath('ancestor::article[1]')
    context=c.text_of(row[0]) if row else c.text_of(a.getparent())
    if len(context)>520:
        context=''
    external=context.replace(label,'',1)
    stamps=list(STAMP.finditer(external))
    if not stamps:
        stamps=[m for m in STAMP.finditer(label) if m.start()==0 or m.end()>=len(label)-2 and not re.search(r'[~∼～]',label)]
    for m in stamps[::-1]:
        parsed=c.day_value(m,today)
        if parsed and parsed.year>=2000:
            return parsed

def parts(tree,root,base,today):
    """Find public navigation and date-supported student announcements."""
    targets={}
    menus={}
    board=False
    for a in tree.xpath('//a[@href]'):
        label=c.norm(c.text_of(a) or a.get('title') or a.get('aria-label') or ' '.join(a.xpath('.//img/@alt')))
        if not label or len(label)>235 or re.search(r'@|01[016789][- ]?\d{3,4}[- ]?\d{4}',label):
            continue
        dest=public_url(root,base,a.get('href'))
        if not dest or dest in (base,root):
            continue
        token=STRIP.sub('',label)
        if len(token)<=22:
            rank=(60 if re.search('장학공지|선발공고|모집공고|장학소식|장학공고',token) else
                  48 if '공지사항' in token else 40 if NEWS.search(token) else 20 if OTHER.search(token) else 0)
            if rank and not re.search(r'기부|초중고|고등학교|회원가입',token) and not re.search(r'wr_id=|articleNo=|mod=document|bmode=view|mode=view|[?&]idx=\d+',dest,re.I):
                menus[dest]=max(menus.get(dest,0),rank)
        if len(token)<6:
            continue
        if STAMP.search(label) or c.DETAIL.search(dest) or re.search(r'[?&](?:no|uid|idx|seq|id|bidx|vid|num|nttId|postId)=\d+|/notice/\d+',dest,re.I):
            if PAGE.search(token) or '공지' in token:
                board=True
        discipline=re.sub(r'장학관|장학숙|장학재단|장학연구재단|장학문화재단|장학회|장학금기부','',token)
        if not PAGE.search(discipline) or not c.ENTRY.search(token) or c.IGNORE.search(token):
            continue
        if re.search(r'선발현황|장학생선정공고|^대학원|구간산정신청|장학생선발안내포스터|무역챔프|공고마감|^\s*(?:마감|종료|완료)|선정발표|[차종]발표|대학원장학생|학자금대출|자선금|업그레이드|장학금지급|기숙사입사|수상자|오디션|장학생[가-힣]*네트워크|초중고생|감사글|임용|마감되었습니다|지급완료|최종발표|활동보고',token) or re.match(r'^\s*[\[【(]\s*(?:모집)?마감',label):
            continue
        if re.search(r'고등학생|고교생|중학생|초등학생|고교장학생|고등학교|초중고|중고등학생|중고생|대학원생',token) and not re.search('대학생|학부생|대학장학생|대학신입생',token):
            continue
        if EXCLUDE.search(token) and not re.search('대학생|대학부|학부생|대학장학',token):
            continue
        if re.search('합격|수여|전달식|감사편지|모집종료|모집결과|접수종료|선발공고결과|심사평|기부|지원후기|봉사후기|선발완료|명단|면접|장학회임원|장학회이사|채용|추첨결과|공모전|설문조사',token):
            continue
        posted=notice_date(a,label,today)
        if posted and (today-posted).days not in range(100):
            continue
        years={int(n) for n in re.findall(r'(?<!\d)(20\d\d)(?=\s*(?:년|학년|[./-]|학기))',label)}
        if not posted and (not years or not years.intersection({today.year,today.year+1})):
            continue
        if not posted and not re.search(r'선발|모집|공고|선정',token):
            continue
        if not posted and max(years,default=0)<=today.year and today.month>=4:
            continue
        if posted and years and max(years)<today.year:
            continue
        if not posted and years=={today.year} and today.month>8 and re.search(r'상반기|1학기',token):
            continue
        if years and max(years)<today.year-1:
            continue
        label=re.sub(r'^(?:아랫글|윗글|다음글|이전글|다음 글|이전 글|보도자료)\s*[:：]?\s*','',label).strip()
        if len(label)%2 and label[:len(label)//2]==label[len(label)//2+1:]:
            label=label[:len(label)//2]
        title=re.sub(r'^[\s\d]{1,4}\s+(?=\[|20\d\d)|^\s*(?:NEW|공지)\s*(?=\[|20\d\d)','',label)
        title=re.sub(r'\s*(?:Read More|자세히 보기|더보기|바로가기|새 글|새창 열림|NEW|\d+회)\s*$','',title,flags=re.I)
        if posted:
            title=re.sub(r'\s*'+str(posted).replace('-',r'[./-]')+r'\.?\s*$','',title)
        title=re.sub(r'^(?:공지|공고)?\s*20\d\d[.\-/]\d\d[.\-/]\d\d\.?\s+', '', title)
        if len(title.strip())<9:
            continue
        targets[dest]=(title.strip()[:155],posted)
    return targets,menus,board

def why(exc):
    if isinstance(exc,URLError) and not isinstance(exc,HTTPError):
        if 'certificate' in str(exc.reason).lower() or 'ssl' in str(exc.reason).lower():
            return '인증서 확인 실패'
        if 'timed out' in str(exc.reason).lower():
            return '응답 지연'
        return '연결 실패'
    if isinstance(exc,ValueError) and str(exc)=='no usable content':
        return '본문 미확인'
    if isinstance(exc,TimeoutError):
        return '응답 지연'
    return c.error_message(exc)

def fetch(provider,old,now,prior,force=False):
    category,name,site=provider
    if (not force and prior.get('home')==site and prior.get('checked') and prior.get('rule')==ARCHIVE
            and now-datetime.fromisoformat(prior['checked'])<timedelta(minutes=345 if prior.get('error') else 45)):
        return prior,[]
    state=dict(source=name,home=site,url=site,group=category,checked=now.isoformat(),count=0,rule=ARCHIVE)
    records=[]
    began=time.monotonic()
    try:
        client=c.Client(site,timeout=10,window=40)
        base=site
        candidates={}
        seen=set()
        found={}
        scholarship=False
        board=False
        best=0
        for pos in range(3):
            seen.add(base)
            try:
                raw=client.read(base)
                if pos==0 and len(raw)<16000:
                    # Several Korean public sites use a literal client-side landing path.
                    destination=re.search(r"""(?:\b(?:window\.)?location(?:\.href)?\s*=\s*|\blocation\.replace\(\s*|<meta[^>]+?\burl\s*=\s*)['"]?([./a-zA-Z0-9_-]{1,110})['"]""",raw,re.I)
                    if destination:
                        route=public_url(site,client.last_url,destination[1])
                        preview=html.fromstring(raw)
                        if route and route!=client.last_url and not preview.xpath('//a[@href]') and not re.search('error|로그인|접근.*제한',raw,re.I):
                            raw=client.read(route)
                actual=client.last_url
                seen.add(actual)
                tree=html.fromstring(raw)
                for el in tree.xpath('//script|//style|//noscript|//template'):
                    el.drop_tree()
                content=c.text_of(tree)
                if BAD_SITE.search(content[:2600]) or len(content)<20:
                    raise ValueError('no usable content')
                posts,menus,listing=parts(tree,site,actual,now.date())
                found.update(posts)
                relevant=bool(PAGE.search(content))
                scholarship=scholarship or relevant
                isboard=bool(posts or listing or (pos and candidates.get(base,0)>=40 and
                             (len(STAMP.findall(content))>=2 or len(tree.xpath('//table//tr'))>3)))
                board=board or isboard
                rank=1000*bool(posts)+200*isboard+80*relevant+candidates.get(base,0)
                if rank>best:
                    state['url']=actual
                    best=rank
                candidates.update(menus)
            except Exception as exc:
                if pos==0:
                    raise
                state['partial']=why(exc)
            nextpages=[u for u in candidates if u not in seen]
            if not nextpages or len(found)>=3 or time.monotonic()-began>25:
                break
            base=max(nextpages,key=candidates.get)
        state['scope']='board' if board and scholarship else 'scholarship' if scholarship else 'unverified'
        if not scholarship:
            state['error']='장학 안내 미확인'
        budget=2
        labels=set()
        for url,(title,posted) in list(found.items())[:18]:
            label=STRIP.sub('',title)
            if label in labels:
                continue
            labels.add(label)
            uid=sha256(url.encode()).hexdigest()[:16]
            prev=old.get(uid,{})
            if prev.get('title')==title and prev.get('detailAt') and now-datetime.fromisoformat(prev['detailAt'])<timedelta(hours=24):
                records.append(prev)
                continue
            desc=''
            row=dict(id=uid,title=title,url=url,org=name,source=name,provider=True,first=prev.get('first',now.isoformat()),
                     auto=True,sector=KINDS[category])
            if category=='대학':
                row['school']=name.split()[0]
                if (org:=re.search(r'[a-zA-Z가-힣]{2,16}(?:문화재단|장학재단|장학회|재단)',title)):
                    row['org']=org[0].removeprefix('재단법인')
                    row['sector']='민간·재단'
            if posted:
                row['posted']=str(posted)
            if budget and time.monotonic()-began<29:
                budget-=1
                try:
                    desc=c.body(client.read(url))
                    row['detailAt']=now.isoformat()
                except Exception as exc:
                    state['partial']=why(exc)
            if not desc and prev.get('title')==title and prev.get('detailAt'):
                records.append(prev)
                continue
            info=c.fields(title,desc,posted or now.date())
            info.pop('sector',None)
            if not posted and info.get('end') and str(now.year) not in title and str(now.year+1) not in title:
                info.pop('end',None)
                info.pop('time',None)
            row.update(info)
            records.append(row)
        state['count']=len(records)
    except Exception as exc:
        state['error']=why(exc)
    print(json.dumps(state,ensure_ascii=False),flush=True)
    return state,records

def collect(providers,old,prior,now,force=False):
    indexed={r['source']:r for r in prior}
    states=[]
    items={}
    with ThreadPoolExecutor(max_workers=12) as pool:
        for state,entries in pool.map(lambda p: fetch(p,old,now,indexed.get(p[1],{}),force),providers):
            states.append(state)
            items.update({r['id']:r for r in entries})
    print('Partners:',len(states),dict(Counter('items' if v['count'] else v.get('error') or v['scope'] for v in states)),flush=True)
    return states,items
