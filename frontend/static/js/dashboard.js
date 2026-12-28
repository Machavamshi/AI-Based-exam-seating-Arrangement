document.addEventListener("DOMContentLoaded", () => {
  const canvas = document.getElementById("room-utilization-chart");
  const dataElement = document.getElementById("room-utilization-data");
  if (!canvas || !dataElement || !window.Chart) return;

  let rooms;
  try {
    rooms = JSON.parse(dataElement.textContent);
  } catch (error) {
    console.error("Could not read room utilization data.", error);
    return;
  }

  new window.Chart(canvas, {
    type: "bar",
    data: {
      labels: rooms.map((room) => room.room_name),
      datasets: [
        {
          label: "Allocated",
          data: rooms.map((room) => room.allocated),
          backgroundColor: "#5847e8",
          borderRadius: 6,
          maxBarThickness: 28,
        },
        {
          label: "Available",
          data: rooms.map((room) => Math.max(0, room.capacity - room.allocated)),
          backgroundColor: "#e5e8f2",
          borderRadius: 6,
          maxBarThickness: 28,
        },
      ],
    },
    options: {
      indexAxis: "y",
      maintainAspectRatio: false,
      responsive: true,
      plugins: {
        legend: {
          position: "bottom",
          labels: { usePointStyle: true, pointStyle: "circle", boxWidth: 7, padding: 18 },
        },
        tooltip: { mode: "index", intersect: false },
      },
      scales: {
        x: {
          beginAtZero: true,
          stacked: true,
          grid: { color: "#f0f1f6" },
          ticks: { precision: 0 },
        },
        y: { stacked: true, grid: { display: false } },
      },
    },
  });
});
