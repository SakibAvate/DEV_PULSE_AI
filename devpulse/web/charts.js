// SVG charts use CSS colors and local data only.
export const number = value => value.toLocaleString("en-US");
export const dateText = (iso, year = false) => new Date(iso).toLocaleDateString("en-US", {
  day: "numeric", month: "short", year: year ? "numeric" : undefined, timeZone: "UTC",
});

const line = (points) => points.map(([x, y], i) => {
  if (!i) return `M${x} ${y}`;
  const [lastX, lastY] = points[i - 1];
  const delta = (x - lastX) * 0.36;
  return `C${lastX + delta} ${lastY},${x - delta} ${y},${x} ${y}`;
}).join("");

function gradient(id, color, opacity) {
  return `<defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1">
    <stop stop-color="var(--${color})" stop-opacity="${opacity}"/>
    <stop offset="1" stop-color="var(--${color})" stop-opacity="0"/>
  </linearGradient></defs>`;
}

export function sparkline(rows, key, color) {
  const raw = rows.map(row => row[key]);
  // Plot at most 30 points. Leave gaps on days without a first review.
  const size = Math.ceil(raw.length / 30);
  const values = [];
  for (let i = 0; i < raw.length; i += size) {
    const chunk = raw.slice(i, i + size).filter(v => v !== null);
    values.push(chunk.length ? chunk.reduce((a, b) => a + b, 0) / chunk.length : null);
  }
  const max = Math.max(1, ...values);
  const id = `spark-${key}`;
  let paths = "", segment = [];
  values.forEach((v, i) => {
    if (v !== null) segment.push([i * 110 / (values.length - 1), 39 - 36 * v / max]);
    if (segment.length && (v === null || i === values.length - 1)) {
      const d = line(segment);
      paths += `<path d="${d}V44H${segment[0][0]}Z" fill="url(#${id})"/>
        <path d="${d}" stroke="var(--${color})" stroke-width="2" fill="none"/>`;
      segment = [];
    }
  });
  return `<svg class="spark" viewBox="0 0 110 44" aria-hidden="true">${gradient(id, color, .3)}${paths}</svg>`;
}

export const bands = [
  ["Under 1h", "lime"], ["1–4h", "violet"], ["4–12h", "cyan"],
  ["12–24h", "gold"], ["24h+", "coral"],
];

export function donut(counts) {
  const total = counts.reduce((a, b) => a + b, 0);
  if (!total) return '<p class="empty">No first reviews in this period.</p>';
  let offset = 0;
  const arcs = counts.map((n, i) => {
    const share = n / total * 100;
    const gap = n === total ? 0 : Math.min(.7, share / 3);
    const arc = `<circle cx="90" cy="90" r="75" pathLength="100" fill="none" stroke-width="19"
      stroke="var(--${bands[i][1]})" stroke-dasharray="${share - gap} ${100 - share + gap}"
      stroke-dashoffset="${-offset - gap / 2}" transform="rotate(-90 90 90)">
      <title>${bands[i][0]} · ${n} PRs</title></circle>`;
    offset += share;
    return n ? arc : "";
  }).join("");
  return `<div class="distribution">
    <div class="donut"><svg viewBox="0 0 180 180" aria-hidden="true">${arcs}</svg>
    <div><strong>${number(total)}</strong><span>PRs reviewed</span></div></div>
    <ul>${bands.map(([label, color], i) => `<li><i class="dot ${color}"></i>${label}
      <b>${counts[i]}</b><span>${(100 * counts[i] / total).toFixed(1)}%</span></li>`).join("")}</ul>
  </div>`;
}

function grouped(series, weekly) {
  const result = [];
  const step = weekly ? 7 : 1;
  for (let end = series.length; end > 0; end -= step) {
    const slice = series.slice(Math.max(0, end - step), end);
    const first = dateText(slice[0].date);
    const label = slice.length > 1 ? first + " – " + dateText(slice.at(-1).date) : first;
    const item = { first, label };
    for (const key of Object.keys(seriesInfo)) {
      if (!(key in slice[0])) continue;
      item[key] = slice.reduce((sum, row) => sum + row[key], 0);
    }
    result.unshift(item);
  }
  return result;
}

const seriesInfo = {
  observed: ["Actual", "lime"], estimate: ["Forecast", "violet"],
  commits: ["Commits", "lime"], merged: ["Merged PRs", "violet"],
  additions: ["Added", "lime"], deletions: ["Deleted", "coral"],
  successful: ["Successful", "cyan"], failed: ["Failed", "coral"],
};

// Use a human-readable tick interval with four or five horizontal guides.
function ticks(max) {
  const unit = Math.pow(10, Math.floor(Math.log10(Math.max(1, max / 4))));
  const step = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].map(x => x * unit)
    .find(x => Number.isInteger(x) && x * 5 >= max);
  return { step, count: Math.max(2, Math.ceil(max / step)) };
}

export function plot(el, series, weekly, keys) {
  const rows = grouped(series, weekly);
  const bars = el.id === "delivery";
  const width = Math.max(220, el.clientWidth), height = el.clientHeight;
  const left = keys.includes("observed") ? 51 : keys.includes("additions") ? 47 : 34;
  const right = width - 21, top = 9, bottom = height - 30;
  const stride = (right - left) / (rows.length - (bars ? 0 : 1));
  const x = i => left + (i + (bars ? .5 : 0)) * stride;
  const max = Math.max(1, ...rows.map(row => bars ? row.successful + row.failed :
    Math.max(...keys.map(key => row[key]))));
  const { step, count } = ticks(max);
  const y = value => bottom - (bottom - top) * value / (count * step);
  let svg = "";
  for (let i = 0; i <= count; i++) {
    const level = y(i * step);
    const tick = i * step >= 10000 ? number(i * step / 1000) + "k" : i * step;
    svg += `<text x="${left - 11}" y="${level + 4}" text-anchor="end">${tick}</text>
      <path class="guide" d="M${left} ${level}H${right}"/>`;
  }
  const labels = Math.min(rows.length, Math.max(2, Math.floor((right - left) / 74) + 1));
  for (let i = 0; i < labels; i++) {
    const index = Math.round(i * (rows.length - 1) / (labels - 1));
    svg += `<text x="${x(index)}" y="${height - 4}" text-anchor="middle">${rows[index].first}</text>`;
  }
  if (bars) {
    const w = Math.min(32, stride * .61);
    rows.forEach((row, i) => {
      const start = x(i) - w / 2;
      const a = y(row.successful), b = y(row.successful + row.failed);
      svg += `<rect x="${start}" y="${a}" width="${w}" height="${bottom - a}" rx="${Math.min(3, w / 4)}" fill="var(--cyan)"/>`;
      if (row.failed) svg += `<rect x="${start}" y="${b}" width="${w}" height="${a - b}" rx="2" fill="var(--coral)"/>`;
    });
  } else {
    for (const key of keys) {
      const color = seriesInfo[key][1];
      const path = line(rows.map((row, i) => [x(i), y(row[key])]));
      svg += gradient(key, color, .22) +
        `<path d="${path}V${bottom}H${left}Z" fill="url(#${key})"/>
         <path d="${path}" stroke="var(--${color})" stroke-width="2.5" stroke-linecap="round" fill="none"/>
         <circle cx="${right}" cy="${y(rows.at(-1)[key])}" r="3.5" fill="var(--${color})"/>`;
    }
  }
  el.innerHTML = `<svg viewBox="0 0 ${width} ${height}" aria-hidden="true">${svg}<g class="cursor"></g></svg>
    <div class="tip" hidden></div>`;
  const tip = el.querySelector(".tip"), cursor = el.querySelector(".cursor");
  let active = rows.length - 1;
  function show(index) {
    active = Math.min(rows.length - 1, Math.max(0, index));
    const row = rows[active], pos = x(active);
    cursor.innerHTML = `<path class="hair" d="M${pos} ${top}V${bottom}"/>` +
      (bars ? "" : keys.map(key => `<circle cx="${pos}" cy="${y(row[key])}" r="5"
      fill="var(--${seriesInfo[key][1]})" stroke="var(--panel)" stroke-width="2"/>`).join(""));
    tip.innerHTML = `<strong>${row.label}</strong>` + keys.map(key => {
      const [label, color] = seriesInfo[key];
      return `<span><i class="dot ${color}"></i>${label}<b>${number(row[key])}</b></span>`;
    }).join("");
    tip.hidden = false;
    const target = pos + tip.offsetWidth + 15 > width ? pos - tip.offsetWidth - 12 : pos + 12;
    tip.style.left = Math.max(0, Math.min(width - tip.offsetWidth, target)) + "px";
    el.setAttribute("aria-valuenow", active + 1);
    el.setAttribute("aria-valuetext", [row.label, ...keys.map(k => seriesInfo[k][0] + " " + row[k])].join(", "));
  }
  function hide() { tip.hidden = true; cursor.replaceChildren(); }
  el.setAttribute("aria-valuemin", 1);
  el.setAttribute("aria-valuemax", rows.length);
  el.setAttribute("aria-valuenow", rows.length);
  el.removeAttribute("aria-valuetext");
  el.onpointermove = el.onpointerdown = event => {
    const distance = event.clientX - el.getBoundingClientRect().left - x(0);
    show(Math.round(distance / stride));
  };
  el.onpointerleave = el.onblur = hide;
  el.onfocus = () => show(active);
  el.onkeydown = event => {
    if (event.key === "Escape") return hide();
    const indexes = { ArrowLeft: active - 1, ArrowRight: active + 1, Home: 0, End: rows.length - 1 };
    if (Object.hasOwn(indexes, event.key)) {
      event.preventDefault();
      show(indexes[event.key]);
    }
  };
}
