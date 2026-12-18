export const pad=n=>String(n).padStart(2,'0')
export const fold=x=>String(x??'').normalize('NFKC').toLowerCase().replace(/\s+/g,'')
export const groups={가:[1,3],나:[4,6],다:[7,8],라:[9,9],마:[10,10]}
export const dayMs=86400000
export function clock(date=new Date()){
  const iso=new Date(+date+9*3600000).toISOString()
  return {today:iso.slice(0,10),time:iso.slice(11,16)}
}
export function offset(ymd,d){return new Date(Date.parse(ymd)+d*dayMs).toISOString().slice(0,10)}
export function status(item,now=clock()){
  if (!item.end) return {state:'일정 미확인',key:2,days:Infinity}
  const days=Math.round((Date.parse(item.end)-Date.parse(now.today))/dayMs)
  if (days<0 || (days===0 && item.time && item.time<=now.time)) return {state:'마감',key:3,days}
  if (item.start>now.today || (item.start===now.today && item.begin>now.time)) return {state:'접수 예정',key:1,days}
  return {state:'접수 중',key:0,days,urgent:days<=7}
}
export function hasProfile(p){return !!(p.school||p.grade||p.income||p.major||String(p.score??''))}
const univ=x=>fold(x).replaceAll('대학교','대').replaceAll('여자대','여대').replace('한국과학기술원','kaist')
const schoolAliases={'서울대':'서울대학교','동국대':'동국대학교','경희대':'경희대학교','연세대':'연세대학교','이화여대':'이화여자대학교','전주대':'전주대학교','국민대':'국민대학교','국립순천대':'국립순천대학교','동아대':'동아대학교','아주대':'아주대학교','유원대':'유원대학교'}
export function compare(r,p){
  const pass=[],fail=[],unknown=[]
  const add=(ok,key)=> (ok===undefined?unknown:ok?pass:fail).push(key)
  if(p.school){
    const a=univ(p.school), b=univ(r.school)
    if(!b) add(r.nationwide?true:undefined,'소속 대학')
    else if(a===b||a.startsWith(b+'(')) add(true,'소속 대학')
    else if(a.length<3||!a.includes('대')||a.includes(b)||b.includes(a)) add(undefined,'소속 대학')
    else add(false,'소속 대학')
  }
  if(p.grade) add(r.grades?.includes(+p.grade),'학년')
  if(p.major) add(r.stemOnly?['공학','자연과학'].includes(p.major):r.anyMajor?true:undefined,'전공 계열')
  if(p.income){
    const [lo,hi]=groups[p.income]||[Number(p.income),Number(p.income)]
    add(r.income==null?undefined:hi<=r.income?true:lo>r.income?false:undefined,'지원구간')
  }
  if(p.score!==''&&p.score!=null){
    const target=r.gpa?.[p.scale]
    if(!(r.freshExempt && p.grade==='1')) add(target==null||r.freshExempt&&!p.grade?undefined:Number(p.score)>=target?true:r.alternateScore?undefined:false,'평점')
    else add(true,'신입생 평점 예외')
  }
  const match=fail.length===0&&pass.length>0&&(!p.strict||unknown.length===0)
  return {pass,fail,unknown,match}
}
export function searchHit(r,f){
  const norm=fold([r.title,r.org,r.source,r.condition,r.method,r.documents,r.benefit,r.type,r.sector,r.school,r.region,r.stem?'이공계':'',r.note,r.originalTitle,...(r.links||[]).map(l=>l.source)].join(' '))
  const target=f.scope==='all'||!f.scope?norm:fold([r[f.scope],f.scope==='org'?r.source:'',f.scope==='title'?r.originalTitle:''].join(' '))
  const pieces=s=>(s||'').trim().split(/[,，\s]+/).map(fold).filter(Boolean)
  const any=pieces(f.any)
  if(!pieces(f.query).every(t=>target.includes(t)) || any.length&&!any.some(t=>norm.includes(t))||pieces(f.exclude).some(t=>norm.includes(t)))return false
  if(f.type&&f.type!==r.type||f.sector&&f.sector!==r.sector)return false
  if(f.amount&&(!r.amount||r.amount<+f.amount))return false
  if(f.stem&&!r.stem||f.outside&&!['민간·재단','국가','지자체','교외'].includes(r.sector))return false
  if((f.from||f.to)&&(!r.end||r.end<f.from||f.to&&r.end>f.to))return false
  if(f.area&&!univ([r.region,r.school,r.source,r.title,r.condition].join(' ')).includes(univ(f.area)))return false
  return true
}
export function sortBy(mode){
  return (a,b)=>{
    const dateOrder=()=>a.status.key-b.status.key||((a.status.key===3?-1:1)*((a.end||'').localeCompare(b.end||'')||(a.time||'99:99').localeCompare(b.time||'99:99')))||Number(!!a.auto)-Number(!!b.auto)
    const newest=()=> (b.posted||b.first?.slice(0,10)||b.reviewed||'').localeCompare(a.posted||a.first?.slice(0,10)||a.reviewed||'')
    if(mode==='title')return a.title.localeCompare(b.title,'ko')
    if(mode==='amount')return (b.amount||0)-(a.amount||0)||dateOrder()
    if(mode==='recent')return newest()||dateOrder()
    return dateOrder()||Number(!a.stem)-Number(!b.stem)||newest()
  }
}
function autoRow(row){
  const r={...row,originalTitle:row.title,auto:true}
  if(/교통사고 생계지원금|\[대학원\]|일반대학원 박사|\(박사\)연구장학생|대학원생만/.test(r.title))return null
  if(r.registry){
    if(r.org.includes('한국장학재단')){
      r.sector='국가'
      r.url=r.url.replace('.dopg=', '.do?pg=')
    }
    if(r.title==='장학생')r.title=r.org+' 장학생'
    if(Date.parse(r.end)-Date.parse(r.start)>190*dayMs){
      r.note='공공데이터에 기재된 기간은 '+r.start+' ~ '+r.end+'입니다. 사업 기간과 실제 학생 접수 기간이 다를 수 있어 접수 기한은 원문에서 확인해 주세요.'
      delete r.end
      delete r.start
    }
  }
  r.title=r.title.replace(/^(?:공통 |서울 \[서울C\] |등록금외지원 |(?:\[(?:학부|홍보|교외|공지|국가|교내|공통)\])\s*)+/g,'').replace(/\s*[(（]\s*(?:~|∼|신청기한|마감).{1,45}$/,'').trim()||row.title
  if(/해외\s*현장학습|설명회\s*참가|구간\s*산정\s*신청|생활관비|장학금\s*지급\s*안내|선발결과|운영\s*안내|활동\s*안내\(추가모집/.test(r.title))return null
  if(r.start&&r.end&&(r.start>r.end||Date.parse(r.end)-Date.parse(r.start)>190*dayMs)){delete r.start;delete r.begin}
  const org=r.title.match(/[a-zA-Z가-힣]{2,16}(?:문화재단|장학재단|장학회|재단)/)?.[0]
  if(org&&!r.org)r.org=org.replace(/^재단법인/,'')
  if(!r.sector){
    if(/교외/.test(row.title))r.sector='교외'
    else if(/구민|도민|시민|지자체|[군시구]장학회|특별자치도|통영시/.test(row.title))r.sector='지자체'
    else if(/정부초청|국가근로|국가장학/.test(r.title))r.sector='국가'
    else if(/교내|이화복지|대학배정|동국가족|복지장학|교육보호장학/.test(row.title))r.sector='대학'
    else if(/재단|장학회/.test(r.source))r.sector='민간·재단'
  }
  if(r.sector==='대학'||/전기전자|산업공학|농생대/.test(r.source))r.school ||= Object.values(schoolAliases).find(s=>r.source.startsWith(univ(s)))
  if(/근로장학/.test(r.title))r.type='근로'
  if(/이공계|공학|기초과학|이공학/.test(r.title))r.stem=true
  r.type ||= '기타'
  if(r.registry&&r.money?.length>16)r.money=null
  r.money=r.money?.trim()||'원문 확인'
  r.org ||= r.source
  r.icon=r.stem?'atom':r.type==='생활비'?'heart':r.type==='근로'?'bag':r.sector==='대학'?'campus':'book'
  return r
}
export function combine(catalog,feed){
  const rows=catalog.map(r=>({...r,links:[]}))
  const all=new Map(), grouped=new Map()
  const matches=rows.filter(c=>c.match).map(c=>[c,new RegExp(c.match,'i')])
  for(const r of rows){
    all.set(r.url,r)
    for(const id of r.alias||[])all.set(id,r)
  }
  for(const original of feed.items){
    const item=autoRow(original)
    if(!item)continue
    const token=fold(original.title).replace(/[\[\]【】]/g,'')
    const national=matches.find(([c,rx])=>rx.test(token)&& (c.end?.slice(0,4)==='2027'||c.id==='dream-samsung'?(/2027|27-1|18기|제18기/.test(token)||item.posted?.startsWith('2026-12')):/2026/.test(token))&&(!item.posted||item.posted<=c.end)&&(!item.end||c.end===item.end))?.[0]
    const mergeKey=fold((item.registry ? item.org+item.id : item.source)+':'+item.title).replace(/[[\]【】()]/g,'')+'|'+(item.end||'')
    const existing=all.get(item.id)||(!item.registry&&all.get(item.url))||national||grouped.get(mergeKey)
    if(existing){
      if(item.url!==existing.url&&!existing.links.some(x=>x.url===item.url)) existing.links.push({url:item.url,source:item.source})
      if(existing.url===item.url && item.end && existing.end && item.end!==existing.end){
        // A previously reviewed general deadline can coexist with a stricter campus submission date.
        if(existing.reviewedLaterDate===item.end && existing.end<item.end && !item.time)continue
        existing.note='자동 수집한 기한('+item.end+')과 검토본('+existing.end+')이 다릅니다. 원문을 다시 확인하세요.'
        delete existing.end
        delete existing.time
      }
      continue
    }
    item.links=[]
    grouped.set(mergeKey,item)
    rows.push(item)
  }
  return rows
}
