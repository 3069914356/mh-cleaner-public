from __future__ import annotations

"""Inert JavaScript used by the isolated WebView2 capture host.

The scripts only inspect the currently rendered document, highlight a user
selection and return JSON-serialisable metadata.  They expose no Python host
objects and cannot write any assistant database.
"""

import json


def selection_script(mode: str) -> str:
    selection_mode = "REGION" if str(mode).upper() == "REGION" else "ELEMENT"
    return r"""
    (() => {
      if (window.__mhCaptureCleanup) window.__mhCaptureCleanup();
      const MODE = __MODE__;
      const state = window.__mhCaptureState = {status:'SELECTING', mode:MODE};
      const root = document.createElement('div');
      root.id = '__mh_capture_root';
      root.style.cssText = 'position:fixed;inset:0;z-index:2147483646;pointer-events:auto;font:14px Microsoft YaHei UI,Arial,sans-serif;';
      const shade = document.createElement('div');
      shade.style.cssText = 'position:fixed;display:none;border:3px solid #1a73e8;background:rgba(26,115,232,.12);box-sizing:border-box;pointer-events:none;';
      const bar = document.createElement('div');
      bar.style.cssText = 'position:fixed;left:16px;top:12px;right:16px;min-height:46px;background:#fff;color:#202124;border:1px solid #dadce0;border-radius:8px;box-shadow:0 4px 18px rgba(0,0,0,.28);display:flex;align-items:center;gap:10px;padding:8px 12px;pointer-events:auto;';
      const tip = document.createElement('span');
      tip.style.cssText = 'flex:1;font-weight:600;';
      tip.textContent = MODE === 'REGION' ? '拖动框选网页区域；松开后确认、重选或取消。' : '移动鼠标并单击目标元素；随后确认、重选或取消。';
      const makeButton = (text) => { const b=document.createElement('button'); b.textContent=text; b.style.cssText='padding:5px 13px;border:1px solid #9aa0a6;border-radius:4px;background:#f8f9fa;cursor:pointer;'; return b; };
      const confirm = makeButton('确认读取'); confirm.disabled = true;
      const reselect = makeButton('重新选择');
      const cancel = makeButton('取消');
      bar.append(tip, confirm, reselect, cancel); root.append(shade, bar); document.documentElement.appendChild(root);

      const cssPath = (node) => {
        if (!node || node === document || node === document.documentElement) return 'html';
        if (node.id) return '#' + CSS.escape(node.id);
        const parts=[]; let current=node;
        while (current && current.nodeType===1 && current!==document.documentElement && parts.length<8) {
          let part=current.tagName.toLowerCase();
          const classes=[...current.classList].filter(v=>!v.startsWith('__mh_')).slice(0,2);
          if (classes.length) part += '.' + classes.map(v=>CSS.escape(v)).join('.');
          const siblings=current.parentElement ? [...current.parentElement.children].filter(n=>n.tagName===current.tagName) : [];
          if (siblings.length>1) part += `:nth-of-type(${siblings.indexOf(current)+1})`;
          parts.unshift(part); current=current.parentElement;
        }
        return parts.join(' > ') || 'body';
      };
      const nodeInfo = (node, rect) => ({
        selector: cssPath(node), tag_name:(node && node.tagName || '').toLowerCase(),
        node_id:(node && node.id || ''), class_name:(node && node.className || '').toString().slice(0,400),
        text_preview:(node && (node.innerText || node.textContent) || '').replace(/\s+/g,' ').trim().slice(0,500),
        rect:{x:Math.round(rect.x),y:Math.round(rect.y),width:Math.round(rect.width),height:Math.round(rect.height)},
        page_rect:{x:Math.round(rect.x+scrollX),y:Math.round(rect.y+scrollY),width:Math.round(rect.width),height:Math.round(rect.height)}
      });
      const paint = rect => { shade.style.display='block'; shade.style.left=rect.left+'px'; shade.style.top=rect.top+'px'; shade.style.width=rect.width+'px'; shade.style.height=rect.height+'px'; };
      let selected=null, dragging=false, startX=0, startY=0;
      const elementsAt = (x,y) => { root.style.display='none'; const rows=document.elementsFromPoint(x,y); root.style.display=''; return rows.filter(n=>n && n.nodeType===1 && !root.contains(n)); };
      const commonAncestor = nodes => {
        if (!nodes.length) return document.body;
        let n=nodes[0];
        while (n && !nodes.every(v=>n===v || n.contains(v))) n=n.parentElement;
        return n || document.body;
      };
      const move = event => {
        if (MODE!=='ELEMENT' || selected || bar.contains(event.target)) return;
        const node=elementsAt(event.clientX,event.clientY)[0]; if (!node) return;
        paint(node.getBoundingClientRect());
      };
      const down = event => {
        if (bar.contains(event.target)) return;
        if (MODE==='ELEMENT') {
          event.preventDefault(); event.stopPropagation();
          const node=elementsAt(event.clientX,event.clientY)[0]; if (!node) return;
          const rect=node.getBoundingClientRect(); selected=nodeInfo(node,rect); paint(rect);
          state.status='SELECTED'; state.selection=selected; confirm.disabled=false; tip.textContent='已选择：'+(selected.text_preview || selected.tag_name);
          return;
        }
        event.preventDefault(); event.stopPropagation(); dragging=true; startX=event.clientX; startY=event.clientY;
        paint({left:startX,top:startY,width:1,height:1});
      };
      const drag = event => {
        if (!dragging || MODE!=='REGION') return;
        const left=Math.min(startX,event.clientX), top=Math.min(startY,event.clientY);
        paint({left,top,width:Math.abs(event.clientX-startX),height:Math.abs(event.clientY-startY)});
      };
      const up = event => {
        if (!dragging || MODE!=='REGION') return;
        dragging=false; event.preventDefault(); event.stopPropagation();
        const left=Math.min(startX,event.clientX), top=Math.min(startY,event.clientY), right=Math.max(startX,event.clientX), bottom=Math.max(startY,event.clientY);
        if (right-left<10 || bottom-top<10) { shade.style.display='none'; return; }
        const points=[[left+2,top+2],[right-2,top+2],[left+2,bottom-2],[right-2,bottom-2],[(left+right)/2,(top+bottom)/2]];
        const nodes=[]; points.forEach(p=>elementsAt(p[0],p[1]).slice(0,2).forEach(n=>{if(!nodes.includes(n)) nodes.push(n);}));
        const node=commonAncestor(nodes), rect={x:left,y:top,width:right-left,height:bottom-top};
        selected=nodeInfo(node,rect); selected.selection_kind='REGION'; selected.dom_bounds=nodeInfo(node,node.getBoundingClientRect()).page_rect;
        paint({left,top,width:right-left,height:bottom-top}); state.status='SELECTED'; state.selection=selected; confirm.disabled=false;
        tip.textContent=`已框选 ${Math.round(right-left)}×${Math.round(bottom-top)} 区域`;
      };
      const clearSelection = () => { selected=null; state.status='SELECTING'; delete state.selection; confirm.disabled=true; shade.style.display='none'; tip.textContent=MODE==='REGION'?'请重新拖动框选网页区域。':'请重新单击目标元素。'; };
      const cleanup = () => { document.removeEventListener('mousemove',move,true); document.removeEventListener('mousedown',down,true); document.removeEventListener('mousemove',drag,true); document.removeEventListener('mouseup',up,true); root.remove(); delete window.__mhCaptureCleanup; };
      confirm.onclick = e => { e.preventDefault();e.stopPropagation(); if(!selected)return; state.status='CONFIRMED'; state.selection=selected; root.style.display='none'; };
      reselect.onclick = e => { e.preventDefault();e.stopPropagation(); clearSelection(); };
      cancel.onclick = e => { e.preventDefault();e.stopPropagation(); state.status='CANCELLED'; cleanup(); };
      document.addEventListener('mousemove',move,true); document.addEventListener('mousedown',down,true); document.addEventListener('mousemove',drag,true); document.addEventListener('mouseup',up,true);
      window.__mhCaptureCleanup=cleanup;
      return state;
    })()
    """.replace("__MODE__", json.dumps(selection_mode))


SELECTION_STATE_SCRIPT = "(() => window.__mhCaptureState || {status:'NONE'})()"


def extract_structure_script(selector: str, selected_region: dict | None = None) -> str:
    encoded_selector = json.dumps(str(selector or "body"), ensure_ascii=False)
    encoded_region = json.dumps(dict(selected_region or {}), ensure_ascii=False)
    return r"""
    (() => {
      const selector=__SELECTOR__, selectedRegion=__REGION__;
      const regionMode=Number(selectedRegion && selectedRegion.width)>0 && Number(selectedRegion && selectedRegion.height)>0;
      let root=null, scopeDocument=document, frameSelector='', frameAccessError='', offsetX=scrollX, offsetY=scrollY;
      try { root=document.querySelector(selector); } catch (_) {}
      if (root && root.tagName==='IFRAME') {
        frameSelector=selector;
        try {
          const frameRect=root.getBoundingClientRect();
          const child=root.contentDocument;
          if(!child || !child.documentElement) throw new Error('iframe正文不可访问');
          scopeDocument=child; root=child.body || child.documentElement;
          offsetX=frameRect.left+scrollX; offsetY=frameRect.top+scrollY;
        } catch (error) { frameAccessError=String(error && error.message || error); root=null; }
      }
      if (!root && !regionMode) root=document.body || document.documentElement;
      const clean=v=>(v||'').replace(/[ \t]+/g,' ').replace(/\n{3,}/g,'\n\n').trim();
      const absolute=v=>{try{return new URL(v,location.href).href}catch(_){return v||''}};
      const visibleText=node=>clean(node && (node.innerText || node.textContent) || '');
      const pageBounds=node=>{const r=node.getBoundingClientRect();return {x:r.left+offsetX,y:r.top+offsetY,width:r.width,height:r.height}};
      const intersects=node=>{
        if(!regionMode)return true;
        const r=pageBounds(node), q=selectedRegion;
        return r.width>0 && r.height>0 && r.x<Number(q.x)+Number(q.width) && r.x+r.width>Number(q.x) && r.y<Number(q.y)+Number(q.height) && r.y+r.height>Number(q.y);
      };
      const blocked=node=>{
        if(!node || !node.isConnected)return true;
        if(node.matches('script,style,noscript,svg,canvas,nav,aside,header,footer,[hidden],[aria-hidden="true"],[data-mh-ad-hidden="true"],[data-ad],[data-advertisement],.advertisement,.ads,.ad,.ad-popup,.popup-ad,.float-ad,.floating-ad,.download-app'))return true;
        const style=scopeDocument.defaultView ? scopeDocument.defaultView.getComputedStyle(node) : null;
        return !!style && (style.display==='none' || style.visibility==='hidden');
      };
      const pick=css=>root ? [...root.querySelectorAll(css)].filter(n=>!blocked(n) && intersects(n)) : [];
      const headings=pick('h1,h2,h3,h4,h5,h6').map(n=>({level:Number(n.tagName.slice(1)),text:visibleText(n).slice(0,2000)})).filter(n=>n.text);
      const blocks=pick('h1,h2,h3,h4,h5,h6,p,li,dt,dd,th,td').map(n=>({
        type:/^H[1-6]$/.test(n.tagName)?'HEADING':(n.tagName==='LI'?'LIST_ITEM':'PARAGRAPH'),
        level:/^H[1-6]$/.test(n.tagName)?Number(n.tagName.slice(1)):0,
        text:visibleText(n).slice(0,20000)
      })).filter(n=>n.text);
      const paragraphs=pick(regionMode?'p,li,dd,dt,th,td':'p,article,section,dd,dt').map(visibleText).filter((v,i,a)=>v && v.length>1 && a.indexOf(v)===i).slice(0,3000);
      if (!regionMode && !paragraphs.length && root) [...root.children].map(visibleText).filter(v=>v).forEach(v=>paragraphs.push(v));
      const lists=pick('ul,ol').map(n=>({ordered:n.tagName==='OL',items:[...n.children].filter(intersects).map(visibleText).filter(Boolean)})).filter(n=>n.items.length);
      const tables=pick('table').map(n=>({rows:[...n.querySelectorAll('tr')].filter(intersects).map(r=>[...r.querySelectorAll('th,td')].filter(intersects).map(visibleText)).filter(r=>r.some(Boolean))})).filter(n=>n.rows.length);
      const images=pick('img').map(n=>{
        const parent=n.closest('figure,li,tr,article,section,div') || n.parentElement;
        const caption=(n.closest('figure')?.querySelector('figcaption')?.textContent || n.alt || n.title || '').trim();
        return {src:absolute(n.currentSrc || n.src || n.getAttribute('data-src') || n.getAttribute('data-original') || ''),alt:n.alt||'',title:n.title||'',caption,context:visibleText(parent).slice(0,1200)};
      }).filter(n=>n.src && !n.src.startsWith('blob:'));
      const links=pick('a[href]').map(n=>({text:visibleText(n).slice(0,500),url:absolute(n.getAttribute('href'))})).filter(n=>n.url);
      const signature=n=>n.tagName+'|'+[...n.classList].filter(v=>!/active|hover|selected|current/i.test(v)).sort().slice(0,3).join('.');
      let repeated=[];
      const containers=(root ? [root,...pick('ul,ol,dl,table,section,article,div')] : []).slice(0,2500);
      for (const container of containers) {
        const groups={}; [...container.children].filter(intersects).forEach(n=>(groups[signature(n)] ||= []).push(n));
        for (const rows of Object.values(groups)) {
          if (rows.length<2 || rows.length>500) continue;
          const mapped=rows.map(n=>{
            const titleNode=n.querySelector('h1,h2,h3,h4,h5,h6,strong,b,.title,.name,a[title]');
            const img=n.querySelector('img'); const text=visibleText(n);
            const title=visibleText(titleNode) || img?.alt || img?.title || text.split('\n')[0] || '';
            const fields={}; [...n.querySelectorAll('dt,th')].forEach(key=>{const val=key.nextElementSibling; if(val) fields[visibleText(key).slice(0,80)]=visibleText(val).slice(0,500)});
            return {title:title.slice(0,500),description:text.slice(0,20000),fields,image_urls:[...n.querySelectorAll('img')].map(i=>absolute(i.currentSrc||i.src||i.getAttribute('data-src')||'')).filter(Boolean)};
          }).filter(n=>n.title && n.description);
          if (mapped.length>repeated.length) repeated=mapped;
        }
      }
      const timeNode=root && root.querySelector('time,[datetime],.date,.time,.publish-time,.article-time');
      const metaValue=(...names)=>{
        for(const name of names){
          const node=document.querySelector(`meta[name="${name}"],meta[property="${name}"]`);
          const value=(node && node.content || '').trim(); if(value)return value;
        }
        return '';
      };
      const authorNode=scopeDocument.querySelector('.author,.account_nickname,.rich_media_meta_nickname,[rel="author"],[itemprop="author"]');
      const rawSelectedText=clean(blocks.map(n=>n.text).filter((v,i,a)=>a.indexOf(v)===i).join('\n'));
      const strategy=regionMode ? (rawSelectedText ? 'REGION_DOM_EXACT' : 'REGION_OCR_REQUIRED') : 'DOM_PRIMARY';
      return {
        title:document.title||'',url:location.href,selector,selected_region:selectedRegion,
        subtitle:metaValue('description','og:description','twitter:description'), extraction_strategy:strategy,
        raw_selected_text:rawSelectedText,
        selection_diagnostics:{requested_region:selectedRegion,selector,frame_selector:frameSelector,frame_access_error:frameAccessError,matched_nodes:blocks.length,actual_read_chars:rawSelectedText.length,ai_input_text:rawSelectedText.slice(0,20000)},
        region_fallback_required:regionMode && !rawSelectedText,
        node:{tag_name:(root&&root.tagName||'').toLowerCase(),node_id:(root&&root.id||''),class_name:(root&&root.className||'').toString().slice(0,500),selector,frame_selector:frameSelector},
        headings,blocks,paragraphs,lists,tables,images,links,related_links:links.slice(0,200),repeated_groups:repeated,
        published_at:(timeNode && (timeNode.getAttribute('datetime') || visibleText(timeNode))) || '',
        author:metaValue('author','article:author','og:article:author') || visibleText(authorNode).slice(0,200),
        publisher:metaValue('publisher','article:publisher','og:site_name'),
        canvas_count:root&&root.querySelectorAll ? pick('canvas').length : 0,
        text_length:regionMode?rawSelectedText.length:visibleText(root).length,viewport:{width:innerWidth,height:innerHeight,scroll_x:scrollX,scroll_y:scrollY,device_pixel_ratio:devicePixelRatio||1}
      };
    })()
    """.replace("__SELECTOR__", encoded_selector).replace("__REGION__", encoded_region)


def long_capture_geometry_script(selector: str, region: dict | None = None) -> str:
    encoded_selector = json.dumps(str(selector or "body"), ensure_ascii=False)
    encoded_region = json.dumps(dict(region or {}), ensure_ascii=False)
    return r"""
    (() => {
      const selector=__SELECTOR__, selectedRegion=__REGION__;
      const hasRegion=Number(selectedRegion&&selectedRegion.width)>0&&Number(selectedRegion&&selectedRegion.height)>0;
      let target=null; try { target=document.querySelector(selector); } catch (_) {}
      target=target || document.documentElement;
      const scrollable=node=>{if(!node||node===document.body||node===document.documentElement)return false;const s=getComputedStyle(node);return /(auto|scroll)/.test(s.overflowY)&&node.scrollHeight>node.clientHeight+20};
      let container=target; while(container && !scrollable(container)) container=container.parentElement;
      const isWindow=!container; container=container||document.scrollingElement||document.documentElement;
      const original=isWindow?(scrollY||container.scrollTop):container.scrollTop;
      const bounds=target.getBoundingClientRect();
      const containerBounds=isWindow?{left:0,top:0,width:innerWidth,height:innerHeight}:container.getBoundingClientRect();
      const fixed=[]; [...document.querySelectorAll('body *')].forEach(n=>{const s=getComputedStyle(n);if((s.position==='fixed'||s.position==='sticky')&&n.id!=='__mh_capture_root'){n.setAttribute('data-mh-capture-old-visibility',n.style.visibility||'');n.style.setProperty('visibility','hidden','important');fixed.push(n);}});
      window.__mhLongCapture={container,isWindow,original,fixed,selector};
      const viewport=isWindow?innerHeight:container.clientHeight;
      const total=isWindow?Math.max(document.documentElement.scrollHeight,document.body?.scrollHeight||0):container.scrollHeight;
      const absoluteTop=isWindow?Math.max(0,original+bounds.top):Math.max(0,original+bounds.top-containerBounds.top);
      const targetExtent=(selector==='body'||selector==='html')?total:Math.max(Math.ceil(bounds.height),Number(target.scrollHeight)||0);
      const targetEnd=(selector==='body'||selector==='html')?total:Math.min(total,absoluteTop+targetExtent);
      const regionClientX=hasRegion?Number(selectedRegion.x||0)-(scrollX||0):Math.max(0,bounds.left);
      const regionClientY=hasRegion?Number(selectedRegion.y||0)-(scrollY||0):Math.max(0,bounds.top);
      const frameHeight=Math.max(40,Math.min(viewport,hasRegion?Number(selectedRegion.height||viewport):viewport));
      const frameWidth=Math.max(1,Math.min(innerWidth-Math.max(0,regionClientX),hasRegion?Number(selectedRegion.width||innerWidth):Math.max(1,bounds.width||innerWidth)));
      const captureStart=hasRegion
        ?Math.max(0,isWindow?Number(selectedRegion.y||absoluteTop):original+regionClientY-containerBounds.top)
        :(selector==='body'||selector==='html'?0:absoluteTop);
      const minimumEnd=Math.min(total,captureStart+frameHeight);
      const targetContinues=targetEnd>minimumEnd+20 && targetExtent>frameHeight+20;
      // A selected rectangle defines the horizontal/viewport crop, not the
      // total capture height. Continue through the selected DOM container; if
      // that node has no longer extent, continue to the scroll-root end.
      const captureEnd=hasRegion
        ?Math.max(minimumEnd,targetContinues?targetEnd:total)
        :(selector==='body'||selector==='html'?total:Math.max(minimumEnd,targetEnd));
      const followsTotalEnd=hasRegion?!targetContinues:(selector==='body'||selector==='html');
      const cropTop=hasRegion?(isWindow?0:Math.max(0,containerBounds.top)):0;
      const cropLeft=hasRegion?Math.max(0,regionClientX):Math.max(0,bounds.left);
      return {selector,is_window:isWindow,original_scroll:original,viewport_height:viewport,total_height:total,device_pixel_ratio:devicePixelRatio||1,
        capture_start:captureStart,capture_end:Math.min(total,captureEnd),frame_height:frameHeight,frame_width:frameWidth,
        follows_total_end:followsTotalEnd,capture_strategy:hasRegion?'REGION_SCROLL_WINDOW':'DOM_TARGET',
        crop_rect:{x:cropLeft,y:cropTop,width:frameWidth,height:frameHeight},
        target_rect:{x:bounds.x,y:bounds.y,width:bounds.width,height:bounds.height},selected_region:selectedRegion,hidden_fixed:fixed.length};
    })()
    """.replace("__SELECTOR__", encoded_selector).replace("__REGION__", encoded_region)


def long_capture_scroll_script(position: int) -> str:
    return r"""
    (() => {
      const state=window.__mhLongCapture;if(!state)return {ok:false};
      const wanted=__POSITION__;
      if(state.isWindow) window.scrollTo(0,wanted); else state.container.scrollTop=wanted;
      const actual=state.isWindow?(scrollY||document.scrollingElement.scrollTop):state.container.scrollTop;
      const total=state.isWindow?Math.max(document.documentElement.scrollHeight,document.body?.scrollHeight||0):state.container.scrollHeight;
      const viewport=state.isWindow?innerHeight:state.container.clientHeight;
      return {ok:true,actual_scroll:actual,total_height:total,viewport_height:viewport};
    })()
    """.replace("__POSITION__", str(max(0, int(position))))


LONG_CAPTURE_RESTORE_SCRIPT = r"""
(() => {
  const state=window.__mhLongCapture;if(!state)return false;
  if(state.isWindow) window.scrollTo(0,state.original); else state.container.scrollTop=state.original;
  (state.fixed||[]).forEach(n=>{if(!n||!n.isConnected)return;const old=n.getAttribute('data-mh-capture-old-visibility')||'';n.style.visibility=old;n.removeAttribute('data-mh-capture-old-visibility');});
  delete window.__mhLongCapture; return true;
})()
"""
