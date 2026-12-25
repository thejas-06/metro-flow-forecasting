export const API_BASE = window.location.origin;

async function request(path, body) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 30000);
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      signal: controller.signal,
      ...(body ? { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body) } : {})
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      const detail = data?.detail;
      const message = Array.isArray(detail)
        ? detail.map(item => `${item.loc?.slice(1).join('.') || 'Input'}: ${item.msg}`).join('; ')
        : typeof detail === 'string' ? detail : `Request failed (${res.status}). Please try again.`;
      throw new Error(message);
    }
    if (!data) throw new Error('The server returned an invalid response.');
    return data;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('The request timed out. Please try again.');
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

export const fetchStations = () => request('/api/stations');
export const fetchSinglePrediction = (station, date, hour) =>
  request('/api/predict/single', { station, date, hour: Number(hour) });
export const fetchForecast = (station, date) =>
  request('/api/predict/forecast', { station, date });
