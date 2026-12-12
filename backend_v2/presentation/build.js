// Builds the HTML and PPTX from one source. The PDF is printed from the HTML:
//   npm install pptxgenjs && node build.js
const fs = require('fs');
const pptxgen = require('pptxgenjs');

const ACTS = [
  ['Act 1', '“People can’t find the recipe”', '10 minutes · searches 1–7'],
  ['Act 2', '“It doesn’t understand me”', '10 minutes · searches 8–12'],
  ['Act 3', '“Cooking isn’t only text”', '13 minutes · searches 13–19'],
];
// [search type, founder says, ask the audience, you type, what happens, how it works, your reply]
const F = [
 ['Keyword','I want a paneer recipe.','What’s for dinner tonight?','paneer','Both paneer recipes appear','match query, ranked by BM25','Easy. Elasticsearch has an index of every word, like the back of a book.'],
 ['Search as you type','My hands are messy, typing is slow.','Shout the first 3 letters of a dish','pan','Paneer dishes appear mid-word','search_as_you_type field + bool_prefix','We store the beginnings of words when the recipe is saved.'],
 ['Fuzzy','People type “biriyani”.','How do you spell it?','biriyani','Biryani recipes still appear','match with fuzziness AUTO','A letter or two wrong is fine.'],
 ['Phrase','Searching butter chicken shows any chicken with butter.','Is that the same dish?','butter chicken','Only Butter Chicken','match_phrase: same words, same order','Now word order counts.'],
 ['Wildcard','Was it parotta or paratha?','Name a dish you can’t spell','par*t','Kerala Parotta and Aloo Paratha','wildcard query on a keyword sub-field','Give me the letters you remember.'],
 ['Filtered','I’m vegetarian and have 20 minutes.','How much time do you have?','veg · 20 minutes','Only quick vegetarian recipes','bool query with term and range filters','Filters are yes or no. They narrow, they don’t score.'],
 ['Geo distance','Which home cook is near me?','Where do you live?','within 3 km','Nearest cooks first, with distance','geo_point field + geo_distance','Every cook has a point on the map.'],
 ['Semantic','No recipe says “sick day”.','What do you eat when you’re ill?','something light for a sick day','Khichdi and soup come first','embeddings in dense_vector + knn','We compare meaning, not words.'],
 ['Hybrid','I want exact words AND meaning.','Would your child eat it?','paneer for kids','Paneer dishes rise to the top','keyword + semantic, merged by rank (RRF)','Two judges vote and we combine their rankings.'],
 ['Sparse (ELSER)','Why did this recipe match?','Guess words linked to “monsoon snack”','monsoon snack','Shows the related words it added','sparse_vector with the ELSER model','This one shows its working.'],
 ['semantic_text','Managing vectors is too much work.','Will you pay for simpler?','comfort food','Meaning search with no embedding code','semantic_text field + semantic query','Elasticsearch creates the vectors itself.'],
 ['Reranking','The best recipe is fifth.','Rank the top three yourself','quick breakfast without frying','The order changes; old rank is shown','a cross-encoder re-scores the top results','A second, slower judge checks the shortlist.'],
 ['Text → image','I know how it looks, not its name.','Describe a dish without naming it','triangle shaped fried snack','A samosa photo comes first','CLIP vectors + knn','Words and pictures live in the same space.'],
 ['Image → image','I took a photo at a wedding.','Who has a food photo?','(upload a photo)','Similar dishes','CLIP vector of the photo + knn','Show me, don’t tell me.'],
 ['Image + text','Like this, but different.','What would you change?','photo + “with red gravy”','Results lean toward both','image vector + text vector, then knn','We add the two ideas together.'],
 ['Voice notes','Grandma sends voice notes.','Share your mum’s best tip','secret tip','Finds the voice note and the moment','Whisper transcript → keyword + semantic','First turn speech into text.'],
 ['By sound','What’s that sound in the kitchen?','Whistle or sizzle?','pressure cooker whistle','Khichdi pot comes first','CLAP audio vectors + knn','No words at all, just the sound.'],
 ['Video: what’s shown','Show me how to roll it.','Who can roll a round roti?','rolling flatbread','Video jumps to that moment','a frame every 3 s → CLIP → knn','Every few seconds becomes a picture.'],
 ['Video: what’s said','When does the chef add salt?','When do you add salt?','add salt','Video jumps to where it is said','Whisper timestamps → keyword + semantic','And we know the exact second.'],
];
const actOf = i => i < 7 ? 0 : i < 12 ? 1 : 2;
const NOTE = { 10: 'Needs the 30-day trial', 11: 'Needs the 30-day trial' };

const slides = [
  { type:'title', title:'ChefMate', sub:'19 ways to search with Elasticsearch', by:'Nikunj Vadodariya · Senior Software Engineer, Hitachi',
    notes:'In this session I’ll tell the story of one product and 19 kinds of search. I need one of you to help me.' },
  { type:'act', title:'Meet your founder', sub:'One volunteer. One recipe app. One engineer.',
    notes:'YOU: What’s your name? Congratulations, you’ve just founded ChefMate. I’m your only engineer. You have a handful of recipes and one hungry user. What should they be able to do?\nFOUNDER: Find a recipe.\nYOU: Let’s start there.' },
];
F.forEach((f, i) => {
  const a = actOf(i);
  if (i === 0 || i === 7 || i === 12) slides.push({ type:'act', title:`${ACTS[a][0]}: ${ACTS[a][1]}`, sub:ACTS[a][2], notes:'Ask the founder what users are complaining about now.' });
  slides.push({ type:'feature', n:i+1, f, act:ACTS[a][0], note:NOTE[i+1],
    notes:`FOUNDER: ${f[1]}\nYOU (to the audience): ${f[2]}\n[Run search ${i+1}: ${f[3]}]\nYOU: ${f[6]}\nYOU (to the founder): Happy? What’s the next problem?` });
});
const recap = F.map((f,i)=>`${i+1}. ${f[0]}`);
slides.push({ type:'recap', title:'19 searches, one product', items:recap, notes:'Count them with the audience, act by act.' });
slides.push({ type:'act', title:'Launch day', sub:'You name the problem, the audience names the search',
  notes:'YOU: A user types “biriyani”. Which search? A user hums a whistle? A user only has a photo?\nThen thank the founder.' });

/* ── HTML ─────────────────────────────────────────── */
const e = s => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');
const html = slides.map((s, n) => {
  const num = `<div class="n">${n+1}</div>`;
  if (s.type === 'title') return `<section class="slide dark"><h1 class="big">${e(s.title)}</h1><p class="sub">${e(s.sub)}</p><p class="by">${e(s.by)}</p></section>`;
  if (s.type === 'act') return `<section class="slide dark"><h1>${e(s.title)}</h1><p class="sub">${e(s.sub)}</p>${num}</section>`;
  if (s.type === 'recap') return `<section class="slide"><h1>${e(s.title)}</h1><div class="grid">${s.items.map(t=>`<div>${e(t)}</div>`).join('')}</div>${num}</section>`;
  const f = s.f;
  return `<section class="slide"><div class="tag">${s.act}${s.note?' · '+s.note:''}</div><h1>${s.n}. ${e(f[0])}</h1>
<div class="quote">Founder: “${e(f[1])}”</div>
<div class="box ask"><b>Ask the audience</b>${e(f[2])}</div>
<div class="box try"><b>Try it</b><code>${e(f[3])}</code><span>${e(f[4])}</span></div>
<div class="how"><b>How it works:</b> ${e(f[5])}</div>${num}</section>`;
}).join('\n');
fs.writeFileSync('ChefMate_19_Searches.html', `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>ChefMate: 19 searches</title><style>
@page{size:10in 5.625in;margin:0}*{box-sizing:border-box;margin:0;padding:0}
body{font-family:Calibri,Carlito,"Helvetica Neue",Arial,sans-serif;color:#10243E}
.slide{width:10in;height:5.625in;position:relative;overflow:hidden;background:#fff;page-break-after:always}
.dark{background:#10243E;color:#fff;display:flex;flex-direction:column;justify-content:center;padding:0 .8in}
h1{font:700 32pt Cambria,Georgia,serif;position:absolute;left:.5in;top:.65in;width:9in}
.dark h1{position:static;width:auto}.big{font-size:60pt!important}.sub{font-size:20pt;color:#FFB68A;margin-top:.2in}.by{font-size:14pt;margin-top:.6in}
.tag{position:absolute;left:.5in;top:.3in;font-size:12pt;font-weight:700;color:#C2410C}
.quote{position:absolute;left:.5in;top:1.45in;width:9in;font-size:18pt;font-style:italic;color:#475569}
.box{position:absolute;top:2.2in;height:2.1in;border-radius:.12in;padding:.2in;display:flex;flex-direction:column;gap:.14in;font-size:18pt}
.box b{font-size:13pt;color:#C2410C}.ask{left:.5in;width:4.35in;background:#FFF1E8}.try{left:5.15in;width:4.35in;background:#EAF2FB}
code{font:700 16pt "Courier New",monospace}.try span{font-size:15pt}
.how{position:absolute;left:.5in;top:4.6in;width:9in;font-size:15pt}
.grid{position:absolute;left:.5in;top:1.6in;width:9in;display:grid;grid-template-columns:1fr 1fr 1fr;grid-template-rows:repeat(7,.42in);grid-auto-flow:column;column-gap:.2in;font-size:16pt}
.n{position:absolute;right:.4in;bottom:.2in;font-size:11pt;color:#94A3B8}
@media screen{body{background:#E9EDF3;padding:24px 0}.slide{margin:0 auto 24px;box-shadow:0 4px 24px rgba(0,0,0,.15)}}
</style></head><body>
${html}
</body></html>`);

/* ── PPTX ─────────────────────────────────────────── */
const pres = new pptxgen(); pres.layout = 'LAYOUT_16x9'; pres.title = 'ChefMate: 19 searches';
const NAVY='10243E', ORANGE='C2410C', HEAD='Cambria', BODY='Calibri';
slides.forEach((s, n) => {
  const sl = pres.addSlide();
  const text = (t, o) => sl.addText(t, { fontFace:BODY, color:NAVY, margin:0, isTextBox:true, ...o });
  const dark = s.type === 'title' || s.type === 'act';
  sl.background = { color: dark ? NAVY : 'FFFFFF' };
  if (s.type === 'title') {
    text(s.title, { x:0.8,y:1.2,w:8.4,h:1.1, fontFace:HEAD, fontSize:60, bold:true, color:'FFFFFF' });
    text(s.sub,   { x:0.8,y:2.5,w:8.4,h:0.5, fontSize:20, color:'FFB68A' });
    text(s.by,    { x:0.8,y:3.7,w:8.4,h:0.4, fontSize:14, color:'FFFFFF' });
  } else if (s.type === 'act') {
    text(s.title, { x:0.8,y:1.3,w:8.4,h:1.6, fontFace:HEAD, fontSize:32, bold:true, color:'FFFFFF', valign:'bottom' });
    text(s.sub,   { x:0.8,y:3.1,w:8.4,h:0.5, fontSize:20, color:'FFB68A' });
  } else if (s.type === 'recap') {
    text(s.title, { x:0.5,y:0.5,w:9,h:0.7, fontFace:HEAD, fontSize:32, bold:true });
    [0,1,2].forEach(c => text(s.items.slice(c*7, c*7+7).map((t,i,a)=>({ text:t, options:{ breakLine:i<a.length-1, paraSpaceAfter:8 } })),
      { x:0.5+c*3.07, y:1.6, w:2.9, h:3.3, fontSize:16, valign:'top' }));
  } else {
    const f = s.f;
    text(s.act + (s.note ? ' · ' + s.note : ''), { x:0.5,y:0.25,w:9,h:0.3, fontSize:12, bold:true, color:ORANGE });
    text(`${s.n}. ${f[0]}`, { x:0.5,y:0.6,w:9,h:0.7, fontFace:HEAD, fontSize:32, bold:true });
    text(`Founder: “${f[1]}”`, { x:0.5,y:1.45,w:9,h:0.5, fontSize:18, italic:true, color:'475569' });
    const box = (x, fill) => sl.addShape(pres.shapes.ROUNDED_RECTANGLE, { x,y:2.2,w:4.35,h:2.1, fill:{color:fill}, line:{color:fill,width:0}, rectRadius:0.12 });
    box(0.5,'FFF1E8'); box(5.15,'EAF2FB');
    text('Ask the audience', { x:0.7,y:2.4,w:3.95,h:0.3, fontSize:13, bold:true, color:ORANGE });
    text(f[2], { x:0.7,y:2.85,w:3.95,h:1.2, fontSize:18, valign:'top' });
    text('Try it', { x:5.35,y:2.4,w:3.95,h:0.3, fontSize:13, bold:true, color:ORANGE });
    text(f[3], { x:5.35,y:2.8,w:3.95,h:0.65, fontFace:'Courier New', fontSize:15, bold:true, valign:'top' });
    text(f[4], { x:5.35,y:3.55,w:3.95,h:0.6, fontSize:15, valign:'top' });
    text([{ text:'How it works: ', options:{ bold:true } }, { text:f[5] }], { x:0.5,y:4.55,w:9,h:0.4, fontSize:15 });
  }
  if (s.type !== 'title') text(String(n+1), { x:9.0,y:5.15,w:0.6,h:0.3, fontSize:11, color:'94A3B8', align:'right' });
  sl.addNotes(s.notes);
});
pres.writeFile({ fileName:'ChefMate_19_Searches.pptx' }).then(()=>console.log(slides.length+' slides'));
