async function smallPhone(page, frame, run, small, larger) {
  const { document } = page;
  await readied(page, run);
  const full = { width: page.innerWidth, height: page.innerHeight };
  const styleOf = (element) => page.getComputedStyle(element);
  const settled = () => stillPage(page, 300);
  const clean = (text) => text.replace(/\s+/g, ' ').trim();
  const near = (one, other, by = 1) => Math.abs(one - other) <= by;
  const SHORT = 12;

  const isIcon = (element) => /\b(icons?|symbols?)\b/i.test(styleOf(element).fontFamily.split(',')[0]);
  const own = (element) => (isIcon(element) ? [] : [...element.childNodes].filter((child) => child.nodeType === 3 && child.data.trim()));
  const isShown = (element) => {
    const style = styleOf(element);
    return style.visibility !== 'hidden' && element.getClientRects().length > 0 && Number(style.opacity) > 0;
  };
  const written = [...document.body.querySelectorAll('*')].filter((element) => own(element).length > 0 && !element.closest('script, style, noscript, svg, template') && isShown(element));
  const isShortened = (element) => {
    const style = styleOf(element);
    return (style.textOverflow !== 'clip' || style.webkitLineClamp !== 'none') && style.overflow !== 'visible';
  };
  const rectsOf = (element) => {
    const edges = [element, ...above(element)].find(isShortened)?.getBoundingClientRect();
    return own(element).flatMap((node) => {
      const range = document.createRange();
      range.selectNodeContents(node);
      return [...range.getClientRects()].map(({ left, right, top, bottom }) => (edges ? { left: Math.max(left, edges.left), right: Math.min(right, edges.right), top, bottom } : { left, right, top, bottom }))
        .filter(({ left, right, top, bottom }) => right > left && bottom > top && (!edges || ((top + bottom) / 2 > edges.top && (top + bottom) / 2 < edges.bottom)));
    });
  };
  const linesOf = (rects) => rects.map(({ top, bottom }) => (top + bottom) / 2).sort((one, two) => one - two).filter((middle, index, all) => index === 0 || middle > all[index - 1] + 3).length;
  const above = (element) => {
    const found = [];
    for (let at = element.parentElement; at; at = at.parentElement) found.push(at);
    return found;
  };
  const isPainted = (style) => !/^rgba\(\d+, \d+, \d+, 0\)$/.test(style.backgroundColor) || style.backgroundImage !== 'none' || style.boxShadow !== 'none' || parseFloat(style.borderTopWidth) > 0;
  const wordsIn = (element) => [...element.childNodes].map((child) => {
    if (child.nodeType === 3) return child.data;
    if (child.nodeType !== 1 || /^(script|style|template|svg)$/i.test(child.tagName) || isIcon(child)) return '';
    return styleOf(child).display === 'inline' ? wordsIn(child) : ` ${wordsIn(child)} `;
  }).join('');
  const textOf = (element) => {
    const text = clean(wordsIn(element));
    return text.length > 40 ? `${text.slice(0, 39).trimEnd()}…` : text;
  };
  const nameOf = (element) => element && (textOf(element) || clean(element.closest('[aria-label]')?.getAttribute('aria-label') ?? element.closest('[title]')?.getAttribute('title') ?? ''));

  const scrollers = (element) => above(element).filter((one) => {
    const style = styleOf(one);
    if (one === document.scrollingElement) return !/hidden|clip/.test(`${style.overflowY} ${styleOf(document.body).overflowY}`) && one.scrollHeight > one.clientHeight;
    return /auto|scroll/.test(`${style.overflowX} ${style.overflowY}`) && (one.scrollHeight > one.clientHeight || one.scrollWidth > one.clientWidth);
  });
  const bring = (element, rect) => {
    for (const one of scrollers(element)) {
      const box = one === document.scrollingElement ? { left: 0, top: 0, width: page.innerWidth, height: page.innerHeight } : one.getBoundingClientRect();
      const now = rect();
      one.scrollTop += (now.top + now.bottom) / 2 - box.top - box.height / 2;
      one.scrollLeft += (now.left + now.right) / 2 - box.left - box.width / 2;
    }
  };
  const clipOf = (element) => above(element).reduce((clip, one) => {
    if (one === document.body || one === document.documentElement || styleOf(one).overflow === 'visible') return clip;
    const box = one.getBoundingClientRect();
    return { left: Math.max(clip.left, box.left), top: Math.max(clip.top, box.top), right: Math.min(clip.right, box.right), bottom: Math.min(clip.bottom, box.bottom) };
  }, { left: 0, top: 0, right: page.innerWidth, bottom: page.innerHeight });
  const hiddenBy = (element, rects) => {
    const clip = clipOf(element);
    for (const { left, right, top, bottom } of rects) {
      const middle = (top + bottom) / 2;
      for (const x of [left + 2, (left + right) / 2, right - 2]) {
        if (x < clip.left || x > clip.right || middle < clip.top || middle > clip.bottom) return { cut: true };
        const hit = document.elementFromPoint(x, middle);
        if (hit && hit !== element && !element.contains(hit) && !hit.contains(element)) return { by: hit };
      }
    }
    return null;
  };
  const problemOf = (element) => {
    const rects = rectsOf(element);
    if (rects.length === 0) return null;
    let hidden = hiddenBy(element, rects);
    if (hidden) {
      const before = above(element).map((one) => [one, one.scrollTop, one.scrollLeft]);
      const states = rects.map((_, index) => {
        bring(element, () => rectsOf(element)[index] ?? rectsOf(element)[0]);
        return hiddenBy(element, [rectsOf(element)[index] ?? rectsOf(element)[0]]);
      });
      hidden = states.find(Boolean) ?? null;
      before.forEach(([one, top, left]) => Object.assign(one, { scrollTop: top, scrollLeft: left }));
    }
    if (hidden) {
      let layer = hidden.by;
      while (layer?.parentElement && !layer.parentElement.contains(element)) layer = layer.parentElement;
      return hidden.by ? { kind: 'under', other: nameOf(hidden.by) || nameOf(layer) } : { kind: 'cut' };
    }
    const box = [element, ...above(element)].find((one) => one !== document.body && one !== document.documentElement && isPainted(styleOf(one)));
    if (box && !/auto|scroll/.test(styleOf(box).overflow)) {
      const edges = box.getBoundingClientRect();
      const [left, right, top, bottom] = [Math.min(...rects.map((one) => one.left)), Math.max(...rects.map((one) => one.right)), Math.min(...rects.map((one) => one.top)), Math.max(...rects.map((one) => one.bottom))];
      const past = Math.max(edges.left - left, right - edges.right);
      if (past > 1 || Math.max(edges.top - top, bottom - edges.bottom) > 3) return { kind: 'out' };
    }
    const text = clean(element.textContent);
    return text.length <= SHORT && linesOf(rects) > 1 && !above(element).some((one) => written.includes(one)) ? { kind: 'broken' } : null;
  };

  const sort = (problem) => (problem && /under|cut/.test(problem.kind) ? 'hidden' : problem?.kind);
  const before = new Map(written.map((element) => [element, sort(problemOf(element))]));
  const spans = [...document.body.querySelectorAll('*')].filter((element) => !element.closest('svg') || element.tagName.toLowerCase() === 'svg').map((element) => [element, element.getBoundingClientRect()]);
  frame.style.width = `${small.width}px`;
  frame.style.height = `${small.height}px`;
  await settled();
  for (const [element, was] of spans) {
    for (const [side, start, end] of [['width', 'left', 'right'], ['height', 'top', 'bottom']]) {
      const less = full[side] - small[side];
      const now = element.getBoundingClientRect();
      const reaches = side === 'width' ? was.width > full.width * 0.6 : near(was.bottom, full.height) && was.height > full.height * 0.5;
      if (reaches && near(now[side], was[side], 0.5) && (now[end] > small[side] + 0.5 || now[start] < -0.5) && was[side] > less) {
        const isLeast = parseFloat(styleOf(element)[side === 'width' ? 'minWidth' : 'minHeight']) >= was[side] - 0.5;
        element.style.setProperty('box-sizing', 'border-box', 'important');
        element.style.setProperty(`min-${side}`, isLeast ? `${was[side] - less}px` : '0', 'important');
        if (!isLeast) element.style.setProperty(side, `${was[side] - less}px`, 'important');
      }
    }
  }
  const sizes = [...written, ...document.body.querySelectorAll('input, textarea, select')].map((element) => [element, parseFloat(styleOf(element).fontSize), parseFloat(styleOf(element).lineHeight)]);
  for (const [element, size, line] of sizes) {
    element.style.setProperty('font-size', `${size * larger}px`, 'important');
    if (line) element.style.setProperty('line-height', `${line * larger}px`, 'important');
  }
  await settled();
  const found = [];
  const kinds = new Map();
  for (const element of written) {
    const problem = problemOf(element);
    if (!problem || sort(problem) === before.get(element) || above(element).some((one) => kinds.get(one) === problem.kind)) continue;
    kinds.set(element, problem.kind);
    found.push({ ...problem, text: textOf(element) });
    element.style.outline = '1.5px solid #ff2d55';
  }
  const first = written.findIndex((element) => kinds.get(element) === 'cut');
  const isToTheEnd = first >= 0 && written.slice(first).every((element) => [element, ...above(element)].some((one) => kinds.get(one) === 'cut'));
  return found.map((one) => (one.kind === 'cut' ? { ...one, isToTheEnd } : one));
}
