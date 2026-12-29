// Progressive enhancement for search sorting & auto-submit
document.addEventListener("DOMContentLoaded", () => {
  const sortSelect = document.getElementById("search-sort");
  const searchForm = document.getElementById("search-filter-form");
  if (sortSelect && searchForm) {
    sortSelect.addEventListener("change", () => searchForm.submit());
  }
});
