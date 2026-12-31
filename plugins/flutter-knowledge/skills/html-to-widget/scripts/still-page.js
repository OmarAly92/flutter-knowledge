const SETTLES = 700;
const FEW_TEXTS = 4;
const SPLASH_LASTS = 2500;
const LOOKS_EVERY = 250;
const HANDED_DOWN = ['color', 'font', 'letterSpacing', 'textTransform', 'visibility'];
const BARE = { display: 'inline', position: 'static', opacity: '1', backgroundColor: 'rgba(0, 0, 0, 0)', padding: '0px', margin: '0px', borderTopWidth: '0px', textDecorationLine: 'none', verticalAlign: 'baseline' };

function staysHere({ document }) {
  const stay = (event) => {
    const link = event.type === 'submit' ? event.target : event.target.closest?.('a[href]');
    if (link && !/^(#|javascript:)/.test(link.getAttribute('href') ?? '')) event.preventDefault();
  };
  for (const type of ['click', 'submit']) document.addEventListener(type, stay, true);
}

function countsChildren(document) {
  return [...document.styleSheets].some((sheet) => {
    try {
      return [...sheet.cssRules].some(({ cssText }) => /:(?:first|last|nth|only)-|:empty|[\w\])*]\s*[+~]\s*[\w.#[*:]/.test(cssText.split('{')[0]));
    } catch {
      return false;
    }
  });
}

const waited = (page, time) => new Promise((done) => page.setTimeout(done, time));

function hold(animation) {
  try {
    if (Number.isFinite(animation.effect?.getComputedTiming().endTime ?? 0)) return animation.finish();
    animation.pause();
    animation.currentTime = 0;
  } catch {}
  return undefined;
}

async function stillPage(page, wait = 0) {
  const { document } = page;
  await document.fonts.ready;
  if (wait > 0) await waited(page, wait);
  for (let count = 0; count < 5; count += 1) {
    const running = document.getAnimations().filter(({ playState, timeline }) => (playState === 'running' || playState === 'pending') && timeline === document.timeline);
    if (running.length === 0) return;
    running.forEach(hold);
    await waited(page, 20);
  }
}

async function pastTheSplash(page) {
  const shown = () => page.document.body.innerText.split('\n').map((line) => line.trim()).filter(Boolean);
  const first = shown();
  if (first.length > FEW_TEXTS) return null;
  for (let time = 0; time < SPLASH_LASTS; time += LOOKS_EVERY) {
    await waited(page, LOOKS_EVERY);
    if (shown().join() === first.join()) continue;
    await stillPage(page, SETTLES);
    return first;
  }
  return null;
}

function stopTimers(page) {
  for (let id = page.setTimeout(() => {}, 0); id > 0; id -= 1) page.clearTimeout(id);
  for (let id = page.requestAnimationFrame(() => {}); id > 0; id -= 1) page.cancelAnimationFrame(id);
}

function wordsTogether(page) {
  const isCounted = countsChildren(page.document);
  for (const hole of page.document.querySelectorAll('span.sc-interp')) {
    const line = hole.parentElement;
    const [own, around] = [page.getComputedStyle(hole), page.getComputedStyle(line)];
    if (isCounted && [...line.children].some((child) => !child.matches('.sc-interp'))) continue;
    if (/flex|grid/.test(around.display) || HANDED_DOWN.some((name) => own[name] !== around[name]) || Object.entries(BARE).some(([name, value]) => own[name] !== value)) continue;
    hole.replaceWith(...hole.childNodes);
    line.normalize();
  }
}

async function readied(page, run) {
  staysHere(page);
  const plain = page.document.createElement('style');
  plain.textContent = '*,*::before,*::after{scroll-behavior:auto!important}';
  page.document.head.append(plain);
  await stillPage(page, SETTLES);
  const splash = await pastTheSplash(page);
  if (run) {
    await page.eval(`(async () => { ${run} })()`);
    await stillPage(page, SETTLES);
  }
  stopTimers(page);
  page.boardIsRead = true;
  wordsTogether(page);
  return splash;
}
