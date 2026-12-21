// Run against the local service. Use --private --legacy to simulate blocked storage and older browsers.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";

import { mkdtemp, readFile, realpath, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";



const base = "http://127.0.0.1:47821";
const tempRoot = await realpath(tmpdir());
const profile = await mkdtemp(path.join(tempRoot, "yvxin-media-test-"));
const edge = path.join(process.env["ProgramFiles(x86)"], "Microsoft/Edge/Application/msedge.exe");
const browser = spawn(edge, [
  "--headless=new", "--disable-extensions", "--disable-background-networking",
  "--no-first-run", "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
  "--user-data-dir=" + profile, "about:blank",
], { windowsHide: true, stdio: "ignore" });
const exited = new Promise((resolve) => browser.once("exit", resolve));

// 只连接临时浏览器的本机端口；端口号和连接路径均由浏览器分配。
const replies = new Map();
let serial = 0;
let socket;
async function connect() {
  for (let i = 0; i < 100; ++i) {
    const info = await readFile(path.join(profile, "DevToolsActivePort"), "utf8").catch(() => "");
    const [port, endpoint] = info.trim().split(/\r?\n/);
    if (port && endpoint) {
      socket = new WebSocket("ws://127.0.0.1:" + port + endpoint);
      socket.onmessage = ({ data }) => {
        const msg = JSON.parse(data);
        replies.get(msg.id)?.(msg);
      };
      await new Promise((resolve, reject) => {
        socket.onopen = resolve;
        socket.onerror = reject;
      });
      return;
    }
    await delay(150);
  }
  throw new Error("Temporary browser failed to start");
}
function command(method, params = {}, sessionId) {
  const id = ++serial;
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      replies.delete(id);
      reject(new Error(method + " timed out"));
    }, 10000);
    replies.set(id, (msg) => {
      replies.delete(id);
      clearTimeout(timeout);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
    });
    socket.send(JSON.stringify({ id, method, params, sessionId }));
  });
}

try {
  await connect();
  const page=await command('Target.createTarget',{url:'about:blank'});
  const {sessionId}=await command('Target.attachToTarget',{...page,flatten:true});
  async function evaluate(expression){
    const r=await command("Runtime.evaluate",{expression,awaitPromise:true,returnByValue:true},sessionId);
    assert(!r.exceptionDetails, r.exceptionDetails?.text);
    return r.result.value;
  }
  await command('Page.enable',{},sessionId);
  const brokenStorage = process.argv.includes('--private');
  const legacy=process.argv.includes('--legacy');
  if (brokenStorage || legacy) await command("Page.addScriptToEvaluateOnNewDocument", {source:
    (brokenStorage ? "Object.defineProperty(window,'localStorage',{get(){throw new Error('blocked')}});Object.defineProperty(document,'cookie',{get(){return ''},set(){}});" : "") +
    (legacy ? 'Object.hasOwn=undefined;' : '')}, sessionId);
  async function click(selector){
    const coords = await evaluate(`(()=>{let r=document.querySelector('${selector}').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased']) await command("Input.dispatchMouseEvent", {type,...coords,button:'left',clickCount:1},sessionId);
    await delay(250);
  }
  async function verify(route,lang) {
    for(let i=0;i<70;i++){
      await delay(50);
      if (await evaluate(`location.pathname==='${route}' && !!document.querySelector('.theme-switch[aria-checked]')`))break;
    }
    const state=await evaluate("[location.pathname,document.documentElement.lang,document.querySelector('.language-picker [aria-pressed=true]')?.lang, document.querySelector('header nav a')?.innerText,document.querySelector('h1')?.innerText]");
    console.log(state);
    assert.equal(/[\u4e00-\u9fff]/.test(state[4]),lang==="zh-CN");
    assert.deepEqual(state.slice(0,4),[route,lang,lang,lang==='en'?'Home':'首页']);
  }
  await command('Page.navigate',{url:base+'/'},sessionId);
  await verify('/','en');
  assert.equal(await evaluate("document.documentElement.dataset.theme"),"light");
  for(const lang of ['zh-CN','en']){
    await click('.language-picker [lang="'+lang+'"]');
    await verify('/',lang);
    await click('header nav a[href*="/download"]');
    await verify('/download',lang);
    await command('Page.reload',{},sessionId); await delay(350);
    await verify('/download',lang);
    await evaluate("history.back()");
    await verify('/',lang);
    await evaluate("history.forward()");
    await verify('/download',lang);
    await click('header nav a:first-child');
    await verify('/',lang);
  }
} finally {
  if (socket?.readyState === WebSocket.OPEN) await command("Browser.close").catch(() => browser.kill());
  else browser.kill();
  await exited;
  if (path.dirname(await realpath(profile)) === tempRoot) {
    await rm(profile, { recursive: true, force: true, maxRetries: 4, retryDelay: 250 });
  }
}
