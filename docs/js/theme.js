/**
 * theme.js - Theme toggle, dynamic favicon, theme-color meta & PWA detection
 */

import { state, elements, COMPACT_LAYOUT_QUERY, isCompactLayout } from './state.js';
import {
  getStoredTheme,
  setStoredTheme,
  getStoredLangMode,
  setStoredLangMode,
  getStoredFontScale,
  setStoredFontScale,
  getStoredFontWeight,
  setStoredFontWeight
} from './storage.js';
import { lightenHexColor, colorToRgba, getFocusableElements, activateFocusTrap } from './utils.js';

let readerPrefsLastFocus = null;
let releaseReaderPrefsTrap = null;

export function detectPwaMode() {
  const isStandalone = (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) || window.navigator.standalone === true;
  if (isStandalone) {
    document.documentElement.classList.add('is-pwa');
  }
  return isStandalone;
}

export function updateThemeColorMeta(theme) {
  const themeColor = theme === 'dark' ? '#151412' : '#FAF8F4';
  const themeColorMeta = document.querySelector('meta[name="theme-color"]');
  if (themeColorMeta) {
    themeColorMeta.setAttribute('content', themeColor);
  }
}

export function updateDynamicFavicon(bgHex) {
  const faviconEl = document.getElementById('dynamic-favicon');
  if (!faviconEl) return;
  const safeHex = (typeof bgHex === 'string' && /^#[0-9a-fA-F]{3,8}$/.test(bgHex.trim()))
    ? bgHex.trim()
    : '#0A2540';
  const svgXml = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <rect width="32" height="32" rx="7" fill="${safeHex}" />
  <rect x="6" y="12" width="2.6" height="8" rx="1.3" fill="#ffffff" />
  <rect x="10.2" y="8" width="2.6" height="16" rx="1.3" fill="#ffffff" />
  <rect x="14.4" y="10.5" width="2.6" height="11" rx="1.3" fill="#ffffff" />
  <rect x="19.2" y="9.5" width="7" height="2.4" rx="1.2" fill="#ffffff" opacity="0.92" />
  <rect x="19.2" y="14.8" width="7" height="2.4" rx="1.2" fill="#ffffff" opacity="0.92" />
  <rect x="19.2" y="20.1" width="4.8" height="2.4" rx="1.2" fill="#ffffff" opacity="0.78" />
</svg>`;
  faviconEl.href = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svgXml)}`;
}

export function applyShowTheme(show) {
  const id = show ? show.id : 'airshow';
  let lightAccent = '#0A2540';
  let darkAccent = '#78B2DF';

  if (id === 'tal' || (show && show.accent_color && show.accent_color.toLowerCase().includes('2d6a4f'))) {
    lightAccent = '#2D6A4F';
    darkAccent = '#74C69D';
  } else if (id === 'sinica' || (show && show.accent_color && show.accent_color.toLowerCase().includes('9b2226'))) {
    lightAccent = '#9B2226';
    darkAccent = '#DF7A74';
  } else if (id === 'airshow') {
    lightAccent = '#0A2540';
    darkAccent = '#78B2DF';
  } else if (show && show.accent_color) {
    lightAccent = show.accent_color;
    darkAccent = lightenHexColor(show.accent_color);
  }

  document.documentElement.style.setProperty('--show-accent-light', lightAccent);
  document.documentElement.style.setProperty('--show-accent-dark', darkAccent);
  document.documentElement.style.setProperty('--show-accent', lightAccent);

  const currentTheme = document.documentElement.getAttribute('data-theme') || 'light';
  const isDark = currentTheme === 'dark';
  const activeAccent = isDark ? darkAccent : lightAccent;
  const tintAlpha = isDark ? 0.15 : 0.10;
  const subtleAlpha = isDark ? 0.07 : 0.05;

  document.documentElement.style.setProperty('--accent-primary', activeAccent);
  document.documentElement.style.setProperty('--accent-tint', colorToRgba(activeAccent, tintAlpha));
  document.documentElement.style.setProperty('--accent-subtle', colorToRgba(activeAccent, subtleAlpha));

  updateDynamicFavicon(lightAccent);
}

export function setTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  setStoredTheme(theme);
  updateThemeColorMeta(theme);

  if (elements.iconSun && elements.iconMoon) {
    if (theme === 'dark') {
      elements.iconSun.style.display = 'block';
      elements.iconMoon.style.display = 'none';
    } else {
      elements.iconSun.style.display = 'none';
      elements.iconMoon.style.display = 'block';
    }
  }

  if (state.currentShow) {
    applyShowTheme(state.currentShow);
  }
  syncReaderPrefsUI();
}

export function toggleTheme() {
  const currentTheme = document.documentElement.getAttribute('data-theme') || 'light';
  const nextTheme = currentTheme === 'dark' ? 'light' : 'dark';
  setTheme(nextTheme);
}

export function initTheme() {
  const savedTheme = getStoredTheme();
  const systemPrefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  const theme = savedTheme || (systemPrefersDark ? 'dark' : 'light');
  setTheme(theme);
}

export function setLanguageMode(mode) {
  state.currentLangMode = mode;
  document.body.setAttribute('data-lang-mode', mode);
  setStoredLangMode(mode);

  document.querySelectorAll('.segment-btn').forEach(btn => {
    const isActive = btn.getAttribute('data-mode') === mode;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
  });
}

export function cycleLanguageMode() {
  const modes = ['bilingual', 'zh', 'en'];
  const currentIndex = modes.indexOf(state.currentLangMode);
  const nextIndex = (currentIndex + 1) % modes.length;
  setLanguageMode(modes[nextIndex]);
}

export function initLanguageMode() {
  const savedMode = getStoredLangMode();
  setLanguageMode(savedMode);

  document.querySelectorAll('.segment-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const mode = btn.getAttribute('data-mode');
      if (mode) setLanguageMode(mode);
    });
  });
}

/* ==========================================================================
   Reader Typography & Appearance Popover (Aa: Font Size, Weight, Theme)
   ========================================================================== */
export function getEffectiveFontWeight() {
  if (state.currentFontWeight === 'standard' || state.currentFontWeight === 'crisp') {
    return state.currentFontWeight;
  }
  return isCompactLayout() ? 'crisp' : 'standard';
}

export function syncReaderPrefsUI() {
  const { readerPrefsPopover } = elements;
  if (!readerPrefsPopover) return;

  const activeScale = state.currentFontScale || 'standard';
  const activeWeight = getEffectiveFontWeight();
  const activeTheme = document.documentElement.getAttribute('data-theme') || 'light';

  readerPrefsPopover.querySelectorAll('[data-font-scale]').forEach(btn => {
    const isActive = btn.dataset.fontScale === activeScale;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
  });
  readerPrefsPopover.querySelectorAll('[data-font-weight]').forEach(btn => {
    const isActive = btn.dataset.fontWeight === activeWeight;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
  });
  readerPrefsPopover.querySelectorAll('[data-theme-choice]').forEach(btn => {
    const isActive = btn.dataset.themeChoice === activeTheme;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
  });
}

export function setFontScale(scale, save = true) {
  if (!['standard', 'large', 'xlarge'].includes(scale)) scale = 'standard';
  state.currentFontScale = scale;
  document.documentElement.setAttribute('data-font-scale', scale);
  if (save) setStoredFontScale(scale);
  syncReaderPrefsUI();
}

export function setFontWeight(weight, save = true) {
  if (weight === 'standard' || weight === 'crisp') {
    state.currentFontWeight = weight;
    document.documentElement.setAttribute('data-font-weight', weight);
    if (save) setStoredFontWeight(weight);
  } else {
    state.currentFontWeight = null;
    document.documentElement.removeAttribute('data-font-weight');
  }
  syncReaderPrefsUI();
}

export function openReaderPrefs() {
  const { readerPrefsPopover, readerPrefsBackdrop, readerPrefsBtn } = elements;
  if (!readerPrefsPopover) return;
  readerPrefsLastFocus = document.activeElement instanceof HTMLElement ? document.activeElement : readerPrefsBtn;
  syncReaderPrefsUI();
  readerPrefsPopover.classList.add('visible');
  if (readerPrefsBackdrop) readerPrefsBackdrop.classList.add('visible');
  if (readerPrefsBtn) {
    readerPrefsBtn.classList.add('active');
    readerPrefsBtn.setAttribute('aria-expanded', 'true');
  }
  if (releaseReaderPrefsTrap) releaseReaderPrefsTrap();
  releaseReaderPrefsTrap = activateFocusTrap(readerPrefsPopover);
  requestAnimationFrame(() => {
    const activeTarget = readerPrefsPopover.querySelector('.prefs-seg-btn.active') || getFocusableElements(readerPrefsPopover)[0];
    if (activeTarget) activeTarget.focus({ preventScroll: true });
  });
}

export function closeReaderPrefs(restoreFocus = false) {
  const { readerPrefsPopover, readerPrefsBackdrop, readerPrefsBtn } = elements;
  const wasVisible = Boolean(readerPrefsPopover && readerPrefsPopover.classList.contains('visible'));
  if (readerPrefsPopover) readerPrefsPopover.classList.remove('visible');
  if (readerPrefsBackdrop) readerPrefsBackdrop.classList.remove('visible');
  if (readerPrefsBtn) {
    readerPrefsBtn.classList.remove('active');
    readerPrefsBtn.setAttribute('aria-expanded', 'false');
  }
  if (releaseReaderPrefsTrap) {
    releaseReaderPrefsTrap();
    releaseReaderPrefsTrap = null;
  }
  if (wasVisible && restoreFocus && readerPrefsLastFocus && document.contains(readerPrefsLastFocus)) {
    readerPrefsLastFocus.focus({ preventScroll: true });
  }
  readerPrefsLastFocus = null;
}

export function toggleReaderPrefs() {
  const { readerPrefsPopover } = elements;
  if (readerPrefsPopover && readerPrefsPopover.classList.contains('visible')) {
    closeReaderPrefs(true);
  } else {
    openReaderPrefs();
  }
}

export function initReaderPrefs() {
  const savedScale = getStoredFontScale();
  const savedWeight = getStoredFontWeight();
  setFontScale(savedScale, false);
  setFontWeight(savedWeight, false);

  const { readerPrefsBtn, readerPrefsBackdrop, readerPrefsPopover } = elements;
  if (readerPrefsBtn) {
    readerPrefsBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleReaderPrefs();
    });
  }
  if (readerPrefsBackdrop) {
    readerPrefsBackdrop.addEventListener('click', () => closeReaderPrefs(true));
  }
  if (readerPrefsPopover) {
    readerPrefsPopover.querySelectorAll('[data-font-scale]').forEach(btn => {
      btn.addEventListener('click', () => setFontScale(btn.dataset.fontScale, true));
    });
    readerPrefsPopover.querySelectorAll('[data-font-weight]').forEach(btn => {
      btn.addEventListener('click', () => setFontWeight(btn.dataset.fontWeight, true));
    });
    readerPrefsPopover.querySelectorAll('[data-theme-choice]').forEach(btn => {
      btn.addEventListener('click', () => setTheme(btn.dataset.themeChoice));
    });
  }

  if (window.matchMedia) {
    const mq = window.matchMedia(COMPACT_LAYOUT_QUERY);
    const onMqChange = () => {
      if (!state.currentFontWeight) {
        syncReaderPrefsUI();
      }
    };
    if (mq.addEventListener) {
      mq.addEventListener('change', onMqChange);
    }
  }
}
