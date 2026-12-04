import assert from "node:assert/strict";
import { mkdir, readdir, readFile, stat, writeFile } from "node:fs/promises";
import { gzipSync } from "node:zlib";
import { chromium } from "playwright";
import { fixture } from "./annotations.js";

const base = process.env.SPIKE_URL ?? "http://127.0.0.1:4173";
const output = process.env.SPIKE_EVIDENCE ?? ".evidence-local";
await mkdir(output, { recursive: true });
const browser = await chromium.launch(process.env.SPIKE_CHROME ? { channel: "chrome" } : {});
const metrics = { chromium: browser.version(), runs: {}, css: {} };
const errors = [];

async function setup(query) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, locale: "ko-KR" });
  page.setDefaultTimeout(6000);
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (["http:", "https:"].includes(url.protocol) && url.origin !== new URL(base).origin) {
      errors.push(`External request: ${url.href}`);
    }
  });
  page.on("requestfailed", (request) => errors.push(request.url()));
  page.on("response", (response) => {
    if (response.status() >= 400) errors.push(`${response.status()} ${response.url()}`);
  });
  const start = performance.now();
  await page.goto(base + query);
  const editor = query.includes("direct") ? page : page.frameLocator("iframe");
  const image = editor.locator("#label-editor img, .editor img").first();
  await image.waitFor({ state: "attached" });
  await image.evaluate((element) => element.decode());
  await editor.getByText("Regions", { exact: true }).first().waitFor();
  await editor.locator("canvas").first().waitFor();
  const imageReadyMs = Math.round(performance.now() - start);
  return { page, editor, image, imageReadyMs };
}

async function run(width, height, query) {
  const { page, editor, image, imageReadyMs } = await setup(query);
  assert.deepEqual(await image.evaluate((i) => [i.naturalWidth, i.naturalHeight]), [width, height]);
  const box = await editor.locator("canvas").first().boundingBox();
  const point = (x, y) => [box.x + box.width * x, box.y + box.height * y];
  const click = async (x, y) => page.mouse.click(...point(x, y));
  async function drag(x, y, toX, toY) {
    await page.mouse.move(...point(x, y));
    await page.mouse.down();
    await page.mouse.move(...point(toX, toY), { steps: 12 });
    await page.mouse.up();
  }
  const find = (pixels, id) => pixels.regions.find((region) => region.id === id);
  const take = async () => {
    // Set up the listener before clicking so a warm export cannot race it.
    await page.evaluate(() => {
      window.exportReceived = new Promise((resolve) => {
        function receive(event) {
          if (!["editor-result", "editor-error"].includes(event.data?.kind)) return;
          clearTimeout(timeout);
          window.removeEventListener("message", receive);
          resolve(event.data.error ?? null);
        }
        const timeout = setTimeout(() => {
          window.removeEventListener("message", receive);
          resolve("No editor export received");
        }, 5000);
        window.addEventListener("message", receive);
      });
    });
    await page.getByRole("button", { name: "JSON 읽기" }).click();
    assert.equal(await page.evaluate(() => window.exportReceived), null);
    const downloads = [];
    for (const name of ["픽셀 JSON 다운로드", "Label Studio JSON 다운로드"]) {
      const [download] = await Promise.all([
        page.waitForEvent("download"),
        page.getByRole("button", { name }).click(),
      ]);
      downloads.push(JSON.parse(await readFile(await download.path(), "utf8")));
    }
    await page.evaluate(() => window.scrollTo(0, 0));
    return downloads;
  };

  const [before] = await take();
  const expected = fixture(width, height);
  for (const id of ["seed-box", "seed-poly"]) {
    assert.deepEqual(find(before, id), find(expected, id));
  }
  assert.deepEqual(find(before, "seed-mask").rle, find(expected, "seed-mask").rle);
  await editor.getByRole("button", { name: "move-tool" }).click();
  await drag(0.23, 0.31, 0.28, 0.35);
  if (width === 1200) {
    // Update selection by clicking the image after the host download stole focus.
    await page.keyboard.press("ControlOrMeta+z");
    const [undone] = await take();
    assert.deepEqual(find(undone, "seed-box"), find(before, "seed-box"));
    await editor.getByRole("button", { name: "move-tool" }).click();
    await page.keyboard.press("ControlOrMeta+Shift+z");
  }
  await editor.getByText("다각형 결함", { exact: true }).last().click();
  await drag(0.47, 0.23, 0.445, 0.20);
  await editor.getByText("마스크 결함", { exact: true }).last().click();
  await editor.getByRole("button", { name: "brush-tool" }).click();
  await drag(0.615, 0.681, 0.68, 0.71);
  const startedExport = performance.now();
  const [after, raw] = await take();
  const exportAndDownloadMs = Math.round(performance.now() - startedExport);
  assert.equal(after.regions.length, 3, "Keep the three existing region IDs");
  assert.ok(find(after, "seed-box").x > find(before, "seed-box").x + width * 0.035);
  assert.ok(find(after, "seed-poly").points[0][0] < find(before, "seed-poly").points[0][0] - width * 0.01);
  if (width === 1200) {
    assert.deepEqual(find(after, "seed-poly").points.slice(1), find(before, "seed-poly").points.slice(1),
      "Dragging the vertex preserves the two other polygon points");
  }
  assert.ok(find(after, "seed-mask").nonzeroAlphaPixels > find(before, "seed-mask").nonzeroAlphaPixels);
  await writeFile(`${output}/pixels-${width}.json`, JSON.stringify(after, null, 2) + "\n");
  await writeFile(`${output}/label-studio-${width}.json`, JSON.stringify(raw, null, 2) + "\n");
  await page.screenshot({ path: `${output}/editor-${width}.png` });
  metrics.runs[width] = { imageReadyMs, exportAndDownloadMs, source: [width, height],
    rendered: [box.width, box.height], beforeMask: { ...find(before, "seed-mask"), rle: undefined },
    afterMask: { ...find(after, "seed-mask"), rle: undefined } };
  await editor.getByRole("button", { name: "move-tool" }).click();
  await click(0.79, 0.18);
  await page.keyboard.press("Escape");
  await page.keyboard.press("1");
  await drag(0.75, 0.18, 0.83, 0.28);
  const [created] = await take();
  assert.equal(created.regions.length, 4, "1 selects the rectangle label for drawing");
  await editor.getByRole("button", { name: "move-tool" }).click();
  await click(0.79, 0.23);
  await page.keyboard.press("Backspace");
  const [deleted] = await take();
  assert.equal(deleted.regions.length, 3, "Backspace deletes the selected rectangle");
  await editor.getByRole("button", { name: "move-tool" }).click();
  await page.keyboard.press("Shift+2");
  const zoomed = await editor.locator("canvas").first().boundingBox();
  assert.ok(zoomed.width > box.width, "Shift+2 switches the canvas to the actual-size view");
  await page.keyboard.press("Shift+1");
  assert.equal((await editor.locator("canvas").first().boundingBox()).width, box.width,
    "Shift+1 returns to fit");
  const [afterZoom] = await take();
  assert.deepEqual(afterZoom, deleted, "Zoom does not alter stored coordinates or RLE");
  metrics.runs[width].actualSizeCanvasViewport = [zoomed.width, zoomed.height];
  await page.close();
}

try {
  await run(1200, 900, "/");
  await run(4000, 3000, "/?large");
  for (const query of ["/", "/?direct"]) {
    const { page, editor } = await setup(query);
    metrics.css[query] = {
      hostBackground: await page.locator("body").evaluate((el) => getComputedStyle(el).backgroundColor),
      editorButtonFont: await editor.getByRole("button", { name: "move-tool" })
        .evaluate((el) => getComputedStyle(el).fontFamily),
      language: await editor.locator("html").getAttribute("lang"),
      englishRegions: await editor.getByText("Regions", { exact: true }).count(),
    };
    await page.close();
  }
  assert.notEqual(metrics.css["/"].hostBackground, metrics.css["/?direct"].hostBackground);
  assert.match(metrics.css["/?direct"].editorButtonFont, /Georgia/);
  assert.doesNotMatch(metrics.css["/"].editorButtonFont, /Georgia/);
  assert.deepEqual(errors, []);
  const directory = "dist/label-studio";
  metrics.standalone = { bundles: {}, otherAssets: {}, distributionBytes: 0 };
  for (const file of await readdir(directory, { recursive: true })) {
    const path = `${directory}/${file}`;
    const info = await stat(path);
    if (!info.isFile()) continue;
    metrics.standalone.distributionBytes += info.size;
    if (/\.(js|css)$/.test(file)) {
      const data = await readFile(path);
      metrics.standalone.bundles[file] = { bytes: data.length, gzipBytes: gzipSync(data).length };
    } else {
      const extension = file.split(".").at(-1);
      metrics.standalone.otherAssets[extension] = (metrics.standalone.otherAssets[extension] ?? 0) + info.size;
    }
  }
  await writeFile(`${output}/measurements.json`, JSON.stringify(metrics, null, 2) + "\n");
  console.log(JSON.stringify(metrics, null, 2));
} finally {
  await browser.close();
}
