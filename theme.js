(function () {
  const STORAGE_KEY = 'mode';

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

  window.addEventListener('pageshow', function () {
    applyMode(getPreferredMode());
  });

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
