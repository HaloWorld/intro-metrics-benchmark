(() => {
  const toggles = document.querySelectorAll("input[data-profile]");
  const update = () => {
    let selected = 0;
    for (const toggle of toggles) {
      const id = toggle.dataset.profile;
      document.getElementById("line-" + id).toggleAttribute("hidden", !toggle.checked);
      document.getElementById("note-" + id).hidden = !toggle.checked;
      if (toggle.checked) selected++;
    }
    const empty = document.getElementById("no-comparison");
    if (empty) empty.hidden = selected > 0;
  };
  toggles.forEach(toggle => toggle.addEventListener("change", update));
  update();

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
