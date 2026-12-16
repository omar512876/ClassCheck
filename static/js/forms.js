// Small progressive enhancements. Every form still works without this file.
(function () {
  "use strict";

  // Textareas marked data-autogrow start as one line and grow with each Enter.
  function fit(el) {
    var max = Math.round(window.innerHeight * 0.6);
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, max) + "px";
    el.style.overflowY = el.scrollHeight > max ? "auto" : "hidden";
  }

  // data-count-target="id" + data-count-mode="lines|words" + data-count-unit="student"
  function count(el) {
    var out = document.getElementById(el.dataset.countTarget);
    if (!out) return;
    var text = el.value, n;
    if (el.dataset.countMode === "words") {
      n = text.trim() ? text.trim().split(/\s+/).length : 0;
    } else {
      n = text.split("\n").filter(function (line) { return line.trim() !== ""; }).length;
    }
    var lang = (document.documentElement.lang || "en").split("-")[0];
    var units = {
      en: { word: ["word", "words"], student: ["student", "students"], item: ["item", "items"] },
      fr: { word: ["mot", "mots"], student: ["élève", "élèves"], item: ["élément", "éléments"] },
      ar: { word: ["كلمة", "كلمات"], student: ["طالب", "طلاب"], item: ["عنصر", "عناصر"] }
    };
    var pair = (units[lang] || units.en)[el.dataset.countUnit] || (units[lang] || units.en).item;
    out.textContent = n + " " + (n === 1 ? pair[0] : pair[1]);
    var min = parseInt(el.dataset.countMin || "0", 10);
    out.classList.toggle("count-low", min > 0 && n > 0 && n < min);
  }

  document.querySelectorAll("textarea").forEach(function (el) {
    var grow = el.hasAttribute("data-autogrow");
    var counts = el.hasAttribute("data-count-target");
    if (!grow && !counts) return;
    function update() {
      if (grow) fit(el);
      if (counts) count(el);
    }
    el.addEventListener("input", update);
    window.addEventListener("resize", update);
    update();
  });

  // "Select all" checkbox for a group: <input type="checkbox" data-select-all="group">
  document.querySelectorAll("[data-select-all]").forEach(function (master) {
    var boxes = document.querySelectorAll('input[type="checkbox"][data-group="' + master.dataset.selectAll + '"]');
    master.addEventListener("change", function () {
      boxes.forEach(function (box) { box.checked = master.checked; });
    });
  });

  // Forms marked data-confirm-form open a confirmation pop-out (a native
  // <dialog>) instead of submitting straight away. Confirming inside the
  // pop-out submits the form; the confirmation is re-checked on the server.
  document.querySelectorAll("form[data-confirm-form]").forEach(function (form) {
    var dialog = form.querySelector("dialog.confirm-dialog");
    var confirmButton = form.querySelector("[data-confirm-submit]");
    var checkbox = form.querySelector('input[type="checkbox"]');
    if (!dialog || !confirmButton || !checkbox || typeof dialog.showModal !== "function") return;

    var usernameInput = form.querySelector('input[name="confirm_username"]');
    var cancelButton = form.querySelector("[data-dialog-cancel]");

    function isConfirmed() {
      if (!checkbox.checked) return false;
      if (usernameInput) {
        return usernameInput.value === usernameInput.dataset.expectedUsername;
      }
      return true;
    }

    function updateConfirmButton() {
      confirmButton.disabled = !isConfirmed();
    }

    checkbox.addEventListener("change", updateConfirmButton);
    if (usernameInput) {
      usernameInput.addEventListener("input", updateConfirmButton);
    }
    if (cancelButton) {
      cancelButton.addEventListener("click", function () {
        dialog.close();
      });
    }
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) dialog.close();
    });
    confirmButton.addEventListener("click", function () {
      form.dataset.confirmed = "yes";
    });
    form.addEventListener("submit", function (event) {
      if (form.dataset.confirmed === "yes") return;
      if (dialog.open && isConfirmed()) {
        form.dataset.confirmed = "yes";
        return;
      }
      event.preventDefault();
      updateConfirmButton();
      if (!dialog.open) dialog.showModal();
      if (cancelButton) cancelButton.focus();
    });
    updateConfirmButton();
  });

})();
