"use strict";

(() => {
  const root = document.documentElement;
  const storageKey = "dellivery-theme";
  let activeTransition = null;

  function readTheme() {
    try {
      return localStorage.getItem(storageKey) === "dark" ? "dark" : "light";
    } catch {
      return "light";
    }
  }

  function reflect() {
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
      button.setAttribute("aria-pressed", String(root.dataset.theme === "dark"));
    });
  }

  function apply(theme) {
    root.dataset.theme = theme;
    try {
      localStorage.setItem(storageKey, theme);
    } catch {
      // Theme still works if storage is unavailable.
    }
    reflect();
  }

  let intendedTheme = readTheme();
  root.dataset.theme = intendedTheme;

  function bind() {
    reflect();
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
      button.addEventListener("click", (event) => {
        const next = intendedTheme === "dark" ? "light" : "dark";
        intendedTheme = next;
        if (
          !document.startViewTransition ||
          window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
        ) {
          apply(next);
          return;
        }
        if (activeTransition) {
          const prior = activeTransition;
          activeTransition = null;
          prior.skipTransition?.();
          delete root.dataset.themeTransition;
          apply(next);
          return;
        }

        const rect = button.getBoundingClientRect();
        const x = event.detail ? event.clientX : rect.left + rect.width / 2;
        const y = event.detail ? event.clientY : rect.top + rect.height / 2;
        const radius = Math.ceil(
          Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)),
        );
        root.style.setProperty("--theme-origin-x", x + "px");
        root.style.setProperty("--theme-origin-y", y + "px");
        root.style.setProperty("--theme-radius", radius + "px");
        root.dataset.themeTransition = "";

        try {
          const transition = document.startViewTransition(() => {
            if (intendedTheme === next) apply(next);
          });
          activeTransition = transition;
          const clear = () => {
            if (activeTransition !== transition) return;
            delete root.dataset.themeTransition;
            activeTransition = null;
          };
          transition.finished.then(clear, () => {
            if (activeTransition === transition && intendedTheme === next) apply(next);
            clear();
          });
        } catch {
          delete root.dataset.themeTransition;
          apply(next);
        }
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind, { once: true });
  } else {
    bind();
  }
})();
