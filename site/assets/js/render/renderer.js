/* The only scene renderer. No DOM, engine, clock, random source, or network.
 * CommonJS in node; RatchetRender in the browser. All dimensions are SVG pixels.
 * Records retain punctuation separately from fields for lossless reconstruction.
 */
(function(root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.RatchetRender = api;
})(typeof globalThis === 'object' ? globalThis : this, function() {
  'use strict';
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
  function record(kind, line, re, keys=[]) {
    const m = re.exec(line);
    if (!m || m[0] !== line) return null;
    const fields = {}, layout = []; let end = 0;
    keys.forEach((key,i) => {
      const [a,b] = m.indices[i+1];
      layout.push(line.slice(end,a), {key}); fields[key] = m[i+1]; end=b;
    });
    layout.push(line.slice(end)); return {kind,fields,layout};
  }
  const literal = (kind,line) => ({kind, fields:{}, layout:[line]});
  const lineOf = r => r.layout.map(p => typeof p === 'string' ? p : r.fields[p.key]).join('');
  const unparse = m => m.records.map(lineOf).join('\n');
  function parse(theme,text) {
    if (typeof text !== 'string') return null;
    const lines=text.split('\n'), records=[];
    if(lines.length<3) return null;
    const progress=record('progress',lines.at(-2),/^marks: ([●○]{5})( +)moves left: (\d+)$/d,['marks','gap','left']);
    const last=record('last',lines.at(-1),/^last: (.*)$/d,['value']);
    if(!progress || !last) return null;
    const body=lines.slice(0,-2);
    let section='', bracket=false;
    for(let i=0;i<body.length;i++) {
      const l=body[i]; let r=null;
      if(theme==='T1') {
        if(!section && !l.startsWith('holding:')) r=record('grid',l,/^([^\s]+)$/d,['cells']);
        else {
          section='readouts';
          r=record('holding',l,/^holding: (.*)$/d,['value']) || record('readout',l,/^(phase|levels|counts|placed): (.*)$/d,['name','value']);
        }
      } else if(theme==='T2') {
        if(i===0) r=record('help',l,/^(Actions: .*)$/d,['value']);
        else if(l==='panel:' || l==='lamps:') {section=l; r=literal('heading',l);}
        else if(section==='panel:') r=record('control',l,/^  (\S+) \[(press|\d+-\d+)\] (-?\d+)$/d,['name','type','value']);
        else if(section==='lamps:') r=record('lamp',l,/^  (\S+) (off|dim|bright|blink)$/d,['name','state']);
      } else if(theme==='T3') {
        if(i===0 && l==='inventory (left to right):') r=literal('heading',l);
        else r=record('item',l,/^(\S+): (\d+) \[(.*)\]$/d,['name','count','state']) || record('readout',l,/^(space): (\d+(?:\/\d+)?)$/d,['name','value']);
      } else if(theme==='T4') {
        if(i===0) r=record('output',l,/^(.*)$/d,['value']);
        else if(i===1 && /^(?:\S+=\S+)(?: +\S+=\S+)*$/.test(l)) r=record('counters',l,/^(.*)$/d,['value']);
        else if(i===2) r=record('columns',l,/^ +(X Y(?: Z| \^ ~)?)$/d,['value']);
        else if(l==='[' && !bracket) {bracket=true; r=literal('bracket',l);}
        else if(l===']' && bracket) {bracket=false; r=literal('bracket',l);}
        else if(l.startsWith('+=')) r=record('queue',l,/^\+=(.*)$/d,['value']);
        else {
          r=record('row',l,/^(\S+) (\S+(?: +\S+)+)$/d,['name','values']);
          if(r) r.group=bracket?'[':']';
        }
      } else if(theme==='T5') {
        if(i===0) r=record('clock',l,/^(time: \d+(?: +\S+: \S+)*)$/d,['value']);
        else if(l.startsWith('resources:')) r=record('resources',l,/^resources: (\S+(?:, ?\S+)*)$/d,['value']);
        else if(l.startsWith('... ')) r=record('readout',l,/^(\.\.\.) (.+)$/d,['name','value']);
        else r=record('body',l,/^(\S+): ((?:[a-zA-Z]\w*=-?\d+)(?: +[a-zA-Z]\w*=-?\d+)*) \[([+-])\]$/d,['name','values','state']);
      } else if(theme==='T6') {
        if(i===0) r=record('you',l,/^you: (.+)$/d,['inventory']);
        else if(l.startsWith('row ')) r=record('association',l,/^row (\S+(?: \S+)+)$/d,['value']);
        else {
          r=record('character',l,/^(\S+) ([\-=+!×]) \| (.+)$/d,['name','state','stock']);
          if(r && !r.fields.stock.split(' | ').every((s,j) => j===0 ? validInv(s) : validExtra(s))) r=null;
        }
      }
      if(!r) return null;
      records.push(r);
    }
    const has=k=>records.some(r=>r.kind===k), count=k=>records.filter(r=>r.kind===k).length;
    if(theme==='T1') {
      const rows=records.filter(r=>r.kind==='grid');
      if(!rows.length || count('holding')!==1 || !rows.every(r=>[...r.fields.cells].length===[...rows[0].fields.cells].length)) return null;
    } else if(theme==='T2') {
      if(records.filter(r=>r.kind==='heading').map(lineOf).join(',')!=='panel:,lamps:' || !has('control') || !has('lamp')) return null;
      if(records.filter(r=>r.kind==='control').some(r=>r.fields.type!=='press' && (Number(r.fields.type.split('-')[1])-Number(r.fields.type.split('-')[0])>20))) return null;
    } else if(theme==='T3' && (!has('item') || records.filter(r=>r.kind==='item').some(r=>{const runs=stateRuns(r.fields.state);return runs.some(v=>!v) || runs.reduce((n,v)=>n+v.count,0)!==Number(r.fields.count);}))) return null;
    else if(theme==='T4' && (!has('columns') || !has('counters') || bracket)) return null;
    else if(theme==='T5' && (!has('body') || !has('resources') || !has('clock') || records.filter(r=>r.kind==='body').some(r=>r.fields.values.split(/ +/).length>3))) return null;
    else if(theme==='T6' && (!has('character') || !has('you') || !validInv(records[0].fields.inventory))) return null;
    else if(!['T1','T2','T3','T4','T5','T6'].includes(theme)) return null;
    return {theme,records:[...records,progress,last]};
  }
  function validInv(s) {return s==='-' || /^(?:[^\s:]+:\d+)(?: [^\s:]+:\d+)*$/.test(s);}
  function validExtra(s) {
    if(s.startsWith('panel ')) return /^panel [^\s:]+:\d+\/\d+(?: [^\s:]+:\d+\/\d+)*$/.test(s);
    if(s.startsWith('~ ')) return validInv(s.slice(2));
    if(s.startsWith('· ')) return validInv(s.slice(2)) || /^[^\s:]+$/.test(s.slice(2));
    return false;
  }
  function hash(world,symbol) {
    let h=2166136261;
    for(const c of `${world}\0${symbol}`) {h^=c.codePointAt(0); h=Math.imul(h,16777619);}
    h^=h>>>16; h=Math.imul(h,0x7feb352d); h^=h>>>15; h=Math.imul(h,0x846ca68b); return (h^(h>>>16))>>>0;
  }
  function appearance(world,symbol) {
    const h=hash(world,symbol), bits=[];
    // Symmetric 7x7 pixel insignia: 28 independent bits, no semantic special cases.
    for(let y=0;y<7;y++) for(let x=0;x<4;x++) if((h>>>((y*4+x)%32))&1) {
      bits.push([x,y]); if(x!==3) bits.push([6-x,y]);
    }
    // FNV's odd multiply and the avalanche are bijections for the final single
    // code point. Thus single-character symbols have distinct full hash hues,
    // without assigning a palette from the current screen (which would flicker).
    return {color:`hsl(${(h*360/4294967296).toFixed(9)} ${54+(h>>>21)%3*12}% ${58+(h>>>24)%3*8}%)`,bits,plan:(h>>>8)%10};
  }
  const rect=(x,y,w,h,fill,rx=0,extra='')=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${rx}" fill="${fill}" ${extra}/>`;
  const circle=(x,y,r,fill,extra='')=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" ${extra}/>`;
  const txt=(x,y,s,size=22,fill='#eef0f6',extra='')=>`<text x="${x}" y="${y}" font-size="${size}" fill="${fill}" ${extra}>${esc(s)}</text>`;
  function wrap(s,width,size=20) {
    // Conservative monospace advance; no clipping, no ellipses, preserves runs/order.
    const n=Math.max(1,Math.floor(width/(size*.63))), lines=[];
    for(const line of String(s).split('\n')) {
      if(!line) lines.push('');
      let rest=line;
      while(rest.length>n) {
        const space=rest.lastIndexOf(' ',n-1);
        const cut=space>=Math.floor(n*.4)?space+1:n;
        lines.push(rest.slice(0,cut));rest=rest.slice(cut);
      }
      if(rest) lines.push(rest);
    }
    return lines;
  }
  function textBlock(x,y,s,width=900,size=20,color='#eef0f6') {
    const lines=wrap(s,width,size);
    return {svg:lines.map((l,i)=>txt(x,y+i*(size+8),l,size,color,'xml:space="preserve"')).join(''),height:lines.length*(size+8)};
  }
  function sprite(world,name,x,y,size=56,opacity=1) {
    const a=appearance(world,name), h=hash(world,name);
    // Ten substantial body plans; the little interior markings are secondary.
    const bodies=[
      '<path d="M16 55L29 33 22 10 43 23 57 23 78 10 71 33 84 55 73 79 27 79Z"/>',
      '<path d="M42 10H58V29H82L92 48 82 68H64V88H36V68H18L8 48 18 29H42Z"/>',
      '<path d="M50 8L87 30V70L50 92 13 70V30Z"/>',
      '<path d="M13 70Q9 25 50 12Q91 25 87 70L72 88 64 71 50 88 36 71 28 88Z"/>',
      '<path d="M50 8L63 33 91 40 69 58 74 88 50 73 26 88 31 58 9 40 37 33Z"/>',
      '<path d="M9 28L36 38 50 9 64 38 91 28 79 67 50 91 21 67Z"/>',
      '<path d="M18 18H82V72L65 89H35L18 72Z"/><path d="M7 35H18V64H7ZM82 35H93V64H82Z"/>',
      '<path d="M50 11C78 11 91 28 88 50C85 68 70 64 64 72L60 90H40L36 72C30 64 15 68 12 50C9 28 22 11 50 11Z"/>',
      '<path d="M8 51L29 16 50 34 71 16 92 51 74 86 50 68 26 86Z"/>',
      '<path d="M24 10H76L90 36 76 50 90 64 76 90H24L10 64 24 50 10 36Z"/>'
    ];
    const detail=(h>>>18)%3;
    const marks=detail===0?'<circle cx="37" cy="47" r="6"/><circle cx="63" cy="47" r="6"/>':
      detail===1?'<path d="M32 42H68V50H32ZM40 61H60V68H40Z"/>':'<path d="M50 33L65 50 50 67 35 50Z"/>';
    return `<g data-sprite="${esc(name)}" data-color="${a.color}" data-plan="${a.plan}" opacity="${opacity}" transform="translate(${x} ${y}) scale(${size/100})">`+
      '<ellipse cx="50" cy="88" rx="36" ry="7" fill="#0b1423" opacity=".45"/>'+
      `<g fill="${a.color}" stroke="#142134" stroke-width="3" stroke-linejoin="round">${bodies[a.plan]}</g>`+
      `<g fill="#243449">${marks}</g><path d="M32 26H44" stroke="#fff" stroke-opacity=".5" stroke-width="4" stroke-linecap="round"/></g>`;
  }
  function terrain(world,name,id) {
    const h=hash(world,name),a=appearance(world,name),k=h%4;
    const paths=['M0 8h14 M18 24h14','M0 0l32 32M-16 0l32 32M16 0l32 32','M8 0v32M24 0v32','M0 16h32M16 0v32'];
    return `<pattern id="${id}" width="32" height="32" patternUnits="userSpaceOnUse">`+
      rect(0,0,32,32,a.color)+rect(0,0,32,32,'#142538',0,'opacity=".77"')+
      `<path d="${paths[k]}" stroke="${a.color}" stroke-width="2" stroke-opacity=".32"/>`+
      circle(7+(h>>>5)%18,5+(h>>>10)%20,1.5,a.color,'opacity=".35"')+'</pattern>';
  }
  function stateRuns(value) {
    if(value==='-')return [];
    return value.split(', ').map(s=>{const m=/^(.*) x(\d+)$/.exec(s);return m?{name:m[1],count:Number(m[2])}:null;});
  }
  function stateBacking(world,state,x,y,size) {
    const h=hash(world,state),color=appearance(world,state).color;
    const shape=(h>>>9)%4;
    const styles=[circle(32,32,29,'#172532',`stroke="${color}" stroke-width="4"`),
      rect(3,3,58,58,'#172532',8,`stroke="${color}" stroke-width="4"`),
      `<path d="M32 1L60 16V48L32 63 4 48V16Z" fill="#172532" stroke="${color}" stroke-width="4"/>`,
      `<path d="M32 1L63 32 32 63 1 32Z" fill="#172532" stroke="${color}" stroke-width="4"/>`];
    return `<g data-state="${esc(state)}" transform="translate(${x} ${y}) scale(${size/64})">${styles[shape]}<path d="M24 4h16" stroke="#e8edf5" stroke-width="3"/></g>`;
  }
  function avatar(world,name,x,y,size=84) {
    const h=hash(world,name),a=appearance(world,name), hair=18+h%16;
    return `<g>`+circle(x+size/2,y+size/2,size/2,'#111c2b')+
      `<path d="M${x+8} ${y+size} Q${x+size/2} ${y+size*.48} ${x+size-8} ${y+size}Z" fill="${a.color}"/>`+
      rect(x+18,y+10,size-36,size*.58,a.color,14)+rect(x+18,y+10,size-36,hair,'#394254',10)+
      circle(x+size*.38,y+size*.4,3,'#101725')+circle(x+size*.62,y+size*.4,3,'#101725')+
      `<path d="M${x+size*.42} ${y+size*.54}h${size*.16}" stroke="#101725" stroke-width="3"/>`+
      sprite(world,name,x+size*.38,y+size*.76,20)+'</g>';
  }
  function hit(content,attrs) {
    return `<g class="scene-hit" tabindex="0" role="button" ${Object.entries(attrs).map(([k,v])=>`data-${k}="${esc(v)}"`).join(' ')}>${content}</g>`;
  }
  function button(x,y,w,label,attrs) {
    return hit(rect(x,y,w,40,'#334456',9,'stroke="#7b91a8"')+txt(x+w/2,y+27,label,20,'#fff','text-anchor="middle"'),attrs);
  }
  function render(theme,world,text) {
    const m=parse(theme,text); let out='', y=170;
    const add=s=>{out+=s;}, rs=k=>m.records.filter(r=>r.kind===k);
    const section=(label)=>{add(txt(42,y+26,label,22,'#c4cede')); y+=48;};
    const readout=(name,value)=>{const b=textBlock(32,y+25,`${name}: ${value}`,960,20);add(b.svg);y+=b.height+12;};
    if(!m) {
      const b=textBlock(40,98,text,944,20);
      return shell(world,theme,148+b.height,txt(40,44,'raw observation (could not draw this screen)',22)+b.svg);
    }
    const p=rs('progress')[0].fields, last=rs('last')[0].fields.value;
    add(txt(40,42,world,26)+txt(984,42,theme,22,'#bac8db','text-anchor="end"'));
    add(txt(40,82,'marks',18,'#bac8db'));
    [...p.marks].forEach((s,i)=>add(circle(124+i*30,75,9,s==='●'?'#d4c5f7':'#172436','stroke="#d4c5f7" stroke-width="2"')));
    add(txt(330,82,`moves left: ${p.left}`,22));
    // Every stripe is one remaining move. No inferred maximum or empty slots.
    for(let i=0;i<Number(p.left);i++) add(rect(650+(i%64)*5,62+Math.floor(i/64)*10,3,6,'#a7b8cf',1));
    const fb=textBlock(58,128,`last: ${last}`,904,22);
    add(rect(40,101,944,fb.height+22,'#243347',10)+fb.svg); y=123+fb.height+30;
    if(theme==='T1') {
      const rows=rs('grid').map(r=>[...r.fields.cells]), cols=rows[0].length;
      const counts={};rows.flat().forEach(s=>counts[s]=(counts[s]||0)+1);
      const terrains=Object.keys(counts).sort((a,b)=>counts[b]-counts[a]||(a<b?-1:a>b?1:0)).slice(0,2);
      const cell=976/cols, startX=24, top=y+8;
      add(`<defs>${terrains.map((s,i)=>terrain(world,s,`terrain-${i}`)).join('')}</defs>`);
      add(rect(16,top-8,992,cell*rows.length+16,'#36424c',12,'stroke="#657481" stroke-width="3"'));
      // Continuous textures have a global origin: no per-cell tile borders.
      rows.forEach((row,r)=>row.forEach((s,c)=>{
        const x=startX+c*cell,cy=top+r*cell, ti=terrains.indexOf(s);
        add(`<g data-terrain-cell="${r},${c}" data-symbol="${esc(s)}">`+
          rect(x,cy,cell+.1,cell+.1,`url(#terrain-${ti<0?0:ti})`)+'</g>');
      }));
      rows.forEach((row,r)=>row.forEach((s,c)=>{
        if(terrains.includes(s))return;
        const x=startX+c*cell,cy=top+r*cell;
        add(`<g data-cell="${r},${c}" data-symbol="${esc(s)}" data-cell-size="${cell}">`+
          sprite(world,s,x+cell*.09,cy+cell*.07,cell*.82)+
          rect(x+4,cy+cell-29,27,25,'#172637',5,'stroke="#8c9ba9" stroke-opacity=".55"')+
          txt(x+17.5,cy+cell-10,s,20,'#fff','text-anchor="middle"')+'</g>');
      }));
      y=top+rows.length*cell+22;
      add(rect(24,y,976,60,'#1b2b3a',10));
      terrains.forEach((s,i)=>add(rect(40+i*220,y+10,48,40,`url(#terrain-${i})`,4)+txt(102+i*220,y+37,s,24)));
      y+=78;
      const holding=rs('holding')[0].fields.value;
      add(txt(32,y+43,'holding',22));
      [...holding].forEach((s,i)=>add(rect(158+i*98,y,88,92,'#1b2b3a',12,'stroke="#6c8194"')+
        sprite(world,s,166+i*98,y+2,68)+txt(202+i*98,y+84,s,22,'#fff','text-anchor="middle"')));
      y+=112; rs('readout').forEach(r=>readout(r.fields.name,r.fields.value));
    } else if(theme==='T2') {
      section('panel');
      const controls=rs('control'), top=y;
      controls.forEach((r,i)=>{
        const f=r.fields,x=24+(i%3)*330, cy=top+Math.floor(i/3)*206;
        add(rect(x,cy,314,190,'#29394a',14,'stroke="#69798b" stroke-width="2"'));
        [[10,10],[304,10],[10,180],[304,180]].forEach(([a,b])=>add(circle(x+a,cy+b,3,'#8997a6')));
        add(sprite(world,f.name,x+18,cy+16,42)+txt(x+76,cy+40,f.name,24)+txt(x+76,cy+69,`[${f.type}] ${f.value}`,20,'#bac8db'));
        if(f.type==='press') {
          add(hit(circle(x+152,cy+130,40,'#101a2b','stroke="#8396ae" stroke-width="5"')+circle(x+152,cy+127,31,appearance(world,f.name).color)+txt(x+152,cy+135,'press',20,'#101725','text-anchor="middle"'),{'action':`press ${f.name}`}));
        } else {
          const [lo,hi]=f.type.split('-').map(Number), angle=(-135+(Number(f.value)-lo)/Math.max(1,hi-lo)*270)*Math.PI/180;
          if(lo===0 && hi===1) {
            add(rect(x+41,cy+98,50,66,'#101a2b',10,'stroke="#8396ae" stroke-width="3"'));
            add(rect(x+56,cy+104,20,54,'#46596c',6));
            add(rect(x+44,cy+(Number(f.value)===1?105:139),44,18,appearance(world,f.name).color,5));
          } else {
            add(circle(x+66,cy+132,33,'#101a2b','stroke="#8396ae" stroke-width="4"'));
            add(`<path d="M${x+66} ${cy+132}l${Math.sin(angle)*25} ${-Math.cos(angle)*25}" stroke="${appearance(world,f.name).color}" stroke-width="6" stroke-linecap="round"/>`);
          }
          for(let n=lo;n<=hi;n++) add(button(x+114+(n-lo)%4*44,cy+112,40,String(n),{action:`set ${f.name} ${n}`}));
        }
      });
      y+=Math.ceil(controls.length/3)*206+12;section('lamps');
      const lamps=rs('lamp'); lamps.forEach((r,i)=>{
        const f=r.fields,x=24+i*(976/lamps.length),w=976/lamps.length-12,col=appearance(world,f.name).color;
        add(rect(x,y,w,132,'#1b2839',14));
        add(circle(x+w/2,y+35,21,'#0f1724','stroke="#74859b" stroke-width="3"'));
        if(f.state!=='off') add(`<g data-blink="${f.state==='blink'}">`+circle(x+w/2,y+35,f.state==='dim'?10:17,col)+'</g>');
        if(f.state==='blink') add(`<path d="M${x+w/2-30} ${y+35}h-6 M${x+w/2+30} ${y+35}h6" stroke="${col}" stroke-width="3"/>`);
        add(txt(x+w/2,y+83,f.name,22,'#fff','text-anchor="middle"')+txt(x+w/2,y+113,f.state,20,'#bac8db','text-anchor="middle"'));
        add(`<g data-lamp="${esc(f.state)}"/>`);
      }); y+=150; const h=textBlock(32,y+24,rs('help')[0].fields.value,960,18);add(h.svg);y+=h.height;
    } else if(theme==='T3') {
      section('inventory (left to right)');
      const items=rs('item'), states=[...new Set(items.flatMap(r=>stateRuns(r.fields.state).map(v=>v.name)))];
      let lx=40,ly=y;
      states.forEach(state=>{
        const w=66+state.length*13;
        if(lx+w>984){lx=40;ly+=66;}
        add(stateBacking(world,state,lx,ly,44)+txt(lx+56,ly+29,state,20));lx+=w+22;
      });
      if(states.length)y=ly+66;
      const benchTop=y;
      let shelves='';
      items.forEach(r=>{
        const f=r.fields, runs=stateRuns(f.state);
        let tx=184,ty=y+14, tokens='';
        function fit(w) {if(tx+w>980){tx=184;ty+=78;}}
        runs.forEach(run=>{
          for(let k=0;k<Math.min(12,run.count);k++) {
            fit(56);tokens+=`<g data-unit="${esc(f.name)}" data-unit-state="${esc(run.name)}">`+
              stateBacking(world,run.name,tx,ty,56)+sprite(world,f.name,tx+5,ty+5,46)+'</g>';tx+=60;
          }
          if(run.count>12){const w=(`x${run.count}`.length)*15+12;fit(w);tokens+=txt(tx+4,ty+39,`x${run.count}`,24);tx+=w;}
          tx+=10;
        });
        const height=Math.max(96,ty-y+82);
        let content=rect(24,y+7,976,height-7,'#332d30',10,'stroke="#827468" stroke-width="2"')+
          rect(28,y+height-13,968,13,'#9d8062',3)+rect(28,y+height,968,5,'#201f28',2)+
          txt(44,y+38,f.name,26)+txt(44,y+72,`× ${f.count}`,24,'#d8c8b3')+
          `<path d="M164 ${y+22}v${height-40}" stroke="#88705a" stroke-width="2"/>`+tokens;
        if(!runs.length)content+=txt(202,y+53,'-',22,'#b4a695');
        shelves+=hit(content,{item:f.name,owner:'inventory'});y+=height+14;
      });
      add(rect(16,benchTop-6,992,y-benchTop+8,'#634f3f',12,'stroke="#aa8f72" stroke-width="3"'));
      for(let by=benchTop+10;by<y;by+=32)add(`<path d="M18 ${by}h988" stroke="#b29270" stroke-opacity=".18"/>`);
      add(shelves);y+=24;
      rs('readout').forEach(r=>readout(r.fields.name,r.fields.value));
    } else if(theme==='T4') {
      const counters=rs('counters')[0].fields.value.split(/ +/), cw=976/Math.min(6,counters.length);
      counters.forEach((s,i)=>{
        const x=24+i%6*cw,cy=y+Math.floor(i/6)*114,[name,value]=s.split('=');
        add(rect(x,cy,cw-10,102,'#6c6871',12,'stroke="#aea5a0" stroke-width="2"')+
          circle(x+(cw-10)/2,cy+51,40,'#202d3a','stroke="#c9c3b6" stroke-width="3"')+
          txt(x+(cw-10)/2,cy+38,name,22,'#c3cfde','text-anchor="middle"')+
          txt(x+(cw-10)/2,cy+74,value,28,'#f6ecd6','text-anchor="middle"'));
      });y+=Math.ceil(counters.length/6)*114+10;
      readout('output',rs('output')[0].fields.value);
      const columns=rs('columns')[0].fields.value.split(' '), bracketed=rs('bracket').length>0;
      const groups=bracketed?['[',']']:['all'], trayTop=y+12, trayWidth=bracketed?478:976;
      const layouts=groups.map((g,gi)=>{
        const rows=rs('row').filter(r=>g==='all'||r.group===g), ncols=bracketed?2:3;
        return {g,rows,ncols,x:24+gi*498,width:trayWidth,height:Math.max(216,88+Math.ceil(rows.length/ncols)*174)};
      });
      const deskHeight=Math.max(...layouts.map(l=>l.height))+26;
      add(rect(16,trayTop-8,992,deskHeight,'#766353',16,'stroke="#b19b81" stroke-width="3"'));
      for(let by=trayTop+16;by<trayTop+deskHeight-12;by+=38)add(`<path d="M20 ${by}h984" stroke="#c2aa8b" stroke-opacity=".18"/>`);
      layouts.forEach(l=>{
        const {g,rows,ncols,x,width,height}=l;
        add(rect(x,trayTop,width,height,'#222735',12,'stroke="#b0a393" stroke-width="3"')+
          rect(x+6,trayTop+6,width-12,height-12,'#3c3b46',9,'stroke="#121d2a" stroke-width="3"'));
        if(g==='[')add(txt(x+20,trayTop+34,'[',26)+txt(x+20,trayTop+height-12,']',26));
        else if(g===']')add(txt(x+20,trayTop+34,'outside',20,'#d0c7b9'));
        const cardWidth=(width-32-(ncols-1)*12)/ncols;
        rows.forEach((r,i)=>{
          const cx=x+16+i%ncols*(cardWidth+12), cy=trayTop+48+Math.floor(i/ncols)*174, f=r.fields;
          let content=rect(cx+4,cy+6,cardWidth,152,'#171e2a',5)+
            rect(cx,cy,cardWidth,152,'#e4daca',5,'stroke="#baac97" stroke-width="2"')+
            `<path d="M${cx+cardWidth-18} ${cy}v18h18" fill="#baa993"/>`+
            rect(cx+12,cy+12,5,39,appearance(world,f.name).color,2)+
            sprite(world,f.name,cx+20,cy+8,46)+txt(cx+76,cy+39,f.name,24,'#263243');
          const values=f.values.split(/ +/), fieldWidth=(cardWidth-24)/columns.length;
          columns.forEach((column,k)=>{
            const fx=cx+12+k*fieldWidth;
            content+=rect(fx,cy+66,fieldWidth-3,70,'#cfc5b4',4)+
              txt(fx+(fieldWidth-3)/2,cy+90,column,18,'#4a5260','text-anchor="middle"')+
              txt(fx+(fieldWidth-3)/2,cy+122,values[k],24,'#202f42','text-anchor="middle"');
          });
          add(hit(content,{row:f.name}));
        });
      });y=trayTop+deskHeight+22;
      rs('queue').forEach(r=>readout('+=',r.fields.value));
    } else if(theme==='T5') {
      const clock=textBlock(32,y+22,rs('clock')[0].fields.value,960,22);add(clock.svg);y+=clock.height+26;
      const bodies=rs('body'), ncols=Math.min(3,bodies.length), w=(976-(ncols-1)*16)/ncols;
      for(let i=0;i<bodies.length;i+=ncols) {
        const row=bodies.slice(i,i+ncols);
        const height=Math.max(...row.map(r=>{const nums=r.fields.values.split(/ +/).map(s=>Number(s.split('=')[1]));return 180+Math.max(1,...nums.map(n=>Math.ceil(Math.max(0,n)/5)))*18;}));
        row.forEach((r,j)=>{
          const f=r.fields,x=24+j*(w+16),values=f.values.split(/ +/);
          // The two frame looks are exchanged by a world hash, without meaning.
          const double=f.state===(hash(world,'bracket-frame')%2?'+':'-');
          let content=rect(x,y,w,height,'#263648',double?30:8,'stroke="#abbaca" stroke-width="2"')+
            rect(x+12,y+height-14,w-24,8,'#627485',4);
          if(double)content+=rect(x+7,y+7,w-14,height-14,'none',24,'stroke="#d0dbe5" stroke-width="4"')+
            `<path d="M${x+14} ${y+40}v${height-80}M${x+w-14} ${y+40}v${height-80}" stroke="#829aaf" stroke-width="6"/>`;
          else content+=`<path d="M${x} ${y+38}v-38h38M${x+w-38} ${y}h38v38M${x} ${y+height-38}v38h38M${x+w-38} ${y+height}h38v-38" fill="none" stroke="#d0dbe5" stroke-width="9"/>`;
          content+=`<ellipse cx="${x+w/2}" cy="${y+12}" rx="${w/2-18}" ry="10" fill="#52677c" stroke="#abbaca"/><ellipse cx="${x+w/2}" cy="${y+height-16}" rx="${w/2-18}" ry="9" fill="#52677c"/>`;
          content+=sprite(world,f.name,x+20,y+22,64)+txt(x+104,y+49,f.name,26)+txt(x+104,y+83,`[${f.state}]`,24);
          values.forEach((s,k)=>{
            const n=Number(s.split('=')[1]),sx=x+20+k*(w-40)/values.length;
            content+=txt(sx,y+130,s,22);
            for(let q=0;q<Math.max(0,n);q++) content+=rect(sx+q%5*17,y+146+Math.floor(q/5)*18,12,12,appearance(world,f.name).color,3);
          });add(hit(content,{body:f.name,state:f.state}));
        }); y+=height+24;
      }
      section('resources');const resources=rs('resources')[0].fields.value.split(/, */),rw=976/resources.length;
      resources.forEach((name,i)=>add(hit(rect(24+i*rw,y,rw-12,94,'#35495b',16)+sprite(world,name,40+i*rw,y+12,64)+txt(122+i*rw,y+54,name,24),{resource:name})));y+=120;
      rs('readout').forEach(r=>readout(r.fields.name,r.fields.value));
    } else if(theme==='T6') {
      // All counts, extra segments and associations come directly from the text.
      const cards=[{kind:'you',fields:{name:'you',state:'',stock:rs('you')[0].fields.inventory}},...rs('character')];
      const entryHeight=entry=>entry==='-'?56:94;
      const panelHeight=entry=>Math.max(78,24+Math.ceil(Number(entry.split('/')[1])/10)*18);
      const stockHeight=stock=>stock.split(' | ').reduce((n,s,i)=>n+(s.startsWith('panel ')?40+s.slice(6).split(' ').reduce((a,e)=>a+panelHeight(e),0):(i>0?34:0)+(i>0?s.slice(2):s).split(' ').reduce((a,e)=>a+entryHeight(e),0)),0);
      for(let i=0;i<cards.length;i+=2) {
        const row=cards.slice(i,i+2),height=Math.max(...row.map(r=>124+stockHeight(r.fields.stock)+22));
        row.forEach((r,j)=>{
          const f=r.fields,x=24+j*496;let cy=y+124;
          add(`<g data-character="${esc(f.name)}">`);
          add(rect(x,y,480,height,'#29394a',22,'stroke="#6b7e94" stroke-width="2"'));
          add(avatar(world,f.name,x+22,y+16,90)+txt(x+130,y+56,f.name,28)+txt(x+130,y+92,f.state,26));
          if(r.kind==='character') add(button(x+330,y+34,128,'greet',{action:`greet ${f.name}`}));
          f.stock.split(' | ').forEach((s,si)=>{
            if(s.startsWith('panel ')) {
              add(txt(x+24,cy+24,'panel',22,'#bac8db'));cy+=40;
              s.slice(6).split(' ').forEach(entry=>{
                const [name,qty]=entry.split(':'),[paid,needed]=qty.split('/').map(Number);
                add(sprite(world,name,x+24,cy,58)+txt(x+94,cy+34,entry,26));
                for(let z=0;z<needed;z++) add(rect(x+254+z%10*17,cy+14+Math.floor(z/10)*18,12,12,z<paid?appearance(world,name).color:'#172436',2,'stroke="#a6b3c3"'));
                cy+=panelHeight(entry);
              });
            } else {
              let entries=s;
              if(si>0) {entries=s.slice(2);add(txt(x+24,cy+24,s.slice(0,1),24));cy+=34;}
              entries.split(' ').forEach(entry=>{
                if(entry==='-') {add(txt(x+24,cy+25,'-',24));cy+=56;return;}
                const [name,qty]=entry.split(':'),count=Number(qty);
                let content=rect(x+16,cy,448,86,'#1a293b',10)+sprite(world,name,x+26,cy+10,64)+txt(x+108,cy+31,name,26);
                if(Number.isFinite(count) && count>1) {
                  for(let k=0;k<Math.min(8,count);k++)content+=`<g data-count-token="${esc(name)}">`+sprite(world,name,x+108+k*30,cy+43,26)+'</g>';
                  content+=txt(x+116+Math.min(8,count)*30,cy+69,`×${qty}`,28);
                } else if(qty!==undefined)content+=txt(x+108,cy+69,`×${qty}`,28);
                add(hit(content,{item:name,owner:f.name,stock:si===0?'true':'false'}));cy+=94;
              });
            }
          });
          add('</g>');
        }); y+=height+22;
      }
      rs('association').forEach(r=>readout('row',r.fields.value));
    }

    return shell(world,theme,Math.ceil(y+36),out);
  }
  function shell(world,theme,height,content) {
    const backgrounds={T1:['#243644','#14232c'],T2:['#202e41','#101a29'],T3:['#51433e','#2b282d'],T4:['#46404a','#252530'],T5:['#243f4a','#152630'],T6:['#353953','#1b2239']}, colors=backgrounds[theme]||backgrounds.T2;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="${height}" viewBox="0 0 1024 ${height}" role="img" aria-label="${esc(world)} ${esc(theme)} observation"><defs><pattern id="grain" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M0 8h9 M18 24h9" stroke="#516175" stroke-opacity=".16"/></pattern><linearGradient id="scene-bg" x2="0" y2="1"><stop stop-color="${colors[0]}"/><stop offset="1" stop-color="${colors[1]}"/></linearGradient></defs>${rect(0,0,1024,height,'url(#scene-bg)')}${rect(0,0,1024,height,'url(#grain)')}<g font-family="DejaVu Sans Mono, monospace">${content}</g></svg>`;
  }
  return {parse,unparse,render,hash,appearance,lineOf};
});
