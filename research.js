/** Public-feed shortlist controls. Research never changes the listening crate automatically. */
export function initChannelResearch({onPreview,onDiscovery}){
  const $=id=>document.getElementById(id),panel=$('channel-builder');
  let timer=null,debounce=null,sequence=0,offset=0,listKey='',state={phase:'idle',results:[]};
  const open=()=>panel.open&&!$('sources-panel').hidden;
  const make=(tag,cls,text)=>{const node=document.createElement(tag);if(cls)node.className=cls;if(text!==undefined)node.textContent=text;return node;};
  const message=text=>{$('builder-status').textContent=text;};
  async function post(action,payload){
    const response=await fetch('/api/channels/build/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const result=await response.json();if(!response.ok)throw new Error(result.error||'The channel search could not be updated. Try again.');return result;
  }
  function render(next,force=false){
    state=next;
    const active=!!next.running,started=next.phase!=='idle';
    $('builder-start').disabled=active;$('builder-target').disabled=active;
    $('builder-start').textContent=active?'Searching…':started?'Resume search':'Find channels';
    $('builder-pause').hidden=!active;$('builder-pause').disabled=next.phase==='pausing';
    $('builder-export').hidden=!next.working;
    if(document.activeElement!==$('builder-target'))$('builder-target').value=String(next.target);
    const phases={idle:'Choose a goal to start. Your existing sources are kept.',preparing:'Preparing the public channel archive…',checking:'Checking one public feed at a time. You can keep listening.',pausing:'Pausing after the current request. Progress will be saved.',paused:'Search paused. Resume when you are ready.',done:'Goal reached. Preview the found channels before adding them.',exhausted:'Candidate pool checked. Fewer feeds met the goal; only the working results are listed.',error:'The search needs attention. Resume to try again.'};
    message(next.error||phases[next.phase]||phases.idle);
    const progress=$('builder-progress');progress.hidden=!started;progress.max=next.target||2000;progress.value=next.working||0;
    $('builder-counts').textContent=started?`${(next.working||0).toLocaleString()} working / ${(next.target||2000).toLocaleString()} goal · ${(next.checked||0).toLocaleString()} checked · ${(next.toReview||0).toLocaleString()} new to review` : '';
    $('builder-query').disabled=!next.working;
    $('builder-pagination').hidden=!next.totalResults;$('builder-previous').disabled=offset===0;$('builder-next').disabled=offset+30>=next.totalResults;
    $('builder-page').textContent=`${next.totalResults?offset+1:0}–${Math.min(offset+30,next.totalResults||0)} of ${(next.totalResults||0).toLocaleString()}`;
    const key=JSON.stringify([offset,next.results,next.phase]);
    if(key===listKey||(!force&&$('builder-results').contains(document.activeElement)))return;
    listKey=key;
    const fragment=document.createDocumentFragment();
    for(const result of next.results||[]){
      const row=make('div','builder-row'),info=make('div','source-info'),actions=make('div','source-actions');
      info.append(make('strong','',result.name),make('span','source-address',`${result.count} recent listings · ${result.saved?'Already in your sources':result.score?'Keyword-prioritised candidate':'Broad music candidate — preview first'}`));
      const preview=make('button','','Preview');preview.type='button';preview.dataset.researchPreview=result.channel_id;preview.setAttribute('aria-label',`Preview found channel ${result.name}`);preview.addEventListener('click',()=>onPreview(result));
      const add=make('button',result.saved?'':'source-primary',result.saved?'In sources':'Add source');add.type='button';add.disabled=!!result.saved;add.setAttribute('aria-label',`${result.saved?'Already saved':'Add found channel'} ${result.name}`);
      add.addEventListener('click',async()=>{add.disabled=true;try{const response=await post('add',{id:result.channel_id});onDiscovery(response.discovery);await load(true);const previews=[...$('builder-results').querySelectorAll('[data-research-preview]')];(previews.find(button=>button.dataset.researchPreview===result.channel_id)||previews[0]||$('builder-query')).focus({preventScroll:true});message(`Added ${result.name}. Its recent records are ready in Dig.`);}catch(error){message(error.message);add.disabled=false;}});
      const ignore=make('button','text-action','Skip');ignore.type='button';ignore.setAttribute('aria-label',`Skip found channel ${result.name}`);ignore.hidden=!!result.saved;
      ignore.addEventListener('click',async()=>{ignore.disabled=true;try{await post('ignore',{id:result.channel_id});await load(true);$('builder-query').focus({preventScroll:true});}catch(error){message(error.message);ignore.disabled=false;}});
      actions.append(preview,add,ignore);row.append(info,actions);fragment.append(row);
    }
    if(!next.results?.length)fragment.append(make('p','sources-empty',next.totalResults?'No channels on this page. Go back to the previous page.':$('builder-query').value?'No found channels match this search.':'Working feeds will appear here. Nothing is added automatically.'));
    $('builder-results').replaceChildren(fragment);
  }
  async function load(force=false){
    clearTimeout(timer);const token=++sequence;
    try{
      const response=await fetch(`/api/channels/build?offset=${offset}&query=${encodeURIComponent($('builder-query').value.trim())}`);
      const result=await response.json();if(token!==sequence)return;
      if(!response.ok)throw new Error(result.error||'Channel research is unavailable. Restart Record Room.');
      if(offset>=result.totalResults&&offset>0){offset=Math.max(0,Math.floor(((result.totalResults||1)-1)/30)*30);return load(force);}
      render(result,force);if(open()&&result.running)timer=setTimeout(()=>load(),3000);
    }catch(error){if(token===sequence)message(error.message||'Could not load the channel search. Close and reopen Find more channels to retry.');}
  }
  panel.addEventListener('toggle',()=>{if(open())void load();else clearTimeout(timer);});
  $('builder-form').addEventListener('submit',async event=>{event.preventDefault();$('builder-start').disabled=true;try{await post('start',{target:Number($('builder-target').value)});offset=0;await load(true);}catch(error){message(error.message);$('builder-start').disabled=false;}});
  $('builder-pause').addEventListener('click',async()=>{try{await post('pause',{});await load(true);}catch(error){message(error.message);}});
  $('builder-query').addEventListener('input',()=>{offset=0;clearTimeout(debounce);debounce=setTimeout(()=>load(true),250);});
  $('builder-previous').addEventListener('click',()=>{offset=Math.max(0,offset-30);void load(true);});
  $('builder-next').addEventListener('click',()=>{offset+=30;void load(true);});
  $('builder-export').addEventListener('click',async()=>{
    try{
      const response=await fetch('/api/channels/build/export');if(!response.ok)throw new Error('The shortlist could not be exported. Try again.');
      const content=await response.json(),url=URL.createObjectURL(new Blob([JSON.stringify(content,null,2)],{type:'application/json'}));
      const link=document.createElement('a');link.href=url;link.download='record-room-working-channels.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);message('Exported the working-channel shortlist. Your saved sources have not changed.');
    }catch(error){message(error.message);}
  });
  return {refreshIfOpen(){if(open())void load();},close(){clearTimeout(timer);}};
}
