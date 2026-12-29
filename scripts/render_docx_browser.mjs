import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require('C:/Users/Administrator/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');

const [inputArg, outputArg] = process.argv.slice(2);
if (!inputArg || !outputArg) {
  throw new Error('Usage: render_docx_browser.mjs <input.docx> <output-dir>');
}
const inputPath = path.resolve(inputArg);
const outputDir = path.resolve(outputArg);
fs.mkdirSync(outputDir, { recursive: true });

const docxBase64 = fs.readFileSync(inputPath).toString('base64');
const toolRoot = path.resolve('artifacts/tools/docx-preview/node_modules');
const jszipUrl = pathToFileURL(path.join(toolRoot, 'jszip/dist/jszip.min.js')).href;
const previewUrl = pathToFileURL(path.join(toolRoot, 'docx-preview/dist/docx-preview.min.js')).href;
const htmlPath = path.join(outputDir, 'preview.html');
const html = `<!doctype html>
<meta charset="utf-8">
<style>
html,body{margin:0;background:#777;font-family:Arial,sans-serif}
#container{padding:24px 0;min-height:100vh}
.docx-wrapper{background:#777!important;padding:0!important}
.docx-wrapper>section.docx{margin:0 auto 24px!important;box-shadow:0 2px 16px rgba(0,0,0,.38)!important}
</style>
<div id="container"></div>
<script src="${jszipUrl}"></script>
<script src="${previewUrl}"></script>
<script>
const binary=atob('${docxBase64}');
const bytes=new Uint8Array(binary.length);
for(let i=0;i<binary.length;i++) bytes[i]=binary.charCodeAt(i);
window.renderDone=docx.renderAsync(bytes.buffer, document.getElementById('container'), null, {
  inWrapper:true, breakPages:true, ignoreLastRenderedPageBreak:false,
  renderHeaders:true, renderFooters:true, renderFootnotes:true, useBase64URL:true
}).then(()=>true).catch(error=>{document.body.dataset.error=String(error); throw error;});
</script>`;
fs.writeFileSync(htmlPath, html, 'utf8');

const browser = await chromium.launch({
  headless: true,
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
});
const page = await browser.newPage({ viewport: { width: 1500, height: 1200 }, deviceScaleFactor: 1.4 });
await page.goto(pathToFileURL(htmlPath).href, { waitUntil: 'load' });
await page.evaluate(() => window.renderDone);
const pages = page.locator('.docx-wrapper > section.docx');
const count = await pages.count();
const metrics = [];
for (let index = 0; index < count; index++) {
  const element = pages.nth(index);
  const metric = await element.evaluate(node => ({
    width: node.getBoundingClientRect().width,
    height: node.getBoundingClientRect().height,
    scrollWidth: node.scrollWidth,
    scrollHeight: node.scrollHeight,
    textLength: (node.innerText || '').length,
  }));
  metric.page = index + 1;
  metrics.push(metric);
  await element.screenshot({ path: path.join(outputDir, `page-${index + 1}.png`) });
}
await page.screenshot({ path: path.join(outputDir, 'full-document.png'), fullPage: true });
await browser.close();
fs.writeFileSync(path.join(outputDir, 'render-metrics.json'), JSON.stringify({ inputPath, pageCount: count, metrics }, null, 2));
process.stdout.write(JSON.stringify({ inputPath, outputDir, pageCount: count, metrics }));
