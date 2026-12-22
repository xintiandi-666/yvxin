// Read before first paint. Preferences belong to this browser, independent of sign-in.
(() => {  // 在页面绘制前读好用户上次的选择
  const root = document.documentElement;  // 主题和语言都写在根标签上
  const themeKey = 'yvxin.web.theme';  // 保存主题用的浏览器键名
  const languageKey = 'yvxin.web.language';  // 保存语言用的浏览器键名
  const params = new URLSearchParams(location.search);  // 浏览器不允许存储时从网址取值
  function read(key) {  // 按本地存储、Cookie、网址的顺序查找
    try {  // 先试浏览器的本地存储
      const value = localStorage.getItem(key);  // 按键名取上次保存的值
      if (value) return value;  // 找到就直接用
    } catch { /* Storage may be restricted. */ }  // 浏览器限制存储时继续尝试其他方式
    try {  // 再看看 Cookie 能不能用
      const cookie = document.cookie.split('; ').find(item => item.startsWith(key + '='));  // 找出同名的那一项
      if (cookie) return cookie.slice(key.length + 1);  // 只留下等号后面的值
    } catch { /* No cookies either. */ }  // Cookie 也不可用时继续查看网址
    return params.get(key);  // 两种存储都用不了时看网址
  }  // 偏好读取到这里结束
  function save(key, value) {  // 尽量在当前浏览器记住这次选择
    try {  // 优先写到本地
      localStorage.setItem(key, value);  // 记下新选项
      if (localStorage.getItem(key) === value) return;  // 再读一次，确认浏览器确实存下来了
    } catch { /* Fall back to a first-party cookie. */ }  // 本地存储写入失败后继续尝试 Cookie
    try {  // 本地存储不可用时改试 Cookie
      document.cookie = key + '=' + value + '; Path=/; Max-Age=31536000; SameSite=Lax';  // 让同站其他页面也能读到这个选项
      if (document.cookie.split('; ').includes(key + '=' + value)) return;  // 写入成功就不必把选项留在网址中
    } catch { /* Carry only the appearance choices through local navigation. */ }  // 浏览器拦截 Cookie 时退回网址传递
    params.set(key, value);  // 最后用查询参数传递选择
    const url = new URL(location.href);  // 从当前地址开始，保留原本的参数
    url.searchParams.set(key, value);  // 只改本次切换的选项
    history.replaceState(history.state, '', url.href);  // 更新地址栏，不多添一条浏览记录
    updateLinks();  // 让站内跳转也带上这次选择
  }  // 偏好保存完毕
  function updateLinks() {  // 需要用网址记住偏好时才改链接
    if (!params.has(languageKey) && !params.has(themeKey)) return;  // 没有外观参数就保留原链接
    for (const a of document.querySelectorAll('a[href]:not([download]),form[action]')) {  // 检查普通链接和表单，跳过文件下载
      const prop = a.tagName === 'FORM' ? 'action' : 'href';  // 表单目标用 action，链接目标用 href
      const url = new URL(a[prop], location.href);  // 把相对地址补全再判断去向
      if (url.origin !== location.origin || !/^\/(?:features|screenshots|pricing|download|account(?:\/.*)?|login|register(?:\/.*)?)?\/?$/.test(url.pathname)) continue;  // 只处理同站且允许带偏好的页面
      for (const key of [languageKey, themeKey]) {  // 分别处理语言和主题
        if (params.has(key)) url.searchParams.set(key, key === languageKey ? root.lang : root.dataset.theme);  // 仅把需要通过网址传递的偏好写进去
      }  // 这两个选项都检查过了
      a[prop] = url.href;  // 把带偏好的网址写回页面
    }  // 继续处理下一个入口
  }  // 站内链接更新完毕
  const preferredLanguage = () => read(languageKey) === 'zh-CN' ? 'zh-CN' : 'en';  // 明确选择中文才用中文，其他情况用英文
  root.dataset.theme = read(themeKey) === 'dark' ? 'dark' : 'light';  // 页面加载时先确定深浅主题
  root.lang = preferredLanguage();  // 让翻译脚本知道当前语言
  root.setAttribute('translate', 'no');  // 关闭浏览器的自动翻译，避免重复处理
  // English is applied by the deferred dictionary before DOMContentLoaded.
  // Avoid showing the Chinese source during navigation on slower connections.
  if (root.lang === 'en') {  // 英文页面要等译文准备好再显示
    root.classList.add('awaiting-language');  // 暂时隐藏还没翻译的正文
    setTimeout(() => root.classList.remove('awaiting-language'), 1500);  // 即使翻译脚本没加载，也不会一直白屏
  }  // 中文页面可以直接显示

  document.addEventListener('DOMContentLoaded', () => {  // 等导航栏出现在页面上再放入开关
    root.classList.remove('awaiting-language');  // 正文准备好了就恢复显示
    updateLinks();  // 同步站内链接携带的选项
    const bar = document.querySelector('.site-preferences');  // 找到导航里留给语言和外观的位置
    if (!bar) return;  // 没有预留位置的页面到这里就够了
    bar.innerHTML = `
      <div class="language-picker" role="group" translate="no">
        <button type="button" lang="zh-CN" aria-label="简体中文">中文</button>
        <button type="button" lang="en" aria-label="English">EN</button>
      </div>
      <button class="theme-switch" type="button" role="switch">
        <span class="theme-thumb">
          <svg class="day-icon" viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="12" cy="12" r="4"/>
            <path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>
          </svg>
          <svg class="night-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M20.8 14.2A9 9 0 0 1 9.8 3.2a9 9 0 1 0 11 11Z"/>
          </svg>
        </span>
      </button>`;  // 主题按钮的结构到这里结束
    const picker = bar.querySelector('.language-picker');  // 找到刚插入的语言选项
    const theme = bar.querySelector('.theme-switch');  // 取出主题按钮以便绑定点击事件
    const languages = picker.querySelectorAll('button');  // 拿到中英文两个按钮

    function sync() {  // 让按钮状态和页面的实际外观保持一致
      const en = root.lang === 'en';  // 判断当前语言，下面据此选择提示语
      const dark = root.dataset.theme === 'dark';  // 读取根标签上的主题
      picker.setAttribute('aria-label', en ? 'Language' : '语言');  // 给语言选项加上读屏名称
      for (const button of languages) button.setAttribute('aria-pressed', button.lang === root.lang);  // 只有正在使用的语言显示为选中
      theme.setAttribute('aria-checked', dark);  // 开关打开代表深色模式
      theme.setAttribute('aria-label', en ? 'Dark mode' : '夜间模式');  // 用当前语言说明开关用途
      theme.title = en ? (dark ? 'Switch to light mode' : 'Switch to dark mode')  // 英文提示写清点击后会切到哪种主题
                       : (dark ? '切换到日间模式' : '切换到夜间模式');  // 中文提示同样说明下一步的效果
    }  // 按钮状态同步完成
    function setLanguage(lang) {  // 切换整页语言
      root.lang = lang;  // 先写入目标语言
      document.dispatchEvent(new Event('languagechange'));  // 通知翻译脚本替换文案和素材
      sync();  // 刷新按钮的提示和选中状态
    }  // 语言切换完成
    for (const button of languages) {  // 两个语言按钮共用下面的逻辑
      button.addEventListener('click', () => {  // 点击后读取按钮自己的语言
        setLanguage(button.lang);  // 立即更新当前页面
        save(languageKey, root.lang);  // 记住用户选中的语言
      });  // 语言按钮的点击处理结束
    }  // 两个选项都已绑定
    theme.addEventListener('click', () => {  // 点击主题开关时切换外观
      root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';  // 在深色和浅色之间切换
      save(themeKey, root.dataset.theme);  // 保存切换后的主题
      sync();  // 重新显示正确的开关状态
    });  // 主题开关绑定完成
    function restore() {  // 从浏览器恢复上次选择
      root.dataset.theme = read(themeKey) === 'dark' ? 'dark' : 'light';  // 先恢复深色或浅色外观
      setLanguage(preferredLanguage());  // 再按保存的语言刷新正文
      sync();  // 校准开关提示
    }  // 偏好恢复完成
    window.addEventListener('storage', event => {  // 监听其他标签页对本地存储的修改
      if (!event.key || [themeKey, languageKey].includes(event.key)) restore();  // 偏好改变或存储清空时重新读取
    });  // 跨页同步监听设置完毕
    window.addEventListener('pageshow', event => { if (event.persisted) restore(); });  // 通过浏览器前进后退恢复页面时也要刷新
    sync();  // 首次加载时显示正确的按钮状态
  });  // 页面控件初始化完成
})();  // 偏好脚本在这里执行完毕

