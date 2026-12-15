const $ = (id) => document.getElementById(id);
const whole = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 });
const date = (iso) => iso.slice(0, 10).split("-").reverse().map(Number).join("/");
const short = (iso) => `${Number(iso.slice(8, 10))}/${Number(iso.slice(5, 7))}`;
const weekday = new Intl.DateTimeFormat("vi-VN", { weekday: "long", timeZone: "UTC" });
const capital = (text) => text[0].toUpperCase() + text.slice(1);
const percent = (part, all) => `${whole.format(all ? (100 * part) / all : 0)}%`;
const sum = (rows) => rows.reduce((total, row) => total + row.objects, 0);

const [raw, outline] = await Promise.all(["data.json", "provinces.json"].map(async (file) => (await fetch(file)).json()));
const rowsOf = ({ columns, rows }) => rows.map((row) => Object.fromEntries(columns.map((column, i) => [column, row[i]])));
const counts = rowsOf(raw.change_day);
const checks = rowsOf(raw.checks);
const NAME = Object.fromEntries(outline.provinces.map((p) => [p.code, p.name]));

// Fixed order: the colours follow the kind, and neighbours in a stack stay apart for colour-blind readers.
const FEATURES = [
  ["road", "Đường", "var(--c1)"],
  ["building", "Nhà", "var(--c2)"],
  ["place", "Địa điểm", "var(--c3)"],
  ["land_water", "Đất và nước", "var(--c4)"],
  ["other", "Khác", "var(--c5)"],
];
const FEATURE = Object.fromEntries(FEATURES.map(([key, name, color]) => [key, { name, color }]));
// How a kind reads inside a sentence.
const IN_TEXT = { road: "đường", building: "nhà", place: "địa điểm", land_water: "đất và nước", other: "loại khác" };
const WHAT = [["added", "thêm"], ["changed", "sửa"], ["removed", "xóa"], ["reshaped", "đổi hình"]];

// Every day from the first to the last, also a day with no counts.
const addDays = (iso, n) => new Date(Date.parse(iso) + n * 86400000).toISOString().slice(0, 10);
const days = [];
{
  const known = counts.map((row) => row.day).sort();
  for (let day = known[0]; day <= known.at(-1); day = addDays(day, 1)) days.push(day);
}
const firstDay = days[0], lastDay = days.at(-1);

// ---------- small helpers ----------

function el(name, attributes = {}, ...children) {
  const svgName = ["svg", "g", "path", "rect", "line", "circle", "text"].includes(name);
  const node = svgName ? document.createElementNS("http://www.w3.org/2000/svg", name) : document.createElement(name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

function svg(width, height, label) {
  return el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": label });
}

function legend(items) {
  return el("div", { class: "legend" }, ...items.map(([color, text]) => el("span", {}, el("i", { style: `background:${color}` }), text)));
}

function table(headers, rows) {
  return el("details", {},
    el("summary", {}, "Xem dạng bảng"),
    el("div", { class: "table" },
      el("table", {},
        el("thead", {}, el("tr", {}, ...headers.map((h) => el("th", {}, h)))),
        el("tbody", {}, ...rows.map((row) => el("tr", {}, ...row.map((cell) => el("td", {}, String(cell)))))))));
}

// Keeps a "Xem dạng bảng" open when the table is drawn again.
function replaceTable(id, headers, rows) {
  const open = $(id).querySelector("details")?.open ?? false;
  $(id).replaceChildren(table(headers, rows));
  $(id).querySelector("details").open = open;
}

const tip = $("tip");
function showTip(event, text) {
  tip.textContent = text;
  tip.hidden = false;
  const box = tip.getBoundingClientRect();
  tip.style.left = `${Math.max(8, Math.min(event.clientX + 14, innerWidth - box.width - 8))}px`;
  tip.style.top = `${event.clientY + 18 + box.height > innerHeight ? event.clientY - box.height - 12 : event.clientY + 18}px`;
}
// A finger tapping a chart sends no pointermove, only pointerdown.
for (const type of ["pointermove", "pointerdown"])
  document.addEventListener(type, (event) => {
    const target = event.target.closest?.("[data-tip]");
    if (target) showTip(event, target.dataset.tip);
    else tip.hidden = true;
  });
document.addEventListener("pointerleave", () => (tip.hidden = true));
document.addEventListener("scroll", () => (tip.hidden = true), { passive: true });

// Draws a chart at the width it really has, and again when that width changes.
function responsive(figure, draw, most = 820) {
  let drawn = 0;
  const observer = new ResizeObserver(() => {
    const width = Math.min(most, Math.floor(figure.clientWidth));
    if (width && width !== drawn) figure.replaceChildren(...draw((drawn = width)));
  });
  observer.observe(figure);
  return () => { drawn = 0; observer.disconnect(); observer.observe(figure); };
}

function choices(id, options, pick) {
  const buttons = options.map(([value, text]) => {
    const button = el("button", { type: "button" }, text);
    button.addEventListener("click", () => pick(value));
    return [value, button];
  });
  $(id).replaceChildren(...buttons.map(([, button]) => button));
  return (chosen) => buttons.forEach(([value, button]) => button.setAttribute("aria-pressed", value === chosen));
}

const byFeature = (rows) => FEATURES.map(([key]) => sum(rows.filter((row) => row.feature === key)));
const featureLines = (rows) => FEATURES.map(([key, name], i) => `${name} ${whole.format(byFeature(rows)[i])}`).join("\n");
const whatLines = (rows) => WHAT.map(([key, name]) => `${capital(name)} ${whole.format(sum(rows.filter((row) => row.what === key)))}`).join("\n");

// ---------- header ----------

$("period").textContent = `Số liệu từ ${date(firstDay)} đến ${date(lastDay)}: ${whole.format(sum(counts))} thay đổi, cập nhật mỗi ngày.`;
{
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" });
  const late = Math.round((Date.parse(today) - Date.parse(lastDay)) / 86400000);
  if (late > 2) {
    $("stale").textContent = `Số liệu mới nhất là của ngày ${date(lastDay)}, ${late} ngày trước. Lần cập nhật hằng ngày đang bị trễ hoặc bị lỗi.`;
    $("stale").hidden = false;
  }
}

// ---------- map ----------

{
  const PERIODS = [[7, "7 ngày"], [30, "30 ngày"], [0, "Tất cả"]];
  const WEST = 101.9, EAST = 113.1, SOUTH = 8.1, NORTH = 23.6, NARROW = Math.cos((16 * Math.PI) / 180);
  const ISLAND_TIPS = {
    "Hoàng Sa": "Hoàng Sa (Đà Nẵng)\nBản trích Việt Nam của Geofabrik không gồm quần đảo này, nên không có số.",
    "Trường Sa": "Trường Sa (Khánh Hòa)\nThay đổi nằm trong ranh giới Khánh Hòa của OpenStreetMap được tính vào Khánh Hòa.",
  };
  const state = { period: 30, feature: "all", width: 0 };
  const markPeriod = choices("map-periods", PERIODS, (period) => update({ period }));
  const markFeature = choices("map-features", [["all", "Tất cả"], ...FEATURES.map(([key, name]) => [key, name])], (feature) => update({ feature }));

  // Five classes holding about as many provinces each, with round limits: Hà Nội has hundreds of times
  // more changes than Điện Biên, so equal steps would leave almost every province in the first one.
  const round = (v) => { const p = 10 ** Math.max(0, Math.floor(Math.log10(v)) - 1); return Math.round(v / p) * p; };
  const classes = (values) => {
    const sorted = [...values].sort((a, b) => a - b);
    return [...new Set([0.2, 0.4, 0.6, 0.8].map((q) => round(sorted[Math.floor(q * (sorted.length - 1))] || 1)))];
  };

  const draw = (chosen, perProvince, steps) => {
    const W = state.width, scale = W / ((EAST - WEST) * NARROW), H = Math.round((NORTH - SOUTH) * scale);
    const x = (lon) => (lon - WEST) * NARROW * scale, y = (lat) => (NORTH - lat) * scale;
    const color = (v) => `var(--q${steps.filter((top) => v > top).length + 1})`;
    const chart = svg(W, H, "Bản đồ số thay đổi theo tỉnh ở Việt Nam");
    const mark = el("path", { class: "mark", visibility: "hidden" });
    const land = el("g");
    land.addEventListener("pointerleave", () => mark.setAttribute("visibility", "hidden"));
    for (const { code, name, rings } of outline.provinces) {
      const rows = perProvince.get(code) ?? [];
      const d = rings.map((ring) => `M${ring.map(([lon, lat]) => `${x(lon).toFixed(1)},${y(lat).toFixed(1)}`).join("L")}Z`).join("");
      const detail = state.feature === "all" ? featureLines(rows) : whatLines(rows);
      const shape = el("path", { d, fill: color(sum(rows)), "data-tip": `${name}\n${whole.format(sum(rows))} thay đổi\n${detail}` });
      shape.addEventListener("pointerenter", () => { mark.setAttribute("d", d); mark.setAttribute("visibility", "visible"); });
      land.append(shape);
    }
    chart.append(land, mark);
    for (const { name, lon, lat } of outline.islands) {
      chart.append(el("circle", { cx: x(lon), cy: y(lat), r: 4, fill: "var(--ink-2)", stroke: "var(--surface)", "stroke-width": 1.5, "data-tip": ISLAND_TIPS[name] }));
      chart.append(el("text", { x: x(lon), y: y(lat) - 10, "text-anchor": "middle" }, name));
    }
    const key = steps.map((top, i) => (i ? `${whole.format(steps[i - 1])} đến ${whole.format(top)}` : `đến ${whole.format(top)}`)).concat(`trên ${whole.format(steps.at(-1))}`);
    $("map-chart").replaceChildren(legend(key.map((text, i) => [`var(--q${i + 1})`, text])), chart);
  };

  const update = (change) => {
    Object.assign(state, change);
    markPeriod(state.period);
    markFeature(state.feature);
    const from = state.period ? addDays(lastDay, 1 - state.period) : firstDay;
    const chosen = counts.filter((row) => row.day >= from && (state.feature === "all" || row.feature === state.feature));
    const perProvince = Map.groupBy(chosen, (row) => row.province_code);
    const ranked = outline.provinces.map(({ code }) => [code, sum(perProvince.get(code) ?? [])]).sort((a, b) => b[1] - a[1]);
    const when = state.period ? `${state.period} ngày qua` : `từ ${date(firstDay)}`;
    const about = state.feature === "all" ? "" : `về ${IN_TEXT[state.feature]} `;
    $("map-title").textContent = `${capital(when)}: ${NAME[ranked[0][0]]} có nhiều thay đổi ${about}nhất, ${whole.format(ranked[0][1])}`;

    $("rank-title").textContent = `10 tỉnh nhiều thay đổi ${about}nhất, ${when}`;
    $("rank").replaceChildren(...ranked.slice(0, 10).flatMap(([code, n]) => [
      el("span", {}, NAME[code]),
      el("span", { class: "bar" }, el("b", { style: `width:${(100 * n) / ranked[0][1]}%` })),
      el("span", { class: "value" }, whole.format(n)),
    ]));
    const loose = sum(perProvince.get(null) ?? []), outside = sum(perProvince.get("outside") ?? []);
    $("map-note").textContent = `Ngoài ra còn ${whole.format(loose)} thay đổi ở quan hệ (tuyến xe buýt, ranh giới...), không gắn với một chỗ nên không thuộc tỉnh nào, và ${whole.format(outside)} thay đổi nằm bên kia biên giới.`;

    const all = counts.filter((row) => row.day >= from);
    const allPer = Map.groupBy(all, (row) => row.province_code);
    replaceTable("map-table", ["Tỉnh thành", "Tổng", ...FEATURES.map(([, name]) => name)],
      outline.provinces.map(({ code }) => [code, allPer.get(code) ?? []])
        .sort((a, b) => sum(b[1]) - sum(a[1]))
        .map(([code, rows]) => [NAME[code], whole.format(sum(rows)), ...byFeature(rows).map((n) => whole.format(n))]));

    const steps = classes(ranked.map(([, n]) => n));
    state.draw = () => draw(chosen, perProvince, steps);
    if (state.width) state.draw();
  };

  update({});
  new ResizeObserver(() => {
    const width = Math.min(480, Math.floor($("map-chart").clientWidth));
    if (width && width !== state.width) { state.width = width; state.draw(); }
  }).observe($("map-chart"));
}

// ---------- day by day ----------

{
  const select = $("day-place");
  select.append(el("option", { value: "" }, "Cả nước"),
    ...[...outline.provinces].sort((a, b) => a.name.localeCompare(b.name, "vi")).map((p) => el("option", { value: p.code }, p.name)));
  const roundRough = (v) => (v >= 1000 ? Math.round(v / 100) * 100 : Math.round(v / 10) * 10);
  const median = (values) => { const s = [...values].sort((a, b) => a - b); return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2; };
  // A rectangle with round top corners, the end where the bar stops.
  const topRound = (x, y, w, h, r) => {
    r = Math.min(r, w / 2, h);
    return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
  };
  const niceStep = (v) => { const p = 10 ** Math.floor(Math.log10(v)); return [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= v); };

  let place = "", series = [];
  const redraw = responsive($("day-chart"), (W) => {
    const H = W < 600 ? 220 : 280, L = 52, R = 8, T = 10, B = 28;
    const most = Math.max(...series.map((d) => d.total), 1);
    const step = niceStep(most / 4), high = Math.ceil(most / step) * step;
    const slot = (W - L - R) / series.length, bar = Math.max(1, slot - (slot > 4 ? 2 : 1));
    const y = (v) => T + ((high - v) / high) * (H - T - B);
    const chart = svg(W, H, `Số thay đổi mỗi ngày theo loại, ${place ? NAME[place] : "cả nước"}`);
    for (let v = 0; v <= high; v += step) {
      chart.append(el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: v ? "var(--line)" : "var(--ink-2)" }));
      chart.append(el("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, whole.format(v)));
    }
    series.forEach((d, i) => {
      const x = L + i * slot + (slot - bar) / 2;
      const top = d.parts.findLastIndex((n) => n > 0);
      let base = 0;
      d.parts.forEach((n, k) => {
        if (!n) return;
        const y0 = y(base), y1 = y(base + n);
        // A gap of the page colour between kinds; the top one ends round.
        if (k === top) chart.append(el("path", { d: topRound(x, y1, bar, y0 - y1, 2), fill: FEATURES[k][2] }));
        else chart.append(el("rect", { x, y: y1 + 1, width: bar, height: Math.max(0, y0 - y1 - 1), fill: FEATURES[k][2] }));
        base += n;
      });
      if (d.day.endsWith("-01") || i === 0)
        chart.append(el("text", { x: L + i * slot + slot / 2, y: H - 8, "text-anchor": i === 0 ? "start" : "middle" }, short(d.day)));
      chart.append(el("rect", {
        x: L + i * slot, y: T, width: slot, height: H - T - B, fill: "transparent",
        "data-tip": `${capital(weekday.format(new Date(d.day)))} ${date(d.day)}\n${whole.format(d.total)} thay đổi\n${featureLines(d.rows)}`,
      }));
    });
    return [legend(FEATURES.map(([, name, color]) => [color, name])), chart];
  });

  const show = () => {
    place = select.value;
    const chosen = place ? counts.filter((row) => row.province_code === place) : counts;
    const perDay = Map.groupBy(chosen, (row) => row.day);
    series = days.map((day) => ({ day, rows: perDay.get(day) ?? [] })).map((d) => ({ ...d, total: sum(d.rows), parts: byFeature(d.rows) }));
    const typical = roundRough(median(series.map((d) => d.total)));
    const busiest = [...series].sort((a, b) => b.total - a.total).slice(0, 3);
    $("day-title").textContent = place ? `${NAME[place]}: khoảng ${whole.format(typical)} thay đổi một ngày` : `Một ngày thường có khoảng ${whole.format(typical)} thay đổi`;
    $("day-text").textContent = `Đó là trung vị của ${days.length} ngày. Ngày nhiều nhất có ${whole.format(busiest[0].total)} thay đổi, ngày ít nhất ${whole.format(Math.min(...series.map((d) => d.total)))}.`;
    $("busy").replaceChildren(...busiest.map((d) => {
      const top = FEATURES[d.parts.indexOf(Math.max(...d.parts))][0];
      let text = `${capital(weekday.format(new Date(d.day)))} ${date(d.day)}: ${whole.format(d.total)} thay đổi, nhiều nhất là ${IN_TEXT[top]} (${percent(Math.max(...d.parts), d.total)})`;
      const [code, rows] = [...Map.groupBy(d.rows.filter((row) => NAME[row.province_code]), (row) => row.province_code)]
        .sort((a, b) => sum(b[1]) - sum(a[1]))[0] ?? [];
      if (!place && code) text += `; ${percent(sum(rows), d.total)} ở ${NAME[code]}`;
      return el("li", {}, `${text}.`);
    }));

    redraw();
    replaceTable("day-table", ["Ngày", "Tổng", ...FEATURES.map(([, name]) => name)],
      [...series].reverse().map((d) => [date(d.day), whole.format(d.total), ...d.parts.map((n) => whole.format(n))]));
  };
  $("day-chart").after(el("div", { id: "day-table" }));
  select.addEventListener("change", show);
  show();
}

// ---------- ways reshaped by their nodes ----------

{
  const of = (feature) => counts.filter((row) => row.feature === feature);
  const roads = of("road");
  const parts = Object.fromEntries(WHAT.map(([key]) => [key, sum(roads.filter((row) => row.what === key))]));
  const total = sum(roads);
  $("reshape").replaceChildren(...WHAT.map(([key, name]) => el("div", { class: key === "reshaped" ? "tile key" : "tile" },
    el("b", {}, whole.format(parts[key])),
    el("span", {}, key === "reshaped" ? `đường đổi hình vì điểm dịch chỗ, ${percent(parts[key], total)}` : `đường được ${name}`))));
  const buildings = sum(of("building").filter((row) => row.what === "reshaped"));
  $("reshape-title").textContent = `${percent(parts.reshaped, total)} thay đổi về đường không nằm trong bản ghi của đường`;
  $("reshape-text").textContent = `Từ ${date(firstDay)}, ${whole.format(parts.reshaped)} con đường đổi hình theo cách này. Nếu chỉ đọc bản ghi của đường trong file thay đổi, sẽ không thấy chúng. Nhà cũng vậy: ${whole.format(buildings)} ngôi nhà đổi hình vì một góc của nó được kéo đi.`;
}

// ---------- checks ----------

{
  const last = checks.at(-1);
  if (!last) $("check-text").textContent = "Chưa có lần kiểm tra nào.";
  else {
    const objects = `${whole.format(last.nodes)} điểm, ${whole.format(last.ways)} đường và ${whole.format(last.relations)} quan hệ`;
    $("check-text").textContent = last.differences
      ? `Lần gần nhất, ngày ${date(last.checked_at)}, lịch sử khác bản đầy đủ ngày ${date(last.copy_day)} ở ${whole.format(last.differences)} đối tượng. Số trên trang có thể sai cho tới khi lỗi được sửa.`
      : `Lần gần nhất, ngày ${date(last.checked_at)}, lịch sử khớp hoàn toàn với bản đầy đủ ngày ${date(last.copy_day)}: ${objects}, không khác một đối tượng nào.`;
    if (last.differences) $("check-text").classList.add("warning");
    replaceTable("check-table", ["Ngày kiểm tra", "Bản đầy đủ", "Điểm", "Đường", "Quan hệ", "Khác biệt", "Giây"],
      [...checks].reverse().map((c) => [date(c.checked_at), date(c.copy_day), whole.format(c.nodes), whole.format(c.ways), whole.format(c.relations), whole.format(c.differences), c.seconds]));
  }
}
