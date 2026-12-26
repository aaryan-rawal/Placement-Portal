const palette = ["#1d5a45", "#f0b429", "#5a8f7b", "#a23b2c", "#17231f", "#8a9a5b", "#c97b2a", "#7d8a84"];
for (const canvas of document.querySelectorAll("canvas[data-chart]")) {
  const { type, labels, sets } = JSON.parse(canvas.dataset.chart);
  const round = type === "doughnut" || type === "pie";
  new Chart(canvas, {
    type,
    data: {
      labels,
      datasets: sets.map((set, index) => ({
        label: set.label,
        data: set.data,
        backgroundColor: round || sets.length === 1 ? palette : palette[index],
      })),
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: round || sets.length > 1, position: "bottom" } },
      scales: round ? {} : { y: { beginAtZero: true, ticks: { precision: 0 } } },
    },
  });
}
