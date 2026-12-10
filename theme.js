(function () {
  const STORAGE_KEY = 'mode';

  // 偵測為關閉重開的新工作階段時，清空 localStorage
  try {
    if (!sessionStorage.getItem('__session_active')) {
      localStorage.clear();
      sessionStorage.setItem('__session_active', '1');
    }
  } catch (e) {}

  function getPreferredMode() {
    let saved = null;
    try {
      saved = sessionStorage.getItem(STORAGE_KEY);
    } catch (e) {}
    if (saved === 'light' || saved === 'dark') return saved;
    const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    return prefersDark ? 'dark' : 'light';
  }

  function applyMode(mode) {
    document.documentElement.dataset.mode = mode;
    const btn = document.getElementById('theme');
    if (btn) {
      btn.textContent = mode === 'light' ? '☾ 深色' : '☀ 亮色';
      btn.setAttribute('aria-label', mode === 'light' ? '切換為深色底' : '切換為亮色底');
    }
  }

  // 於 <head> 立即套用，防止換頁閃爍
  applyMode(getPreferredMode());

  function initThemeUI() {
    applyMode(getPreferredMode());

    const btn = document.getElementById('theme');
    if (btn && !btn.dataset.themeBound) {
      btn.dataset.themeBound = '1';
      btn.addEventListener('click', function () {
        const next = document.documentElement.dataset.mode === 'light' ? 'dark' : 'light';
        applyMode(next);
        try {
          sessionStorage.setItem(STORAGE_KEY, next);
        } catch (e) {}
      });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initThemeUI);
  } else {
    initThemeUI();
  }

  // 按瀏覽器「上一頁」從快取恢復時同步主題
  window.addEventListener('pageshow', function () {
    applyMode(getPreferredMode());
  });

  // 尚未手動切換時，跟隨系統深淺色變化即時切換
  if (window.matchMedia) {
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () {
      let saved = null;
      try {
        saved = sessionStorage.getItem(STORAGE_KEY);
      } catch (e) {}
      if (!saved) applyMode(getPreferredMode());
    });
  }
})();
