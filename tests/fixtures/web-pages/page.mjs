import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const [chrome, folder, html, walks] = process.argv.slice(2);
const { chromium } = createRequire(import.meta.url)('playwright');
const { WebPages } = await import(pathToFileURL(`${folder}/app-web.mjs`));
const { screenLines } = await import(pathToFileURL(`${folder}/app-screen.mjs`));

const read = (literal) => JSON.parse(literal.replaceAll('\\$', '$'));
const view = () => ({ kind: 'native view', text: 'plugins.flutter.io/webview', marks: [], x: '200', y: '400', place: '', value: '', id: '7', index: 0 });
const screen = () => ({ items: [view()], further: '', behind: 0, natives: [[0, 100, 400, 900]], width: 400, height: 1000 });

const browser = await chromium.launch({ executablePath: chrome, headless: true });
try {
  const answers = {};
  for (const [walk, steps] of Object.entries(JSON.parse(walks))) {
    const page = await browser.newPage({ viewport: { width: 400, height: 900 } });
    await page.route('https://bank.example.invalid/**', (route) => route.fulfill({ contentType: 'text/html', body: '<button>Confirm</button>' }));
    await page.goto(pathToFileURL(html).href);
    const live = {
      awaited: async (app, { page: { source } }, expression) => {
        const [, act] = /^page\(7(?:, (".*"))?\)$/s.exec(expression);
        return `${await page.evaluate(read(act ?? /act \?\? (".*");\n {2}final done/s.exec(source)[1]))}`;
      },
    };
    const pages = new WebPages(live, {});
    let shown = await pages.into(screen());
    const answered = [];
    for (const [step, name, text] of steps) {
      const item = shown.items.find((one) => one.text === name);
      if (step === 'list') answered.push(screenLines((shown = await pages.into(screen()))));
      else if (step === 'place') answered.push([item.x, item.y, item.place]);
      else if (step === 'forget') await page.evaluate(() => document.querySelector('#close').remove());
      else answered.push(await (step === 'submit' ? pages.submit(shown) : step === 'scroll' ? pages.scroll(shown, name) : pages[step](item, text)));
    }
    answers[walk] = answered;
    await page.close();
  }
  process.stdout.write(JSON.stringify(answers));
} finally {
  await browser.close();
}
