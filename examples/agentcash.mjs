// Offline integration contract for agentcash@0.17.1. No real wallet, keys or payments.
import fs from 'node:fs'
import net from 'node:net'
import path from 'node:path'
import {randomBytes} from 'node:crypto'
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
net.Socket.prototype.connect=()=>{throw Error('Network disabled in example')}
const [mode,folder]=process.argv.slice(2)
assert(['200','202','504','timeout','resume'].includes(mode)&&folder,'Use MODE PRIVATE_NEW_DIRECTORY')
const file=path.join(folder,'state.json')
const base='eip155:8453', asset='0x833589fcd6edb6e08f4c7c32d4f71b54bda02913'
const payTo='0x81c8853e1fef160b723d3b0ffbc567bc09f012c6'
const url='https://csv-quality-x402.x402-microservices.workers.dev/v1/json-quality'
const payer='0x'+'22'.repeat(20), cap=10000n
const fixture=JSON.parse(fs.readFileSync(new URL('workflows.json',import.meta.url))).cases['json-stop']
const enc=x=>Buffer.from(JSON.stringify(x)).toString('base64')
const offer={x402Version:2,resource:{url,description:'JSON quality',mimeType:'application/json'},accepts:[
 {scheme:'exact',network:base,asset,payTo,amount:'10000',maxTimeoutSeconds:600,
  extra:{name:'USD Coin',version:'2',assetTransferMethod:'eip3009'}}]}
let state
function save(){
 const tmp=file+'.new'
 const fd=fs.openSync(tmp,'wx',0o600)
 try{fs.writeFileSync(fd,JSON.stringify(state));fs.fsyncSync(fd)}finally{fs.closeSync(fd)}
 fs.renameSync(tmp,file)
 const d=fs.openSync(folder,'r');try{fs.fsyncSync(d)}finally{fs.closeSync(d)}
}
if(mode==='resume'){
 const st=fs.lstatSync(folder)
 assert(st.isDirectory()&&st.uid===process.getuid()&&!(st.mode&0o077))
 assert(fs.lstatSync(file).isFile())
 state=JSON.parse(fs.readFileSync(file))
 assert(state.url===url&&state.attempted&&/^[a-f0-9]{64}$/.test(state.key))
}else{
 fs.mkdirSync(folder,{mode:0o700}) // refuse reuse, including simultaneous starts
 state={key:randomBytes(32).toString('hex'),url,attempted:true,settled:false}
 save()
}
const receipt={success:true,network:base,payer,transaction:'0x'+'aa'.repeat(32)}
const ok=()=>Response.json({result:fixture.result},{headers:{'payment-response':enc(receipt)}})
let signed=0
globalThis.fetch=async (input,init)=>{
 const r=new Request(input,init)
 if(new URL(r.url).pathname==='/api/balance')return Response.json({balance:1,network:base,paymentNetwork:'base',chainId:8453})
 if(r.url!==url||r.headers.get('idempotency-key')!==state.key)throw Error('Unexpected request')
 if(r.method==='GET'){
  assert(!r.headers.has('payment-signature'))
  return state.settled?ok():new Response(null,{status:404})
 }
 assert(mode!=='resume'&&r.method==='POST')
 assert.deepEqual(await r.json(),fixture.request)
 if(!r.headers.has('payment-signature'))return Response.json(offer,{status:402,headers:{'payment-required':enc(offer)}})
 assert(signed===1&&!state.settled)
 state.settled=true // mock merchant state only
 save()
 if(mode==='timeout')throw new DOMException('fixture','TimeoutError')
 return mode==='200'?ok():new Response(null,{status:Number(mode)})
}
async function purchase(){
 const require=createRequire(import.meta.url)
 const dir=path.dirname(require.resolve('agentcash/package.json'))
 assert.equal(require('agentcash/package.json').version,'0.17.1')
 const module=name=>import(pathToFileURL(path.join(dir,'dist/esm',name)))
 const {executeFetch}=await module('chunk-YIECO2O4.js')
 const {cliFetchRequestSchema}=await module('chunk-YOY6D3SX.js')
 const params=cliFetchRequestSchema.parse({url,method:'POST',paymentProtocol:'x402',paymentNetwork:'base',
  maxAmount:0.01,headers:['Idempotency-Key: '+state.key],body:JSON.stringify(fixture.request)})
 const wallets={evm:{address:payer,signTypedData:async({domain,message,primaryType})=>{
  assert(primaryType==='TransferWithAuthorization'&&Number(domain.chainId)===8453)
  assert(domain.verifyingContract.toLowerCase()===asset&&domain.name==='USD Coin'&&domain.version==='2')
  assert(message.to.toLowerCase()===payTo&&message.from.toLowerCase()===payer)
  assert(BigInt(message.value)===10000n&&BigInt(message.value)<=cap&&++signed===1)
  return '0x'+'00'.repeat(65) // deliberately invalid, offline only
 }},svm:{address:'11111111111111111111111111111111'}}
 const r=await executeFetch(params,{surface:'cli',wallets,flags:{provider:'lab',sessionId:'offline'},params})
 if(r.isErr()){assert(mode==='timeout'&&state.settled);return null}
 assert.equal(r.value.response.status,Number(mode))
 return r.value.response
}
const reply=mode==='resume'?await fetch(url,{headers:{'Idempotency-Key':state.key}}):await purchase()
if(reply?.status===200){
 const proof=JSON.parse(Buffer.from(reply.headers.get('payment-response'),'base64'))
 assert(proof.success&&proof.network===base&&proof.payer===payer&&/^0x[0-9a-f]{64}$/.test(proof.transaction))
 const {result}=await reply.json()
 console.log(JSON.stringify({simulation:true,action:result.status==='pass'?'ALLOW':'HOLD',result}))
}else console.log(JSON.stringify({simulation:true,status:reply?.status??'timeout',action:'STOP. Resume only with the same directory.'}))
