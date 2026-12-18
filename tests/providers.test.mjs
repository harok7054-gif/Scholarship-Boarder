import test from 'node:test'
import assert from 'node:assert/strict'
import {keyOf,providerKeys,sourceState,metrics,makeDirectory,findProviders} from '../docs/providers.mjs'
import {combine,compare} from '../docs/core.mjs'

const src=[{source:'KC미래장학재단',group:'민간·재단',count:2},{source:'테스트지역',group:'지역재단',count:0,scope:'board'},
{source:'준비중',count:0,error:'연결 실패'},{source:'한국장학재단 공공데이터',group:'공공데이터',count:420}]
const raw=[{org:'(재) KC 미래장학재단',title:'이공계 모집',end:'2027-01-02',source:'서울대',links:[{source:'국민대'}]},
{org:'미래장학회',title:'공학장학금',end:'2026-01-02',source:'한국장학재단 공공데이터'}]
const reg=[{name:'재단법인 KC미래장학재단',kind:'기타',examples:['미래 동행']},{name:'미래장학회',kind:'기타',examples:['전기공학']}]
const db=makeDirectory(src,reg,raw,{today:'2026-12-18',time:'12:30'})
test('Annual registry entries do not inflate crawler totals',()=>{
  assert.equal(db.length,5)
  assert.deepEqual(metrics(src),{notice:1,board:1,info:0,error:1,data:1,all:4,direct:2})
  assert.equal(sourceState({count:0,scope:'scholarship'}),'info')
  assert.equal(findProviders(db,{mode:'registered'}).length,4)
})
test('Normalize legal forms and find related university notices',()=>{
  assert.equal(keyOf(' 재단법인  KC 미래장학재단'),keyOf('（재）KC미래장학재단'))
  assert.equal(keyOf('재단법인 우양'),keyOf('우양재단'))
  assert.equal(providerKeys(raw[0]).includes('국민대'),true)
  assert.equal(findProviders(db,{keyword:'KC 이공계',filter:'open'})[0].open,1)
  assert.equal(findProviders(db,{keyword:'미래 동행'})[0].rows.length,1)
})
test('Private, unverified, annual and starred options are independent',()=>{
  const stars=[keyOf('미래장학회')]
  assert.equal(findProviders(db,{filter:'error'}).length,1)
  assert.equal(findProviders(db,{mode:'favorites',stars})[0].state,'index')
  assert.equal(findProviders(db,{mode:'favorites',stars,filter:'open'}).length,0)
  assert.equal(findProviders(db,{mode:'registered',group:'민간·재단',filter:'notice'}).length,1)
  assert.equal(findProviders(db,{keyword:'전기공학'}).length,1)
})
test('Show distinct campus and foundation deadlines even when their names match',()=>{
  const data=combine([],{items:[{id:'1',source:'대학 A',title:'미래장학생 선발',end:'2027-01-02',org:'미래장학회',url:'https://example.edu/a'},
    {id:'2',source:'미래장학회',provider:true,title:'미래장학생 선발',end:'2027-01-15',org:'미래장학회',url:'https://example.org/b'}]})
  assert.equal(makeDirectory([],reg,data).find(x=>x.key==='미래장학회').rows.length,2)
})
test('Prioritize foundation names and avoid substring matches inside Latin acronyms',()=>{
  const items=makeDirectory([...src,{source:'SK C&C',scope:'info'}],reg,raw)
  const hits=findProviders(items,{keyword:'KC'})
  assert.equal(hits.length,1)
  assert.equal(hits[0].name,'KC미래장학재단')
})

test('Keep an alternative percentile route when the GPA is low',()=>{
  const offer={gpa:{'4.5':3.5},alternateScore:'백분위 87점 이상'}
  assert.deepEqual(compare(offer,{score:'3.4',scale:'4.5'}).unknown,['평점'])
  assert.deepEqual(compare(offer,{score:'3.5',scale:'4.5'}).pass,['평점'])
})

test('A reviewed campus cutoff survives only the documented later date',()=>{
  const item={id:'ref',title:'장학금 신청 안내',source:'대학 A',url:'https://example.edu/apply',end:'2026-12-22',time:'13:00',reviewedLaterDate:'2026-12-30'}
  const result=(update)=>combine([item],{items:[{title:item.title,source:item.source,id:'a',url:item.url,...update}]})[0]
  assert.equal(result({end:'2026-12-30'}).end,'2026-12-22')
  assert.equal(result({end:'2026-12-21'}).end,undefined)
  assert.equal(result({end:'2026-12-30',time:'10:00'}).end,undefined)
})
