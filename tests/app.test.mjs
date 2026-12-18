import {readFileSync} from 'node:fs'
import test from 'node:test'
import assert from 'node:assert/strict'
import {clock,status,compare,combine,searchHit,offset,sortBy} from '../docs/core.mjs'

const read=name=>JSON.parse(readFileSync(new URL('../docs/'+name+'.json',import.meta.url)))
const catalog=read('catalog')
const board=combine(catalog, read('feed'))
const kc=catalog.find(r=>r.id==='kc-khu')
const profile={school:'경희대',scale:'4.5',score:'3.75',income:'다',major:'공학',grade:'3',strict:true}
const now={today:'2026-12-18',time:'16:00'}
test('Seoul midnight and calendar month boundaries',()=>{
  assert.deepEqual(clock(new Date('2026-12-31T15:00:00Z')),{today:'2027-01-01',time:'00:00'})
  assert.equal(offset('2028-02-28',1),'2028-02-29')
})
test('KST application window, minute boundary and a missing deadline',()=>{
  assert.equal(status({end:now.today,time:'16:00'},now).state,'마감')
  assert.equal(status({end:now.today,time:'16:01'},now).urgent,true)
  assert.equal(status({end:now.today},now).state,'접수 중')
  assert.equal(status({start:now.today,begin:'17:00',end:'2026-12-25'},now).state,'접수 예정')
  assert.equal(status({},now).state,'일정 미확인')
})
test('Explicit matching across GPA scales, school and two income systems',()=>{
  assert.equal(compare(kc,profile).pass.length,5)
  assert.equal(compare(kc,profile).match,true)
  assert.equal(compare(kc,{...profile,score:'3.29'}).match,false)
  assert.equal(compare(kc,{...profile,scale:'4.3',score:'3.0'}).match,true)
  assert.deepEqual(compare(kc,{...profile,scale:'4.0'}).unknown,['평점'])
  assert.equal(compare(kc,{...profile,income:'마'}).match,false)
  assert.equal(compare(kc,{...profile,school:'연세대학교'}).match,false)
  assert.equal(compare(kc,{...profile,income:'9'}).match,true)
  assert.deepEqual(compare({income:5},{income:'나'}).unknown,['지원구간'])
})
test('Do not count an unknown condition as a match',()=>{
  assert.equal(compare({},profile).match,false)
  assert.equal(compare({income:9},{...profile,strict:false}).match,true)
  assert.equal(compare({income:9},profile).match,false)
  assert.equal(compare({income:9,grades:[1]},{...profile,strict:false}).match,false)
})
test('Search AND, OR, excluded words, date and disclosed sum',()=>{
  assert.ok(searchHit(kc,{query:'KC 기계공학',any:'영어 반도체',from:now.today,to:now.today,amount:'400'}))
  assert.equal(searchHit(kc,{exclude:'회계 기계공학'}),false)
  assert.equal(searchHit(kc,{amount:401}),false)
  assert.equal(searchHit({}, {from:'2026-01-01'}),false)
  assert.equal(searchHit(kc,{stem:true,outside:true}),true)
})
test('Records retain distinct deadlines and point to real source pages',()=>{
  assert.equal(new Set(board.map(x=>x.id)).size,board.length)
  assert.ok(new Set(board.filter(x=>x.org==='KC미래장학재단').map(x=>x.end)).size>=3)
  for(const r of board){
    assert.match(r.url,/^https?:\/\//)
    assert.ok(r.title&&r.source)
    if(r.end) assert.ok(!isNaN(Date.parse(r.end)))
    if(r.start&&r.end) assert.ok(r.start<=r.end)
    if(r.time) assert.match(r.time,/^(?:[01]\d|2[0-3]):[0-5]\d$/)
  }
})
test('A correction needs review before becoming open',()=>{
  const next={...kc,auto:true,end:'2026-12-30',id:'ref',source:'경희대'}
  const combined=combine([kc],{items:[next]})
  assert.equal(combined.length,1)
  assert.equal(status(combined[0],now).state,'일정 미확인')
})
test('Deadline order prefers open applications before scheduled, unknown and closed',()=>{
  const rows=board.map(r=>({...r,status:status(r,now)})).sort(sortBy('deadline'))
  assert.equal(rows[0].end,now.today)
  assert.ok(rows.every((r,i)=>i===0||r.status.key>=rows[i-1].status.key))
})
test('Flag year-long operating periods and exclude explicitly doctoral-only posts',()=>{
  const base={title:'국가근로장학금',org:'한국장학재단',source:'한국장학재단 공공데이터',registry:true,id:'a',url:'https://www.kosaf.go.kr',end:'2027-02-28',start:'2026-03-01'}
  const result=combine([],{items:[base,{...base,title:'[대학원] 박사장학생',id:'b'}]})
  assert.equal(result.length,1)
  assert.equal(status(result[0],now).state,'일정 미확인')
})
