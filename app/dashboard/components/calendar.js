// Google Calendar style view of every scheduled, published and failed post.
//
// Python sends all events at once, so moving between dates and views happens here without
// a round trip. Only clicking a post goes back to Python, which opens its details.

const HOUR = 48;          // px per hour row
const BLOCK_MINUTES = 30; // posts have no duration, so each is drawn half an hour tall
const REFRESH_MS = 60000;
const STORE = "content-automator-calendar";
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const VIEWS = { day: "Day", week: "Week", month: "Month", list: "List" };

const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const weekStart = (d) => addDays(d, -d.getDay());
const sameDay = (a, b) => midnight(a).getTime() === midnight(b).getTime();
const minutesOf = (d) => d.getHours() * 60 + d.getMinutes();
const fmt = (d, options) => d.toLocaleDateString("en-US", options);

function clock(d) {
  const hour = d.getHours() % 12 || 12;
  const minutes = d.getMinutes() ? ":" + String(d.getMinutes()).padStart(2, "0") : "";
  return hour + minutes + (d.getHours() < 12 ? "am" : "pm");
}

// Plain scheduled posts are the normal case, so only the other states carry an icon.
const mark = (event) => (event.state === "scheduled" ? "" : event.icon + " ");

// Text always goes in as textContent: titles are user content, never HTML.
function el(tag, className, text, onClick) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  if (tag === "button") node.type = "button";
  if (onClick) node.addEventListener("click", onClick);
  return node;
}

function load() {
  let saved = {};
  try { saved = JSON.parse(sessionStorage.getItem(STORE)) || {}; } catch (e) { /* start fresh */ }
  return {
    view: VIEWS[saved.view] ? saved.view : "week",
    date: saved.date ? new Date(saved.date) : null,
    hidden: Array.isArray(saved.hidden) ? saved.hidden : [],
    scroll: typeof saved.scroll === "number" ? saved.scroll : null,
  };
}

// Put events whose blocks would overlap side by side. Each gets a lane, and every event in
// an overlapping run shares the same lane count so their widths line up.
function layOut(events) {
  const placed = [];
  let run = [], lanes = [], runEnd = -1;
  const close = () => { run.forEach((p) => { p.lanes = lanes.length; }); run = []; lanes = []; };
  for (const event of events) {
    const start = Math.min(minutesOf(event.at), 24 * 60 - BLOCK_MINUTES);
    if (start >= runEnd) close();
    let lane = lanes.findIndex((end) => end <= start);
    if (lane < 0) lane = lanes.push(0) - 1;
    lanes[lane] = start + BLOCK_MINUTES;
    runEnd = Math.max(runEnd, start + BLOCK_MINUTES);
    const entry = { event, start, lane };
    run.push(entry);
    placed.push(entry);
  }
  close();
  return placed;
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const root = parentElement.querySelector(".cal");

  // The server's clock decides when posts go out, so "now" follows it, not the browser's.
  const skew = new Date(data.now).getTime() - Date.now();
  const now = () => new Date(Date.now() + skew);

  const state = load();
  if (!state.date || isNaN(state.date)) state.date = midnight(now());
  const all = data.events.map((e) => ({ ...e, at: new Date(e.at) }));
  const save = () => {
    try { sessionStorage.setItem(STORE, JSON.stringify(state)); } catch (e) { /* not essential */ }
  };

  const visible = () => all.filter((e) => !state.hidden.includes(e.platform));
  const onDay = (events, day) => events.filter((e) => sameDay(e.at, day));
  const show = (changes) => { Object.assign(state, changes); save(); render(); };
  const open = (event) => setTriggerValue("opened", event.key);

  function step(n) {
    const d = state.date;
    if (state.view === "month") show({ date: new Date(d.getFullYear(), d.getMonth() + n, 1) });
    else show({ date: addDays(d, state.view === "day" ? n : 7 * n) });
  }

  function heading() {
    const d = state.date;
    if (state.view === "list") return "All posts";
    if (state.view === "day") return fmt(d, { weekday: "long", month: "long", day: "numeric", year: "numeric" });
    if (state.view === "week") {
      const a = weekStart(d), b = addDays(a, 6);
      if (a.getFullYear() !== b.getFullYear())
        return fmt(a, { month: "short", year: "numeric" }) + " – " + fmt(b, { month: "short", year: "numeric" });
      if (a.getMonth() !== b.getMonth())
        return fmt(a, { month: "short" }) + " – " + fmt(b, { month: "short", year: "numeric" });
    }
    return fmt(d, { month: "long", year: "numeric" });
  }

  function eventButton(event, className, text) {
    const button = el("button", `event ${className} is-${event.state}`, text, () => open(event));
    if (event.attention) button.classList.add("attention");
    button.style.setProperty("--color", event.color);
    button.title = `${event.label} · ${event.status}\n${fmt(event.at, { weekday: "short", month: "short", day: "numeric" })}, ${clock(event.at)}\n${event.title}`;
    return button;
  }

  function toolbar() {
    const bar = el("div", "toolbar");
    bar.append(el("button", "pill", "Today", () => show({ date: midnight(now()), scroll: null })));
    if (state.view !== "list") {
      const previous = el("button", "arrow", "‹", () => step(-1));
      const next = el("button", "arrow", "›", () => step(1));
      previous.setAttribute("aria-label", "Previous");
      next.setAttribute("aria-label", "Next");
      bar.append(previous, next);
    }
    bar.append(el("div", "heading", heading()));
    const select = el("select", "pill");
    select.setAttribute("aria-label", "View");
    for (const [value, label] of Object.entries(VIEWS)) {
      const option = el("option", "", label);
      option.value = value;
      select.append(option);
    }
    select.value = state.view;
    select.addEventListener("change", () => show({ view: select.value }));
    bar.append(select);
    return bar;
  }

  function sidebar() {
    const side = el("div", "side");
    const first = new Date(state.date.getFullYear(), state.date.getMonth(), 1);

    const head = el("div", "mini-head");
    const jump = (n) => () => show({ date: new Date(first.getFullYear(), first.getMonth() + n, 1) });
    const previous = el("button", "arrow small", "‹", jump(-1));
    const next = el("button", "arrow small", "›", jump(1));
    previous.setAttribute("aria-label", "Previous month");
    next.setAttribute("aria-label", "Next month");
    head.append(el("span", "", fmt(first, { month: "long", year: "numeric" })), previous, next);

    const mini = el("div", "mini");
    DAYS.forEach((d) => mini.append(el("span", "mini-name", d[0])));
    const start = weekStart(first), events = visible();
    for (let i = 0; i < 42; i++) {
      const day = addDays(start, i);
      const button = el("button", "mini-day", day.getDate(),
        () => show({ date: day, view: state.view === "day" ? "day" : "week" }));
      if (day.getMonth() !== first.getMonth()) button.classList.add("outside");
      if (sameDay(day, now())) button.classList.add("today");
      else if (sameDay(day, state.date)) button.classList.add("selected");
      if (onDay(events, day).length) button.classList.add("busy");
      button.setAttribute("aria-label", fmt(day, { month: "long", day: "numeric", year: "numeric" }));
      mini.append(button);
    }

    side.append(head, mini, el("div", "side-title", "Platforms"));
    for (const platform of data.platforms) {
      const row = el("label", "check");
      const box = el("input");
      box.type = "checkbox";
      box.checked = !state.hidden.includes(platform.id);
      box.style.accentColor = platform.color;
      box.addEventListener("change", () => show({
        hidden: box.checked ? state.hidden.filter((p) => p !== platform.id)
                            : [...state.hidden, platform.id],
      }));
      row.append(box, el("span", "", platform.label));
      side.append(row);
    }

    side.append(el("div", "side-title", "Status"));
    for (const status of data.statuses) side.append(el("div", "legend", `${status.icon} ${status.label}`));
    return side;
  }

  function timeGrid(days) {
    const scroller = el("div", "scroller");
    const grid = el("div", "time-grid");
    grid.style.setProperty("--days", days.length);
    grid.style.setProperty("--hour", HOUR + "px");

    const header = el("div", "day-heads");
    header.append(el("div", "zone", data.timezone));
    for (const day of days) {
      const cell = el("button", "day-head", undefined, () => show({ date: day, view: "day" }));
      cell.append(el("span", "day-name", DAYS[day.getDay()]), el("span", "day-number", day.getDate()));
      if (sameDay(day, now())) cell.classList.add("today");
      header.append(cell);
    }

    const body = el("div", "day-columns");
    const hours = el("div", "hours");
    for (let h = 1; h < 24; h++) {
      const label = el("span", "", `${h % 12 || 12} ${h < 12 ? "AM" : "PM"}`);
      label.style.top = h * HOUR + "px";
      hours.append(label);
    }
    body.append(hours);

    const events = visible(), wide = days.length === 1, maxLanes = wide ? 8 : 3;
    for (const day of days) {
      const column = el("div", "day-column");
      const overflow = new Map();
      for (const { event, start, lane, lanes } of layOut(onDay(events, day))) {
        const crowded = lanes > maxLanes;
        if (crowded && lane >= maxLanes - 1) {
          // Too many at once to read side by side; gather the rest into one chip.
          const slot = Math.floor(start / BLOCK_MINUTES);
          overflow.set(slot, [...(overflow.get(slot) || []), event]);
          continue;
        }
        const width = 100 / (crowded ? maxLanes : lanes);
        const text = wide ? `${mark(event)}${event.label}, ${clock(event.at)} · ${event.title}`
                          : `${mark(event)}${event.label}, ${clock(event.at)}`;
        const button = eventButton(event, "block", text);
        button.style.top = (start / 60) * HOUR + "px";
        button.style.height = (BLOCK_MINUTES / 60) * HOUR - 2 + "px";
        button.style.left = lane * width + "%";
        button.style.width = `calc(${width}% - 3px)`;
        column.append(button);
      }
      for (const [slot, hiddenEvents] of overflow) {
        const more = el("button", "event block more", `+${hiddenEvents.length}`,
          () => show(wide ? { view: "list" } : { date: day, view: "day", scroll: slot * HOUR / 2 - HOUR }));
        more.title = hiddenEvents.map((e) => `${e.label}, ${clock(e.at)}`).join("\n");
        const width = 100 / maxLanes;
        more.style.top = slot * (BLOCK_MINUTES / 60) * HOUR + "px";
        more.style.height = (BLOCK_MINUTES / 60) * HOUR - 2 + "px";
        more.style.left = (maxLanes - 1) * width + "%";
        more.style.width = `calc(${width}% - 3px)`;
        column.append(more);
      }
      if (sameDay(day, now())) column.append(el("div", "now-line"));
      body.append(column);
    }

    grid.append(header, body);
    scroller.append(grid);
    return scroller;
  }

  function monthGrid() {
    const grid = el("div", "month-grid");
    DAYS.forEach((d) => grid.append(el("div", "month-name", d)));
    const first = new Date(state.date.getFullYear(), state.date.getMonth(), 1);
    const last = new Date(first.getFullYear(), first.getMonth() + 1, 0);
    const events = visible();
    for (let day = weekStart(first); day <= last || day.getDay() !== 0; day = addDays(day, 1)) {
      const date = day, cell = el("div", "month-cell");
      if (day.getMonth() !== first.getMonth()) cell.classList.add("outside");
      const openDay = () => show({ date, view: "day", scroll: null });
      const number = el("button", "month-number", day.getDate(), openDay);
      if (sameDay(day, now())) number.classList.add("today");
      cell.append(number);
      const today = onDay(events, day);
      const shown = today.length > 4 ? today.slice(0, 3) : today;
      shown.forEach((e) => cell.append(eventButton(e, "chip", `${mark(e)}${clock(e.at)} ${e.label}`)));
      if (shown.length < today.length)
        cell.append(el("button", "chip-more", `+${today.length - shown.length} more`, openDay));
      grid.append(cell);
    }
    return grid;
  }

  function list() {
    const box = el("div", "list"), events = visible();
    const sections = [
      ["Needs attention", events.filter((e) => e.attention)],
      ["Coming up", events.filter((e) => !e.attention && e.state !== "published")],
      ["Published", events.filter((e) => e.state === "published").reverse().slice(0, 30)],
    ];
    for (const [title, group] of sections) {
      if (!group.length) continue;
      box.append(el("div", "list-title", title));
      for (const event of group) {
        const row = el("button", "row", undefined, () => open(event));
        row.style.setProperty("--color", event.color);
        row.append(
          el("span", "row-date", fmt(event.at, { weekday: "short", month: "short", day: "numeric", year: "numeric" })),
          el("span", "row-time", clock(event.at)),
          el("span", "dot"),
          el("span", "row-platform", event.label),
          el("span", "row-title", event.title),
          el("span", "row-status", `${event.icon} ${event.status}`));
        box.append(row);
      }
    }
    if (!box.children.length) box.append(el("div", "empty", "No posts to show."));
    return box;
  }

  function placeNowLine() {
    const line = root.querySelector(".now-line");
    if (line) line.style.top = (minutesOf(now()) / 60) * HOUR + "px";
  }

  function render() {
    const main = el("div", "main");
    main.append(toolbar());

    const attention = all.filter((e) => e.attention).length;
    if (attention && state.view !== "list") {
      main.append(el("button", "banner",
        `⚠️ ${attention} post${attention > 1 ? "s need" : " needs"} attention. Click to see ${attention > 1 ? "them" : "it"}.`,
        () => show({ view: "list", hidden: [] })));
    }

    let scroller = null;
    if (state.view === "week") {
      const start = weekStart(state.date);
      scroller = timeGrid([...Array(7)].map((_, i) => addDays(start, i)));
      main.append(scroller);
    } else if (state.view === "day") {
      scroller = timeGrid([state.date]);
      main.append(scroller);
    } else {
      main.append(state.view === "month" ? monthGrid() : list());
    }

    root.replaceChildren(sidebar(), main);
    placeNowLine();
    if (scroller) {
      // First look lands a little above the current time, as Google Calendar does.
      scroller.scrollTop = state.scroll ?? (now().getHours() - 2) * HOUR;
      scroller.addEventListener("scroll", () => { state.scroll = scroller.scrollTop; save(); });
    }
  }

  render();

  const timer = setInterval(() => {
    placeNowLine();
    // Asking Python for fresh data reruns the page, which would close an open dialog.
    if (!document.hidden && !document.querySelector('[role="dialog"]')) setTriggerValue("refreshed", Date.now());
  }, REFRESH_MS);
  return () => clearInterval(timer);
}
