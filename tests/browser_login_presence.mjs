// 启动独立的无头浏览器，对本机开发服务验证标签切换、刷新和关闭事件。
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdtemp, readFile, realpath, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";

const base = "http://127.0.0.1:47821";
const device = "browser-presence-test";
const challenge = randomBytes(32).toString("hex");
const login = new URL("/login", base);
login.search = new URLSearchParams({ device_id: device, challenge });
const tempRoot = await realpath(tmpdir());
const profile = await mkdtemp(path.join(tempRoot, "yvxin-browser-test-"));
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
async function state() {
  const response = await fetch(base + "/api/v1/auth/poll", {
    method: "POST", headers: { "Content-Type": "application/json", "X-Device-Id": device },
    body: JSON.stringify({ device_id: device, challenge }),
  });
  assert.equal(response.status, 200);
  const { payload } = await response.json();
  const { data } = JSON.parse(Buffer.from(payload, "base64"));
  assert.equal(data.ready, false);
  return data.page_state;
}
async function waitFor(expected) {
  for (let i = 0; i < 16; ++i) {
    if (await state() === expected) return;
    await delay(500);
  }
  assert.fail("Expected page state: " + expected);
}

try {
  await connect();
  assert.equal(await state(), "unknown");
  const page = await command("Target.createTarget", { url: login.href });
  await waitFor("open");
  const { sessionId } = await command("Target.attachToTarget", { ...page, flatten: true });
  await command("Target.createTarget", { url: "about:blank" });
  await delay(4000);
  assert.equal(await state(), "open");
  await command("Page.reload", {}, sessionId);
  await delay(4000);
  assert.equal(await state(), "open");
  await command("Page.navigate", { url: login.href + "&mode=code" }, sessionId);
  await delay(4000);
  assert.equal(await state(), "open");
  const second = await command("Target.createTarget", { url: login.href });
  await delay(1000);
  await command("Target.closeTarget", page);
  await delay(4000);
  assert.equal(await state(), "open");
  await command("Target.closeTarget", second);
  await waitFor("closed");
  console.log("Passed: background tab, reload, login mode change, duplicate tab, last tab closed.");
} finally {
  if (socket?.readyState === WebSocket.OPEN) await command("Browser.close").catch(() => browser.kill());
  else browser.kill();
  await exited;
  if (path.dirname(await realpath(profile)) === tempRoot) {
    await rm(profile, { recursive: true, force: true, maxRetries: 4, retryDelay: 250 });
  }
}
