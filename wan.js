'use strict';
// Served only by the company gateway, never loaded by the LAN viewer.
window.wan = (() => {
 const fragment = location.hash.slice(1)
 const valid = v => /^[0-9]{9}\.[a-f0-9]{32}\.[a-f0-9]{64}$/.test(v)
 const hex = h => Uint8Array.from(h.match(/../g),c=>parseInt(c,16))
 const stored = id => {
   try { return JSON.parse(localStorage.getItem('linkdesk:'+id)) } catch { return null }
 }
 let binding = valid(fragment)?fragment:''
 if(!binding && /^[0-9]{9}$/.test(fragment))binding=stored(fragment)?.binding||''
 if(!valid(binding))binding=''
 const [id,invite,pub]=binding.split('.')
 const token=()=>{const s=stored(id);return s?.binding===binding && s.expiry>Date.now()?s.token:''}
 const forget=()=>localStorage.removeItem('linkdesk:'+id)
 function save(token){
   if(!/^[0-9a-f]{64}$/.test(token))return
   try{
     localStorage.setItem('linkdesk:'+id,JSON.stringify({binding,token,expiry:Date.now()+2592000000}))
     history.replaceState(null,'','#'+id)
   }catch{document.getElementById('status').textContent='浏览器未保存授权'}
 }
 function directory(){
   const card=document.querySelector('article')
   card.replaceChildren()
   const heading=document.createElement('h1')
   heading.textContent='连接公司电脑'
   const note=document.createElement('p')
   note.textContent='首次连接请打开被控电脑生成的邀请链接。已绑定的电脑可直接选择或输入 ID。'
   const field=document.createElement('input')
   field.placeholder='9 位设备 ID';field.inputMode='numeric';field.maxLength=9;field.required=true
   const btn=document.createElement('button');btn.textContent='打开设备';btn.className='primary'
   card.append(heading,note,field,btn)
   const select=code=>{
     if(!/^\d{9}$/.test(code)||!stored(code)?.binding){note.textContent='尚未绑定，请先打开该电脑的邀请链接。';return}
     sessionStorage.setItem('connectOnce',code)
     location.replace('/#'+code);location.reload()
   }
   document.getElementById('login').onsubmit=e=>{e.preventDefault();select(field.value.trim())}
   for(const k of Object.keys(localStorage)){
     if(!/^linkdesk:\d{9}$/.test(k))continue
     const recent=document.createElement('button')
     recent.type='button';recent.style.marginTop='10px'
     recent.textContent='常用电脑   '+k.slice(9);recent.onclick=()=>select(k.slice(9))
     card.append(recent)
   }
 }
 function connect(){
   const signal=new WebSocket('wss://'+location.host+'/join')
   let pc,channel,closed=false,frames=[],size=0,answered=false
   const timeout=setTimeout(()=>fail('连接超时，请检查公司网络或中继服务'),45000)
   const socket={readyState:0,send:v=>channel.send(v),close:()=>finish()}
   const finish=()=>{
     if(closed)return
     closed=true;clearTimeout(timeout);socket.readyState=3
     signal.close();pc?.close();socket.onclose?.()
   }
   function fail(reason){
     if(closed)return
     document.getElementById('err').textContent=reason;finish()
   }
   signal.onopen=()=>signal.send(JSON.stringify({id,invite}))
   signal.onclose=()=>{if(!answered)fail('公司服务未响应，请确认地址和网络')}
   signal.onmessage=async e=>{
     try{
       const msg=JSON.parse(e.data)
       if(msg.error){fail(msg.error);return}
       if(msg.ice&&!pc){
         pc=new RTCPeerConnection({iceServers:msg.ice})
         pc.onconnectionstatechange=()=>{if(['failed','closed'].includes(pc.connectionState))finish()}
         channel=pc.createDataChannel('linkdesk')
         channel.binaryType='arraybuffer'
         channel.onopen=()=>{clearTimeout(timeout);socket.readyState=1;socket.onopen()}
         channel.onclose=finish
         channel.onmessage=event=>{
           if(typeof event.data==='string'){socket.onmessage(event);return}
           if(event.data.byteLength){
             size+=event.data.byteLength;if(size>5000000){finish();return}
             frames.push(event.data)
           }else{
             socket.onmessage({data:new Blob(frames,{type:'image/jpeg'})});frames=[];size=0
           }
         }
         await pc.setLocalDescription(await pc.createOffer())
         if(pc.iceGatheringState!=='complete')await new Promise(resolve=>{
           const limit=setTimeout(resolve,6000)
           pc.onicegatheringstatechange=()=>{if(pc.iceGatheringState==='complete'){clearTimeout(limit);resolve()}}
         })
         socket.offer=pc.localDescription.sdp
         signal.send(JSON.stringify({offer:socket.offer}))
       }else if(msg.answer&&pc){
         answered=true
         const key=await crypto.subtle.importKey('raw',hex(pub),'Ed25519',false,['verify'])
         const payload=new TextEncoder().encode('LinkDesk answer '+socket.offer+'\n'+msg.answer)
         if(!await crypto.subtle.verify('Ed25519',key,hex(msg.proof),payload)){fail('设备身份不匹配，请重新核实邀请链接');return}
         await pc.setRemoteDescription({type:'answer',sdp:msg.answer})
       }
     }catch{fail('协商失败，请使用支持 WebRTC 和 Ed25519 的新版浏览器')}
   }
   socket.route=async()=>{
     const stats=await pc.getStats()
     for(const item of stats.values()){
       if(item.type!=='transport'||!item.selectedCandidatePairId)continue
       const pair=stats.get(item.selectedCandidatePairId)
       const relay=[pair.localCandidateId,pair.remoteCandidateId].some(i=>stats.get(i)?.candidateType==='relay')
       return relay?'中继':'直连'
     }
     return '外网'
   }
   return socket
 }
 return {id,connect,save,token,forget,directory}
})()
