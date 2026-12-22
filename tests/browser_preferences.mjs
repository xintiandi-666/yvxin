// Run against the local service. Use --private --legacy to simulate blocked storage and older browsers.
import assert from "node:assert/strict";  // 用严格断言核对页面状态
import { spawn } from "node:child_process";  // 启动单独的浏览器进程

import { mkdtemp, readFile, realpath, rm } from "node:fs/promises";  // 准备临时目录，读取调试端口，结束后清理
import { tmpdir } from "node:os";  // 使用系统临时目录
import path from "node:path";  // 拼接浏览器和配置目录的路径
import { setTimeout as delay } from "node:timers/promises";  // 给浏览器留出响应时间



const base = "http://127.0.0.1:47821";  // 本轮测试只访问本机服务
const tempRoot = await realpath(tmpdir());  // 先取得真实路径，便于退出时核对清理范围
const profile = await mkdtemp(path.join(tempRoot, "yvxin-media-test-"));  // 使用全新配置，避免借用个人浏览记录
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

try {  // 即使检查失败也要关闭浏览器
  await connect();  // 先等测试浏览器就绪
  const page=await command('Target.createTarget',{url:'about:blank'});  // 打开一个空白标签页供测试使用
  const {sessionId}=await command('Target.attachToTarget',{...page,flatten:true});  // 连接到刚才打开的页面
  async function evaluate(expression){  // 读取网页里实际显示的内容
    const r=await command("Runtime.evaluate",{expression,awaitPromise:true,returnByValue:true},sessionId);  // 等待页面脚本执行完成，直接取回结果值
    assert(!r.exceptionDetails, r.exceptionDetails?.text);  // 网页脚本报错时让测试失败
    return r.result.value;  // 返回页面计算出的值
  }  // 网页读取方法准备完毕
  await command('Page.enable',{},sessionId);  // 允许接收页面加载和导航事件
  const brokenStorage = process.argv.includes('--private');  // 这个参数用来模拟浏览器禁用存储
  const legacy=process.argv.includes('--legacy');  // 另一个参数模拟旧版浏览器
  if (brokenStorage || legacy) await command("Page.addScriptToEvaluateOnNewDocument", {source:  // 在页面自己的脚本运行之前设置测试条件
    (brokenStorage ? "Object.defineProperty(window,'localStorage',{get(){throw new Error('blocked')}});Object.defineProperty(document,'cookie',{get(){return ''},set(){}});" : "") +  // 模拟本地存储和 Cookie 都不可用
    (legacy ? 'Object.hasOwn=undefined;' : '')}, sessionId);  // 模拟浏览器缺少较新的对象方法
  async function click(selector){  // 像用户一样点击指定控件
    const coords = await evaluate(`(()=>{let r=document.querySelector('${selector}').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);  // 取按钮中心作为鼠标落点
    for (const type of ['mousePressed','mouseReleased']) await command("Input.dispatchMouseEvent", {type,...coords,button:'left',clickCount:1},sessionId);  // 依次按下和松开鼠标左键
    await delay(250);  // 给页面一点时间完成切换
  }  // 一次点击到此结束
  async function verify(route,lang) {  // 对照预期路径和语言检查页面
    for(let i=0;i<70;i++){  // 页面可能还在跳转，先短暂轮询
      await delay(50);  // 每次检查间隔五十毫秒
      if (await evaluate(`location.pathname==='${route}' && !!document.querySelector('.theme-switch[aria-checked]')`))break;  // 地址正确且主题按钮就绪才开始检查
    }  // 等待页面初始化的循环结束
    const state=await evaluate("[location.pathname,document.documentElement.lang,document.querySelector('.language-picker [aria-pressed=true]')?.lang, document.querySelector('header nav a')?.innerText,document.querySelector('h1')?.innerText]");  // 同时读取地址、语言、选中按钮、导航和标题
    console.log(state);  // 出错时可以从日志看到当前页面内容
    assert.equal(/[\u4e00-\u9fff]/.test(state[4]),lang==="zh-CN");  // 中文标题应含汉字，英文标题不应残留汉字
    assert.deepEqual(state.slice(0,4),[route,lang,lang,lang==='en'?'Home':'首页']);  // 核对页面语言、按钮状态和首页链接是否一致
  }  // 当前页面检查完成
  await command('Page.navigate',{url:base+'/'},sessionId);  // 先从官网首页开始
  await verify('/','en');  // 全新的浏览器默认显示英文
  assert.equal(await evaluate("document.documentElement.dataset.theme"),"light");  // 首次访问用浅色主题
  for(const lang of ['zh-CN','en']){  // 来回切换两种语言各测一次
    await click('.language-picker [lang="'+lang+'"]');  // 点击要验证的语言
    await verify('/',lang);  // 首页应立即换成所选语言
    await click('header nav a[href*="/download"]');  // 从导航进入下载页
    await verify('/download',lang);  // 跨页后语言应当保留
    await command('Page.reload',{},sessionId); await delay(350);  // 重新加载下载页并等待渲染
    await verify('/download',lang);  // 确认刷新没有丢失选择
    await evaluate("history.back()");  // 模拟浏览器后退
    await verify('/',lang);  // 返回首页仍应使用相同语言
    await evaluate("history.forward()");  // 再前进到下载页
    await verify('/download',lang);  // 确认历史记录恢复后的语言
    await click('header nav a:first-child');  // 通过导航回到首页
    await verify('/',lang);  // 再次核对首页语言
  }  // 两种语言的场景都测完了
} finally {  // 无论用例是否通过都执行清理
  if (socket?.readyState === WebSocket.OPEN) await command("Browser.close").catch(() => browser.kill());  // 优先正常关闭浏览器，失败时结束本次进程
  else browser.kill();  // 没有连上时直接结束本次浏览器
  await exited;  // 等浏览器释放配置文件
  if (path.dirname(await realpath(profile)) === tempRoot) {  // 只清理系统临时目录下本次生成的配置
    await rm(profile, { recursive: true, force: true, maxRetries: 4, retryDelay: 250 });  // 文件还被占用时稍后重试
  }  // 已核对清理范围
}  // 浏览器测试结束
