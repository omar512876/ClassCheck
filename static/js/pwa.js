/* ClassCheck PWA: service-worker registration + friendly install prompt.
 *
 * - Registration is feature-checked and failure-proof: if anything goes
 *   wrong the site simply behaves as a normal website.
 * - Android/desktop Chromium: capture beforeinstallprompt and offer our
 *   own dismissible banner; dismissal is remembered for 30 days.
 * - iOS Safari has no install prompt, so show Share -> Add to Home Screen
 *   instructions instead (only on iOS Safari, only when not installed).
 */
(function () {
  "use strict";

  var DISMISS_KEY = "classcheck-pwa-install-dismissed";
  var DISMISS_DAYS = 30;

  /* --- Service worker ------------------------------------------------- */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker
        .register("/sw.js", { scope: "/" })
        .then(function (registration) {
          /* Check for a newer worker; activation waits for old tabs to
           * close so a teacher never loses form input to a forced reload
           * (pages/assets are network-first, so nothing goes stale). */
          registration.update().catch(function () {});
        })
        .catch(function () {
          /* Offline support is a bonus, never a requirement. */
        });
    });
  }

  /* --- Install banner ------------------------------------------------- */
  var banner = document.getElementById("pwa-install");
  if (!banner) return;

  var installButton = document.getElementById("pwa-install-button");
  var dismissButton = document.getElementById("pwa-install-dismiss");
  var iosHint = document.getElementById("pwa-install-ios");
  var deferredPrompt = null;

  function isStandalone() {
    return (
      window.matchMedia("(display-mode: standalone)").matches ||
      window.navigator.standalone === true
    );
  }

  function recentlyDismissed() {
    try {
      var dismissedAt = Number(window.localStorage.getItem(DISMISS_KEY) || 0);
      return (
        dismissedAt > 0 &&
        Date.now() - dismissedAt < DISMISS_DAYS * 24 * 60 * 60 * 1000
      );
    } catch (error) {
      return false;
    }
  }

  function rememberDismissal() {
    try {
      window.localStorage.setItem(DISMISS_KEY, String(Date.now()));
    } catch (error) {
      /* Private mode etc.: the banner simply may reappear next visit. */
    }
  }

  function showBanner() {
    if (isStandalone() || recentlyDismissed()) return;
    /* Never stack on top of the cookie notice: wait until it is gone. */
    var cookieNotice = document.getElementById("cookie-notice");
    if (cookieNotice && !cookieNotice.hidden) {
      window.setTimeout(showBanner, 1500);
      return;
    }
    banner.hidden = false;
  }

  function hideBanner() {
    banner.hidden = true;
  }

  if (dismissButton) {
    dismissButton.addEventListener("click", function () {
      rememberDismissal();
      hideBanner();
    });
  }

  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    deferredPrompt = event;
    if (iosHint) iosHint.hidden = true;
    if (installButton) installButton.hidden = false;
    showBanner();
  });

  if (installButton) {
    installButton.addEventListener("click", function () {
      if (!deferredPrompt) return;
      deferredPrompt.prompt();
      deferredPrompt.userChoice
        .then(function (choice) {
          if (choice.outcome !== "accepted") rememberDismissal();
          deferredPrompt = null;
          hideBanner();
        })
        .catch(function () {
          deferredPrompt = null;
          hideBanner();
        });
    });
  }

  window.addEventListener("appinstalled", function () {
    deferredPrompt = null;
    hideBanner();
  });

  /* iOS Safari: no beforeinstallprompt, so teach the manual route. Other
   * iOS browsers cannot add to the Home Screen the same way, so only
   * Safari (not CriOS/FxiOS/EdgiOS) gets the hint. */
  var userAgent = window.navigator.userAgent || "";
  var isIos = /iPhone|iPad|iPod/.test(userAgent);
  var isIosSafari =
    isIos && /Safari/.test(userAgent) && !/CriOS|FxiOS|EdgiOS|OPiOS/.test(userAgent);
  if (isIosSafari && !isStandalone()) {
    if (installButton) installButton.hidden = true;
    if (iosHint) iosHint.hidden = false;
    showBanner();
  }
})();
