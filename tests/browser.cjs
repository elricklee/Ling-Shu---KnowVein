// Optional UI acceptance test. Requires playwright-core and a local Chromium binary.
const { chromium } = require("playwright-core");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const readline = require("node:readline");
const { once } = require("node:events");
const assert = require("node:assert/strict");

async function run() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "lingsheng-ui-"));
  const server = spawn(process.env.PYTHON || "python",
    ["server.py","--port","0","--db",path.join(dir,"test.sqlite3")],
    {cwd:path.join(__dirname,".."),windowsHide:true,env:{...process.env,PYTHONIOENCODING:"utf-8"}});
  let browser;
  try {
    const lines = readline.createInterface({input:server.stdout});
    const [line] = await once(lines,"line",{signal:AbortSignal.timeout(10000)});
    lines.close();
    const url = line.match(/http:\/\/127\.0\.0\.1:\d+/)[0];
    browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH,headless:true});
    const owner = await browser.newPage(), caller = await browser.newPage();
    // Count Web Audio starts rather than inferring playback from receipt text.
    await caller.addInitScript(()=>{
      window.audioStarts=0;
      const start=AudioBufferSourceNode.prototype.start;
      AudioBufferSourceNode.prototype.start=function(...args){
        window.audioStarts++;return start.apply(this,args);
      };
    });
    const capture=async(page,name,selector)=>{
      if(!process.env.DEMO_IMAGES)return;
      fs.mkdirSync(process.env.DEMO_IMAGES,{recursive:true});
      await page.locator(selector).screenshot({path:path.join(process.env.DEMO_IMAGES,name+".png")});
    };
    await owner.goto(url);
    await owner.locator("#grant").check();
    await owner.locator("#create").click();
    await owner.locator("#callerLink").waitFor();
    await caller.goto(await owner.locator("#callerLink").getAttribute("href"));
    await caller.getByText("试用投柜原话",{exact:true}).click();
    await caller.locator("#say").click();
    await owner.locator("article").filter({hasText:"已播报（来电端确认）"}).waitFor();
    await caller.getByText("试用改放原话",{exact:true}).click();
    await caller.locator("#say").click();
    await owner.locator("#card").waitFor();
    assert.match(await owner.locator("#card").innerText(),/三号门柜内/);
    assert.match(await owner.locator("#card").innerText(),/三号门门口/);
    assert.match(await caller.locator("article").last().innerText(),/尚无答复/);
    await owner.locator("#keep").click();
    await owner.locator("article").nth(1).filter({hasText:"已播报（来电端确认）"}).waitFor();
    await caller.getByText("试用改放原话",{exact:true}).click();
    await caller.locator("#say").click();
    await owner.locator("#card").waitFor();
    const before=await caller.evaluate(()=>window.audioStarts);
    // Delay only state polling: the owner still sees the old card when the correction arrives.
    let release;
    const gate=new Promise(resolve=>{release=resolve;});
    await owner.route("**/state",async route=>{await gate;await route.continue();});
    await caller.getByText("改口去西门",{exact:true}).click();
    await capture(caller,"caller-correction","#caller");
    await caller.locator("#say").click();
    await caller.locator("article").nth(3).waitFor();
    const stale=owner.waitForResponse(r=>r.url().endsWith("/choose"));
    await owner.locator("#once").click();
    assert.equal((await stale).status(),409);
    assert.equal(await caller.evaluate(()=>window.audioStarts),before);
    release();
    await owner.locator("#place").filter({hasText:"西门"}).waitFor();
    await owner.locator("#error").evaluate(e=>{if(!e.textContent.includes("旧卡"))throw Error("旧卡未提示失效")});
    await capture(owner,"owner-confirm","#card");
    await owner.locator("#once").dblclick();
    await owner.locator("article").nth(3).filter({hasText:"已播报（来电端确认）"}).waitFor();
    assert.equal(await caller.evaluate(()=>window.audioStarts),before+1);
    await caller.locator("#end").click();
    await owner.getByRole("heading",{name:"本次通话回执"}).waitFor();
    await owner.reload();
    await owner.getByRole("heading",{name:"本次通话回执"}).waitFor();
    assert.equal(await owner.locator("article").count(),4);
    assert.match(await owner.locator("article").first().innerText(),/机主预设/);
    assert.match(await owner.locator("article").nth(1).innerText(),/已播内容：请仍放柜内/);
    assert.match(await owner.locator("article").nth(2).innerText(),/来电方已更正 · 未播报/);
    assert.match(await owner.locator("article").last().innerText(),/已播内容：仅这一次，可以放在西门/);
    await capture(owner,"call-receipt","#room");
    console.log("PASS: A+C, stale door card 409 / zero starts; west card double-click / one audio start; four-turn receipt persisted");
  } finally {
    if (browser) await browser.close();
    const stopped = once(server,"close");
    server.kill();await stopped;
    fs.rmSync(dir,{recursive:true,force:true});
  }
}
run().catch(e=>{console.error(e.message);process.exitCode=1;});
