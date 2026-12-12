/* SGL assistant: conversational answers grounded in the live SGL branch, room and menu data. */
(() => {
  "use strict";
  const area = document.body.dataset.area;
  if (!['public', 'resident'].includes(area) || document.getElementById('sgl-chat-launcher')) return;
  const root = document.body.dataset.root || '';
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const branchesUrl = `${root}branches.html`;
  const menuUrl = `${root}food-menu.html`;
  const bookingUrl = `${root}booking.html`;
  const helpUrl = area === 'resident' ? `${root}resident/help.html` : `${root}login.html`;
  const requestsUrl = area === 'resident' ? `${root}resident/requests.html` : `${root}login.html`;
  const paymentUrl = area === 'resident' ? `${root}resident/payments.html` : `${root}login.html`;
  const launcher = document.createElement('button');
  launcher.id = 'sgl-chat-launcher'; launcher.type = 'button'; launcher.className = 'sgl-chat-launcher';
  launcher.setAttribute('aria-expanded','false'); launcher.setAttribute('aria-controls','sgl-chat-panel'); launcher.setAttribute('aria-label','Open SGL assistant');
  launcher.innerHTML = '<span aria-hidden="true">✦</span><span>Ask SGL</span>';
  const panel = document.createElement('section');
  panel.id = 'sgl-chat-panel'; panel.className = 'sgl-chat-panel'; panel.hidden = true;
  panel.setAttribute('role','dialog'); panel.setAttribute('aria-modal','false'); panel.setAttribute('aria-labelledby','sgl-chat-title');
  panel.innerHTML = `<header class="sgl-chat-head"><div><span class="sgl-chat-mark" aria-hidden="true">✦</span><div><h2 id="sgl-chat-title">SGL assistant</h2><p>Ask about SGL or what to do next</p></div></div><button class="sgl-chat-close" type="button" aria-label="Close assistant">×</button></header>
    <div class="sgl-chat-privacy">I can answer questions about SGL. Don’t send passwords or payment details.</div>
    <div class="sgl-chat-log" role="log" aria-live="polite" aria-relevant="additions text"><article class="sgl-chat-message bot">Hi! Ask me about the branches, rent, meals, repairs, payments, or your stay.</article></div>
    <div class="sgl-chat-prompts" aria-label="Common questions"><button type="button">Compare branches</button><button type="button">How do I file a complaint?</button><button type="button">Today’s menu</button><button type="button">Room availability</button><button type="button">Directions</button></div>
    <form class="sgl-chat-form"><label class="sr-only" for="sgl-chat-input">Ask a question</label><input id="sgl-chat-input" name="question" maxlength="500" autocomplete="off" placeholder="Ask a question about SGL…" required><button type="submit" aria-label="Send question">Send</button></form>`;
  document.body.append(launcher,panel);
  const closeButton = panel.querySelector('.sgl-chat-close');
  const log = panel.querySelector('.sgl-chat-log');
  const form = panel.querySelector('.sgl-chat-form');
  let branchPromise, branchCache = null, branchCacheAt = 0, lastIntent = '', lastMenuDay = null;
  function getBranches() {
    if (branchCache && Date.now()-branchCacheAt < 15000) return Promise.resolve(branchCache);
    if (!branchPromise) branchPromise = window.SGLData.getBranches().then(rows => { branchCache=rows; branchCacheAt=Date.now(); return rows; }).catch(() => []).finally(() => { branchPromise=null; });
    return branchPromise;
  }
  const getMenu = () => window.SGLData.api('/api/food-menu').then(rows => Array.isArray(rows) ? rows : []).catch(() => []);
  const link = (href,label,external=false) => `<a href="${esc(href)}"${external?' target="_blank" rel="noopener noreferrer"':''}>${esc(label)} ↗</a>`;
  function addMessage(text, role='user') {
    const node = document.createElement('article'); node.className = `sgl-chat-message ${role}`; node.textContent = text;
    log.append(node); log.scrollTop = log.scrollHeight;
  }
  const directions = address => `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(address)}`;
  const freeBeds = branch => (branch.rooms || []).reduce((sum,room)=>sum+(room.beds || []).filter(bed=>bed==='vacant').length,0);
  const money = value => new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:0}).format(value || 0);
  const dayNames = ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'];
  function normalize(text) {
    return text.toLowerCase().replace(/[’']/g,' ')
      .replace(/\bbarch(?:es)?\b/g,'branch').replace(/\bbracnh\b/g,'branch')
      .replace(/\bdiffr?ence(?:s)?\b/g,'difference').replace(/\bdiffernce(?:s)?\b/g,'difference')
      .replace(/\bcomplai?nt(?:s)?\b/g,'complaint').replace(/\bcomplait(?:s)?\b/g,'complaint').replace(/\bcompliant(?:s)?\b/g,'complaint').replace(/\bcomplan(?:t)?s?\b/g,'complaint')
      .replace(/\bfilke\b/g,'file').replace(/\bfileing\b/g,'filing').replace(/\bmenue\b/g,'menu')
      .replace(/\bwednsday\b/g,'wednesday').replace(/\bthrusday\b/g,'thursday').replace(/\bavailble\b/g,'available');
  }
  function branchNumber(q, n) {
    const word = n === 1 ? '(?:1|one|first)' : '(?:2|two|second)';
    return new RegExp(`\\b(?:branch\\s*${word}|b\\s*${n})\\b`).test(q);
  }
  function chosenBranches(q, branches) {
    const one=branchNumber(q,1), two=branchNumber(q,2);
    return one||two ? branches.filter(b => (one && Number(b.number)===1)||(two && Number(b.number)===2)) : branches;
  }
  function dayIndex(q) {
    const day = dayNames.findIndex(name => new RegExp(`\\b${name.toLowerCase()}\\b`).test(q));
    if (day >= 0) return day;
    if (/\b(today|tonight)\b/.test(q)) return (new Date().getDay()+6)%7;
    if (/\b(tomorrow|tmrw)\b/.test(q)) return (new Date().getDay()+6)%7 === 6 ? 0 : (new Date().getDay()+6)%7 + 1;
    return null;
  }
  function mealName(q) {
    if (/\b(breakfast|morning meal)\b/.test(q)) return 'breakfast';
    if (/\b(lunch|midday meal)\b/.test(q)) return 'lunch';
    if (/\b(dinner|supper|tonight)\b/.test(q)) return 'dinner';
    return null;
  }
  function menuAnswer(q) {
    return /\b(food|meal|menu|breakfast|lunch|dinner|supper|veg|non.?veg)\b/.test(q) || (/\b(today|tonight|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b/.test(q) && /\b(what|serve|eat|menu)\b/.test(q)) || (lastIntent==='menu' && dayIndex(q)!==null);
  }
  async function answerMenu(q, branches) {
    const requested=dayIndex(q);
    const index=requested !== null ? requested : lastIntent==='menu' ? lastMenuDay : null;
    lastIntent='menu';
    if(index===null) return `Both branches serve breakfast, lunch, and dinner. Vegetarian food is available every day; non-veg is scheduled for Wednesday and Sunday. Which day would you like me to check? ${link(menuUrl,'Open the weekly menu')}`;
    lastMenuDay=index;
    const rows=await getMenu();
    if(!rows.length) return `I can’t load the current menu right now. The weekly menu page has the latest entries. ${link(menuUrl,'View the weekly menu')}`;
    const selected=chosenBranches(q,branches);
    const meal=mealName(q);
    const dayRows=rows.filter(row=>Number(row.day_index)===index && (!selected.length || selected.some(b=>Number(b.apiId)===Number(row.branch_id))));
    if(!dayRows.length) return `I couldn’t find a saved menu for ${dayNames[index]}${selected.length===1?` at ${esc(selected[0].name)}`:''}. ${link(menuUrl,'View the weekly menu')}`;
    const answer=dayRows.map(row=>{
      const meals=[['Breakfast',row.breakfast],['Lunch',row.lunch],['Dinner',row.dinner]].filter(([name])=>!meal||name.toLowerCase()===meal);
      const detail=meals.map(([name,value])=>`<li><strong>${name}:</strong> ${esc(value)}</li>`).join('');
      return `<strong>${esc(row.day_name)} · ${esc(row.branch_name)}</strong><ul>${detail}</ul><small>${row.has_non_veg?'Veg and non-veg options are listed.':'Vegetarian menu.'}</small>`;
    }).join('<hr>');
    return `${answer}<br>${link(menuUrl,'See the full weekly menu')}`;
  }
  function comparisonAnswer(branches,q) {
    lastIntent='comparison';
    const [a,b]=branches;
    if(!a||!b) return `I need details for both branches to compare them. ${link(branchesUrl,'Open branch comparison')}`;
    const features=branch=>[...(branch.facilities||[]),...(branch.amenities||[])];
    const norm=x=>x.toLowerCase().replace(/[^a-z0-9]/g,'');
    const af=features(a), bf=features(b), bSet=new Set(bf.map(norm)), aSet=new Set(af.map(norm));
    const onlyA=af.filter(x=>!bSet.has(norm(x))), onlyB=bf.filter(x=>!aSet.has(norm(x)));
    const rates=(a.roomTypes||[]).map(type=>{
      const other=(b.roomTypes||[]).find(x=>x.bedsPerRoom===type.bedsPerRoom);
      return `${type.bedsPerRoom}-sharing: ${money(type.rent)}/month${other&&other.rent===type.rent?' at both branches':` at ${esc(a.name)}`}`;
    }).join(' · ');
    const commonAmenities=af.filter(x=>bSet.has(norm(x)));
    const noAc=[...(a.roomTypes||[]),...(b.roomTypes||[])].every(x=>!x.ac);
    const gym=branches.find(branch=>features(branch).some(x=>/gym/i.test(x)));
    let opener='Here’s the practical difference:';
    if(/\b(which|better|prefer|recommend)\b/.test(q)) opener='Choose based on what matters most to you:';
    return `${opener}<ul><li><strong>${esc(a.name)}:</strong> ${onlyA.map(esc).join(', ')||'See branch details'}.</li><li><strong>${esc(b.name)}:</strong> ${onlyB.map(esc).join(', ')||'See branch details'}.</li><li><strong>Rent:</strong> ${rates}.</li>${noAc?'<li><strong>Both:</strong> non-AC rooms.</li>':''}<li><strong>Shared features:</strong> ${commonAmenities.map(esc).join(', ')||'See the branch pages'}.</li><li><strong>Meals:</strong> both serve three meals daily, with veg daily and non-veg on Wednesday and Sunday.</li><li><strong>Parking:</strong> neither branch has car or two-wheeler parking.</li></ul>${gym?`If a gym is your priority, choose ${esc(gym.name)}. `:''}${link(branchesUrl,'See branch details and directions')}`;
  }
  function complaintAnswer(q) {
    lastIntent='support';
    const repair=/\b(repair|maintenance|leak|broken|electric|plumb|washing machine|wifi|wi fi)\b/.test(q);
    if(area!=='resident') return `To send a complaint, sign in with a resident account first. Then open Help center, enter a short topic and describe what happened, and choose “Send to the owner.” You can check the owner’s reply and request status in “Your requests.” ${link(helpUrl,'Sign in to contact the owner')}`;
    if(repair) return `For a repair, open Requests & visitors → Request a repair. Enter the issue and details, choose its urgency, and attach a photo if it helps. Select “Send repair request”; you can follow its status on the same page. ${link(requestsUrl,'Open Requests & visitors')}<br>For another kind of complaint, enter a topic and message in Help center. ${link(helpUrl,'Open Help center')}`;
    return `To file a complaint:<ol><li>Open Help center.</li><li>Under “Send a message,” enter a short topic and describe the issue, including the room number and when it happened if relevant.</li><li>Select “Send to the owner.”</li><li>Return to “Your requests” to read the reply and follow the status.</li></ol>${link(helpUrl,'Open Help center')}<br>Please don’t include passwords, card numbers, or other payment details.`;
  }
  function facilityAnswer(q,branches) {
    const selected=chosenBranches(q,branches);
    if(/\b(parking|two.?wheeler|bike parking|car parking)\b/.test(q)) return `Neither branch has car or two-wheeler parking. ${link(branchesUrl,'Compare branches')}`;
    if(/\b(ac|air.?condition|air conditioning)\b/.test(q)) return `Neither branch has AC rooms. ${link(branchesUrl,'Compare room types')}`;
    const term=(q.match(/lift|elevator|gym|balcony|biometric|washing|refrigerator|fridge|cook|terrace|wifi|wi-fi|curfew/)||[])[0];
    if(!term) return `Branch 1 has a lift and a balcony in every room. Branch 2 has no lift, one balcony room per floor, and a gym. Both have biometric entry, a terrace with seating, shared washing machines, refrigerators, and self-cooking options. Neither has parking or AC rooms. ${link(branchesUrl,'Compare all facilities')}`;
    const key=term==='elevator'?'lift':term==='fridge'?'refrigerator':term.replaceAll('-','');
    const lines=selected.map(branch=>{
      const items=[...(branch.facilities||[]),...(branch.amenities||[])];
      const match=items.filter(x=>x.toLowerCase().replaceAll('-','').includes(key));
      if(key==='lift') return `<strong>${esc(branch.name)}:</strong> ${match.some(x=>/^no lift/i.test(x))?'No lift; stairs access.':match.length?'Has a lift.':'No lift is listed.'}`;
      if(key==='balcony') return `<strong>${esc(branch.name)}:</strong> ${match.map(esc).join(', ')||'No balcony detail is listed.'}`;
      if(key==='gym') return `<strong>${esc(branch.name)}:</strong> ${match.length?'Has a gym.':'No gym is listed.'}`;
      return `<strong>${esc(branch.name)}:</strong> ${match.map(esc).join(', ')||'This is not listed for the branch.'}`;
    });
    return `${lines.join('<br>')} ${link(branchesUrl,'See all branch facilities')}`;
  }
  async function answer(raw) {
    const q=normalize(raw);
    const continuingComparison=lastIntent==='comparison' && dayIndex(q)===null && /\b(they|them|both|other one|each branch)\b/.test(q);
    const compare=/\b(compare|comparison|difference|different|versus|vs|better|recommend)\b/.test(q) || continuingComparison;
    if(compare) return comparisonAnswer(await getBranches(),q);
    const branches=await getBranches();
    if(menuAnswer(q)) return answerMenu(q,branches);
    if(/\b(file|filing|submit|make|send|report|complaint|complain|repair|maintenance|leak|broken|issue|problem|help center|support)\b/.test(q)) return complaintAnswer(q);
    if(/\b(room change|change rooms|move.?out|leave request|visitor|guest|curfew|house rules|rules)\b/.test(q)) {
      if(/\b(visitor|guest)\b/.test(q)) return `Visitors are allowed in the lobby from 9 am to 7 pm. Both branches have no curfew for residents. ${link(branchesUrl,'See branch rules')}`;
      if(/\b(room change|change rooms|move.?out|leave request)\b/.test(q)) return `Open Requests & visitors and submit a room-change, leave, or move-out request. The owner reviews it; a booking or request does not change your allocation until it is approved and recorded. ${area==='resident'?link(requestsUrl,'Open Requests & visitors'):link(helpUrl,'Sign in to make a resident request')}`;
      const rules=branches.map(b=>`<strong>${esc(b.name)}:</strong> ${(b.houseRules||[]).map(esc).join('; ')}`).join('<br>');
      return `${rules} ${link(branchesUrl,'Compare branch rules')}`;
    }
    if(/\b(room|bed|vacan|availab|book|booking|reserve|allocation|allocated|move.?in)\b/.test(q)) {
      if(/\b(book|booking|reserve|request a room)\b/.test(q)) return `To request a room, open Book a room, choose a branch and move-in date, then send the request. The owner reviews it and confirms the bed. Your resident dashboard shows the allocation after move-in is recorded. ${link(bookingUrl,'Open room booking')}`;
      const totals=branches.map(b=>`<strong>${esc(b.name)}:</strong> ${freeBeds(b)} vacant beds`).join('<br>');
      return `${totals}<br>These are current counts and can change. For your move-in date, check the booking page and send a request. ${link(bookingUrl,'Check availability and book')}`;
    }
    if(/\b(rent|price|cost|deposit|sharing|share|how much)\b/.test(q)) {
      const selected=chosenBranches(q,branches);
      const prices=selected.map(b=>`<strong>${esc(b.name)}:</strong> ${(b.roomTypes||[]).map(t=>`${esc(t.label)} ${money(t.rent)}/month${t.deposit===t.rent?' · one-month deposit':''}`).join('; ')}`).join('<br>');
      return `${prices}<br>There is no single-sharing room. ${link(branchesUrl,'Compare room types')}`;
    }
    if(/\b(map|direction|address|location|where|reach|route)\b/.test(q)) {
      const selected=chosenBranches(q,branches);
      if(!selected.length) return `I can’t load branch locations right now. ${link(branchesUrl,'Open branch locations')}`;
      return `Here ${selected.length===1?'is':'are'} the directions:${selected.map(b=>`<br><strong>${esc(b.name)}:</strong> ${esc(b.address)} ${link(directions(b.address),'Open Google Maps',true)}`).join('')}`;
    }
    if(/\b(lift|elevator|gym|balcony|parking|two.?wheeler|bike parking|car parking|biometric|washing|refrigerator|fridge|cook|terrace|wifi|wi-fi|facilit|amenit|ac|air.?condition|curfew)\b/.test(q)) return facilityAnswer(q,branches);
    if(/\b(pay|payment|upi|card|bank|rent due|receipt|history)\b/.test(q)) return `To pay rent, open Rent and payments, choose the rent charge, select UPI, card, or net banking, and continue to checkout. Your previous transactions and receipts are in Payment history. ${area==='resident'?link(paymentUrl,'Open rent and payments'):link(helpUrl,'Sign in to view payments')}`;
    if(/\b(sign.?in|login|account|password|register|profile|phone number)\b/.test(q)) return `Use the sign-in page for your resident account. After signing in, the dashboard has your room and rent; Profile lets you update your contact details. ${link(`${root}login.html`,'Open sign in')}`;
    if(/\b(hello|hi|hey|good morning|good evening)\b/.test(q)) return `Hi! Ask me about a branch, room, menu day, payment, complaint, or directions. What would you like to know?`;
    return `I can help with SGL questions about branch differences, rooms and prices, food for a particular day, complaints and repairs, resident requests, payments, rules, facilities, and directions. Tell me a branch or day if it matters. For a personal issue, ${link(helpUrl,area==='resident'?'open Help center':'sign in for resident support')}.`;
  }
  async function send(text) {
    const question=text.trim(); if(!question)return;
    addMessage(question); form.elements.question.value='';
    const thinking=document.createElement('article');thinking.className='sgl-chat-message bot';thinking.textContent='Checking SGL details…';log.append(thinking);log.scrollTop=log.scrollHeight;
    try { thinking.innerHTML=await answer(question); }
    catch { thinking.textContent='I couldn’t load that SGL information just now. Please try again, or open Help center for support.'; }
    log.scrollTop=log.scrollHeight;
  }
  function setOpen(open) { panel.hidden=!open;launcher.setAttribute('aria-expanded',String(open));if(open)panel.querySelector('#sgl-chat-input').focus();else launcher.focus(); }
  launcher.addEventListener('click',()=>setOpen(panel.hidden));closeButton.addEventListener('click',()=>setOpen(false));
  panel.addEventListener('click',event=>{const b=event.target.closest('.sgl-chat-prompts button');if(b)send(b.textContent);});
  form.addEventListener('submit',event=>{event.preventDefault();send(form.elements.question.value);});
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!panel.hidden)setOpen(false);});
})();
