if (document.querySelector("[data-visit]")) {
  const root=document.querySelector("[data-visit]"), out=document.querySelector("#reading"), depth=document.querySelector("#depth")
  const params=new URLSearchParams(location.search)
  let readingRequest=0
  depth.value=params.get("depth")==="short"?"short":"full"
  const path=root.dataset.visit?"shows/"+root.dataset.visit:"plays/"+encodeURIComponent(root.dataset.play)
  function add(tag,text,cls=""){
    const node=document.createElement(tag)
    node.textContent=text
    node.className=cls
    out.append(node)
    return node
  }
  async function loadVisit(openArticle=false){
    const requestId=++readingRequest
    params.set("depth",depth.value)
    out.setAttribute("aria-busy","true")
    try {
      const response=await fetch("/api/"+path+"/prep/?"+params)
      if(!response.ok)throw Error()
      const data=await response.json()
      if(requestId!==readingRequest)return
      if(data.choices?.length){
        out.replaceChildren()
        add("h2",data.status==="unavailable"?"Подготовка по вашей категории пока в работе":"Выберите ракурс")
        add("p","Статьи об этом спектакле")
        for(const c of data.choices){
          const a=add("a",c.label)
          const query=new URLSearchParams(params)
          query.set("category",c.code)
          a.href="/visit/play/"+encodeURIComponent(root.dataset.play)+"/?"+query
        }
        return
      }
      if(root.dataset.preview && !data.version && !data.blocks.length){
        const questions={
          music:"Прислушайтесь, как меняется музыка при появлении нового героя. Когда она подсказывает больше, чем реплика?",
          comedy:"Что первым вызывает смех в зале? Понаблюдайте, что делает актёр в паузе после этой шутки.",
          children:"Выберите один предмет на сцене и следите, как герои им пользуются. К концу спектакля его роль изменилась?",
          drama:"Выберите героя и понаблюдайте, когда его поступки расходятся со словами. Как это меняет ваше отношение к нему?"
        }
        data.blocks.push({label:"Вопрос для просмотра",text:questions[root.dataset.preview]||"Запомните первую картину на сцене. Что изменится в свете, звуке и расположении актёров к финалу?"})
        if(depth.value==="full") data.blocks.push({label:"После спектакля",text:"Вспомните момент, когда ваше мнение о герое изменилось. Если вы пришли вместе, сравните, какие сцены каждый из вас выбрал бы для разговора по дороге домой."})
        data.blocks.push({label:"Тестовый материал",text:"Это общая подсказка. Кураторская подготовка к этому спектаклю ещё не опубликована."})
      }
      root.querySelector("h1").textContent=data.title
      out.textContent=data.blocks.length||data.has_article?"":"Подготовка в работе"
      if(data.category_label){
        add("p","Ракурс · "+data.category_label,"angle")
        params.set("category",data.category)
      }
      history.replaceState(null,"","?"+params)
      for(const tip of data.guide||[]){
        add("h2",tip.label)
        add("p",tip.text,"tip")
      }
      for(const block of data.blocks){
        const heading=add("h2",block.label,data.guide?.length?"article-heading":"")
        if(openArticle===true){
          heading.tabIndex=-1
          heading.focus()
          heading.scrollIntoView({block:"start"})
          openArticle=false
        }
        add("p",block.text,"article-body")
      }
      if(depth.value==="short"&&data.has_article){
        const open=add("button","Прочитать статью целиком")
        open.type="button"
        open.onclick=()=>{depth.value="full";loadVisit(true)}
      }
      for(const link of data.links)add("a","Материалы театра").href=link
    }catch{
      if(requestId!==readingRequest)return
      out.textContent="Материал пока недоступен. "
      const retry=document.createElement("button")
      retry.textContent="Повторить"
      retry.onclick=loadVisit
      out.append(retry)
    }finally{
      if(requestId===readingRequest)out.removeAttribute("aria-busy")
    }
  }
  depth.onchange=loadVisit;loadVisit()
} else {
(() => {
  const cards = window.prepContent;
  const query = new URLSearchParams(location.search);
  const origin = query.get('from');
  const back = document.querySelector('.prep-back');
  if (origin === 'program') {
    back.href = 'index.html#program';
    back.textContent = 'В мою программу';
  } else if (origin === 'portrait') {
    back.href = 'index.html#portrait';
    back.textContent = 'К моему профилю';
  }
  const byId = id => document.getElementById(id);
  const select = byId('production');
  const fileInput = byId('draft');
  const status = byId('draft-status');
  const moscowDate = new Intl.DateTimeFormat('ru-RU', {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow'
  });
  let draft = null;
  let selected = null;

  function element(tag, text) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    return node;
  }

  function sourceLink(source) {
    const link = element('a', source.title);
    link.href = source.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  }

  function shortExcerpt(fact) {
    const words = fact.split(/\s+/u);
    if (words.length <= 20) return fact;
    const prefix = words.slice(0, 20).join(' ');
    const clause = prefix.match(/^(.{45,}?)\s+[—–]\s/u);
    return (clause ? clause[1] : prefix).replace(/[,;:–—]+$/u, '') + '…';
  }

  function readingProfile() {
    try { return JSON.parse(localStorage.getItem('vash-vykhod.program.v1'))?.profile || {}; }
    catch { return {}; }
  }

  let readingOverride = null;
  const depthButton = byId('reading-depth');
  function setReadingDepth(expanded) {
    byId('paragraphs').querySelectorAll('[data-extra]').forEach(node => { node.hidden = !expanded; });
    depthButton.setAttribute('aria-expanded', String(expanded));
    depthButton.textContent = expanded ? 'Оставить одну подсказку' : 'Прочитать подробнее';
  }
  depthButton.addEventListener('click', () => {
    readingOverride = depthButton.getAttribute('aria-expanded') !== 'true';
    setReadingDepth(readingOverride);
  });

  function shortParagraph(paragraphs, interests) {
    if (!Array.isArray(interests) || !interests.length) return 0;
    const cues = {
      music: /(?:ари[яиью]|польк[ауи]|романс|оркестр|мужской хор)/iu,
      space: /(?:стена усадьбы|сценограф|декораци|освещени[ея]|пространств[оа] сцены)/iu,
      acting: /(?:выражение лица|простой жест|сценической импровизаци|произносит речь|разговор стоит поймать)/iu
    };
    const index = paragraphs.findIndex(p => interests.some(interest => Object.hasOwn(cues, interest) && cues[interest].test(p)));
    return Math.max(index, 0);
  }

  function drawText() {
    const text = draft?.id === selected.id ? draft : selected;
    const generated = text === draft || selected.autoStatus === 'draft';
    const pending = selected.autoStatus && !generated;
    const marker = byId('draft-indicator');
    marker.hidden = !generated && !pending;
    marker.textContent = generated ? 'Черновик модели' : 'Материалы собраны автоматически';
    byId('synopsis').textContent = text.synopsis;
    byId('synopsis').hidden = !text.synopsis;
    byId('reading-title').textContent = pending ? 'Материалы к спектаклю' : 'Перед поднятием занавеса';
    const copy = byId('paragraphs');
    copy.replaceChildren();
    depthButton.hidden = Boolean(pending) || text.paragraphs.length < 2;
    if (pending) {
      copy.append(element('p', selected.autoStatus === 'needs_sources'
        ? 'Для подготовки не хватило сведений. ' + (selected.autoReason || '')
        : 'Подготовка ещё не написана. Пока можно прочитать, что о постановке рассказывает сам театр.'));
    } else {
      const profile = readingProfile();
      const first = shortParagraph(text.paragraphs, profile.interests);
      for (const [index, paragraph] of text.paragraphs.entries()) {
        const part = element('p', paragraph);
        part.toggleAttribute('data-extra', index !== first);
        copy.append(part);
        if (!generated) continue;
        const refs = text.evidence?.[index + 1];
        if (!Array.isArray(refs)) continue;
        const links = element('div');
        links.className = 'prep-evidence';
        for (const [i, source] of selected.sources.entries()) {
          if (source.facts.some((_, j) => refs.includes('s' + (i + 1) + 'f' + (j + 1)))) {
            links.append(sourceLink(source));
          }
        }
        if (links.childElementCount) {
          links.toggleAttribute('data-extra', index !== first);
          copy.append(links);
        }
      }
      setReadingDepth(readingOverride ?? (profile.depth !== 'brief'));
    }
    byId('source-panel').open = Boolean(pending);
    byId('restore').hidden = text !== draft;
    byId('restore').textContent = selected.autoStatus ? 'Закрыть загруженный черновик' : 'Вернуть редакционную версию';
  }

  function displayCard() {
    selected = cards.find(card => card.id === location.hash.slice(1)) || cards[0];
    select.value = selected.id;
    document.title = selected.title + ' · ' + selected.venue + ' · Ваш выход';
    byId('prep-title').textContent = selected.title;
    byId('venue').textContent = selected.venue;
    byId('ticketland').href = selected.ticketland.ticketlandUrl;
    const dates = window.programLogic.futureShows([selected], 0);
    const visitId = query.get('show');
    let caption;
    if ((origin === 'program' || origin === 'portrait') && visitId?.startsWith(selected.id + '@')) {
      const visit = dates.find(show => show.id === visitId);
      const label = origin === 'program' ? 'Ваш показ' : 'Показ из подборки';
      caption = visit ? label + ' · ' + moscowDate.format(visit.start) + ' мск' : 'Дата этого показа изменилась в афише.';
    } else {
      caption = dates.filter(show => show.start > Date.now()).slice(0, 2)
        .map(show => moscowDate.format(show.start)).join(' · ');
    }
    byId('show-dates').textContent = caption;
    byId('show-dates').hidden = !caption;
    status.textContent = '';
    fileInput.value = '';
    const frame = byId('photo');
    const image = element('img');
    image.alt = 'Афиша постановки «' + selected.title + '» · ' + selected.venue;
    image.referrerPolicy = 'no-referrer';
    frame.replaceChildren(image);
    image.addEventListener('error', () => {
      if (frame.contains(image)) frame.replaceChildren(element('figcaption', 'Афиша доступна на странице Ticketland'));
    }, { once: true });
    image.src = selected.ticketland.imageUrl;
    byId('sources').replaceChildren(...selected.sources.map((source, i) => {
      const item = element('li');
      item.append(sourceLink(source));
      if (selected.autoStatus === 'sources_only' || selected.autoStatus === 'needs_sources') {
        const refs = Object.values(selected.interestEvidence || {});
        const detail = source.facts.find((_, j) => refs.includes('s' + (i + 1) + 'f' + (j + 1)));
        if (detail) {
          const quote = element('blockquote', shortExcerpt(detail));
          quote.cite = source.url;
          item.append(element('small', 'Выдержка из материала театра'), quote);
        } else {
          const credit = source.facts.find(fact => /^(?:постановка|режисс[её]р)\s*[-–—:]/iu.test(fact) && fact.length <= 110);
          if (credit) item.append(element('p', credit));
        }
      }
      return item;
    }));
    drawText();
  }

  for (const card of cards) select.add(new Option(card.title + ' — ' + card.venue, card.id));
  select.addEventListener('change', () => { location.hash = select.value; });
  window.addEventListener('hashchange', displayCard);
  byId('restore').addEventListener('click', () => {
    draft = null;
    fileInput.value = '';
    drawText();
    status.textContent = selected.autoStatus ? 'Загруженный черновик закрыт.' : 'Показана редакционная версия.';
  });
  fileInput.addEventListener('change', async () => {
    const file = fileInput.files[0];
    const target = selected;
    if (!file) return;
    try {
      if (file.size > 200000) throw Error('Слишком большой файл для одного черновика.');
      const data = JSON.parse(await file.text());
      if (target !== selected || file !== fileInput.files[0]) return;
      if (data?.id !== selected.id) throw Error('Выберите постановку, для которой создан этот черновик.');
      if (data.status === 'needs_sources') throw Error('Модели нужны дополнительные сведения. ' + (typeof data.reason === 'string' ? data.reason : ''));
      const isText = value => typeof value === 'string' && value.trim().length > 0;
      if (data.status !== 'draft' || !isText(data.synopsis) || !Array.isArray(data.paragraphs) ||
          data.paragraphs.length !== 2 || !data.paragraphs.every(isText)) {
        throw Error('Нужен JSON-черновик генератора с синопсисом и двумя абзацами.');
      }
      draft = data;
      drawText();
      status.textContent = 'Черновик открыт для сравнения. Файл читает только этот браузер.';
    } catch (error) {
      if (target === selected && file === fileInput.files[0]) {
        status.textContent = error instanceof SyntaxError ? 'Файл не удалось прочитать как JSON.' : error.message;
      }
    }
  });
  displayCard();
})();
}
