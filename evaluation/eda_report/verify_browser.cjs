// Optional, offline end-to-end check using an already-installed Playwright browser.
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

async function main() {
  const report = path.resolve(__dirname, "../../local/eda-report/report.html");
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "intro-eda-browser-"));
  let browser;
  try {
    const isolated = path.join(temp, "report.html");
    await fs.copyFile(report, isolated);
    browser = await chromium.launch({
      headless: true,
      executablePath: process.env.EDA_CHROMIUM_PATH || undefined,
      args: ["--disable-background-networking", "--disable-component-update"],
    });
    const context = await browser.newContext({
      offline: true,
      viewport: { width: 1440, height: 960 },
      serviceWorkers: "block",
    });
    const page = await context.newPage();
    const errors = [];
    const external = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", req => {
      if (/^https?:/.test(req.url())) external.push(req.url());
    });
    await page.goto(pathToFileURL(isolated).href, { waitUntil: "load" });
    const figs = page.locator("figure > svg");
    assert.equal(await figs.count(), 15);
    assert.equal(await page.locator("h2[id^=m]").count(), 7);
    assert.match(await page.locator("#found").innerText(), /320 \/ 320/);
    const clipped = await figs.evaluateAll(roots => roots.flatMap(root => {
      const r = root.getBoundingClientRect();
      return [...root.querySelectorAll("text")].filter(t => {
        const b = t.getBoundingClientRect();
        return b.left < r.left - 2 || b.right > r.right + 2 || b.top < r.top - 2 || b.bottom > r.bottom + 2;
      }).map(t => root.parentElement.id + " " + t.textContent);
    }));
    assert.deepEqual(clipped, [], "Figure text clipped");
    await page.getByRole("link", {name: /逐篇索引与复现/}).click();
    await page.locator('[data-filter="corpus"]').selectOption("screen");
    await page.locator('[data-filter="tier"]').selectOption("Oral");
    assert.equal(await page.locator("#paperlist tbody tr:visible").count(), 22);
    const indexed = page.locator('#paperlist tbody tr:visible:not([data-cluster="缺测"])').first();
    await page.locator("#search").fill(await indexed.getAttribute("data-id"));
    assert.match(await page.locator("#found").innerText(), /1 \/ 320/);
    await page.getByRole("link", {name: "在聚类图中查看所选论文"}).click();
    assert.equal(await page.locator('#fig-3A g[data-paper]:not([data-paper=""]):not(.filtered-out)').count(), 2);
    await page.locator('#fig-3A button').click();
    await page.locator("#scale").selectOption("2");
    assert.equal(await page.locator("dialog").isVisible(), true);
    assert.match(await page.locator("#canvas").getAttribute("style"), /200%/);
    await page.keyboard.press("Escape");
    assert.equal(await page.locator("dialog").isVisible(), false);
    await page.locator("#reset").click();
    assert.equal(await page.locator("#paperlist tbody tr:visible").count(), 320);
    await page.locator('[data-filter="carrier"]').selectOption("pdf_extracted_txt");
    await page.locator('[data-filter="type"]').selectOption("resource");
    assert.equal(await page.locator("#paperlist tbody tr:visible").count(), 5);
    await page.locator('[data-filter="cluster"]').selectOption("缺测");
    assert.equal(await page.locator("#paperlist tbody tr:visible").count(), 0);
    await page.locator("#reset").click();
    await page.getByRole("link", {name: /逐篇还原错例/}).click();
    const detail = page.locator("details").filter({has: page.locator("summary", {hasText: "逐轮四维保留意见"})}).first();
    await detail.locator("summary").click();
    assert.equal(await detail.locator("tbody tr:visible").count(), 12);
    await detail.locator("summary").click();
    if (process.env.EDA_PREVIEW_DIR) {
      for (const key of ["2A","3A","4B-all"]) {
        await page.locator("#fig-"+key+" > svg").screenshot({path: path.join(process.env.EDA_PREVIEW_DIR, key+".png")});
      }
    }
    await page.setViewportSize({width: 390, height: 844});
    await page.getByRole("link", {name: /逐篇索引与复现/}).click();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth+1), "Mobile page overflow");
    await page.locator("#fig-2A button").click();
    assert.equal(await page.locator("dialog svg").count(),1);
    await page.locator("#closezoom").click();
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    console.log("独立 HTML 离线通过 · 15 SVG · 7 模块 · 筛选与点图联动 · 图表放大 · 案例展开 · 移动端 · 外部请求 0");
  } finally {
    try {
      if (browser) await browser.close();
    } finally {
      await fs.rm(temp, {recursive: true, force: true});
    }
  }
}
main().catch(error => {console.error(error);process.exitCode=1;});
