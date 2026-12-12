// Captura la app en viewport movil real (Playwright).
const { chromium } = require('playwright');

const URL = process.env.SHOT_URL || 'http://localhost:4181/_preview.html';
const OUT = process.env.SHOT_OUT || 'mobile.png';
const WIDTH = Number(process.env.SHOT_W || 390);
const HEIGHT = Number(process.env.SHOT_H || 844);
const CLICK = process.env.SHOT_CLICK || '';

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    viewport: { width: WIDTH, height: HEIGHT },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
  });
  const page = await ctx.newPage();
  await page.goto(URL, { waitUntil: 'networkidle' });
  await page.waitForTimeout(2500);
  if (CLICK) {
    await page.click(CLICK);
    await page.waitForTimeout(600);
  }
  await page.screenshot({ path: OUT, fullPage: false });
  const sizes = await page.evaluate(() => ({
    inner: window.innerWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  console.log(JSON.stringify(sizes));
  await browser.close();
})();
