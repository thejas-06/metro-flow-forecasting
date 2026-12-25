// Local, keyboard-accessible hourly chart. The main forecast includes the exact values in a table.
function draw(containerId, data) {
  const container = document.getElementById(containerId);
  const list = document.createElement('div');
  list.className = 'hour-bars';
  const caption = document.createElement('p');
  caption.className = 'hour-caption';
  caption.textContent = 'Select an hour to inspect estimated boardings.';
  const scale = Math.max(1, ...data.hourly_forecast.map(p => p.predicted_boarding));
  for (const p of data.hourly_forecast) {
    const bar = document.createElement('button');
    bar.type = 'button';
    bar.className = p.is_peak_hour ? 'hour-bar peak' : 'hour-bar';
    bar.style.height = `${Math.max(2, 100 * p.predicted_boarding / scale)}%`;
    bar.title = `${p.time_label}: ${p.predicted_boarding.toLocaleString()} boardings`;
    bar.setAttribute('aria-label', bar.title);
    const inspect = () => { caption.textContent = bar.title; };
    for (const event of ['focus', 'mouseenter', 'click']) bar.addEventListener(event, inspect);
    list.appendChild(bar);
  }
  const axis = document.createElement('div');
  axis.className = 'hour-axis';
  for (const hour of ['00:00', '06:00', '12:00', '18:00', '23:00']) {
    const tick = document.createElement('span');
    tick.textContent = hour;
    axis.appendChild(tick);
  }
  container.replaceChildren(list, axis, caption);
}

export const renderMainChart = data => draw('forecastChart', data);
export const renderModalChart = data => draw('modalForecastChart', data);
export const destroyModalChart = () => document.getElementById('modalForecastChart').replaceChildren();
