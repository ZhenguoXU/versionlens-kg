(() => {
"use strict";
const D=window.VL_DATA, notes=window.VL_NOTES, all=D.cases, byId=new Map(all.map(c=>[c.id,c]));
const repo='https://github.com/ZhenguoXU/versionlens-kg', base=repo+'/blob/'+D.commit+'/', data=base+'data/p0/';
const $=s=>document.querySelector(s);
const $$=s=>Array.from(document.querySelectorAll(s));
const safe=x=>String(x).replace(/[&<>"']/g,t=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[t]));
const paths={
  sun:'M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0',
  moon:'M20.9 14a9 9 0 0 1-11-11 9.1 9.1 0 1 0 11 11Z',
  menu:'M3 5h18M3 12h18M3 19h18', close:'M5 5l14 14M5 19 19 5',
  code:'m7.5 6-6 6 6 6m9-12 6 6-6 6M14.5 3l-5 18',
  book:'M12 6C9 4 5 3.5 2 4.5v14c3-1 7-.5 10 1.5 3-2 7-2.5 10-1.5v-14c-3-1-7-.5-10 1.5v14',
  copy:'M9 9h12v12H9zM5 15H3V3h12v2',
  graph:'M3 3v18h18M8 15v-4m5 4V5m5 10V8',
  risk:'M10.4 4a1.85 1.85 0 0 1 3.2 0l8.2 14a1.8 1.8 0 0 1-1.6 2.7H3.8A1.8 1.8 0 0 1 2.2 18ZM12 9v4m0 3v.3',
  not_impacted:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM7.5 12l3.2 3.2 6-6.4',
  unknown:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM9.1 9a3 3 0 1 1 4.8 2.5c-1 .6-1.9 1-1.9 2.5m0 3v.1',
  doc:'M4 2h11l5 5v15H4ZM14 2v6h6M8 12h8M8 16h6',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0Zm-2 5.4 5 5',
  layers:'m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  link:'m9 15 6-6m-5 8-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 5.5-.5M14 7l1-1a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-5.5.5',
  terminal:'m3 5 7 7-7 7m10 0h8',tick:'m4 12 5 5L20 6',
  list:'M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1',
  target:'M2 12h3m14 0h3M12 2v3m0 14v3M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0ZM14.5 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0'
};
const icon=(name,n=18)=>`<svg class="ic" width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
const ext=(url,txt,cls='link')=>`<a class="${cls}" target="_blank" rel="noopener noreferrer" href="${safe(url)}">${txt}</a>`;
const statuses={risk:'存在风险',not_impacted:'排除该影响',unknown:'暂无法判断'};
const states=Object.keys(statuses), n=all.length, count=k=>all.filter(c=>c.state===k).length;
const tally=k=>({matches:all.filter(c=>c[k]===c.expected).length, definite:all.filter(c=>c[k]!=='unknown').length,
   errors:all.filter(c=>c[k]!=='unknown'&&c[k]!==c.expected).length});
const metrics=tally('state'),simple=tally('simple'), pct=i=>+(100*i/n).toFixed(1)+'%';
const focusIds=['wrong_guard','same_guard','early_continue'];
let hero=focusIds[0], dark=false, timer, currentCase, filter='all', query='', cause='';
const causes={
  identity_unresolved:'调用对象或方法无法确认', downstream_unproved:'无法确定下游如何使用结果',
  dynamic_or_invalid_arguments:'参数动态传入或绑定无效', unsupported_pattern:'匹配模式超出规则范围',
  source_incompatible:'源版本不支持该参数', different_api:'同名 API 超出范围'
};
const evid={
  'glob-signature-312':['3.12 的方法签名','Path.glob(pattern, *, case_sensitive=None)'],
  'glob-signature-313':['3.13 的方法签名','Path.glob(pattern, *, case_sensitive=None, recurse_symlinks=False)'],
  'glob-terminal-star-312':['升级前的递归匹配','末尾是独立的 ** 路径分量时，只返回目录。3.13 的版本说明回顾了这一行为。'],
  'glob-terminal-star-313':['升级后的递归匹配','相同模式现在可以匹配普通文件和目录。要结合调用方如何使用这些结果来判断影响。'],
  'glob-trailing-slash-312-313':['尾随路径分隔符','在两个版本中，模式末尾的路径分隔符都会将结果限定为目录，例如 **/。'],
  'iterdir-nondirectory-313':['遍历目录的前提','路径不是目录或无法访问时，遍历 iterdir() 的结果可能引发 OSError。'],
  'is-dir-check-313':['目录检查的对象','is_dir() 检查当前路径是否指向目录。对根目录的检查无法说明每个匹配项的类型。']
};
const title=c=>notes[c.id]?.[0]||c.id;
const note=c=>notes[c.id]?.[1]||c.reasons.join(' · ');
const version=()=>`<span class="versions">Python ${D.source}<svg viewBox="0 0 20 10" width="20" height="10" aria-label="升级至"><path d="M1 5h17m-4-4 4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>${D.target}</span>`;
const label=k=>`<span class="label ${k}">${icon(k,17)}${statuses[k]}</span>`;
const copyBtn=(id,what='代码')=>`<button class="copy" type="button" data-copy="${safe(id)}" title="复制${what}" aria-label="复制${what}">${icon('copy',16)}</button>`;
const ribbon=()=>`<svg class="ribbons" viewBox="0 0 1500 630" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="wash"><stop offset="0" stop-color="#a1aeff" stop-opacity="0"/><stop offset=".54" stop-color="#9b95fa" stop-opacity=".65"/><stop offset="1" stop-color="#6c90fe" stop-opacity=".68"/></linearGradient></defs>
<g stroke="url(#wash)" stroke-width="1.1" fill="none">${Array.from({length:29},(_,i)=>`<path d="M${260+i*5} 660 C${740+i*4} ${630-i*6} ${717-i*6} ${20+i*17} 1000 ${99+i*14} S1370 ${360-i*12} 1540 ${-60+i*14}"/>`).join('')}</g></svg>`;
function highlight(str){
  return str.split(/("(?:[^"\\]|\\.)*"|'[^']*'|#.*|\b(?:for|in|import|from|as|if|else|def|or|not|continue|raise|True|False|None|glob|iterdir|is_dir|list|Path|range|getattr|RuntimeError)\b)/g)
    .map((s,i)=>i%2?`<span class="${/^["']/.test(s)?'str':s[0]==='#'?'comment':/^(glob|iterdir|is_dir|list|getattr)$/.test(s)?'fn':/^[A-Z]/.test(s)?'obj':'kw'}">${safe(s)}</span>`:safe(s)).join('');
}
function editor(c,home=false){
  const line=notes[c.id]?.[2]||c.line;
  const source=c.code.trimEnd().split('\n').map((s,i)=>`<span class="line${i+1===line?' marked':''}"><span class="num" aria-hidden="true">${i+1}</span>${highlight(s.replace(/\s+# target$/,''))}</span>`).join('');
  return `<div class="panel ${c.state} ${home?'mini':'full'}">
  <div class="win"><span class="filename"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span>${safe(c.id)}.py</span><span class="filetools">Python${copyBtn(c.id)}</span></div>
  ${home?`<div class="triggers" role="group" aria-label="切换代码写法">${focusIds.map(id=>`<button type="button" data-hero="${id}" aria-pressed="${c.id===id}">${title(byId.get(id))}</button>`).join('')}</div>`:''}
  <pre class="snippet" aria-label="Python 代码" tabindex="0"><code>${source}</code></pre>
  <div class="verdict" aria-live="polite"><div class="row"><span class="tag">${icon(c.state,19)}${statuses[c.state]}<small>${c.state}</small></span>${home?`<a href="#cases/${c.id}">${icon('layers',15)}判断依据</a>`:''}</div>
  <p>${safe(note(c))}</p></div></div>`;
}
function distribution(){
  return `<div class="distribution"><div class="dist-label"><b>判断分布</b><span>${n} 个受控案例</span></div>
  <div class="bars" aria-hidden="true">${states.map(k=>`<span class="${k}" style="flex:${count(k)}">${'<i></i>'.repeat(count(k))}</span>`).join('')}</div>
  <div class="legend">${states.map(k=>`<a href="#cases/filter/${k}" class="${k}"><i></i>${statuses[k]}<strong>${count(k)}</strong></a>`).join('')}</div></div>`;
}
function results(){
  return `<div class="summary">
    <div class="metric"><span>标签一致</span><strong>${metrics.matches}<small> / ${n}</small></strong></div>
    <div class="metric"><span>确定性覆盖率</span><strong>${pct(metrics.definite)}</strong></div>${distribution()}</div>`;
}
const articles=()=>`<div class="articles">
${ext('https://zhenguoxu.github.io/posts/my-first-note/',`<span>${icon('doc',16)}VersionLens-KG 01</span><b>Python 3.13 的 Path.glob("**") 变了，为什么检查了 is_dir() 仍可能出错？</b>`,'article')}
${ext('https://zhenguoxu.github.io/posts/judgment-coverage/',`<span>${icon('doc',16)}VersionLens-KG 02</span><b>40 个样例全部符合预期，为什么系统的确定性覆盖率只有 40%？</b>`,'article')}</div>`;
function home(){
  return `<section class="intro"><div class="gridpaper"></div>${ribbon()}<div class="wrap opening">
  <div class="pitch"><div class="eyeline"><span class="stage"><i></i>P0 研究原型</span>${version()}</div>
  <h1>API 升级，<br><em>哪些代码</em>会受影响？</h1>
  <p>VersionLens-KG 结合官方文档和调用上下文评估升级风险。试着切换三种目录检查，比较 <code>Path.glob("**")</code> 的判断结果。</p>
  <div class="actions"><a class="btn primary" href="#cases">${icon('code',20)}浏览 ${n} 个案例</a><a class="btn" href="#docs">${icon('book',19)}快速上手</a></div>
  </div>
  <div class="example"><div id="demo">${editor(byId.get(hero),true)}</div><div class="tip">${icon("layers",14)}预计算案例 · 仅回放 P0 分析结果</div></div>
  </div></section>
  <section class="wrap block"><div class="row"><h2>P0 评测概览</h2><a class="link" href="#benchmarks">${icon('graph',17)}完整评测</a></div>
  ${results()}<p class="fine">开发集中的 ${n-metrics.definite} 个案例按预期保留了判断。标签一致率只描述这组案例，无法推断真实项目的准确率。</p></section>
  <section class="wrap block reads"><h2>技术文章</h2>${articles()}</section>`;
}

const pageHead=(name,sub,act='')=>`<div class="pageHead"><div><h1>${name}</h1><p>${sub}</p></div>${act}</div>`;
const box=(heading,text)=>`<section class="box"><h2>${heading}</h2>${text}</section>`;
const issue=c=>c.reasons.find(r=>Object.hasOwn(causes,r));
function matching(){
  const q=query.trim().toLowerCase();
  return all.filter(c=>(filter==='all'||filter===c.state)&&(!cause||issue(c)===cause)&&
     [c.id,title(c),c.expr,c.code,c.state,...c.reasons].join(' ').toLowerCase().includes(q));
}
function renderList(){
  const items=matching();
  $('#total').textContent=items.length+' / '+n;
  $('#caseList').innerHTML=items.length?items.map(c=>`<a href="#cases/${c.id}" class="caseLink ${c.state}" ${currentCase===c.id?'aria-current="true"':''}><i aria-label="${statuses[c.state]}"></i><span>${safe(title(c))}<small>${safe(c.id)}.py</small></span></a>`).join(''):`<p class="empty">没有匹配的案例。<br><button data-filter="all" class="link">重置筛选</button></p>`;
  $$('#filters button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.filter===filter));
  $('#activeCause').innerHTML=cause?`<button data-filter="unknown" aria-label="移除原因筛选">${causes[cause]}${icon('close',14)}</button>`:'';
}
function detail(c){
  if(!c)return `<div class="empty box"><h2>没有匹配的案例</h2><p>请更换关键词或清除筛选条件。</p><button data-filter="all" class="btn">显示全部</button></div>`;
  const refs=Array.from(new Set(Object.values(c.refs).flat()));
  const event=(id,name)=>`<div class="event"><b>${name}</b>${c.events[id]?label(c.events[id]):'<span class="muted">未进入事件判断</span>'}</div>`;
  return `<div class="caseName"><h2>${safe(title(c))}</h2>${ext(data+'controlled_cases/'+c.id+'.py#L'+c.line,icon("link",16)+'源文件 · L'+c.line)}</div>
   ${editor(c)}<div class="caseInfo"><div class="row"><h3>逐项判断</h3><span class="muted">预期标签 <code>${c.expected}</code></span></div>
   <div class="events">${event("signature","方法签名")}${event("behavior","匹配行为")}</div>
   <div class="reasons">${c.reasons.map(r=>`<code>${safe(r)}</code>`).join('')}</div>
   <h3>证据记录</h3><p class="sub">${refs.length?'以下是本条评估引用的证据，适用条件还需结合上面的代码。':'当前调用没有关联变更证据。请先核实调用的 API 身份及范围。'}</p>
   <div class="refLinks">${refs.map(id=>`<a href="#evidence/${id}/${c.id}">${icon('doc',15)}${evid[id][0]}</a>`).join('')}</div>
   <div class="caseBottom"><a class="link" href="#benchmarks">${icon('graph',16)}评测口径</a>${ext(data+'baseline_result.json',icon('doc',16)+'原始评测 JSON')}</div></div>`;
}
function selectCase(id,scroll=false){
  const row=matching().find(c=>c.id===id)||matching()[0];
  currentCase=row?.id;
  $('#detail').innerHTML=detail(row);
  renderList();
  if(scroll){
    const active=$('.caseLink[aria-current]');
    if(active)$('#caseList').scrollTop=Math.max(0,active.offsetTop-$('#caseList').clientHeight/3);
  }
}
function cases(part,key,from){
  const keep=part&&byId.has(part)&&(from==='cases'||from==='evidence');
  if(!keep){filter='all';query='';cause=''}
  if(part==='filter'&&states.includes(key)){filter=key}
  if(part==='reason'&&Object.hasOwn(causes,key)){filter='unknown';cause=key}
  if(byId.has(part)&&!matching().some(c=>c.id===part)){filter='all';query='';cause=''}
  $('#content').innerHTML=`<div class="wrap page casePage">
  ${pageHead('案例库','对照同一个 API 的不同写法。这里展示保存的 P0 结果，不上传或执行代码。',version())}
  <div class="caseGrid"><aside class="picker"><div class="row"><h3>受控案例</h3><span id="total" class="muted"></span></div>
  <div class="search">${icon('search',17)}<input id="query" type="search" placeholder="搜索代码、标题或文件名" aria-label="搜索案例" value="${safe(query)}"></div>
  <div class="filters" id="filters" role="group" aria-label="按判断筛选">${['all',...states].map((k,i)=>`<button data-filter="${k}">${['全部','风险','排除','未知'][i]}</button>`).join('')}</div>
  <div id="activeCause"></div><div id="caseList"></div></aside><section id="detail" aria-label="案例详情"></section></div></div>`;
  selectCase(byId.has(part)?part:part?undefined:hero,true);
  $('#query').oninput=e=>{query=e.target.value;selectCase(currentCase)};
}
function evidence(id,ref){
  const back=byId.get(ref);
  const groups=[['匹配结果的变化',['glob-terminal-star-312','glob-terminal-star-313','glob-trailing-slash-312-313']],
    ['下游使用条件',['is-dir-check-313','iterdir-nondirectory-313']],['方法签名的变化',['glob-signature-312','glob-signature-313']]];
  const active=Object.hasOwn(evid,id)?id:'glob-terminal-star-313';
  const record=key=>{
    const item=D.evidence[key], [name,body]=evid[key], sig=key.startsWith('glob-signature');
    return `<article class="evidenceLine ${key===active?'selected':''}" id="ev-${key}"><div class="row"><h3>${name}</h3><span class="evver">适用 ${item.applies.join(' / ')}</span></div>
      <p>${sig?`<code>${body}</code>`:body}</p><div class="meta">${ext(item.url,icon('link',15)+'Python '+item.version+' 官方文档')}<span>${key}</span></div></article>`;
  };
  return `<div class="wrap page">${pageHead('变更证据','共 7 条官方文档记录。资料的发布版本和行为的适用版本分别标注。',back?`<a class="btn" href="#cases/${back.id}">返回案例</a>`:version())}
  <div class="eviGrid"><aside class="sideNav"><strong>证据索引</strong>${groups.map(([name,keys])=>`<span>${name}</span>${keys.map(k=>`<a class="${k===active?'on':''}" href="#evidence/${k}${back?'/'+back.id:''}">${evid[k][0]}</a>`).join('')}`).join('')}</aside>
  <div class="stack"><div class="info"><b>为什么要分开看？</b><p>Python 3.13 新增了关键字参数 <code>recurse_symlinks</code>。即使调用没有传入这个参数，末尾 <code>**</code> 的匹配结果也会发生变化。判断下游风险还要看结果如何被使用。</p>
  <a class="link" href="#cases/${back?back.id:'wrong_guard'}">${icon('code',17)}${back?'回到「'+safe(title(back))+'」':'对照检查根目录的案例'}</a></div>
  ${groups.map(([name,keys])=>box(name,keys.map(record).join(''))).join('')}
  ${ext(data+'path_glob_evidence.json',icon('doc',16)+'查看原始证据记录')}</div></div></div>`;
}
function benchmarks(){
  const compare=(name,t)=>`<tr><th>${name}</th><td>${t.matches} / ${n} · ${pct(t.matches)}</td><td>${t.definite} / ${n} · ${pct(t.definite)}</td><td>${t.errors}</td></tr>`;
  const reasons=Object.entries(causes).map(([reason,name])=>({reason,name,num:all.filter(c=>issue(c)===reason).length})).sort((a,b)=>b.num-a.num);
  const undecided=count('unknown');
  return `<div class="wrap page bench">
    ${pageHead('评测结果','Python 3.12 升级到 3.13 的 Path.glob 合成开发集。所有统计均按目标调用计数。',ext(data+'baseline_result.json',icon('doc')+'原始结果','btn'))}
    <div class="box score">${results()}</div>
    <div class="split">
    ${box('为什么全部符合预期，覆盖率却只有 40%？',`<p>${metrics.matches} 个结果与预设标签一致，其中有 ${undecided} 个样例的预期就是 <code>unknown</code>。能够给出明确判断的只有 ${count('risk')} 个风险提示和 ${count('not_impacted')} 个特定影响排除。</p>
    <div class="formula">(${count('risk')} + ${count('not_impacted')}) / ${n} = <b>${pct(metrics.definite)}</b></div>
    <p>标签一致率衡量结果是否符合预设，确定性覆盖率衡量多少调用得到明确判断。开发集用于检查既有规则，未做独立留出验证。</p>
    ${ext('https://zhenguoxu.github.io/posts/judgment-coverage/',icon('book',16)+'阅读评测解读')}`)}
    ${box(undecided+' 个案例为什么保留判断？',`<p class="sub">选择任意一行，查看这类案例。</p><div class="causeRows">${reasons.map(r=>`<a href="#cases/reason/${r.reason}"><span>${r.name}</span><i><i style="width:${r.num/reasons[0].num*100}%"></i></i><b>${r.num}</b></a>`).join('')}</div>`)}
    </div>
    ${box('同一组样例，两种判断方式',`<div class="scroll"><table><thead><tr><th>方法</th><th>标签一致</th><th>确定性覆盖率</th><th>明确判断与标签不符</th></tr></thead><tbody>${compare('仅按方法名判断',simple)}${compare('P0 证据与上下文',metrics)}</tbody></table></div>
    <p class="sub">只看方法名时，${simple.errors} 个明确判断与标签不一致。其中 ${all.filter(c=>c.simple==='risk'&&c.expected==='unknown').length} 个预期为未知，${all.filter(c=>c.simple==='risk'&&c.expected==='not_impacted').length} 个预期排除该影响。高覆盖率也要结合错误数解读。</p>
    <a href="#docs" class="link">${icon('terminal',16)}本地复现步骤</a>`)}
  </div>`;
}
const commands=['python -B -m versionlens_kg data/p0/controlled_cases --source 3.12 --target 3.13',
'python -B evaluate_p0.py','python -B scripts/check_project.py --public-only'];
function docs(){
  const cmd=(i,heading,explain)=>`<article class="step"><h3><span>0${i+1}</span>${heading}</h3><p>${explain}</p><div class="command"><pre tabindex="0"><code>${commands[i]}</code></pre>${copyBtn('cmd'+i,'命令')}</div></article>`;
  return `<div class="wrap page">${pageHead('使用文档','网站用于回放受控案例。在自己的电脑上使用命令行工具，可以分析有权访问的 Python 代码。',ext(repo+'/tree/'+D.commit,icon('code')+'对应源码','btn'))}
  <div class="docGrid">
  <div class="stack">
  ${box('本地快速上手',`<p>准备好项目源码，在仓库根目录运行以下命令。P0 分析器仅依赖 Python 标准库，项目原基线使用 CPython 3.11.8。参数 3.12 和 3.13 表示评估的版本对。</p>
    ${cmd(0,'扫描受控案例','读取源码并将 JSON 报告写入标准输出。目录参数可替换为自己的项目路径。')}
    ${cmd(1,'运行 P0 评测','核对受控案例的预期标签和实际判断，并检查确定性覆盖率。')}
    ${cmd(2,'检查公开项目材料','运行面向公开仓库的检查。依赖本地保留材料的部分会跳过。')}
    <p class="fine">命令行退出码 0 不代表所有调用都没有风险。退出码 2 表示存在输入、证据或扫描诊断，需查看报告。</p>
    ${ext(base+'docs/P0.md',icon('book',16)+'P0 技术设计')}`)}
  <section class="box" id="roadmap"><h2>开发计划</h2>
  <div class="phases">${[['P0','已验收','官方证据、静态扫描和确定性评估。网站提供受控案例回放。'],['P1','计划中','版本化知识图谱与证据子图检索，比较不同检索方法。'],['P2','计划中','受限工具调用与多步补证，对照固定工作流。'],['Release','计划中','完善接口、部署、许可与跨环境复现。']].map(([p,status,desc])=>`<div><b>${p}</b><span>${status}</span><p>${desc}</p></div>`).join('')}</div></section>
  </div><aside class="stack">${box('读懂三种判断',states.map((k,i)=>`<div class="meaning">${label(k)}<code>${k}</code><p>${['存在满足条件的风险，实际触发取决于文件和运行环境。','仅排除当前的变化或风险机制，其他错误仍需检查。','证据、调用身份或静态规则不足，需要进一步核实。'][i]}</p></div>`).join(''))}
  ${box('数据来源',`<p>当前站点使用固定提交中的开发样例、官方证据和基线文件。样例旁的中文解读为导读。</p>${ext(repo+'/tree/'+D.commit+'/data/p0',icon('link',16)+'数据快照 · '+D.commit.slice(0,8))}`)}
  </aside></div></div>`;
}

function switchMenu(open){
  $('#menu').setAttribute('aria-expanded',String(open));
  $('#menu').setAttribute('aria-label',open?'关闭导航':'展开导航');
  $('#menu').innerHTML=icon(open?'close':'menu',22);
  $('#sections').classList.toggle('open',open);
}
function theme(){
  document.documentElement.classList.toggle('dark',dark);
  $('#theme').innerHTML=icon(dark?'sun':'moon',19);
  $('#theme').title=dark?'切换至浅色':'切换至深色';
  $('#theme').setAttribute('aria-label',$('#theme').title);
}
let route='';
const names={home:'概览',cases:'案例库',evidence:'变更证据',benchmarks:'评测结果',docs:'使用文档'};
function render(){
  const [first,part,key]=location.hash.slice(1).split('/');
  if(first==='content'){$('#content').focus();return}
  const previous=route;
  route=Object.hasOwn(names,first)?first:'home';
  switchMenu(false);
  $$('#sections a').forEach(a=>a.hash==='#'+route?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
  document.title=(route==='home'?'API 升级影响评估':names[route])+' · VersionLens-KG';
  if(route==='cases')cases(part,key,previous);
  else $('#content').innerHTML=({home,evidence,benchmarks,docs})[route](part,key);
  const target=route==='evidence'&&Object.hasOwn(evid,part)?$('#ev-'+part):route==='docs'&&part==='roadmap'?$('#roadmap'):null;
  if(previous)$('#content').focus({preventScroll:true});
  if(target)target.scrollIntoView({block:'center'});
  else window.scrollTo(0,0);
}
function announce(s){
  clearTimeout(timer);$('#notice').hidden=false;$('#notice').textContent=s;
  timer=setTimeout(()=>{$('#notice').hidden=true},1800);
}
async function copy(id){
  const s=byId.get(id)?.code??commands[Number(id.slice(3))];
  try {await navigator.clipboard.writeText(s); announce('已复制到剪贴板')}
  catch {$('#plain textarea').value=s;$('#plain').showModal();$('#plain textarea').select()}
}
$('#close').onclick=()=>$('#plain').close();
$('#menu').onclick=()=>switchMenu($('#menu').getAttribute('aria-expanded')!=='true');
$('#theme').onclick=()=>{dark=!dark;theme()};
document.addEventListener('keydown',e=>{if(e.key==='Escape')switchMenu(false)});
document.addEventListener('click',e=>{
  const b=e.target.closest('button,a');
  // Replacing the menu icon detaches its SVG. Use the original event path.
  if(e.composedPath().includes($('#menu')))return;
  if($('#menu').getAttribute('aria-expanded')==='true')switchMenu(false);
  if(!b)return;
  if(b.classList.contains('skip')){e.preventDefault();$('#content').focus();return}
  if(b.dataset.hero){
    hero=b.dataset.hero;$('#demo').innerHTML=editor(byId.get(hero),true);
    $('#demo [aria-pressed="true"]').focus({preventScroll:true});
  }else if(b.dataset.copy)copy(b.dataset.copy);
  else if(b.dataset.filter){
    filter=b.dataset.filter;cause='';query='';$('#query').value='';
    selectCase(currentCase,true);
  }else if(b.tagName==='A'&&b.getAttribute('href')?.startsWith('#')&&b.hash===location.hash){
    e.preventDefault();render();
  }
});
window.addEventListener('hashchange',render);
theme();render();
})();
