// Authored 5x7 display alphabet. Each lit pixel is a separate physical-style dot.
const FONT = {
 '0':['01110','10001','10011','10101','11001','10001','01110'], '1':['00100','01100','00100','00100','00100','00100','01110'],
 '2':['01110','10001','00001','00010','00100','01000','11111'], '3':['11110','00001','00001','01110','00001','00001','11110'],
 '4':['00010','00110','01010','10010','11111','00010','00010'], '5':['11111','10000','10000','11110','00001','00001','11110'],
 '6':['01110','10000','10000','11110','10001','10001','01110'], '7':['11111','00001','00010','00100','01000','01000','01000'],
 '8':['01110','10001','10001','01110','10001','10001','01110'], '9':['01110','10001','10001','01111','00001','00001','01110'],
 A:['01110','10001','10001','11111','10001','10001','10001'], B:['11110','10001','10001','11110','10001','10001','11110'],
 C:['01111','10000','10000','10000','10000','10000','01111'], D:['11110','10001','10001','10001','10001','10001','11110'],
 E:['11111','10000','10000','11110','10000','10000','11111'], F:['11111','10000','10000','11110','10000','10000','10000'],
 G:['01111','10000','10000','10111','10001','10001','01111'], H:['10001','10001','10001','11111','10001','10001','10001'],
 I:['01110','00100','00100','00100','00100','00100','01110'], J:['00111','00010','00010','00010','10010','10010','01100'],
 K:['10001','10010','10100','11000','10100','10010','10001'], L:['10000','10000','10000','10000','10000','10000','11111'],
 M:['10001','11011','10101','10101','10001','10001','10001'], N:['10001','11001','10101','10011','10001','10001','10001'],
 O:['01110','10001','10001','10001','10001','10001','01110'], P:['11110','10001','10001','11110','10000','10000','10000'],
 Q:['01110','10001','10001','10001','10101','10010','01101'], R:['11110','10001','10001','11110','10100','10010','10001'],
 S:['01111','10000','10000','01110','00001','00001','11110'], T:['11111','00100','00100','00100','00100','00100','00100'],
 U:['10001','10001','10001','10001','10001','10001','01110'], V:['10001','10001','10001','10001','10001','01010','00100'],
 W:['10001','10001','10001','10101','10101','10101','01010'], X:['10001','10001','01010','00100','01010','10001','10001'],
 Y:['10001','10001','01010','00100','00100','00100','00100'], Z:['11111','00001','00010','00100','01000','10000','11111'],
 ':':['00000','00100','00100','00000','00100','00100','00000'], '.':['00000','00000','00000','00000','00000','00110','00110'],
 '+':['00000','00100','00100','11111','00100','00100','00000'], '-':['00000','00000','00000','11111','00000','00000','00000'],
 '%':['11001','11010','00100','01000','10110','00110','00000'], ' ':Array(7).fill('00000')
};

const lastDisplays = new WeakMap();
export function drawMatrix(canvas, {time=0,duration=0,rate=1,local=false,grooves=null,state='Stopped'}={}) {
 const progress=duration?Math.min(1,time/duration):0;
 // Redraw only when a visible dot or label changes, retaining full playback
 // timing and the existing display resolution.
 const key=[canvas.width,canvas.height,Math.floor(Math.max(0,time)),local,
  local?(rate*100/3).toFixed(1):rate.toFixed(2),state,
  Math.round(progress*51),Math.floor(progress*52)].join('|');
 const previous=lastDisplays.get(canvas);
 if(previous?.key===key&&previous.grooves===grooves)return;
 const ctx=canvas.getContext('2d'); ctx.fillStyle='#101212';ctx.fillRect(0,0,192,288);
 const dot=(x,y,color='#e4ece5')=>{ctx.beginPath();ctx.arc(x*3+1.5,y*3+1.5,1,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();};
 for(let y=5;y<91;y++)for(let x=3;x<61;x++)dot(x,y,'#242b27');
 const text=(value,y,scale=1)=>{value=String(value).toUpperCase();const start=(64-(value.length*6-1)*scale)/2;[...value].forEach((ch,i)=>(FONT[ch]||FONT[' ']).forEach((row,dy)=>[...row].forEach((on,dx)=>{if(on==='1')for(let a=0;a<scale;a++)for(let b=0;b<scale;b++)dot(start+(i*6+dx)*scale+a,y+dy*scale+b);})));};
 text(local?'VINYL':'STREAM',12);
 const secs=Math.max(0,Math.floor(time)), minutes=Math.floor(secs/60);
 text(`${String(minutes).padStart(2,'0')}:${String(secs%60).padStart(2,'0')}`,26,minutes<100?2:1);
 if(local&&grooves?.length){
  for(let x=0;x<52;x++){const energy=grooves[Math.min(grooves.length-1,Math.floor(x/52*grooves.length))],height=Math.max(1,Math.round(energy*9));for(let y=-height;y<=height;y++)dot(x+6,57+y,x/52<=progress?'#e7eee7':'#748177');}
 }else{for(let x=6;x<58;x++)dot(x,57,x/52<=progress?'#e7eee7':'#748177');}
 const cursor=6+Math.round(progress*51);for(let y=47;y<=67;y++)dot(cursor,y,'#d58278');
 text(local?`${(rate*100/3).toFixed(1)}RPM`:`${rate.toFixed(2)}X`,73);
 text(state==='Speeding up'?'SPIN UP':state==='Slowing down'?'BRAKING':state.slice(0,9),85);
 const description=`${local?'Vinyl':'Stream'}, ${minutes}:${String(secs%60).padStart(2,'0')}, ${rate.toFixed(2)} times speed, ${state}`;
 if(canvas.getAttribute('aria-label')!==description)canvas.setAttribute('aria-label',description);
 lastDisplays.set(canvas,{key,grooves});
}
