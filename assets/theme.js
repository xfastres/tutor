/**
 * Flash-free light/dark theme toggle for static Tutor lesson pages.
 */
(function () {
  'use strict';

  var root = document.documentElement;
  var storageKey = 'teach-theme';
  var colorScheme = window.matchMedia
    ? window.matchMedia('(prefers-color-scheme: dark)')
    : null;
  var isEn = /^en\b/i.test(root.getAttribute('lang') || '');

  function readPreference() {
    try {
      var value = window.localStorage.getItem(storageKey);
      return value === 'light' || value === 'dark' ? value : null;
    } catch (error) {
      return null;
    }
  }

  function savePreference(value) {
    try {
      window.localStorage.setItem(storageKey, value);
    } catch (error) {
      // Theme switching still works for this page when storage is unavailable.
    }
  }

  function currentTheme() {
    var explicitTheme = root.getAttribute('data-theme');
    if (explicitTheme === 'light' || explicitTheme === 'dark') {
      return explicitTheme;
    }
    return colorScheme && colorScheme.matches ? 'dark' : 'light';
  }

  function themeLabel(theme) {
    if (isEn) {
      return theme === 'dark' ? 'Dark' : 'Light';
    }
    return theme === 'dark' ? '深色' : '浅色';
  }

  function updateButton(button) {
    var isDark = currentTheme() === 'dark';
    var nextTheme = isDark ? 'light' : 'dark';
    var targetName = themeLabel(nextTheme);
    var label = isEn ? 'Switch to ' + targetName + ' mode' : '切换到' + targetName + '模式';
    var icon = button.querySelector('.theme-toggle__icon');
    var text = button.querySelector('.theme-toggle__text');

    button.setAttribute('aria-label', label);
    button.setAttribute('title', label);
    if (icon) {
      icon.textContent = isDark ? '☀\uFE0E' : '☾';
    }
    if (text) {
      text.textContent = targetName;
    }
  }

  function announce(status, theme) {
    status.textContent = '';
    window.setTimeout(function () {
      var name = themeLabel(theme);
      status.textContent = isEn ? 'Switched to ' + name + ' mode' : '已切换到' + name + '模式';
    }, 50);
  }

  function mountToggle() {
    if (document.querySelector('[data-theme-toggle]')) {
      return;
    }

    var button = document.createElement('button');
    var icon = document.createElement('span');
    var text = document.createElement('span');
    var status = document.createElement('div');

    button.type = 'button';
    button.className = 'theme-toggle';
    button.setAttribute('data-theme-toggle', '');

    icon.className = 'theme-toggle__icon';
    icon.setAttribute('aria-hidden', 'true');
    text.className = 'theme-toggle__text';

    status.className = 'theme-status sr-only';
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    status.setAttribute('aria-atomic', 'true');

    button.appendChild(icon);
    button.appendChild(text);
    document.body.appendChild(button);
    document.body.appendChild(status);
    updateButton(button);

    button.addEventListener('click', function () {
      var nextTheme = currentTheme() === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', nextTheme);
      savePreference(nextTheme);
      updateButton(button);
      announce(status, nextTheme);
    });

    var followSystemChange = function () {
      if (!root.hasAttribute('data-theme')) {
        updateButton(button);
      }
    };
    if (colorScheme) {
      if (colorScheme.addEventListener) {
        colorScheme.addEventListener('change', followSystemChange);
      } else if (colorScheme.addListener) {
        colorScheme.addListener(followSystemChange);
      }
    }

    window.requestAnimationFrame(function () {
      root.classList.add('theme-ready');
    });
  }

  // Flash-free boot: apply stored theme before first paint
  var savedTheme = readPreference();
  if (savedTheme) {
    root.setAttribute('data-theme', savedTheme);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mountToggle);
  } else {
    mountToggle();
  }
})();
