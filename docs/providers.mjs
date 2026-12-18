import {fold,status,sortBy} from './core.mjs'

const names = {우양:'우양재단',엠비케이장학재단:'mbk장학재단',케이씨미래장학재단:'kc미래장학재단',중외학술복지재단:'jw이종호재단'}
export function keyOf(name){
  const key=fold(name).replace(/^(?:(?:\((?:재단법인|재|사|재단)\)|재단법인|사단법인|사회복지법인|공익법인|재\)))+/,'').replace(/[·ㆍ-]/g,'')
  return names[key]||key
}
export function providerKeys(rec){
  return [...new Set([rec.org,rec.source,...(rec.links||[]).map(x=>x.source)].map(keyOf).filter(Boolean))]
}
export function sourceState(s){
  if(s.error)return 'error'
  if(s.group==='공공데이터'||s.source==='한국장학재단 공공데이터')return 'data'
  if(s.count>0)return 'notice'
  if(s.scope==='board')return 'board'
  if(s.scope==='scholarship')return 'info'
  return 'error'
}
export function metrics(sources){
  const counts={notice:0,board:0,info:0,error:0,data:0}
  for(const s of sources)counts[sourceState(s)]++
  return {...counts,all:sources.length,direct:counts.notice+counts.board+counts.info}
}
function inferredGroup(s){
  if(s.group)return s.group
  if(s.source.includes('공공데이터'))return '공공데이터'
  if(s.source==='한국장학재단')return '공공기관'
  return /재단|장학회/.test(s.source)?'민간·재단':'대학'
}
function publicGroup(o){
  if(o.kind?.includes('지자체'))return '지역재단'
  if(o.kind!=='기타')return '공공기관'
  if(/장학회|재단|장학금고|육영회/.test(o.name))return '민간·재단'
  return '기타'
}
export function makeDirectory(sources,registry,records,now){
  const index=new Map()
  for(const source of sources){
    const key=keyOf(source.source)
    index.set(key,{key,name:source.source,group:inferredGroup(source),state:sourceState(source),source,examples:[],rows:[]})
  }
  for(const r of registry||[]){
    const key=keyOf(r.name)
    if(!key)continue
    let entry=index.get(key)
    if(!entry){
      entry={key,name:r.name,group:publicGroup(r),state:'index',examples:[],rows:[]}
      index.set(key,entry)
    }
    entry.examples=[...new Set([...entry.examples,...(r.examples||[])])].slice(0,4)
  }
  for(const row of records){
    const prepared={...row,status:status(row,now)}
    for(const key of providerKeys(row))index.get(key)?.rows.push(prepared)
  }
  const result=[...index.values()]
  for(const entry of result){
    entry.rows.sort(sortBy('deadline'))
    entry.open=entry.rows.filter(r=>r.status.key===0).length
    entry.fields=[entry.name,entry.key,...entry.examples,...entry.rows.map(r=>r.title)].map(fold)
  }
  return result.sort((a,b)=>Number(b.open>0)-Number(a.open>0)||Number(b.rows.length>0)-Number(a.rows.length>0)||
    Number(a.state==='error')-Number(b.state==='error')||a.name.localeCompare(b.name,'ko'))
}
export function findProviders(list,{mode='all',group='',keyword='',filter='',stars=[]}={}){
  const terms=keyword.split(/[\s,]+/).map(fold).filter(Boolean)
  const hits=list.filter(s=>{
    if(mode==='registered'&&!s.source||mode==='index'&&s.source||mode==='favorites'&&!stars.includes(s.key))return false
    if(group&&group!==s.group)return false
    if(filter==='open'&&!s.open||filter==='listed'&&!s.rows.length||filter==='notice'&&s.state!=='notice'||
      filter==='error'&&s.state!=='error'||filter==='board'&&!['info','board'].includes(s.state))return false
    return terms.every(w=>s.fields.some(t=>{
      if(/^[a-z]{1,3}$/.test(w))return new RegExp('(?:^|[^a-z])'+w).test(t)
      return t.includes(w)
    }))
  })
  const rank=s=>{
    let r=s.group==='민간·재단'?2:s.group==='지역재단'?1:0
    if(s.state==='data')r-=1
    if(s.open>0)r+=6
    if(s.rows.length)r+=3
    if(s.source&&s.state!=='error')r+=1
    if(terms.length&&terms.every(w=>s.key.includes(w)))r+=20
    return r
  }
  return hits.sort((a,b)=>rank(b)-rank(a))
}
