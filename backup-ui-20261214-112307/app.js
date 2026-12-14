'use strict'
const $ = id => document.getElementById(id)
const body = document.body
const icons = {
 settings:'M4 6h6m4 0h6M4 18h6m4 0h6M4 12h1m4 0h11M10 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0M5 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0M10 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
 close:'M6 6l12 12M6 18 18 6',bar:'M3 6h18v12H3ZM3 14h18',mini:'M5 12h14',
 mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 1 1-6 0ZM5 10v2a7 7 0 0 0 14 0v-2M12 19v3',
 arrow:'M12 20V4m-7 7 7-7 7 7',stop:'M6 6h12v12H6Z',expand:'M5 10V5h5m4 0h5v5m0 4v5h-5m-4 0H5v-5',
 pulse:'M2 12h5l3-8 4 16 3-8h5',clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6l4 2',
 play:'M6 4v16l13-8Z',speaker:'M3 9h4l5-4v14l-5-4H3ZM16 9q3 3 0 6M19 6q6 6 0 12',
 wave:'M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4'
}
function icon(el, label) {
 const path=icons[el.dataset.icon]
 el.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+path+'"/></svg>'
 el.append(document.createTextNode(label))
 if(el.title) el.setAttribute('aria-label',el.title)
}
document.querySelectorAll('[data-icon]').forEach(b=>icon(b,b.textContent))
const modes={
 rapida:['Rápida','Antônio em PT-BR, mais grave. Requer internet.'],
 rvc:['Jarvis RVC','Edge online e conversão no PC. Usa mais tempo e memória.'],
 piper:['Piper local','Faber em português brasileiro. A fala funciona sem internet.'],
 mudo:['Só texto','Mostra as respostas sem reproduzir áudio.']
}
const states={idle:'Em espera',ouvindo:'Ouvindo',pensando:'Pensando',gerando:'Gerando voz',falando:'Falando'}
let api, config, mic=false, busy=false
function aviso(s){
 $('notice').textContent=s
 $('notice').title=s
 $('cmd').placeholder=(s && body.dataset.view==='barra') ? s : 'Fale ou digite para o Jarvis…'
}
function estado(s){
 body.dataset.state=s
 $('state').textContent=states[s]
 $('miniState').textContent=s==='idle'?'J.A.R.V.I.S.':states[s]
}
function microfone(v){
 mic=v
 $('mic').setAttribute('aria-pressed',v)
 $('mic').title=v?'Desligar microfone':'Ligar microfone'
 $('mic').setAttribute('aria-label',$('mic').title)
}
function stats(c,r){
 for(const [id,v] of [['cpu',c],['ram',r]]){
   $(id).textContent=v+'%'

 }
}
function mensagem(tipo,texto,origem,ms){
 $('welcome').hidden=true
 const el=document.createElement('div')
 el.className='msg '+tipo
 if(tipo==='jarvis'){
  const label=document.createElement('small')
  label.textContent='JARVIS'
  if(origem){
   const meta=document.createElement('span')
   meta.textContent=origem+'  ·  '+(ms<1000?ms+' ms':(ms/1000).toFixed(1)+' s')
   label.append(meta)
  }
  el.append(label)
 }
 el.append(document.createTextNode(texto))
 const box=$('history')
 box.append(el)
 if(box.children.length>61)box.children[1].remove()
 box.scrollTop=box.scrollHeight
}
// A preferência do Jarvis é independente das animações do Windows.
function animar(){return body.dataset.motion!=='parado'}
let anterior='barra', timer
async function view(mode){
 const atual=body.dataset.view
 if(mode!==atual){
  if($('panel').open)$('panel').close()
  if(mode==='mini')anterior=atual
  clearTimeout(timer)
  const fechar=atual==='orbe' && mode==='barra' && animar()
  body.toggleAttribute('data-closing',fechar)
  if(fechar)timer=setTimeout(()=>body.removeAttribute('data-closing'),210)
  body.dataset.view=mode
  $('hud').inert=mode!=='orbe'
  $('toggle').setAttribute('aria-expanded',mode==='orbe')
  $('toggle').title=mode==='orbe'?'Recolher painel':'Abrir painel'
  $('toggle').setAttribute('aria-label',$('toggle').title)
  aviso($('notice').textContent)
  await api?.definir_modo(mode,animar())
 }
 if(body.dataset.view===mode && mode!=='mini' && !$('panel').open)$('cmd').focus()
}
function expandir(){return view('orbe')}
$('toggle').onclick=()=>view(body.dataset.view==='orbe'?'barra':'orbe')
$('mini').onclick=()=>view('mini')
$('restore').onclick=()=>view(anterior)
$('pill').ondblclick=e=>{if(!e.target.closest('button'))view(anterior)}
$('close').onclick=()=>api?.fechar()
$('mic').onclick=async()=>{
 if(!api)return
 $('mic').disabled=true
 try{await api.alternar_microfone(!mic)}finally{$('mic').disabled=false}
}
document.querySelectorAll('.stop').forEach(b=>b.onclick=()=>api?.parar())
async function enviar(texto){
 if(!texto.trim()||busy)return
 if(!api){aviso('Aguardando o aplicativo…');return}
 busy=true
 $('send').disabled=true
 try{
  if(body.dataset.view!=='orbe')await expandir()
  if($('cmd').value===texto)$('cmd').value=''
  if(!(await api.enviar_comando(texto))){
   if(!$('cmd').value)$('cmd').value=texto
   aviso('Ainda estou processando o pedido anterior.')
  }
 }catch{aviso('Não consegui enviar o comando.');if(!$('cmd').value)$('cmd').value=texto}
 finally{busy=false;$('send').disabled=false}
}
$('send').onclick=()=>enviar($('cmd').value)
$('cmd').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)enviar(e.target.value)}

document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!$('panel').open)api?.parar()
})
function preencher(){
 const {voz,wake,whisper}=config
 body.dataset.motion=config.movimento||'vivo'
 document.querySelectorAll('[data-speed]').forEach(b=>{
  b.setAttribute('aria-pressed',b.dataset.speed===body.dataset.motion)
  b.onclick=()=>salvar(voz,wake,config.local_stt,b.dataset.speed)
 })
 $('modes').replaceChildren()
 for(const [id,[nome,desc]] of Object.entries(modes)){
  const b=document.createElement('button')
  b.textContent=nome
  const small=document.createElement('small')
  b.disabled=!config.modos.includes(id)
  small.textContent=b.disabled?(id==='piper'?'Opcional. Execute Instalar-Piper.cmd para habilitar.':'Applio ou pesos locais ausentes.'):desc
  b.append(small)
  b.setAttribute('aria-pressed',id===voz)
  b.onclick=()=>salvar(id,wake)
  $('modes').append(b)
 }
 icon($('profile'),modes[voz][0])
 $('wake').setAttribute('aria-pressed',wake)
 icon($('wake'),wake?'Só Jarvis':'Livre')
 $('listening').value=wake?'wake':'livre'
 $('test').disabled=voz==='mudo'
 $('sampleInfo').textContent=voz==='piper'?'A prévia usa o modelo local.':voz==='mudo'?'Áudio desativado.':'Prévia salva no PC. Frases novas enviam texto ao Edge.'
 $('local').checked=config.local_stt
 $('local').disabled=!whisper
 $('privacy').textContent=!config.local_stt?'Com o microfone ligado, o áudio vai ao Whisper da Groq antes do filtro “Jarvis”. Se a conexão falhar, o Vosk assume.':'O áudio do microfone fica neste PC. A IA e a voz online ainda podem enviar texto.'
}
async function salvar(voz,wake,local_stt=config.local_stt,movimento=body.dataset.motion){
 if(await api.configurar(voz,wake,local_stt,movimento)){
  Object.assign(config,{voz,wake,local_stt,movimento})
  preencher()
 }
}
$('profile').onclick=$('settings').onclick=()=>{if(config)$('panel').showModal()}
$('back').onclick=()=>$('panel').close()
$('test').onclick=()=>api?.testar_voz()
$('wake').onclick=()=>config&&salvar(config.voz,!config.wake)
$('listening').onchange=e=>salvar(config.voz,e.target.value==='wake')
$('local').onchange=e=>salvar(config.voz,config.wake,e.target.checked)
window.addEventListener('pywebviewready',async()=>{
 api=window.pywebview.api
 config=await api.configuracao()
 preencher()
 if(body.dataset.view!=='mini')$('cmd').focus()
})

// O reflexo acompanha o cursor sem capturar cliques nem bloquear o arraste.
for(const glass of document.querySelectorAll('.glass')){
 glass.addEventListener('pointermove',e=>{
  if(!animar())return
  const box=glass.getBoundingClientRect()
  glass.style.setProperty('--reflexo',Math.round(e.clientX-box.left)+'px')
 })
 glass.addEventListener('pointerleave',()=>glass.style.removeProperty('--reflexo'))
}
