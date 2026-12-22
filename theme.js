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

  function resolveMode(setting) {
    if (setting === 'light' || setting === 'dark') return setting;
    const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    return prefersDark ? 'dark' : 'light';
  }

  function applyMode(setting) {
    const currentSetting = setting || readSavedSetting();
    const mode = resolveMode(currentSetting);
    document.documentElement.dataset.mode = mode;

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

  window.addEventListener('storage', function (e) {
    if (!e || e.key === STORAGE_KEY || e.key === null) {
      applyMode();
    }
  });

  if (window.matchMedia) {
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () {
      if (readSavedSetting() === 'system') applyMode('system');
    });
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
