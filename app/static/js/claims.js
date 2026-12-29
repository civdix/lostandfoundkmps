// Progressive enhancement for claim review confirmation & modal helpers
document.addEventListener("DOMContentLoaded", () => {
  const rejectBtns = document.querySelectorAll("[data-confirm]");
  rejectBtns.forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      const msg = btn.getAttribute("data-confirm");
      if (msg && !window.confirm(msg)) {
        ev.preventDefault();
      }
    });
  });
});
