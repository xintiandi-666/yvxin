// Read before first paint. Preferences belong to this browser, independent of sign-in.
(() => {
  const root = document.documentElement;
  const themeKey = 'yvxin.web.theme';
  const languageKey = 'yvxin.web.language';
  const params = new URLSearchParams(location.search);
  function read(key) {
    try {
      const value = localStorage.getItem(key);
      if (value) return value;
    } catch { /* Storage may be restricted. */ }
    try {
      const cookie = document.cookie.split('; ').find(item => item.startsWith(key + '='));
      if (cookie) return cookie.slice(key.length + 1);
    } catch { /* No cookies either. */ }
    return params.get(key);
  }
  function save(key, value) {
    try {
      localStorage.setItem(key, value);
      if (localStorage.getItem(key) === value) return;
    } catch { /* Fall back to a first-party cookie. */ }
    try {
      document.cookie = key + '=' + value + '; Path=/; Max-Age=31536000; SameSite=Lax';
      if (document.cookie.split('; ').includes(key + '=' + value)) return;
    } catch { /* Carry only the appearance choices through local navigation. */ }
    params.set(key, value);
    const url = new URL(location.href);
    url.searchParams.set(key, value);
    history.replaceState(history.state, '', url.href);
    updateLinks();
  }
  function updateLinks() {
    if (!params.has(languageKey) && !params.has(themeKey)) return;
    for (const a of document.querySelectorAll('a[href]:not([download]),form[action]')) {
      const prop = a.tagName === 'FORM' ? 'action' : 'href';
      const url = new URL(a[prop], location.href);
      if (url.origin !== location.origin || !/^\/(?:features|screenshots|pricing|download|account(?:\/.*)?|login|register(?:\/.*)?)?\/?$/.test(url.pathname)) continue;
      for (const key of [languageKey, themeKey]) {
        if (params.has(key)) url.searchParams.set(key, key === languageKey ? root.lang : root.dataset.theme);
      }
      a[prop] = url.href;
    }
  }
  const preferredLanguage = () => read(languageKey) === 'zh-CN' ? 'zh-CN' : 'en';
  root.dataset.theme = read(themeKey) === 'dark' ? 'dark' : 'light';
  root.lang = preferredLanguage();
  root.setAttribute('translate', 'no');
  // English is applied by the deferred dictionary before DOMContentLoaded.
  // Avoid showing the Chinese source during navigation on slower connections.
  if (root.lang === 'en') {
    root.classList.add('awaiting-language');
    setTimeout(() => root.classList.remove('awaiting-language'), 1500);
  }

  document.addEventListener('DOMContentLoaded', () => {
    root.classList.remove('awaiting-language');
    updateLinks();
    const bar = document.querySelector('.site-preferences');
    if (!bar) return;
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
      </button>`;
    const picker = bar.querySelector('.language-picker');
    const theme = bar.querySelector('.theme-switch');
    const languages = picker.querySelectorAll('button');

    function sync() {
      const en = root.lang === 'en';
      const dark = root.dataset.theme === 'dark';
      picker.setAttribute('aria-label', en ? 'Language' : '语言');
      for (const button of languages) button.setAttribute('aria-pressed', button.lang === root.lang);
      theme.setAttribute('aria-checked', dark);
      theme.setAttribute('aria-label', en ? 'Dark mode' : '夜间模式');
      theme.title = en ? (dark ? 'Switch to light mode' : 'Switch to dark mode')
                       : (dark ? '切换到日间模式' : '切换到夜间模式');
    }
    function setLanguage(lang) {
      root.lang = lang;
      document.dispatchEvent(new Event('languagechange'));
      sync();
    }
    for (const button of languages) {
      button.addEventListener('click', () => {
        setLanguage(button.lang);
        save(languageKey, root.lang);
      });
    }
    theme.addEventListener('click', () => {
      root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
      save(themeKey, root.dataset.theme);
      sync();
    });
    function restore() {
      root.dataset.theme = read(themeKey) === 'dark' ? 'dark' : 'light';
      setLanguage(preferredLanguage());
      sync();
    }
    window.addEventListener('storage', event => {
      if (!event.key || [themeKey, languageKey].includes(event.key)) restore();
    });
    window.addEventListener('pageshow', event => { if (event.persisted) restore(); });
    sync();
  });
})();

