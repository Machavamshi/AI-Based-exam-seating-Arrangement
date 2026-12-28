document.addEventListener("DOMContentLoaded", () => {
  const sidebarToggle = document.querySelector("[data-sidebar-toggle]");
  const sidebarClose = document.querySelector("[data-sidebar-close]");

  const closeSidebar = () => document.body.classList.remove("sidebar-open");
  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", () => {
      document.body.classList.toggle("sidebar-open");
    });
  }
  if (sidebarClose) {
    sidebarClose.addEventListener("click", closeSidebar);
  }
  document.querySelectorAll(".sidebar-link").forEach((link) => {
    link.addEventListener("click", closeSidebar);
  });

  const roomSelect = document.querySelector("[data-grid-fields]");
  if (roomSelect) {
    const gridFields = document.getElementById(roomSelect.dataset.gridFields);
    const toggleGridFields = () => {
      const isAllRooms = roomSelect.value === "all";
      gridFields.classList.toggle("is-disabled", isAllRooms);
      gridFields.querySelectorAll("input").forEach((input) => {
        input.disabled = isAllRooms;
        if (isAllRooms) input.value = "";
      });
    };
    roomSelect.addEventListener("change", toggleGridFields);
    toggleGridFields();
  }

  const globalSearch = document.querySelector(".global-search input");
  document.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (globalSearch) globalSearch.focus();
    }
    if (event.key === "Escape") closeSidebar();
  });
});
