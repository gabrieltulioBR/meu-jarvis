'use strict'

// Um único relógio desenha as superfícies visíveis. A barra não renderiza o HUD fechado.
;(() => {
 const hud = $('orb').getContext('2d')
 const bar = $('barOrb').getContext('2d')
 const mini = $('miniOrb').getContext('2d')
 const {sin, cos, PI, exp, min, max} = Math
 const tau = 2*PI
 const targets = {
  idle:     [193, 1.22, .47],
  ouvindo:  [158, 1.64, .49],
  pensando: [253, 3.28, .85],
  gerando:  [224, 2.45, .73],
  falando:  [187, 1.89, .63]
 }
 let [hue, speed, energy] = targets.idle
 let previous=0, phase=.35, seconds=0, request=0
 let audio=0, volume=0, lastAudio=0
 const color=(l,a,offset=0)=>'hsla('+(hue+offset)+',100%,'+l+'%,'+a+')'
 const samples=Array.from({length:129},(_,i)=>{
  const a=tau*i/128
  return {a,x:cos(a),y:sin(a)}
 })
 window.nivelAudio=value=>{
  audio=max(0,min(1,Number(value)||0))
  lastAudio=performance.now()
 }

 function glow(c,x,y,r,primary,edge){
  const g=c.createRadialGradient(x,y,0,x,y,r)
  g.addColorStop(0,primary)
  g.addColorStop(1,edge)
  c.fillStyle=g
  c.fillRect(x-r,y-r,2*r,2*r)
 }
 function arc(c,r,a,b,width,stroke){
  c.strokeStyle=stroke
  c.lineWidth=width
  c.beginPath()
  c.arc(0,0,r,a,b)
  c.stroke()
 }

 function orbit(c,amount){
  const line=color(75,.27)
  arc(c,85,0,tau,.65,line)
  arc(c,72,0,tau,.6,line)
  c.save()
  c.rotate(-phase*.46)
  c.setLineDash([.92,tau*79/96-.92])
  arc(c,79,0,tau,3,color(75,.46))
  c.setLineDash([1.25,tau*79/12-1.25])
  arc(c,79,0,tau,6,color(82,.79))
  c.restore()
  for(let i=0;i<3;i++){
   const a=i*tau/3+phase*.89
   arc(c,85,a-.9,a,1.4,color(64,.62,i*28))
   arc(c,85,a-.2,a,2.4,color(79,.96,i*28))
   arc(c,71,-a,-a+.61,1.5,color(58,.63,38))
   const x=cos(a)*85,y=sin(a)*85
   glow(c,x,y,7+amount*2,color(68,.67,i*25),color(50,0))
   c.fillStyle='#eefeff'
   c.beginPath()
   c.arc(x,y,1.75,0,tau)
   c.fill()
  }
 }

 function waves(c,amount){
  for(const side of [-1,1]){
   const g=c.createLinearGradient(side*90,0,side*249,0)
   g.addColorStop(0,color(74,.86))
   g.addColorStop(.42,color(69,.71,side===1?48:-10))
   g.addColorStop(1,color(61,0,48))
   c.strokeStyle=g
   for(let j=0;j<9;j++){
    c.lineWidth=j===0?1.45:.72
    c.globalAlpha=j===0?.96:.42
    c.beginPath()
    for(let i=0;i<=152;i+=2){
     const a=i*.081-phase*3.1+j*.41
     const envelope=sin(i*PI/152)**2
     const signal=sin(a)*.68+cos(.51*a-phase*1.59)*.49+.20*sin(a*1.8+j)
     c.lineTo(side*(i+94),signal*envelope*(12+21*amount)*(1-.063*j))
    }
    c.stroke()
   }
   c.globalAlpha=1
   c.fillStyle=g
   for(let i=0;i<148;i+=5)c.fillRect(side*(i+96),-.6,1.2,1.2)
  }
 }

 // Vidro hemisférico, correntes de cor no interior e filamentos de luz na superfície.
 function sphere(c,amount,small){
  const radius=small?53:51+2.3*sin(phase*1.6)+amount*5
  const p=phase
  c.save()
  c.scale(radius/55,radius/55)
  c.beginPath()
  c.arc(0,0,55,0,tau)
  c.clip()
  c.fillStyle='#09133b'
  c.fillRect(-56,-56,112,112)
  c.globalCompositeOperation='lighter'
  for(let i=0;i<4;i++){
   const t=i*PI/2+p*(i%2?1.24:-1.06)
   const x=cos(t)*(32+7*cos(p*1.59+i)),y=sin(t)*(34+8*sin(p+i))
   const shift=[-18,39,92,10][i]
   glow(c,x,y,60,color(49,.88,shift),color(32,0,shift))
  }
  // As curvas têm profundidade e se entrelaçam enquanto giram.
  for(let k=0;k<3;k++){
   const t=(k===1?-p:p)*1.22+k*2.09
   c.save()
   c.rotate(t*.7)
   const count=small?4:14
   for(let i=0;i<count;i++){
    const v=i/count
    c.beginPath()
    for(let n=0;n<samples.length;n+=small?4:1){
     const {a,x,y}=samples[n]
     const z=sin(a*2+t+v*2)
     const r=36+11*z+5*cos(a*3-2*t+v*4)*amount
     c.lineTo(x*r+sin(t+v)*8,y*r*(.65+.25*cos(t+v*2))+z*9)
    }
    c.closePath()
    c.strokeStyle=color(74,i===0?.63:small?.19:.12,k*43-16)
    c.lineWidth=i===0?(small?3.8:1.52):.85
    c.stroke()
   }
   c.restore()
  }
  if(!small){
   c.fillStyle=color(89,.53)
   for(let i=0;i<125;i++){
    const a=i*2.4+p*1.25,y=(i+.5)/62.5-1
    const d=Math.sqrt(1-y*y),z=sin(a)*d
    const r=43+amount*5*sin(p*3+i*.4)
    const size=1+z*.75
    c.fillRect(d*cos(a)*r,(y*cos(p*.8)+z*sin(p*.8))*r,size,size)
   }
  }
  glow(c,0,0,20+12*amount,color(70,.71),color(38,0))
  glow(c,0,0,7+6*amount,'#f7ffff',color(68,0))
  c.globalCompositeOperation='source-over'
  const shell=c.createRadialGradient(0,0,32,0,0,55)
  shell.addColorStop(0,'#020d3b00')
  shell.addColorStop(.63,'#080f342c')
  shell.addColorStop(.96,'#a6ecff66')
  shell.addColorStop(1,'#eaffffc2')
  c.fillStyle=shell
  c.fillRect(-55,-55,110,110)
  c.save()
  c.rotate(-.43+.25*sin(p))
  c.scale(1,.43)
  glow(c,-3,-93,39,'#ffffffac','#ffffff00')
  c.restore()
  arc(c,53,3.65,4.49,small?3:1.25,'#ffffffbd')
  arc(c,53,.61,1.15,1,'#e6f6ffad')
  c.restore()
 }
 function drawIcon(c,amount){
  const w=c.canvas.width
  c.setTransform(w/118,0,0,w/118,w/2,w/2)
  c.clearRect(-60,-60,120,120)
  sphere(c,amount,true)
 }

 function frame(now){
  request=0
  if(document.hidden)return
  const mode=body.dataset.motion
  const paused=mode==='parado'
  const soft=mode==='suave'
  const large=body.dataset.view==='orbe' && !$('panel').open
  const state=body.dataset.state
  const active=state!=='idle'
  const fps=soft?24:large?(active?60:45):active?40:30
  if(!paused)request=requestAnimationFrame(frame)
  const elapsed=now-previous
  if(!paused && previous && elapsed<1000/fps-1)return
  previous=now
  const dt=min(elapsed/1000,.055)
  const blend=paused?1:1-exp(-10*dt)
  const [tone,rate,power]=targets[state]||targets.idle
  const level=now-lastAudio<240 && (state==='ouvindo'||state==='falando')?audio:0
  volume+=((paused?0:level)-volume)*(1-exp(-(volume<level?30:10)*dt))
  hue+=(tone-hue)*blend
  energy+=(power-energy)*blend
  speed+=(rate-speed)*blend
  if(!paused){
   seconds+=dt*(soft?.45:1)
   phase+=dt*(speed+.82*volume)*(soft?.42:1)
  }
  const amount=(energy*(1+.24*sin(3*seconds))+volume*1.14)*(soft?.68:1)
  drawIcon(body.dataset.view==='mini'?mini:bar,amount)
  if(!large)return
  hud.setTransform(2,0,0,2,520,188)
  hud.clearRect(-260,-94,520,188)
  hud.globalCompositeOperation='lighter'
  glow(hud,0,0,112,color(44,.44),color(40,0))
  waves(hud,amount)
  orbit(hud,amount)
  hud.globalCompositeOperation='source-over'
  sphere(hud,amount,false)
 }
 function refresh(){
  cancelAnimationFrame(request)
  previous=0
  if(!document.hidden)request=requestAnimationFrame(frame)
 }
 const observer=new MutationObserver(refresh)
 observer.observe(body,{attributes:true,attributeFilter:['data-view','data-state','data-motion']})
 observer.observe($('panel'),{attributes:true,attributeFilter:['open']})
 document.addEventListener('visibilitychange',refresh)
 window.addEventListener('pageshow', refresh)
 refresh()
})()
