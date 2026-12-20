// 启动独立的无头浏览器，对本机开发服务验证标签切换、刷新和关闭事件。
import assert from "node:assert/strict";  // 用严格断言检查接口返回值
import { spawn } from "node:child_process";  // 单独启动测试用的 Edge 进程
import { randomBytes } from "node:crypto";  // 每轮测试都用新的随机数
import { mkdtemp, readFile, realpath, rm } from "node:fs/promises";  // 创建临时目录、读端口文件并在最后清理
import { tmpdir } from "node:os";  // 取系统的临时目录
import path from "node:path";  // 按当前系统的规则拼接路径
import { setTimeout as delay } from "node:timers/promises";  // 给异步测试用的等待函数

const base = "http://127.0.0.1:47821";  // 本机开发服务的地址
const device = "browser-presence-test";  // 给这次测试用一个固定的设备名
const challenge = randomBytes(32).toString("hex");  // 生成本轮登录专用的随机标识
const login = new URL("/login", base);  // 拼出浏览器要打开的登录地址
login.search = new URLSearchParams({ device_id: device, challenge });  // 让网页和后面的轮询请求带上相同的登录参数
const tempRoot = await realpath(tmpdir());  // 先把临时目录解析成实际路径，清理时要核对
const profile = await mkdtemp(path.join(tempRoot, "yvxin-browser-test-"));  // 单独建一份浏览器配置，避免碰到日常使用的资料
const edge = path.join(process.env["ProgramFiles(x86)"], "Microsoft/Edge/Application/msedge.exe");  // 按 Windows 的默认安装位置查找 Edge
const browser = spawn(edge, [  // 另起一个 Edge 进程
  "--headless=new", "--disable-extensions", "--disable-background-networking",  // 不显示窗口，关闭扩展和浏览器的后台联网
  "--no-first-run", "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",  // 跳过初次启动引导，只在本机随机分配调试端口
  "--user-data-dir=" + profile, "about:blank",  // 使用临时配置，先打开空白页
], { windowsHide: true, stdio: "ignore" });  // 隐藏进程窗口，忽略浏览器的输出
const exited = new Promise((resolve) => browser.once("exit", resolve));  // 提前监听退出事件，清理前要等进程退出

// 只连接临时浏览器的本机端口；端口号和连接路径均由浏览器分配。
const replies = new Map();  // 用命令编号找到等待这条回复的回调
let serial = 0;  // 先把命令计数器清零
let socket;  // 保存后面要用的调试连接
async function connect() {  // 等浏览器启动并接入调试端口
  for (let i = 0; i < 100; ++i) {  // 最多检查 100 次
    const info = await readFile(path.join(profile, "DevToolsActivePort"), "utf8").catch(() => "");  // 读取 Edge 写下的调试信息，文件没生成时先当作空白
    const [port, endpoint] = info.trim().split(/\r?\n/);  // 前两行分别是端口号和连接路径
    if (port && endpoint) {  // 两项都有了才尝试连接
      socket = new WebSocket("ws://127.0.0.1:" + port + endpoint);  // 连到刚启动的本机浏览器
      socket.onmessage = ({ data }) => {  // 处理浏览器返回的每条消息
        const msg = JSON.parse(data);  // 把消息文本转成对象
        replies.get(msg.id)?.(msg);  // 按编号分发回复，没有对应命令的通知直接略过
      };  // 消息处理方式已经设好
      await new Promise((resolve, reject) => {  // 在这里等连接成功或失败
        socket.onopen = resolve;  // 连上后允许测试继续
        socket.onerror = reject;  // 连接失败时把错误交给调用方
      });  // 等到浏览器给出连接结果
      return;  // 连上后就不用再读端口文件了
    }  // 信息还不完整时继续等
    await delay(150);  // 隔 150 毫秒再检查
  }  // 到这里已经试完所有次数
  throw new Error("Temporary browser failed to start");  // 一直没拿到调试地址，报启动失败
}  // 浏览器连接准备到这里为止
function command(method, params = {}, sessionId) {  // 发送一条调试指令，可指定要操作的标签页会话
  const id = ++serial;  // 每条指令取一个新编号
  return new Promise((resolve, reject) => {  // 等指定编号的回复或超时
    const timeout = setTimeout(() => {  // 为这条指令单独计时
      replies.delete(id);  // 超时后不再等待这条回复
      reject(new Error(method + " timed out"));  // 指出超时的是哪条命令
    }, 10000);  // 每条指令最多等 10 秒
    replies.set(id, (msg) => {  // 先登记回调，再把命令发出去
      replies.delete(id);  // 同一条回复只处理一次
      clearTimeout(timeout);  // 收到消息就取消超时计时
      if (msg.error) reject(new Error(msg.error.message));  // 把浏览器报错转成测试错误
      else resolve(msg.result);  // 成功时交回指令执行结果
    });  // 回复处理方式已登记
    socket.send(JSON.stringify({ id, method, params, sessionId }));  // 发出命令编号、方法、参数和会话编号
  });  // 发送后由回复或超时决定结果
}  // 调试命令的发送和等待到这里结束
async function state() {  // 向服务端查询本轮登录的页面状态
  const response = await fetch(base + "/api/v1/auth/poll", {  // 调用客户端平时使用的登录轮询接口
    method: "POST", headers: { "Content-Type": "application/json" },  // 用 POST 发送 JSON
    body: JSON.stringify({ device_id: device, challenge }),  // 带上打开登录页面时用的设备和随机标识
  });  // 等服务端返回结果
  assert.equal(response.status, 200);  // 请求本身要成功
  const { payload } = await response.json();  // 取出响应中封装的数据
  const { data } = JSON.parse(Buffer.from(payload, "base64"));  // 解开 Base64，再读出里面的 JSON 数据
  assert.equal(data.ready, false);  // 测试只操作标签页，期间不应该完成登录
  return data.page_state;  // 只把页面状态交给后续断言
}  // 完成一次状态查询
async function waitFor(expected) {  // 等服务端记录变成指定的状态
  for (let i = 0; i < 16; ++i) {  // 最多轮询 16 次
    if (await state() === expected) return;  // 一旦符合预期，立即继续测试
    await delay(500);  // 没变化就等半秒再查
  }  // 到这里仍没等到预期状态
  assert.fail("Expected page state: " + expected);  // 在测试错误中写清期待的状态
}  // 状态等待逻辑到此结束

try {  // 无论哪一步失败，最后都要关闭测试浏览器
  await connect();  // 先连上临时浏览器
  assert.equal(await state(), "unknown");  // 还没打开登录页，服务端应当没有记录
  const page = await command("Target.createTarget", { url: login.href });  // 打开第一个登录标签页并记住它的编号
  await waitFor("open");  // 等页面上报已打开
  const { sessionId } = await command("Target.attachToTarget", { ...page, flatten: true });  // 连接第一个标签页，后续用会话编号刷新和跳转
  await command("Target.createTarget", { url: "about:blank" });  // 另开空白页，让登录页退到后台
  await delay(4000);  // 留出时间观察后台标签的状态
  assert.equal(await state(), "open");  // 切到其他标签页仍算打开
  await command("Page.reload", {}, sessionId);  // 刷新原来的登录页
  await delay(4000);  // 等新页面重新上报
  assert.equal(await state(), "open");  // 刷新后仍要保持打开状态
  await command("Page.navigate", { url: login.href + "&mode=code" }, sessionId);  // 在同一页切到验证码登录
  await delay(4000);  // 等切换后的页面加载并上报
  assert.equal(await state(), "open");  // 切换登录方式不该结束等待
  const second = await command("Target.createTarget", { url: login.href });  // 用同一组参数再开一个登录页
  await delay(1000);  // 给第二个页面留出登记时间
  await command("Target.closeTarget", page);  // 关掉第一个登录页
  await delay(4000);  // 等服务端收到离开通知
  assert.equal(await state(), "open");  // 还有第二个页面，所以仍应显示打开
  await command("Target.closeTarget", second);  // 再关掉最后一个登录页
  await waitFor("closed");  // 现在才应该收到已关闭状态
  console.log("Passed: background tab, reload, login mode change, duplicate tab, last tab closed.");  // 所有场景通过后打印测试结果
} finally {  // 无论测试成败都执行清理
  if (socket?.readyState === WebSocket.OPEN) await command("Browser.close").catch(() => browser.kill());  // 能连接时先请求正常退出，失败再终止进程
  else browser.kill();  // 还没连上就直接终止进程
  await exited;  // 等 Edge 退出并释放配置文件
  if (path.dirname(await realpath(profile)) === tempRoot) {  // 核对实际路径，确保只清理临时目录下的测试资料
    await rm(profile, { recursive: true, force: true, maxRetries: 4, retryDelay: 250 });  // 删除这次测试的配置，文件还在占用时稍后重试
  }  // 路径不符合预期就保留文件
}  // 测试和清理全部完成
