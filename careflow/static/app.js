'use strict';
const $=s=>document.querySelector(s);
$('#menuToggle')?.addEventListener('click',()=>{$('#sidebar')?.classList.toggle('open');$('#mobileShade')?.classList.toggle('open')});
$('#mobileShade')?.addEventListener('click',()=>{$('#sidebar')?.classList.remove('open');$('#mobileShade')?.classList.remove('open')});
document.querySelectorAll('[data-confirm]').forEach(el=>el.addEventListener('click',e=>{if(!confirm(el.dataset.confirm))e.preventDefault()}));
document.querySelectorAll('[data-print]').forEach(el=>el.addEventListener('click',()=>window.print()));
const form=$('#bookingForm');
if(form){
 const doctor=$('#doctor'),day=$('#day'),slot=$('#start'),msg=$('#slotMessage'),save=$('#saveBooking');let requestId=0;
 async function update(){
   const seq=++requestId;const walk=form.querySelector('[name=mode]:checked')?.value==='walk_in';
   form.querySelectorAll('.slot-field').forEach(el=>el.hidden=walk);day.disabled=walk;slot.disabled=true;day.required=!walk;slot.required=!walk;save.disabled=true;
   if(walk){save.disabled=!doctor.value;return}
   slot.replaceChildren(new Option('Select time slot',''));msg.textContent='';
   if(!doctor.value||!day.value)return;
   msg.textContent='Loading availability…';
   try {
      const url=new URL(form.dataset.slotsUrl,window.location.origin);url.searchParams.set('doctor',doctor.value);url.searchParams.set('day',day.value);if(form.dataset.exclude)url.searchParams.set('exclude',form.dataset.exclude);
      const res=await fetch(url,{headers:{Accept:'application/json'}});if(seq!==requestId)return;const data=await res.json();
      if(!res.ok)throw Error(data.error||'Could not load time slots.');
      data.slots.forEach(s=>slot.add(new Option(s.start+' – '+s.end,s.start)));
      msg.textContent=data.slots.length?data.slots.length+' available slots':'No available slots; try another date.';
      slot.disabled=!data.slots.length;
   }catch(e){if(seq===requestId)msg.textContent='Unable to load availability. Try another date or sign in again.'}
 }
 doctor.addEventListener('change',update);day.addEventListener('change',update);
 form.querySelectorAll('[name=mode]').forEach(e=>e.addEventListener('change',update));slot.addEventListener('change',()=>save.disabled=!slot.value);update();
}
