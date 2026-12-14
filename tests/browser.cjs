// npm ci; npx playwright install chromium; start the fictional local preview.
// GUIDE_TEST_URL and CHROME_PATH can override the URL and browser executable.
const {chromium}=require("@playwright/test");
const AxeBuilder=require("@axe-core/playwright").default;
const fs=require("node:fs");
const path=require("node:path");
const base=process.env.GUIDE_TEST_URL||"http://127.0.0.1:8787";
const out=path.resolve(__dirname,"../work");
(async()=>{
 fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined,headless:true});
 const results=[];
 for(const [width,colour] of [[1280,"light"],[320,"light"],[420,"dark"]]){
  const context=await browser.newContext({viewport:{width,height:900},colorScheme:colour});
  const page=await context.newPage();
  await page.goto(base+"/?platform=freeview&platform=sky&range=available");
  await page.getByRole("heading",{name:/programmes found/}).waitFor();
  const audit=await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21aa","wcag22aa"]).analyze();
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
  await page.keyboard.press("Tab");
  if(await page.evaluate(()=>document.activeElement?.textContent)!=="Skip to main content")throw Error("Skip link not first in tab order");
  results.push({width,colour,violations:audit.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.length})),horizontalOverflow:overflow});
  await page.getByRole("button",{name:"Audio-described films this week"}).click();
  await page.getByRole("heading",{name:/programmes? found/}).waitFor();
  if(!await page.getByRole("checkbox",{name:"Audio description",exact:true}).isChecked())throw Error("AD preset not applied");
  if(await page.getByRole("combobox",{name:"Programme type"}).inputValue()!=="film")throw Error("Film preset not applied");
  await page.getByRole("combobox",{name:"TV region"}).selectOption("wales");
  await page.getByRole("button",{name:"Show programmes",exact:true}).click();
  if(!await page.getByText("Wales ·").count())throw Error("Region change did not persist");
  await page.screenshot({path:path.join(out,"preview-"+width+".png"),fullPage:true});
  await page.evaluate(()=>navigator.serviceWorker.ready);
  await context.setOffline(true);
  await page.goto(base+"/?offline-check=1");
  await page.getByRole("heading",{name:"You’re offline",exact:true}).waitFor();
  results.push({width,offlineFallback:true});
  await context.close();
 }
 const context=await browser.newContext({javaScriptEnabled:false});
 const page=await context.newPage();
 await page.goto(base+"/?platform=freeview&kind=film&ad=1&range=week");
 await page.getByRole("heading",{name:/programmes? found/}).waitFor();
 if(!await page.getByRole("checkbox",{name:"Audio description",exact:true}).isChecked())throw Error("Non-JS filter failed");
 results.push({javascriptDisabled:true,filtersWork:true});
 await context.close();await browser.close();
 fs.writeFileSync(path.join(out,"browser-results.json"),JSON.stringify(results,null,2));
 console.log(JSON.stringify(results,null,2));
 if(results.some(r=>r.violations?.length||r.horizontalOverflow))process.exitCode=1;
})().catch(error=>{console.error(error);process.exitCode=1;});
