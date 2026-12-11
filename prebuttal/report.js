(() => {
  const toggles = document.querySelectorAll("input[data-profile]");
  const update = () => {
    let selected = 0;
    for (const toggle of toggles) {
      const id = toggle.dataset.profile;
      const ticks = document.getElementById("line-" + id);
      ticks.toggleAttribute("hidden", !toggle.checked);
      document.getElementById("note-" + id).hidden = !toggle.checked;
      if (toggle.checked) selected++;
    }
    const empty = document.getElementById("no-comparison");
    if (empty) empty.hidden = selected > 0;
  };
  toggles.forEach(toggle => toggle.addEventListener("change", update));
  update();

  const drawers = [...document.querySelectorAll("details.drawer, details.clear-group, details.targets")];
  const expand = document.querySelector("[data-expand]");
  function updateExpand() {
    const allOpen = drawers.length > 0 && drawers.every(d => d.open);
    expand.textContent = allOpen ? "收起全部依据" : "展开全部依据";
    expand.setAttribute("aria-expanded", String(allOpen));
    expand.disabled = !drawers.length;
  }
  expand.addEventListener("click", () => {
    const open = !drawers.every(d => d.open);
    drawers.forEach(d => { d.open = open; });
    updateExpand();
  });
  drawers.forEach(d => d.addEventListener("toggle", updateExpand));
  updateExpand();

  // Open enclosing disclosures before the browser scrolls to a linked promise.
  function reveal(hash) {
    let el = document.getElementById(hash.slice(1));
    while (el) {
      if (el.tagName === "DETAILS") el.open = true;
      el = el.parentElement;
    }
  }
  document.addEventListener("click", event => {
    const link = event.target.closest('a[href^="#"]');
    if (link) reveal(link.hash);
  });
  window.addEventListener("hashchange", () => reveal(location.hash));
  if (location.hash) reveal(location.hash);

  let printState;
  window.addEventListener("beforeprint", () => {
    if (printState) return;
    printState = [...document.querySelectorAll("details")].map(d => [d, d.open]);
    printState.forEach(([d]) => { d.open = true; });
  });
  window.addEventListener("afterprint", () => {
    if (!printState) return;
    printState.forEach(([d, open]) => { d.open = open; });
    printState = null;
    updateExpand();
  });

  const modal = document.getElementById("standards");
  let opener, previousX, previousY;
  for (const button of document.querySelectorAll("[data-standards]")) {
    button.addEventListener("click", () => {
      opener = button;
      previousX = window.scrollX;
      previousY = window.scrollY;
      modal.showModal();
      modal.scrollTop = 0;
      document.documentElement.classList.add("modal-open");
      const targetId = button.dataset.standardsTarget;
      const target = targetId && document.getElementById(targetId);
      if (target && modal.contains(target)) {
        target.focus({preventScroll: true});
        const header = modal.querySelector(".modal-head");
        modal.scrollTop = target.getBoundingClientRect().top - header.getBoundingClientRect().bottom;
      }
    });
  }
  modal.querySelector("[data-close]").addEventListener("click", () => modal.close());
  modal.addEventListener("click", event => {
    if (event.target !== modal) return;
    const r = modal.getBoundingClientRect();
    if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) modal.close();
  });
  modal.addEventListener("close", () => {
    document.documentElement.classList.remove("modal-open");
    if (opener) {
      opener.focus({preventScroll: true});
      window.scrollTo(previousX, previousY);
    }
  });
})();
