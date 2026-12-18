import {clock,offset,status,combine,compare,sortBy,searchHit,hasProfile,pad,dayMs} from './core.mjs'
import {icon} from './icons.mjs'
import {providerKeys,makeDirectory,findProviders,metrics} from './providers.mjs'
const $=sel=>document.querySelector(sel)
const $$=sel=>[...document.querySelectorAll(sel)]
const html=x=>String(x??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]))
const safeURL=x=>{try{const u=new URL(x);return /^https?:$/.test(u.protocol)&&!u.username&&!u.password?html(u.href):'#'}catch{return '#'}}
const link=(url,label,cls='')=>`<a class="${cls}" href="${safeURL(url)}" target="_blank" rel="noopener noreferrer">${html(label)}</a>`
const read=(key,def)=>{try{return JSON.parse(localStorage.getItem('sb:'+key))??def}catch{return def}}
let timer
function notify(s){clearTimeout(timer);$('#toast').textContent=s;$('#toast').hidden=false;timer=setTimeout(()=>$('#toast').hidden=true,2700)}
function remember(key,value){
  try{if(value===null)localStorage.removeItem('sb:'+key);else localStorage.setItem('sb:'+key,JSON.stringify(value))}
  catch{notify('저장 공간에 접근할 수 없어 이 화면에서만 유지됩니다.')}
}
const url='https://raw.githubusercontent.com/harok7054-gif/Scholarship-Boarder/live/feed.json'
const states=['전체','접수 중','마감 임박','접수 예정','마감','일정 미확인']
const tabs={list:'장학금 공고',calendar:'마감 캘린더',saved:'저장한 공고'}
const PAGE=12
let profile=read('profile',{}), saved=read('saved',{}), feed, catalog=[], records=[], visible=[], current
let state='전체', mode=read('view','list'), tab='list', page=1, busy=false, online=false, loaded=false
let focusDate=clock().today, month=focusDate.slice(0,7)
const field=name=>$('#search').elements.namedItem(name)
const date=(v,year=true)=>v?html((year?v:v.slice(5)).replaceAll('-','.')):''
const stamp=t=>{const {today,time}=clock(new Date(t));return date(today)+' '+time}
const dayTime=r=>date(r.end)+(r.time?' '+html(r.time):'')
const prettyRange=r=>!r.end?'원문에서 일정 확인':r.start?date(r.start)+' ~ '+date(r.end,r.start.slice(0,4)!==r.end.slice(0,4)):date(r.end)+'까지'
const category=t=>({생활비:'life',등록금:'tuition',근로:'work',복합지원:'mix',선택지원:'mix'}[t]||'other')
const type=r=>`<span class="tag ${category(r.type)}">${html(r.type)}</span>`
const symbol=r=>`<span class="symbol ${html(r.icon)}">${icon(r.icon,23)}</span>`
const bookmark=r=>`<button type="button" class="bookmark ${saved[r.id]?'on':''}" aria-pressed="${!!saved[r.id]}" data-save="${html(r.id)}" aria-label="${html(r.title)} ${saved[r.id]?'저장 해제':'저장'}" title="${saved[r.id]?'저장 해제':'저장'}">${icon('bookmark',21)}</button>`
const org=r=>[r.org,r.source!==r.org?r.source:''].filter(Boolean).map(html).join(' <span class="dotsep">·</span> ')
const amount=r=>`<strong>${html(r.money)}</strong>${r.period?`<small>${html(r.period)}</small>`:''}`
const when=r=>`<span>${prettyRange(r)}</span>${r.time?`<small>${html(r.time)} 마감</small>`:''}`
function badge(r){
  const {key,days,urgent,state}=r.status
  let label=key===0?(days===0?'D-Day':'D-'+days):key===2?'일정 확인':state
  return `<span class="badge ${key===0?(urgent?'urgent':'open'):key===1?'future':'expired'}">${label}</span>`
}
function named(r){
  const memo=r.auto?'<span class="auto">'+(r.registry?'공공데이터':r.provider?'기관 원문':'자동 수집')+'</span>':''
  const extra=$('#matching').checked&&r.fit?.match?`<span class="fit">${r.fit.pass.length}개 일치</span>`:''
  return `${symbol(r)}<div class="name"><button class="titleBtn" data-open="${html(r.id)}">${html(r.title)}</button><div class="sub">${org(r)}${memo}${extra}</div></div>`
}
function listView(rows){
  return `<div class="panel tablePanel"><table><thead><tr><th>장학금명 · 주관 기관</th><th>장학 유형</th><th>지원 금액</th><th>신청 기간</th><th>마감</th><th>저장</th></tr></thead><tbody>${rows.map(r=>`<tr data-row="${html(r.id)}">
    <td class="mainCell"><div>${named(r)}</div></td><td class="kind">${type(r)}</td><td class="money">${amount(r)}</td><td class="when">${when(r)}</td><td class="state">${badge(r)}</td><td class="save">${bookmark(r)}</td></tr>`).join('')}</tbody></table></div>`
}
function cards(rows){
  return `<div class="cards">${rows.map(r=>`<article class="panel card" data-row="${html(r.id)}"><div class="cardtop">${badge(r)}${type(r)}${bookmark(r)}</div><div class="cardName">${named(r)}</div><div class="cardbottom"><div class="money">${amount(r)}</div><div class="when">${when(r)}</div></div></article>`).join('')}</div>`
}
function empty(){
  const isNew=tab==='saved'&&!Object.keys(saved).length
  return `<div class="empty panel">${icon(isNew?'bookmark':'search',34)}<h3>${isNew?'저장한 공고가 없습니다':'검색 결과가 없습니다'}</h3><p>${isNew?'공고 옆 북마크를 누르면 이곳에서 모아 볼 수 있습니다.':'조건을 줄이거나 다른 키워드로 검색해 보세요.'}</p><button class="btn yellow" data-action="clear">${isNew?'장학금 둘러보기':'필터 초기화'}</button></div>`
}
function pagination(n){
  const pages=Math.ceil(n/PAGE)
  if(pages<=1)return ''
  const first=Math.max(1,Math.min(page-2,pages-4))
  const btn=(k,txt,label)=>`<button data-page="${k}" aria-label="${label}" ${k<1||k>pages?'disabled':''} ${k===page?'aria-current="page"':''}>${txt}</button>`
  return btn(page-1,icon('left',18),'이전 페이지')+Array.from({length:Math.min(pages,5)},(_,j)=>btn(first+j,first+j,(first+j)+' 페이지')).join('')+btn(page+1,icon('right',18),'다음 페이지')
}
function calendar(){
  const [y,m]=month.split('-').map(Number), start=new Date(Date.UTC(y,m-1,1)).getUTCDay(),cnt=new Date(Date.UTC(y,m,0)).getUTCDate()
  const weekday=['일','월','화','수','목','금','토']
  const onDay=v=>visible.filter(r=>r.end===v)
  const days=Array.from({length:7*Math.ceil((cnt+start)/7)},(_,i)=>{
    const d=i-start+1, key=month+'-'+pad(d)
    if(d<=0||d>cnt)return '<div class="blank"></div>'
    const rows=onDay(key)
    return `<button data-day="${key}" class="day ${focusDate===key?'selected':''} ${key===clock().today?'today':''}" aria-label="${key} 마감 ${rows.length}건"><b>${d}</b>${rows.length?`<span>${rows.length}건</span>`:''}</button>`
  }).join('')
  const selected=onDay(focusDate)
  return `<div class="cal panel"><div class="month"><div><button data-month="-1" aria-label="이전 달">${icon('left')}</button><h3>${y}년 ${m}월</h3><button data-month="1" aria-label="다음 달">${icon('right')}</button><button data-month="0">오늘</button></div><label><input type="checkbox" id="calSaved" ${calendarSaved?'checked':''}>저장한 공고만</label></div>
  <div class="week">${weekday.map(v=>'<b>'+v+'</b>').join('')}</div><div class="days">${days}</div>
  <h3 class="dayTitle">${date(focusDate)} 마감 · ${selected.length}건</h3>${selected.length?listView(selected):'<p class="light">선택한 날짜에 마감하는 공고가 없습니다.</p>'}<p class="calHint">마감일을 확인할 수 있는 공고만 달력에 표시합니다.</p></div>`
}
let calendarSaved=false
function render(reset=false){
  if(!loaded)return
  if(reset)page=1
  const now=clock(), active=$('#matching').checked&&hasProfile(profile)
  const extras=Object.fromEntries(new FormData($('#search'))), dN=Object.values(extras).filter(Boolean).length
  $('#detailN').textContent=dN||''
  const filter={...extras,query:$('#query').value,scope:$('#scope').value,stem:$('#stem').checked,outside:$('#outside').checked}
  const set=[...records]
  if(tab==='saved'||tab==='calendar'&&calendarSaved){
    const ids=new Set(set.map(r=>r.id))
    for(const r of Object.values(saved)) if(!ids.has(r.id))set.push(r)
  }
  const all=set.map(r=>({...r,status:status(r,now),fit:compare(r,profile)}))
  visible=all.filter(r=>scoped(r)&&((tab!=='saved'&&!(tab==='calendar'&&calendarSaved))||saved[r.id])&&(!active||r.fit.match)&&
    (state==='전체'||(state==='마감 임박'?r.status.urgent:r.status.state===state))&&searchHit(r,filter)).sort(sortBy($('#sort').value))
  
  selectedBar()
  $('#title').textContent=tabs[tab]
  $('#savedN').textContent=Object.keys(saved).length
  $('#profileBtn').classList.toggle('configured',hasProfile(profile))
  $$('[data-nav]').forEach(b=>{b.classList.toggle('current',b.dataset.nav===tab);if(b.dataset.nav===tab)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')})
  $$('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)))
  $$('[data-state]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.state===state)))
  $('#total').innerHTML=`총 <b>${visible.length.toLocaleString('ko-KR')}</b>건`
  $('#tools').hidden=tab==='calendar'
  $('#matches').hidden=!active
  if(active)$('#matches').innerHTML=`<span>${profile.strict?'입력한 모든 항목을 비교해 일치한 공고입니다.':'입력한 조건 중 하나 이상이 맞고 확인된 불일치가 없는 공고입니다.'} 세부 자격은 원문을 확인하세요.</span><button data-action="profile">조건 수정</button>`
  page=Math.min(Math.max(1,Math.ceil(visible.length/PAGE)),page)
  const slice=visible.slice((page-1)*PAGE,page*PAGE)
  $('#content').innerHTML=tab==='calendar'?calendar():!visible.length?empty():mode==='grid'?cards(slice):listView(slice)
  $('#pager').innerHTML=tab==='calendar'?'':pagination(visible.length)
}
function resetFilters(){
  chosen=null
  $('#search').reset()
  $('#matching').checked=$('#stem').checked=$('#outside').checked=false
  $('#sort').value='deadline'
  state='전체'
  calendarSaved=false
  setExtra(false)
  render(true)
}
function setExtra(yes){
  $('#detailsBtn').setAttribute('aria-expanded',String(yes))
  $('#extra').hidden=!yes
}
function goNav(key){
  if(tab!==key||chosen){tab=key;resetFilters()}
  if(key==='calendar'){focusDate=clock().today;month=focusDate.slice(0,7)}
  render(true)
}
function toggleSave(id){
  const r=records.find(a=>a.id===id)||saved[id]
  if(!r)return
  if(saved[id]){delete saved[id];notify('저장한 공고에서 삭제했습니다.')}
  else{saved[id]=r;notify('공고를 이 브라우저에 저장했습니다.')}
  remember('saved',saved)
  render()
  if($('#detail').open)$('#detail .bookmark').outerHTML=bookmark(r)
}
function showModal(d){if(!d.open)d.showModal();d.scrollTop=0}
function openProfile(){
  const f=$('#myForm')
  f.reset()
  f.elements.namedItem('school').setCustomValidity('')
  for(const [key,v] of Object.entries(profile)){
    const field=f.elements.namedItem(key)
    if(!field)continue
    if(field.type==='checkbox')field.checked=!!v
    else field.value=v
  }
  $('#score').max=$('#scale').value
  showModal($('#profile'))
}
const closeBtn=`<button type="button" data-close aria-label="닫기">${icon('x')}</button>`
function openRow(id){
  const r=records.find(x=>x.id===id)||saved[id]
  if(!r)return
  current={...r,status:status(r)}
  const a=current, fit=compare(a,profile)
  const facts=[
    a.gpa?Object.entries(a.gpa).map(([scale,v])=>v.toFixed(2)+' / '+scale).join(' 또는 ')+' 이상'+(a.alternateScore?' 또는 '+a.alternateScore:''):'',
    a.income? a.income===10?'지원구간 제한 없음':'기존 '+a.income+'구간 이하':'',
    a.grades?a.grades.join('·')+'학년':'',a.stem?a.stemOnly?'이공계 대상':'이공계 관련':''
  ].filter(Boolean)
  const matchNotes=[['일치',fit.pass],['불일치',fit.fail],['확인 필요',fit.unknown]].map(([label,l])=>l.length?`<div><b>${label}</b> ${html(l.join(' · '))}</div>`:'').join('')
  const d=$('#detail')
  const times=a.end?((a.start?date(a.start)+(a.begin?' '+html(a.begin):'')+' ~ ':'')+dayTime(a)+(a.time?'':' (시각 미확인)')):'원문에서 확인'
  d.innerHTML=`<div class="modalTitle"><div>${badge(a)}${type(a)}</div><div>${bookmark(a)}${closeBtn}</div></div>
    <h2 id="detailTitle">${html(a.title)}</h2><p class="light">${org(a)}</p>
    <div class="facts"><div><b>지원 금액</b><strong>${html(a.money)}</strong> ${html(a.period)}</div><div><b>신청 기한</b>${times}</div>${a.school?`<div><b>대상 학교</b>${html(a.school)} · 해당 공고 기준</div>`:''}${a.posted?`<div><b>공고일</b>${date(a.posted)}</div>`:''}</div>
    ${a.note?`<p class="warning">${html(a.note)}</p>`:''}
    ${a.benefit?`<h3>지원 내용</h3><p>${html(a.benefit)}</p>`:''}
    <h3>지원 조건</h3>${facts.length?`<div class="criteria">${facts.map(t=>'<span>'+html(t)+'</span>').join('')}</div>`:''}
    <p>${html(a.condition||'학년, 학점, 지원구간과 소속 대학의 추천 여부를 원문에서 확인하세요.')}</p>
    ${hasProfile(profile)?`<div class="compare">${matchNotes}<span>기재된 수치와 범위만 비교합니다. 최종 지원 자격은 주관 기관이 판단합니다.</span></div>`:''}
    ${a.documents?`<h3>제출 서류</h3><p>${html(a.documents)}</p>`:''}
    <h3>신청 방법</h3><p>${html(a.registry?'한국장학재단 월간 자료에 기재된 기관 홈페이지에서 해당 모집 공고와 제출 방법을 확인하세요.':a.method||'아래 공고 원문에서 신청 경로, 제출 서류, 교내 추천 기한을 확인하세요.')}</p>
    ${a.links?.length||a.extraUrl?`<div class="related">${a.extraUrl?link(a.extraUrl,a.extraText):''}${(a.links||[]).map(x=>link(x.url,x.source+' 공고')).join('')}</div>`:''}
    <p class="disclaimer">${a.registry?'한국장학재단 학자금지원정보(대학생)에서 가져온 자료입니다. 최신 공고를 확인하세요.':a.auto?'자동 수집한 공고입니다. 원문의 조건과 마감 시각을 확인하세요.':'원문 검토일 '+date(a.reviewed)+' · 이후 변경된 내용은 공고 원문을 기준으로 합니다.'}</p>
    <div class="detailActions">${a.end?`<button data-action="ics" class="btn outline">${icon('calendar',17)}일정 저장</button>`:''}${a.apply?link(a.apply,'신청 사이트','btn outline'):''}${link(a.url,a.registry?(a.url.includes('data.go.kr/data/')?'자료 출처 보기':'기관 사이트 보기'):'공고 원문 보기','btn yellow')}</div>`
  showModal(d)
}
function ics(a){
  const escape=v=>String(v).replaceAll('\\','\\\\').replaceAll('\n','\\n').replaceAll(',','\\,').replaceAll(';','\\;')
  const utc=d=>d.toISOString().replace(/[-:]/g,'').split('.')[0]+'Z'
  const day=a.end.replaceAll('-',''),ts=a.time?new Date(a.end+'T'+a.time+':00+09:00'):null
  const lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Scholarship Boarder//Deadlines//KO','BEGIN:VEVENT','UID:'+a.id+'@scholarship-boarder','DTSTAMP:'+utc(new Date()),'SUMMARY:'+escape('[마감] '+a.title+' · '+a.source),'DESCRIPTION:'+escape((a.time?'한국 시각 '+a.time:'마감 시각 원문 확인')+' '+a.url),'URL:'+a.url,
    ts?'DTSTART:'+utc(ts):'DTSTART;VALUE=DATE:'+day,ts?'DTEND:'+utc(new Date(+ts+60000)):'DTEND;VALUE=DATE:'+offset(a.end,1).replaceAll('-',''),'END:VEVENT','END:VCALENDAR','']
  const data=lines.map(line=>{let bytes=0,s='';for(const c of line){const len=new TextEncoder().encode(c).length;if(bytes+len>73){s+='\r\n ';bytes=1}bytes+=len;s+=c}return s}).join('\r\n')
  const aEl=document.createElement('a')
  aEl.download='Scholarship-'+a.id+'.ics'
  aEl.href=URL.createObjectURL(new Blob([data],{type:'text/calendar;charset=utf-8'}))
  aEl.click()
  setTimeout(()=>URL.revokeObjectURL(aEl.href),5000)
}

let stars=read('orgStars',[]), chosen=null, registry=[], dir=[], dirPage=1, dirMode='all', registryReady=false, indexSaved=false, loadingIndex=false
const PER_PAGE=6
const dlg=$('#sourcesDlg')
function scopeTitle(scope){return scope?.favorite?'관심 기관':scope?.name}
function scoped(row){
  if(!chosen)return true
  const keys=providerKeys(row)
  return chosen.favorite?keys.some(key=>stars.includes(key)):keys.includes(chosen.key)
}
function selectedBar(){
  const box=$('#agencyFilter')
  box.hidden=!chosen
  if(!chosen){box.innerHTML='';return}
  box.innerHTML=`<button id="reselect">${icon(chosen.favorite?'star':'campus',17)}${html(scopeTitle(chosen))} <span>관련 공고</span>${icon('down',15)}</button><button id="removeScope" aria-label="기관 선택 해제">${icon('x',17)}</button>`
}
function openScope(item){
  dlg.close()
  tab='list'
  resetFilters()
  chosen=item
  render(true)
  $('#results').scrollIntoView({behavior:'smooth',block:'start'})
}
function buildDirectory(){
  dir=makeDirectory(feed.sources,registry,records,clock())
  const tally=metrics(feed.sources)
  $('#summary').innerHTML=`<div class="directoryFigures">
    <div><b>${tally.all}</b><span>등록 수집처</span></div>
    <div><b>${tally.notice}</b><span>직접 수집 성공</span></div>
    <div><b>${tally.board+tally.info}</b><span>게시판·안내 확인</span></div>
    <div><b>${tally.error}</b><span>수집 보류</span></div>
    </div><div class="directoryNote">${stamp(feed.checked)} KST · ${feed.partial?'일부 공고 표시':online?'공개 데이터 연결':'저장본 사용'} · 공공데이터 ${tally.data}곳 별도 집계</div>`
  drawDirectory()
}
function sourceStatus(r){
  const s=r.source
  if(!s)return '공공목록'
  if(r.state==='error')return '수집 보류'
  if(r.state==='notice')return '직접 수집 '+s.count+'건'
  if(r.state==='data')return '공공데이터 '+s.count+'건'
  if(r.state==='board')return '게시판 확인'
  return '장학 안내 확인'
}
function sourceNote(r){
  const s=r.source
  if(!s)return ''
  const errors={'URLError':'연결 실패','대상 링크 미확인':'모집 링크 미확인',TimeoutError:'응답 지연','수집 범위 제한':'접근 범위 제한',ValueError:'형식 미확인',ParserError:'내용 미확인','content type':'페이지 형식 미지원','redirect':'주소 변경'}
  let error=s.error?(errors[s.error]||s.error):s.partial?'일부 확인 불가':''
  return [error,stamp(s.checked||feed.checked).slice(5)+(s.error?' 시도':' 확인')].filter(Boolean).join(' · ')
}
function entry(r){
  const s=r.source
  const on=stars.includes(r.key)
  const active=r.open>0
  const label=sourceStatus(r)
  const terms=$('#orgQuery').value.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const related=terms.length&&r.rows.find(x=>terms.every(t=>x.title.toLowerCase().includes(t)))
  const notes=related?related.title:r.rows.length?r.rows[0].title:r.examples.length?'사업 예시 · '+r.examples.slice(0,2).join(', '):'현재 연결된 공고가 없습니다.'
  return `<article class="provider">
    <button type="button" data-star="${html(r.key)}" class="starBtn" aria-pressed="${on}" aria-label="${html(r.name)} 관심 기관 ${on?'해제':'저장'}" title="${on?'관심 기관 해제':'관심 기관 저장'}">${icon('star',22)}</button>
    <div class="orgData"><div><strong>${html(r.name)}</strong><span>${html(r.group)}</span></div>
      <div class="example" title="${html(notes)}">${html(notes)}</div>
      <div class="orgDetails"><span class="orgState ${r.state}">${html(label)}</span>${html(sourceNote(r))}</div>
    </div>
    <div class="orgActions">${r.rows.length?`<button class="toPosts ${active?'active':''}" data-provider="${html(r.key)}" aria-label="${html(r.name)} 관련 공고 ${r.rows.length}건 보기">관련 공고 ${r.rows.length}건${active?`<span>접수 중 ${r.open}</span>`:''}</button>`:''}
      ${s&&s.url&&(!s.error||!s.home)?link(s.url,r.state==='data'?'자료 출처':r.state==='info'?'기관 사이트':'게시판','providerLink'):''}
    </div></article>`
}
function drawDirectory(reset=false){
  if(reset)dirPage=1
  const rows=findProviders(dir,{mode:dirMode,group:$('#orgGroup').value,filter:$('#orgFilter').value,keyword:$('#orgQuery').value,stars})
  const max=Math.max(1,Math.ceil(rows.length/PER_PAGE))
  dirPage=Math.min(max,Math.max(1,dirPage))
  const start=(dirPage-1)*PER_PAGE
  $('#sourceTitle').textContent=dirMode==='registered'?'공고 수집 현황':dirMode==='favorites'?'관심 기관':'장학재단 찾기'
  $('#starTotal').textContent=stars.length
  $$('[data-set]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.set===dirMode)))
  $('#orgCount').textContent=rows.length.toLocaleString('ko-KR')+'곳'+(dirMode==='all'&&loadingIndex?' · 공공목록 불러오는 중':dirMode==='all'&&!registryReady?' · 수집처만 표시':dirMode==='all'&&indexSaved?' · 공공목록 저장본':'')
  $('#orgAll').hidden=!stars.length||dirMode!=='favorites'
  $('#orgAll').textContent='관심 기관 공고 모아보기'
  $('#orgList').innerHTML=rows.length?rows.slice(start,start+PER_PAGE).map(entry).join(''):`<div class="orgEmpty">${dirMode==='favorites'&&!stars.length?'재단 이름 왼쪽의 별을 눌러 관심 기관을 저장하세요.':'조건에 맞는 기관이 없습니다. 검색어나 유형을 바꿔보세요.'}</div>`
  $('#orgPager').innerHTML=max>1?`<button data-org-page="-1" aria-label="이전 기관" ${dirPage<=1?'disabled':''}>${icon('left',17)}</button>${dirPage} / ${max}<button data-org-page="1" aria-label="다음 기관" ${dirPage>=max?'disabled':''}>${icon('right',17)}</button>`:''
  if(reset||max>1)$('#orgList').scrollTop=0
}
async function loadIndex(){
  if(loadingIndex||registryReady&&!indexSaved)return
  loadingIndex=true
  drawDirectory()
  try{
    let index
    try{
      index=await data(url.replace('feed.json','directory.json')+'?day='+clock().today,5000)
      indexSaved=false
    }catch{
      index=await data('./directory.json')
      indexSaved=true
    }
    if(!Array.isArray(index.items)||!index.items.every(x=>typeof x.name==='string'&&Array.isArray(x.examples)))throw new Error()
    registry=index.items
    registryReady=true
  }catch{
    registryReady=registry.length>0
  }finally{
    loadingIndex=false
    if(dlg.open)buildDirectory()
  }
}
function showSources(mode='registered',keep=false){
  if(!feed)return
  dirMode=mode
  dirPage=1
  if(!keep){
    $('#orgQuery').value=''
    $('#orgGroup').value=''
    $('#orgFilter').value=''
    $('#orgHelp').open=false
  }
  buildDirectory()
  showModal(dlg)
  loadIndex()
}
function toggleStar(key){
  const already=stars.includes(key)
  stars=already?stars.filter(s=>s!==key):[...stars,key]
  remember('orgStars',stars)
  drawDirectory()
  if(chosen?.favorite){if(!stars.length)chosen=null;render(true)}
}
$('#findProvider').onclick=()=>showSources('all')
$('#orgQuery').oninput=()=>drawDirectory(true)
$('#orgGroup').onchange=$('#orgFilter').onchange=()=>drawDirectory(true)
$('#orgAll').onclick=()=>openScope({favorite:true})
$('#orgReset').onclick=()=>showSources(dirMode)
dlg.addEventListener('click',e=>{
  const target=e.target.closest('button')
  if(!target)return
  const d=target.dataset
  if(d.set)showSources(d.set)
  if(d.orgPage){dirPage+=Number(d.orgPage);drawDirectory()}
  if(d.star){
    const top=$('#orgList').scrollTop
    toggleStar(d.star)
    $('#orgList').scrollTop=top
    const btn=[...dlg.querySelectorAll('[data-star]')].find(x=>x.dataset.star===d.star)
    btn?.focus({preventScroll:true})
  }
  if(d.provider){const r=dir.find(s=>s.key===d.provider);if(r)openScope({name:r.name,key:r.key})}
})
$('#agencyFilter').onclick=e=>{
  if(e.target.closest('#removeScope')){chosen=null;render(true)}
  if(e.target.closest('#reselect'))showSources(chosen?.favorite?'favorites':'all',true)
}
function rebuild(){
  records=combine(catalog,feed)
  if(dlg.open)buildDirectory()
  loaded=true
  const old=Date.now()-Date.parse(feed.checked)>6*3600000
  $('#stamp').textContent=stamp(feed.checked)+(old?' 기준': ' 업데이트')
  $('#syncinfo').title='수집 현황과 출처 보기'
  $('#syncinfo').classList.toggle('stale',old)
  $('#notice').hidden=!old
  if(old)$('#notice').textContent='마지막 수집 후 6시간 이상 지났습니다. 접수 전 원문을 확인하세요.'
  for(const r of records)if(saved[r.id])saved[r.id]=r
  render()
}
async function data(src,timeout=10000){
  const response=await fetch(src,{cache:'no-store',credentials:'omit',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(timeout)})
  if(!response.ok)throw new Error('fetch')
  return response.json()
}
function valid(a){
  return a?.version===1 && Number.isFinite(Date.parse(a.checked))&&Array.isArray(a.sources)&&Array.isArray(a.items)&&a.items.length>0&&a.items.every(r=>/^[a-f0-9]{16}$/.test(r.id)&&typeof r.title==='string'&&typeof r.url==='string'&&/^https?:\/\//.test(r.url)&&safeURL(r.url)!=='#'&&(r.registry===true||r.url.startsWith('https://'))&&typeof r.source==='string'&&(!r.end||/^\d{4}-\d\d-\d\d$/.test(r.end)))
}
async function refresh(manual=false){
  if(busy)return
  if(!loaded){await boot();return}
  busy=true
  $('#refresh').classList.add('busy')
  try{
    const next=await data(url+'?v='+Math.floor(Date.now()/300000))
    if(!valid(next))throw new Error('feed')
    online=true
    const changed=Date.parse(next.checked)>Date.parse(feed.checked)||next.checked===feed.checked&&feed.partial===true
    if(changed){
      feed=next
      try{localStorage.setItem('sb:feed',JSON.stringify(next))}catch{}
      rebuild()
    }
    if(manual)notify(changed?'새 공고 목록을 반영했습니다.':'최신 수집본을 보고 있습니다.')
  }catch{
    online=false
    if(manual)notify('공개 피드에 연결되지 않아 마지막 목록을 유지합니다.')
  }finally{busy=false;$('#refresh').classList.remove('busy')}
}
async function boot(){
  try{
    const [verified,backup]=await Promise.all([data('./catalog.json'),data('./feed.json')])
    catalog=verified
    const local=read('feed',null)
    feed=valid(local)&&(Date.parse(local.checked)>Date.parse(backup.checked)||local.checked===backup.checked&&backup.partial&&!local.partial)?local:backup
    rebuild()
    refresh()
  }catch(error){
    $('#stamp').textContent='공고 불러오기 실패'
    $('#content').innerHTML='<div class="panel empty"><h3>공고를 불러오지 못했습니다.</h3><button class="btn yellow" data-action="retry">다시 시도</button></div>'
    console.error(error)
  }
}
$$('[data-i]').forEach(el=>el.outerHTML=icon(el.dataset.i))
$('#old').innerHTML=Array.from({length:10},(_,i)=>`<option value="${i+1}">${i+1}구간</option>`).join('')
$('#statuses').innerHTML=states.map((t,i)=>`<button data-state="${t}" aria-pressed="${i===0}">${i===2?icon('timer',16):''}${t}</button>`).join('')
$('#search').onsubmit=e=>{
  e.preventDefault()
  if(field('from').value&&field('to').value&&field('to').value<field('from').value){notify('마감일의 시작과 종료 날짜를 확인해 주세요.');return}
  render(true)
  if(innerWidth<760)$('#results').scrollIntoView({behavior:'smooth'})
}
$('#search').oninput=e=>{if(!e.isComposing)render(true)}
$('#search').onchange=()=>render(true)
$('#query').addEventListener('compositionend',()=>render(true))
$('#sort').onchange=$('#stem').onchange=$('#outside').onchange=()=>render(true)
$('#matching').onchange=e=>{
  if(e.target.checked&&!hasProfile(profile)){e.target.checked=false;openProfile()}
  else render(true)
}
$('#detailsBtn').onclick=()=>setExtra($('#extra').hidden)
$('#reset').onclick=resetFilters
$('#refresh').onclick=()=>refresh(true)
$('#sources').onclick=$('#syncinfo').onclick=()=>{if(feed)showSources()}
$('#profileBtn').onclick=openProfile
$('#scale').onchange=e=>$('#score').max=e.target.value
$('#myForm').onsubmit=e=>{
  e.preventDefault()
  const p=Object.fromEntries(new FormData(e.target))
  p.school=p.school.trim()
  if(!hasProfile(p)){e.target.elements.namedItem('school').focus();e.target.elements.namedItem('school').setCustomValidity('비교할 조건을 한 가지 이상 입력하세요.');e.target.reportValidity();return}
  profile=p
  remember('profile',profile)
  $('#profile').close()
  $('#matching').checked=true
  render(true)
}
$('#myForm').oninput=()=>$('#myForm').elements.namedItem('school').setCustomValidity('')
$('#erase').onclick=()=>{
  profile={}
  remember('profile',null)
  $('#profile').close()
  $('#myForm').elements.namedItem('school').setCustomValidity('')
  $('#matching').checked=false
  render(true)
  notify('저장한 조건을 삭제했습니다.')
}
document.addEventListener('change',e=>{if(e.target.id==='calSaved'){calendarSaved=e.target.checked;render()}})
document.addEventListener('click',e=>{
  if(e.target.tagName==='DIALOG'){
    const b=e.target.getBoundingClientRect()
    if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)e.target.close()
    return
  }
  const b=e.target.closest('button,[data-row]')
  if(!b)return
  const d=b.dataset
  if('close' in d){b.closest('dialog').close();return}
  if(d.nav)goNav(d.nav)
  if(d.state){state=d.state;render(true)}
  if(d.mode){mode=d.mode;remember('view',mode);render()}
  if(d.page){page=Number(d.page);render();$('#results').scrollIntoView({behavior:'smooth',block:'start'})}
  if(d.save)toggleSave(d.save)
  if(d.open||d.row)openRow(d.open||d.row)
  if(d.day){focusDate=d.day;render()}
  if(d.month){
    const [y,m]=month.split('-').map(Number)
    focusDate=+d.month?new Date(Date.UTC(y,m-1+Number(d.month),1)).toISOString().slice(0,10):clock().today
    month=focusDate.slice(0,7)
    render()
  }
  if('fast' in d){
    const days=+d.fast
    field('from').value=days===-1?'':clock().today
    field('to').value=days===-1?'':offset(clock().today,days)
    render(true)
  }
  if(d.action==='profile')openProfile()
  if(d.action==='clear'){if(tab==='saved'&&!Object.keys(saved).length)goNav('list');else resetFilters()}
  if(d.action==='retry')boot()
  if(d.action==='ics')ics(current)
})
window.addEventListener('storage',e=>{
  if(e.key==='sb:orgStars'){stars=read('orgStars',[]);if(dlg.open)drawDirectory();if(chosen?.favorite&&!stars.length)chosen=null}
  if(e.key==='sb:saved')saved=read('saved',{})
  if(e.key==='sb:profile'){profile=read('profile',{});if(!hasProfile(profile))$('#matching').checked=false}
  render()
})
const compact=matchMedia('(max-width:520px)')
function placeholder(){$('#query').placeholder=compact.matches?'장학금명, 기관명':'장학금명, 기관명, 키워드를 검색하세요'}
compact.addEventListener('change',placeholder)
placeholder()
let lastTick=clock()
function tick(){
  const now=clock()
  if(now.today!==lastTick.today||records.some(r=>status(r,lastTick).key!==status(r,now).key)){
    render()
    if(dlg.open)buildDirectory()
    if($('#detail').open)openRow(current.id)
  }
  lastTick=now
}
setInterval(tick,15000)
setInterval(()=>{if(!document.hidden)refresh()},300000)
document.addEventListener('visibilitychange',()=>{if(!document.hidden){tick();refresh()}})
boot()
