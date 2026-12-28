document.addEventListener("DOMContentLoaded", () => {
  const printButton = document.querySelector(".print-chart-button");
  if (printButton) {
    printButton.addEventListener("click", () => window.print());
  }
});
