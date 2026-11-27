/* Optional release QA runner. Playwright and Chromium/Edge are test-only. */
const {chromium}=require(process.env.BB_PLAYWRIGHT||"playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {spawn}=require("node:child_process");

async function waitUntil(fn, timeoutMs=15000) {
  for(const deadline=Date.now()+timeoutMs;Date.now()<deadline;){
    const result=await fn();
    if(result) return result;
    await new Promise(resolve=>setTimeout(resolve,150));
  }
  throw Error("Timed out waiting for test state.");
}
async function run(){
  const work=fs.mkdtempSync(path.join(process.cwd(),"browser-qa-"));
  const data=path.join(work,"Local data é");
  const ready=path.join(work,"ready.txt");
  const launcher=spawn(process.env.BB_PYTHON||"py",["-3","app.py","--data-root",data,"--port","0","--no-browser","--ready-file",ready],
    {windowsHide:true,stdio:["ignore","pipe","pipe"]});
  let details="";
  launcher.stderr.on("data",data=>{details+=data.toString()});
  let browser;
  try{
    const origin=await waitUntil(()=>fs.existsSync(ready)&&fs.readFileSync(ready,"utf8"));
    browser=await chromium.launch({executablePath:process.env.BB_BROWSER || undefined,headless:true,
      args:["--disable-gpu","--no-sandbox"]});
    const page=await browser.newPage({viewport:{width:1440,height:950},reducedMotion:"reduce"});
    const errors=[],outbound=[];
    page.on("pageerror",error=>errors.push(error.message));
    page.on("request",request=>{if(!request.url().startsWith(origin))outbound.push(request.url());});
    await page.goto(origin);
    await page.getByRole("heading",{name:"Command center"}).waitFor();
    const panels=await page.locator(".grid").first().locator(".panel").all();
    const first=await panels[0].boundingBox(),second=await panels[1].boundingBox();
    assert.equal(first.y,second.y);assert.ok(Math.abs(first.width-second.width)<3);
    await page.keyboard.press("Tab");
    assert.ok(await page.evaluate(()=>document.activeElement.matches(".skip")||Boolean(document.activeElement.closest("button,a,input,select"))));
    await page.getByRole("button",{name:"Clock in",exact:true}).click();
    await page.getByRole("button",{name:"Start break",exact:true}).click();
    await page.getByRole("button",{name:"End break / resume",exact:true}).waitFor();
    await page.reload();
    await page.getByRole("button",{name:"End break / resume",exact:true}).click();
    await page.getByRole("button",{name:"Clock out",exact:true}).click();
    await page.getByRole("button",{name:"Clock in",exact:true}).waitFor();
    await page.getByRole("button",{name:"Areas & projects",exact:true}).click();
    await page.getByRole("button",{name:"New project",exact:true}).click();
    await page.getByLabel("Title",{exact:true}).fill("Synthetic browser project");
    await page.getByRole("button",{name:"Save",exact:true}).click();
    await page.getByRole("heading",{name:"Synthetic browser project"}).waitFor();
    await page.getByRole("button",{name:"Open context",exact:true}).click();
    await page.getByRole("button",{name:"Context Vault",exact:true}).click();
    await page.getByRole("button",{name:"Import text or Markdown",exact:true}).click();
    await page.locator("input[type=file]").setInputFiles({name:"evidence.md",mimeType:"text/markdown",buffer:Buffer.from("Synthetic evidence")});
    await page.getByRole("button",{name:"Import file",exact:true}).click();
    await page.getByRole("heading",{name:"evidence.md"}).waitFor();
    await page.getByRole("button",{name:"Use in chat",exact:true}).click();
    await page.getByLabel("Message",{exact:true}).fill("Synthetic draft");
    await page.getByRole("button",{name:"Expand",exact:true}).click();
    assert.ok(await page.locator("#chat").evaluate(n=>n.classList.contains("expanded")));
    await page.getByRole("button",{name:"Close",exact:true}).click();
    await page.getByRole("button",{name:"Documents & notes",exact:true}).click();
    await page.getByRole("button",{name:"Nebula Chat",exact:true}).click();
    assert.equal(await page.getByLabel("Message",{exact:true}).inputValue(),"Synthetic draft");
    await page.getByRole("button",{name:"Close",exact:true}).click();
    await page.getByRole("button",{name:"Knowledge",exact:true}).click();
    await page.getByRole("heading",{name:"Navigator guides",exact:true}).waitFor();
    const print=page.waitForEvent("download");
    await page.getByRole("button",{name:"Printable session",exact:true}).first().click();
    assert.equal((await print).suggestedFilename(),"Compendium-session.html");
    const index=page.waitForEvent("download");
    await page.getByRole("button",{name:"Printable index",exact:true}).click();
    assert.equal((await index).suggestedFilename(),"Compendium-index.html");
    await page.setViewportSize({width:390,height:844});
    await page.getByRole("button",{name:"Navigation",exact:true}).click();
    await page.getByRole("button",{name:"Command center",exact:true}).click();
    const mobile=await page.locator(".grid").first().locator(".panel").all();
    assert.ok((await mobile[1].boundingBox()).y>(await mobile[0].boundingBox()).y);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
    assert.deepEqual(outbound,[]);assert.deepEqual(errors,[]);
    console.log("Browser passed: desktop split; phone stack; keyboard focus; durable break; create project; Vault import; chat expand/draft; print session/index; zero external requests and page errors.");
  }finally{
    if(browser)await browser.close();
    launcher.kill();
    await new Promise(resolve=>launcher.once("close",resolve));
    if(details)console.error(details);
  }
}
run().catch(error=>{console.error(error);process.exitCode=1});
