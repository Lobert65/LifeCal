(function () {
  const STORAGE_KEY = 'mode';

  function readSavedSetting() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'light' || saved === 'dark' || saved === 'system') return saved;
    } catch (e) {}
    try {
      const saved = sessionStorage.getItem(STORAGE_KEY);
      if (saved === 'light' || saved === 'dark' || saved === 'system') return saved;
    } catch (e) {}
    return 'system';
  }

  function writeSavedSetting(setting) {
    const val = setting === 'light' || setting === 'dark' ? setting : 'system';
    try {
      if (val === 'system') {
        localStorage.removeItem(STORAGE_KEY);
      } else {
        localStorage.setItem(STORAGE_KEY, val);
      }
    } catch (e) {}
    try {
      if (val === 'system') {
        sessionStorage.removeItem(STORAGE_KEY);
      } else {
        sessionStorage.setItem(STORAGE_KEY, val);
      }
    } catch (e) {}
  }

  const darkQuery = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

  function getSystemMode() {
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  function resolveMode(setting) {
    if (setting === 'light' || setting === 'dark') return setting;
    return getSystemMode();
  }

  function applyMode(setting) {
    const currentSetting = setting || readSavedSetting();
    const mode = resolveMode(currentSetting);
    document.documentElement.dataset.mode = mode;

    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      metaTheme.setAttribute('content', mode === 'light' ? '#f4f6f9' : '#08090a');
    }

    const btn = document.getElementById('theme');
    if (btn) {
      btn.textContent = mode === 'light' ? '☾ 深色' : '☀ 亮色';
      btn.setAttribute('aria-label', mode === 'light' ? '切換為深色底' : '切換為亮色底');
    }

    document.dispatchEvent(new CustomEvent('lifecal:themechange', {
      detail: { setting: currentSetting, mode: mode }
    }));

    return mode;
  }

  applyMode();

  function initThemeUI() {
    applyMode();

    const btn = document.getElementById('theme');
    if (btn && !btn.dataset.themeBound) {
      btn.dataset.themeBound = '1';
      btn.addEventListener('click', function () {
        const next = document.documentElement.dataset.mode === 'light' ? 'dark' : 'light';
        writeSavedSetting(next);
        applyMode(next);
      });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initThemeUI);
  } else {
    initThemeUI();
  }

  window.addEventListener('pageshow', function () {
    applyMode();
  });

  window.addEventListener('focus', function () {
    if (readSavedSetting() === 'system') applyMode('system');
  });

  // 主畫面 App 在背景時切換系統主題，回到前景時重新套用
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden) applyMode();
  });

  window.addEventListener('storage', function (e) {
    if (!e || e.key === STORAGE_KEY || e.key === null) {
      applyMode();
    }
  });

  if (darkQuery) {
    const onSystemChange = function () {
      if (readSavedSetting() === 'system') applyMode('system');
    };
    // 舊版 Safari 只支援 addListener
    if (darkQuery.addEventListener) darkQuery.addEventListener('change', onSystemChange);
    else darkQuery.addListener(onSystemChange);
  }

  window.LifeCalTheme = {
    getSetting: readSavedSetting,
    setSetting: function (setting) {
      const normalized = setting === 'light' || setting === 'dark' ? setting : 'system';
      writeSavedSetting(normalized);
      return applyMode(normalized);
    },
    getResolvedMode: function () {
      return resolveMode(readSavedSetting());
    },
    apply: function () {
      return applyMode();
    }
  };
})();
