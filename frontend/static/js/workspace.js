(() => {
  const toggle = document.getElementById('sidebar-toggle');
  const scrim = document.getElementById('sidebar-scrim');
  const mobile = () => window.matchMedia('(max-width: 900px)').matches;
  const close = () => { document.body.classList.remove('sidebar-open'); if (scrim) scrim.hidden = true; if (toggle) toggle.setAttribute('aria-expanded', mobile() ? 'false' : 'true'); };
  if (toggle) {
    toggle.setAttribute('aria-expanded', mobile() ? 'false' : 'true');
    toggle.addEventListener('click', () => {
      if (mobile()) {
        const open = document.body.classList.toggle('sidebar-open');
        scrim.hidden = !open;
        toggle.setAttribute('aria-expanded', String(open));
      } else {
        const compact = document.body.classList.toggle('sidebar-compact');
        toggle.setAttribute('aria-expanded', String(!compact));
      }
    });
    scrim.addEventListener('click', close);
    document.addEventListener('keydown', event => { if (event.key === 'Escape') { close(); toggle.focus(); } });
    window.addEventListener('resize', close);
  }
  const data = document.getElementById('activity-chart-data');
  const canvas = document.getElementById('activity-chart');
  if (data && canvas && window.Chart) {
    const chart = JSON.parse(data.textContent);
    const secretary = document.body.classList.contains('secretary-workspace');
    const axisLabels = secretary ? {color: '#50654f', font: {size: 12, family: 'Segoe UI, system-ui, sans-serif'}} : {};
    if (chart.values.length) new Chart(canvas, {type: 'bar', data: {labels: chart.labels, datasets: [{data: chart.values, backgroundColor: '#4c8160', borderRadius: 4, maxBarThickness: 32}]}, options: {responsive: true, maintainAspectRatio: false, plugins: {legend: {display: false}}, scales: {y: {beginAtZero: true, ticks: {precision: 0, ...axisLabels}, grid: {color: '#eef2eb'}, border: {display: false}}, x: {grid: {display: false}, border: {display: false}, ticks: secretary ? axisLabels : {font: {size: 10}, color: '#869580'}}}}});
  }
})();
