/* Small stand-in for the Claude dashboard runtime, so the page runs anywhere.
   Provides dash.data, dash.draw, dash.calc, dash.colors, dash.setLink and dash.onData. */
(function () {
  const SOURCES = {
    players: { url: 'data/all_players.csv', format: 'csv' },
    league: { url: 'data/league.csv', format: 'csv' },
    games: { url: 'data/games.csv', format: 'csv' },
    schedule: { url: 'data/schedule.csv', format: 'csv' },
  };
  const state = {};          // dataset id -> { status, data, columns, message }
  const calcs = {};          // calc id -> { inputs, fn }
  const calcCache = {};      // calc id -> result
  const draws = new Map();   // drawing name -> fn
  const onDataFns = [];
 
  for (const id of Object.keys(SOURCES)) state[id] = { status: 'loading', data: [], columns: [] };
 
  const dash = {
    colors: ['#4f6bed', '#e0912f', '#2f9e74', '#c4508a', '#7c5cd6', '#2b9bc4', '#b9772e', '#5d6b7a'],
 
    data(id) {
      if (state[id]) {
        const s = state[id];
        const out = { status: s.status, data: s.data, message: s.message || '', refreshing: false, truncated: false };
        Object.defineProperty(out, 'columns', { value: s.columns, enumerable: false });
        return out;
      }
      if (calcs[id]) {
        const c = calcs[id];
        const inputs = c.inputs.map((i) => dash.data(i));
        const bad = inputs.find((d) => d.status !== 'ok');
        if (bad) return { status: bad.status === 'error' ? 'error' : 'loading', data: null };
        if (!(id in calcCache)) {
          try { calcCache[id] = c.fn(...inputs.map((d) => d.data)); }
          catch (e) { console.error('calc ' + id, e); return { status: 'error', data: null, message: String(e) }; }
        }
        return { status: 'ok', data: calcCache[id] };
      }
      return { status: 'missing', data: [] };
    },
 
    calc(id, def) { calcs[id] = def; },
 
    draw(name, fn) {
      if (typeof fn === 'function') { draws.set(name, fn); return; }
      const f = draws.get(name);
      if (!f) return;
      for (const el of document.querySelectorAll(`[data-draw="${name}"]`)) {
        try { f(el); } catch (e) { console.error('draw ' + name, e); }
      }
    },
 
    onData(fn) { onDataFns.push(fn); try { fn(); } catch (e) { console.error(e); } },
 
    setLink(name) {
      try { history.replaceState(null, '', '#' + name); } catch (e) { /* ignore */ }
    },
  };
 
  function drawAll() {
    for (const fn of onDataFns) { try { fn(); } catch (e) { console.error(e); } }
    for (const name of draws.keys()) dash.draw(name);
    // Clear any loading placeholders left behind.
    for (const el of document.querySelectorAll('.dash-skeleton')) el.classList.remove('dash-skeleton');
  }
 
  async function load() {
    await Promise.all(Object.entries(SOURCES).map(async ([id, src]) => {
      try {
        const res = await fetch(src.url + '?v=' + Date.now());
        if (!res.ok) throw new Error(res.status + ' ' + res.statusText);
        const text = await res.text();
        const rows = d3.csvParse(text, (r) => {
          for (const k of Object.keys(r)) if (r[k] === '') r[k] = null;
          return r;
        });
        state[id] = { status: 'ok', data: rows.slice(), columns: rows.columns || [] };
      } catch (e) {
        console.error('load ' + id, e);
        state[id] = { status: 'error', data: [], columns: [], message: String(e) };
      }
    }));
    for (const k of Object.keys(calcCache)) delete calcCache[k];
    drawAll();
    try {
      const meta = await (await fetch('data/meta.json?v=' + Date.now())).json();
      for (const el of document.querySelectorAll('[data-asof]')) {
        const d = new Date(meta.updated);
        el.textContent = isNaN(d) ? meta.updated : d.toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
      }
    } catch (e) { /* no meta file yet */ }
  }
 
  let t = null;
  window.addEventListener('resize', () => { clearTimeout(t); t = setTimeout(drawAll, 200); });
 
  window.dash = dash;
  window.dashBoot = load;
})();
 
