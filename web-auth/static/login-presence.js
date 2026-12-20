(() => {  // 用一个函数把本页的变量包起来
  const { endpoint, device, challenge, csrf } = document.currentScript.dataset;  // 从脚本标签取上报地址、设备和登录校验信息
  let pageId;  // 用来区分同一次登录打开的多个标签页
  let heartbeat;  // 留着定时器编号，离开时用它停掉心跳

  function report(event) {  // 通知服务端这个标签页的状态
    const body = new URLSearchParams({  // 按表单格式准备要发的数据
      device_id: device,  // 标明是哪个客户端发起的登录
      challenge,  // 对应客户端这一次登录请求
      csrf_token: csrf,  // 带上服务端校验表单用的令牌
      page_id: pageId,  // 标明消息来自哪个标签页
      event,  // 区分打开、心跳和关闭
    });  // 表单数据已备好
    // pagehide 后普通请求可能被浏览器中止。只在离开时使用退出后仍可发送的请求。
    if (event === "close" && navigator.sendBeacon?.(endpoint, body)) return;  // 关闭消息已成功排队就不用再发一次
    fetch(endpoint, { method: "POST", body, keepalive: event === "close" }).catch(() => {});  // 其余情况用 POST 上报，离开时尽量发完，失败也不打断登录
  }  // 这次上报到这里就结束了

  function openPage() {  // 每次打开或从缓存恢复都分配新编号
    const bytes = crypto.getRandomValues(new Uint8Array(16));  // 随机取 16 个字节
    pageId = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");  // 每个字节写成两位十六进制数，拼成页面编号
    report("open");  // 先告诉服务端页面已打开
    heartbeat = window.setInterval(() => report("ping"), 30000);  // 每隔 30 秒报一次在线
  }  // 接下来靠定时器定期上报

  // 切换标签、最小化和切回桌面都保留等待。刷新、关闭或离开文档才报告离开。
  window.addEventListener("pagehide", () => {  // 页面离开或被浏览器放进缓存时触发
    clearInterval(heartbeat);  // 停止这个页面的定时上报
    report("close");  // 告诉服务端这个页面已经离开
  });  // 离开时只处理当前的页面编号
  window.addEventListener("pageshow", (event) => {  // 页面首次出现或从缓存恢复时触发
    if (event.persisted) openPage();  // 只有从缓存恢复时才在这里重新登记
  });  // 正常首次打开由下面一行负责
  openPage();  // 脚本加载后立即登记本页
})();  // 立即启动页面状态上报
