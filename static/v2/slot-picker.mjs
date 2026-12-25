// Compose an editable customer request; never send it or decide whether it can be booked.
const locales = {
  en: {tag:"en-IN", day:"Requested day (India)", slot:"Time of day", parts:["Morning","Afternoon","Evening"], add:"Use in message", cancel:"Cancel", hint:"A request, not a booking. Review the message before sending.", draft:(d,s)=>`Please deliver on ${d} in the ${s}.`},
  hinglish: {tag:"en-IN", day:"Din chunein (India)", slot:"Samay", parts:["Subah","Dopahar","Shaam"], add:"Message mein daalein", cancel:"Band karein", hint:"Yeh sirf request hai. Bhejne se pehle message check karein.", draft:(d,s)=>`Mujhe ${d} ko ${s} delivery chahiye.`},
  hi: {tag:"hi-IN", day:"दिन चुनें (भारत)", slot:"समय", parts:["सुबह","दोपहर","शाम"], add:"संदेश में जोड़ें", cancel:"बंद करें", hint:"यह अनुरोध है, बुकिंग नहीं। भेजने से पहले संदेश जाँच लें।", draft:(d,s)=>`कृपया ${d} को ${s} डिलीवरी करें।`},
  ta: {tag:"ta-IN", day:"தேதி (இந்திய நேரம்)", slot:"நேரம்", parts:["காலை","மதியம்","மாலை"], add:"செய்தியில் சேர்க்கவும்", cancel:"மூடு", hint:"இது கோரிக்கை மட்டுமே. அனுப்பும் முன் செய்தியைச் சரிபார்க்கவும்.", draft:(d,s)=>`${d} அன்று ${s} டெலிவரி செய்யவும்.`},
};
export const slotKeys = ["morning","afternoon","evening"];
const indiaDay = new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"});
export function requestDays(instant=new Date()){
  const parts=Object.fromEntries(indiaDay.formatToParts(instant).map(p=>[p.type,p.value]));
  const anchor=Date.UTC(+parts.year,+parts.month-1,+parts.day);
  return Array.from({length:4},(_,i)=>new Date(anchor+i*86400000))
    .filter(d=>d.getUTCDay()!==0).map(d=>d.toISOString().slice(0,10));
}
export function slotCopy(lang){return Object.hasOwn(locales,lang)?locales[lang]:locales.en;}
export function draftSlot(lang,day,slot,now){
  const i=slotKeys.indexOf(slot),copy=slotCopy(lang);
  if(i<0||!requestDays(now).includes(day))return null;
  return copy.draft(day,copy.parts[i].toLowerCase());
}
export function displayDay(lang,day){
  return new Intl.DateTimeFormat(slotCopy(lang).tag,{timeZone:"UTC",weekday:"short",day:"numeric",month:"short"}).format(new Date(day+"T12:00:00Z"));
}
