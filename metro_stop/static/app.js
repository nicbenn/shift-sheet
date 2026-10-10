const form = document.querySelector("#lookup");
const codeInput = document.querySelector("#code");
const go = document.querySelector("#go");
const refresh = document.querySelector("#refresh");
const status = document.querySelector("#status");
const result = document.querySelector("#result");

let ready = false;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null && text !== "") node.textContent = text;
  return node;
}

function setStatus(text, isError) {
  status.textContent = text || "";
  status.classList.toggle("error", Boolean(isError));
}

function timeNode(value) {
  if (!value) return el("span", "", "—");
  const node = el("span", "time", value.text);
  if (value.nextMorning) node.append(el("span", "next-day", "next morning"));
  return node;
}

function stat(label, value) {
  const wrap = el("div", "stat");
  const dd = el("dd");
  dd.append(value);
  wrap.append(el("dt", "", label), dd);
  return wrap;
}

function renderService(service) {
  const row = el("article", "service");
  const title = el("div", "service-title", service.route);
  if (service.name && service.name !== service.route && service.name !== service.towards) {
    title.append(el("span", "route-name", " " + service.name));
  }
  const towards = el("div", "towards", "to " + service.towards);
  row.append(
    title,
    towards,
    stat("First", timeNode(service.first)),
    stat("Last", timeNode(service.last)),
    stat("Trips", document.createTextNode(String(service.trips))),
    stat("How often", document.createTextNode(service.frequency || "—"))
  );
  return row;
}

function renderPattern(pattern, only, hideHeading) {
  const block = el("section", "pattern");
  if (!hideHeading && (!only || !pattern.coversAll)) {
    block.append(el("h3", "", pattern.title));
  }
  if (!hideHeading) block.append(el("p", "summary", pattern.summary));
  if (!pattern.services.length) {
    block.append(el("p", "empty", "No services at this stop."));
    return block;
  }
  const last = pattern.last.nextMorning ? `${pattern.last.text} next morning` : pattern.last.text;
  const count = pattern.services.length === 1 ? "1 service" : `${pattern.services.length} services`;
  block.append(el("p", "span", `First service ${pattern.first.text} · Last service ${last} · ${count}`));
  let mode = "";
  pattern.services.forEach((service) => {
    if (service.mode !== mode) {
      mode = service.mode;
      block.append(el("h3", "mode", mode));
    }
    block.append(renderService(service));
  });
  return block;
}

function renderStop(body) {
  result.replaceChildren();
  if (body.ambiguous) {
    const card = el("section", "day");
    card.append(el("h2", "", `Code ${body.code} is used by more than one stop`));
    card.append(el("p", "hint", "Choose the stop you mean."));
    const list = el("ul", "choices");
    body.matches.forEach((match) => {
      const item = el("li", "choice");
      const text = el("div");
      text.append(el("strong", "", match.name));
      if (match.parent) text.append(el("div", "hint", match.parent));
      const button = el("button", "secondary", "Use this stop");
      button.type = "button";
      button.addEventListener("click", () => load(body.code, match.id));
      item.append(text, button);
      list.append(item);
    });
    card.append(list);
    result.append(card);
    return;
  }

  const stop = body.stop;
  const head = el("section", "day");
  head.append(el("p", "eyebrow", stop.code));
  head.append(el("h2", "", stop.name));
  if (stop.parent) head.append(el("p", "hint", stop.parent));
  if (stop.description) head.append(el("p", "hint", stop.description));
  const feed = body.feed;
  const version = feed.version ? `, version ${feed.version}` : "";
  head.append(el("p", "summary", `Timetable ${feed.start} – ${feed.end}${version}`));
  if (stop.lat != null && stop.lon != null) {
    const link = el("a", "", "Map");
    link.href = `https://www.google.com/maps/search/?api=1&query=${stop.lat},${stop.lon}`;
    link.target = "_blank";
    link.rel = "noopener";
    head.append(link);
  }
  result.append(head);

  body.days.forEach((day) => {
    const card = el("section", "day");
    card.append(el("h2", "", day.day));
    if (!day.patterns.length) {
      card.append(el("p", "empty", day.note || "No dates."));
    }
    day.patterns.forEach((pattern, index) => {
      const only = day.patterns.length === 1;
      if (index === 0) {
        card.append(renderPattern(pattern, only, false));
        return;
      }
      const details = el("details", "more");
      details.append(el("summary", "", pattern.title + " — " + pattern.summary));
      details.append(renderPattern(pattern, false, true));
      card.append(details);
    });
    if (day.note && day.patterns.length) card.append(el("p", "note", day.note));
    result.append(card);
  });
}

async function load(code, stopId) {
  go.disabled = true;
  setStatus("Looking up " + code + "…");
  const query = stopId ? `?stopId=${encodeURIComponent(stopId)}` : "";
  try {
    const response = await fetch(`/api/stops/${encodeURIComponent(code)}${query}`);
    const body = await response.json();
    if (!response.ok) {
      result.replaceChildren();
      setStatus(body.error || "That stop could not be looked up.", true);
      return;
    }
    renderStop(body);
    const name = body.stop ? body.stop.name : "more than one stop";
    setStatus(body.ambiguous ? `Code ${code} matches ${name}.` : `${code} · ${name}`);
  } catch (error) {
    setStatus("The page could not reach the timetable.", true);
  } finally {
    go.disabled = !ready;
  }
}

async function waitUntilReady() {
  for (;;) {
    let body;
    try {
      body = await fetch("/api/status").then((response) => response.json());
    } catch (error) {
      setStatus("The page could not reach the timetable.", true);
      return;
    }
    if (body.ready) {
      ready = true;
      go.disabled = false;
      refresh.disabled = false;
      const version = body.version ? `, version ${body.version}` : "";
      setStatus(`Timetable ${body.start} – ${body.end}${version}.`);
      return;
    }
    refresh.disabled = true;
    go.disabled = true;
    if (body.error) {
      setStatus(body.error, true);
      return;
    }
    setStatus(body.message || "Reading the timetable…");
    await new Promise((resolve) => setTimeout(resolve, 400));
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const code = codeInput.value.trim();
  if (!/^\d{5}$/.test(code)) {
    setStatus("Enter the 5-digit stop code.", true);
    return;
  }
  load(code);
});

refresh.addEventListener("click", async () => {
  ready = false;
  go.disabled = true;
  refresh.disabled = true;
  setStatus("Updating the timetable…");
  result.replaceChildren();
  const pending = fetch("/api/refresh", { method: "POST" });
  const watch = (async () => {
    while (true) {
      await new Promise((resolve) => setTimeout(resolve, 400));
      const body = await fetch("/api/status").then((response) => response.json());
      if (body.ready || body.error) return;
      setStatus(body.message || "Updating the timetable…");
    }
  })();
  try {
    const response = await pending;
    const body = await response.json();
    await watch;
    if (!response.ok || body.error) {
      setStatus(body.error || body.message || "The timetable could not be updated.", true);
      return;
    }
    await waitUntilReady();
  } catch (error) {
    setStatus("The timetable could not be updated.", true);
  }
});

waitUntilReady();
