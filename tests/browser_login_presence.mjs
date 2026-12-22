// 启动独立的无头浏览器，对本机开发服务验证标签切换、刷新和关闭事件。
import assert from "node:assert/strict";  // 用严格断言核对页面状态
import { spawn } from "node:child_process";  // 启动单独的浏览器进程
import { randomBytes } from "node:crypto";  // 为这轮登录生成不重复的随机标识
import { mkdtemp, readFile, realpath, rm } from "node:fs/promises";  // 准备临时目录，读取调试端口，结束后清理
import { tmpdir } from "node:os";  // 使用系统临时目录
import path from "node:path";  // 拼接浏览器和配置目录的路径
import { setTimeout as delay } from "node:timers/promises";  // 给浏览器留出响应时间

const base = "http://127.0.0.1:47821";  // 本轮测试只访问本机服务
const device = "browser-presence-test";  // 给本轮模拟登录一个固定设备名
const challenge = randomBytes(32).toString("hex");  // 每次测试用新的随机值，避免读到旧页面状态
const login = new URL("/login", base);  // 准备浏览器登录地址
login.search = new URLSearchParams({ device_id: device, challenge });  // 网页和轮询接口共用同一组设备与登录标识
const tempRoot = await realpath(tmpdir());  // 记下临时目录的真实路径
const profile = await mkdtemp(path.join(tempRoot, "yvxin-browser-test-"));  // 给本轮浏览器开一个独立的配置目录
const edge = path.join(process.env["ProgramFiles(x86)"], "Microsoft/Edge/Application/msedge.exe");  // 从 Windows 的程序目录定位 Edge
const browser = spawn(edge, [  // 用刚才找到的浏览器开始测试
  "--headless=new", "--disable-extensions", "--disable-background-networking",  // 不显示窗口，不加载扩展或后台服务
  "--no-first-run", "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",  // 只在本机监听，由系统分配空闲端口
  "--user-data-dir=" + profile, "about:blank",  // 先打开空白页，使用隔离的浏览器配置
], { windowsHide: true, stdio: "ignore" });  // 隐藏启动窗口，不把浏览器日志混到测试结果里
const exited = new Promise((resolve) => browser.once("exit", resolve));  // 记录退出时机，等进程结束后再清理

// 只连接临时浏览器的本机端口；端口号和连接路径均由浏览器分配。
const replies = new Map();  // 用消息编号找到还在等回复的操作
let serial = 0;  // 每发一条命令就增加一次编号
let socket;  // 连接成功后在这里保存通信对象
async function connect() {  // 等本轮浏览器写好连接信息
  for (let i = 0; i < 100; ++i) {  // 限制重试次数，避免启动失败后一直等待
    const info = await readFile(path.join(profile, "DevToolsActivePort"), "utf8").catch(() => "");  // 读取临时配置目录下的端口记录
    const [port, endpoint] = info.trim().split(/\r?\n/);  // 第一行是端口，第二行是连接路径
    if (port && endpoint) {  // 两项都有了才能建立连接
      socket = new WebSocket("ws://127.0.0.1:" + port + endpoint);  // 连接刚启动的本机浏览器
      socket.onmessage = ({ data }) => {  // 接收浏览器发回的消息
        const msg = JSON.parse(data);  // 把消息正文解析为对象
        replies.get(msg.id)?.(msg);  // 只把回复交给编号匹配的请求
      };  // 消息处理方法已准备好
      await new Promise((resolve, reject) => {  // 等连接成功或明确报错后再往下走
        socket.onopen = resolve;  // 连接成功就可以继续测试
        socket.onerror = reject;  // 连接失败时把错误传回测试程序
      });  // 连接结果已经有了处理方式
      return;  // 已经连上，无需再查端口
    }  // 本轮连接尝试到这里结束
    await delay(150);  // 稍等一会再检查浏览器是否就绪
  }  // 超过重试次数就不再等待
  throw new Error("Temporary browser failed to start");  // 让测试明确报告浏览器没能启动
}  // 浏览器连接准备结束
function command(method, params = {}, sessionId) {  // 发送一条操作命令，可指定要控制的标签页
  const id = ++serial;  // 为这次请求分配独立编号
  return new Promise((resolve, reject) => {  // 等收到对应回复再交出结果
    const timeout = setTimeout(() => {  // 给每条命令设等待上限
      replies.delete(id);  // 超时后不再保留回调
      reject(new Error(method + " timed out"));  // 指出是哪条命令没等到回复
    }, 10000);  // 每条命令最多等十秒
    replies.set(id, (msg) => {  // 按编号保存收到回复时要做的事
      replies.delete(id);  // 同一条回复只处理一次
      clearTimeout(timeout);  // 已经有回复就取消超时计时
      if (msg.error) reject(new Error(msg.error.message));  // 浏览器返回错误时保留报错原因
      else resolve(msg.result);  // 成功时只取调用方需要的结果
    });  // 当前命令的回调已登记
    socket.send(JSON.stringify({ id, method, params, sessionId }));  // 把编号、命令、参数和标签页信息一起发出
  });  // 之后由回复或超时决定结果
}  // 发送命令的方法到这里结束
async function state() {  // 查询桌面端看到的网页登录状态
  const response = await fetch(base + "/api/v1/auth/poll", {  // 向本机服务查询当前这次登录
    method: "POST", headers: { "Content-Type": "application/json", "X-Device-Id": device },  // 用 JSON 提交查询条件
    body: JSON.stringify({ device_id: device, challenge }),  // 带上对应的设备和随机标识
  });  // 等服务端返回状态
  assert.equal(response.status, 200);  // 轮询请求应当正常返回
  const { payload } = await response.json();  // 先拿到接口返回的消息正文
  const { data } = JSON.parse(Buffer.from(payload, "base64"));  // 从编码后的正文读出实际状态
  assert.equal(data.ready, false);  // 本轮只打开页面，没有完成登录
  return data.page_state;  // 把网页状态交给用例判断
}  // 单次状态查询结束
async function waitFor(expected) {  // 等服务端记录的状态跟上浏览器
  for (let i = 0; i < 16; ++i) {  // 限制轮询次数
    if (await state() === expected) return;  // 状态达到预期就提前结束
    await delay(500);  // 两次查询之间等半秒
  }  // 多次查询仍未达到期望
  assert.fail("Expected page state: " + expected);  // 报告一直没有出现的状态
}  // 状态等待方法结束

try {  // 无论哪一步失败都要清理浏览器
  await connect();  // 连接新开的浏览器进程
  assert.equal(await state(), "unknown");  // 打开登录页之前应当还没有状态
  const page = await command("Target.createTarget", { url: login.href });  // 打开带本轮登录标识的网页
  await waitFor("open");  // 等服务端收到首次页面心跳
  const { sessionId } = await command("Target.attachToTarget", { ...page, flatten: true });  // 接管刚才的登录标签页
  await command("Target.createTarget", { url: "about:blank" });  // 再开一个空白页，把登录页放到后台
  await delay(4000);  // 留出一个心跳周期
  assert.equal(await state(), "open");  // 在后台的登录页仍应算作打开
  await command("Page.reload", {}, sessionId);  // 刷新原来的登录页
  await delay(4000);  // 等刷新后的页面重新上报
  assert.equal(await state(), "open");  // 刷新不能误判为关闭
  await command("Page.navigate", { url: login.href + "&mode=code" }, sessionId);  // 切换到验证码登录模式
  await delay(4000);  // 等待新页面上报状态
  assert.equal(await state(), "open");  // 切换登录方式也不应断开
  const second = await command("Target.createTarget", { url: login.href });  // 再打开一个同一次登录的标签页
  await delay(1000);  // 等第二个页面完成初始化
  await command("Target.closeTarget", page);  // 只关掉第一个登录页
  await delay(4000);  // 等关闭通知和心跳被处理
  assert.equal(await state(), "open");  // 第二个页面仍开着，登录应能继续
  await command("Target.closeTarget", second);  // 现在才关闭最后一个页面
  await waitFor("closed");  // 确认服务端最终标记为关闭
  console.log("Passed: background tab, reload, login mode change, duplicate tab, last tab closed.");  // 打印这轮已经覆盖的场景
} finally {  // 无论用例是否通过都执行清理
  if (socket?.readyState === WebSocket.OPEN) await command("Browser.close").catch(() => browser.kill());  // 优先正常关闭浏览器，失败时结束本次进程
  else browser.kill();  // 没有连上时直接结束本次浏览器
  await exited;  // 等浏览器释放配置文件
  if (path.dirname(await realpath(profile)) === tempRoot) {  // 只清理系统临时目录下本次生成的配置
    await rm(profile, { recursive: true, force: true, maxRetries: 4, retryDelay: 250 });  // 文件还被占用时稍后重试
  }  // 已核对清理范围
}  // 浏览器测试结束
