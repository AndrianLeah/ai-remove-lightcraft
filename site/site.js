/* AI Remove's page: the raccoon, the glass, the systems. Without this script the page still says everything. */
(() => {
"use strict";
const $ = (sel, from = document) => from.querySelector(sel);
const $$ = (sel, from = document) => [...from.querySelectorAll(sel)];
const calm = matchMedia("(prefers-reduced-motion: reduce)");

/* ---- pictures that are asked for only when they are about to be needed ---- */
const wake = (from) => Promise.all($$("img[data-src]", from).map((img) => {
  img.src = img.dataset.src;
  img.removeAttribute("data-src");
  return img.decode().catch(() => {});
}));

/* ---- old cut-out animation: twelve drawings a second, each held still until the next ---- */
const DRAWING = 1000 / 12;
const wait = (drawings) => new Promise((done) => {
  let left = drawings * DRAWING, last = performance.now();
  const step = (now) => {
    left -= Math.min(now - last, 250);  // a page in the background stops, and goes on where it was
    last = now;
    if (left <= 8) done(); else requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
});
const lerp = (a, b, t) => a + (b - a) * t;
const mix = (a, b, t) => a.map((v, i) => lerp(v, b[i], t));
const ease = (t) => t * t * (3 - 2 * t);

/* ---- things on strings: pulled up, let down and pushed, each on its own ----
   columns: for each thing, where it starts and ends in the drawing and where its string is, in parts of the width. */
const hang = (img, columns) => {
  const all = columns.map((c, i) => i ? img.cloneNode() : img), place = img.parentElement;
  img.after(...all.slice(1));
  const things = all.map((el, i) => {
    ["--from", "--to", "--string"].forEach((k, n) => el.style.setProperty(k, columns[i][n] * 100 + "%"));
    el.classList.add("hung");
    let up = !calm.matches, want = false, busy = false, there = calm.matches, push = null;
    const drop = (v) => {  // lower than its place, it is the string that stretches
      el.style.setProperty("--drop", Math.min(v, 0) + "%");
      el.style.setProperty("--stretch", 1 + Math.max(v, 0) / 100);
    };
    const swing = async (by) => {  // less and less, and still again within five seconds
      const mine = push = {};
      for (let n = 0; n < 28 && push === mine && !calm.matches; n++) {
        el.style.setProperty("--swing", (by * Math.exp(-n / 9) * Math.sin(n * .62)).toFixed(2) + "deg");
        await wait(2);
      }
      if (push === mine) el.style.removeProperty("--swing");
    };
    const pull = async (to) => {
      want = to;
      if (!there || busy) return;
      busy = true;
      while (up !== want) {
        up = want;
        if (!calm.matches) for (const v of up ? [4, -26, -21, -70] : [-60, -66, -20, 7, -3]) { drop(v); await wait(1); }
        drop(up ? -100 : 0);
      }
      busy = false;
      if (!up) swing(i % 2 ? -3 : 3);
    };
    if (up) drop(-100);
    el.addEventListener("pointerenter", () => { if (!up && !busy) swing(i % 2 ? 3 : -3); });
    return { el, pull, enter: () => { there = true; pull(want); } };
  });
  // let down one after the other, once there is somebody to see it
  if (!calm.matches) new IntersectionObserver(async (seen, watch) => {
    if (!seen.some((s) => s.isIntersecting)) return;
    watch.disconnect();
    await Promise.all(all.map((el) => { el.loading = "eager"; return el.decode().catch(() => {}); }));
    for (const thing of things) { thing.enter(); await wait(4); }
  }, { threshold: .4 }).observe(place);
  return things;
};

/* ---- the opening ----
   Heads are [x, y, lean], in the photo's units. The numbers are those of the approved film. */
const stage = $("#stage");
const REST = [560, -160.2, 4];
const GAZE = { rest: [-10, 9], reader: [-2, 2, 24], bored: [-3, -6, 21], prey: [-6, 13], left: [-15, -3], right: [15, -3],
  down: [1, 17], smell: [-3, 14], aside: [-14, -2] };
const CLOUD = { couple: [80, -138], man: [236, -92] };
/* Where each visitor is taken: the head over it, its middle, and back up at the mouth. */
const TAKE = {
  couple: { over: [392, -34, 3], at: [338, 282], up: [478, -104.9, 4], mouth: [472, 177.1], poses: ["open", "grab", "hold"], held: 1.061, spin: 360, sniff: true },
  man: { over: [637, -40, -2], at: [612, 284], up: [566, -104.9, 2], mouth: [556, 177.1], poses: ["open2", "grab2", "hold2"], held: 1.032, spin: -340 },
  hidden: { over: [588, -40, -2], at: [563, 284], up: [566, -104.9, 2], mouth: [556, 177.1], poses: ["open2", "grab2", "hold2"], held: 1.032, spin: -340 },
};

const theatre = () => {
  const eyes = $(".raccoon.real .eyes", stage), pupils = $$(".pupil", eyes), lids = $$(".lid", eyes);
  const mouth = $(".raccoon.real .mouth", stage), jaw = $(".raccoon.real .jaw", stage);
  const said = $("#said"), hint = $(".board.hint", stage), back = $(".board.back", stage);
  const buttons = { couple: $(".visitor.couple", stage), man: $(".visitor.man", stage) };
  const where = { couple: "photo", man: "photo" };
  const vars = (v) => { for (const k in v) stage.style.setProperty("--" + k, v[k]); };
  const queue = [];
  let ready = null, busy = false, drawings = 0;

  const look = (gaze, lid = .28) => {
    const [x, y, r = 25] = GAZE[gaze];
    pupils.forEach((p) => {
      p.setAttribute("transform", `translate(${x} ${y})`);
      p.firstElementChild.setAttribute("r", r);
    });
    lids.forEach((l) => l.setAttribute("transform", `translate(0 ${48 * lid})`));
  };
  const talk = (open) => {
    stage.classList.toggle("talks", open > 0);
    const d = 78 * open;
    $(".gap", mouth).setAttribute("d", `M440 690L565 694L692 690L704 ${712 + d}H428z`);
    const tongue = $(".tongue", mouth);
    tongue.setAttribute("cy", 753 + d * .675);
    tongue.setAttribute("ry", 37 + d * .325);
    jaw.style.transform = `translateY(calc(${d * .375} * var(--u)))`;
  };
  const head = (q) => vars({ hx: q[0], hy: q[1], ht: q[2] });
  const arms = (pose, q) => { stage.dataset.pose = pose; vars({ ax: q[0], ay: q[1] }); };
  const onFrame = (q = REST) => arms("rest-l rest-r", [q[0], REST[1]]);
  const lean = (t) => { stage.classList.toggle("leans", t > 0); vars({ cy: lerp(-115, 0, t) }); };
  const hold = (who, x, y, angle, scale) => {
    if (who) stage.dataset.held = who; else delete stage.dataset.held;
    vars({ vx: x || 0, vy: y || 0, vt: angle || 0 });
    $$(".held", stage).forEach((h) => { h.style.scale = scale || 1; });
  };
  const put = (who, place) => { where[who] = place; stage.dataset[who] = place; };
  const cloud = (who, v) => $$(`.cloud.${who}`, stage).forEach((c) => { for (const k in v) c.style.setProperty("--" + k, v[k]); });
  /* While something happens the clouds sway on their strings, now and then and never smoothly. */
  const hoist = { couple: 0, man: 0 };
  const sway = () => {
    const w = busy ? [0, 3, 1, -2][Math.floor(drawings / 5) % 4] : 0;
    cloud("couple", { sway: hoist.couple + w });
    cloud("man", { sway: hoist.man - w });
  };
  const show = async (n = 1) => {
    for (let i = 0; i < n; i++) { drawings++; sway(); await wait(1); }
  };
  const red = (who) => { if (who) stage.dataset.red = who; else delete stage.dataset.red; };

  const rest = (gaze = "rest", lid = .26) => { head(REST); onFrame(); lean(0); hold(null); look(gaze, lid); talk(0); };

  /* The raccoon takes one of them: down with both paws, up to the nose, and away on a cloud. */
  const take = async (who) => {
    const hidden = where[who] === "puppet", k = TAKE[hidden ? "hidden" : who], near = mix(REST, k.over, .52);
    if (hidden) {
      look("reader", 1); await show(1);
      look("bored", .42); await show(4);
      look("down");
    } else {
      red(who); look("rest", .26); await show(1);
      look("rest", .3); near[1] = -128.2;
      for (const t of [.5, 1]) { const q = mix(REST, near, t); head(q); onFrame(q); await show(1); }
      await show(2);
    }
    const from = hidden ? REST : near, gaze = hidden ? "down" : "prey", [open, grab, carry] = k.poses;
    const spot = where[who];
    look(gaze);
    for (const [i, t] of [.16, .5, .84, 1].entries()) {
      const q = mix(from, k.over, t);
      head(q); lean(t);
      if (i) arms(open, q); else onFrame(q);
      if (i === 3) red(null);
      await show(1);
    }
    await show(2);
    put(who, "held");
    arms(grab, k.over); hold(who, k.at[0], k.at[1], spot === "photo" ? -3 : 0, k.held);
    look(gaze, .3); await show(2);
    for (const [i, t] of [.16, .5, .84, 1].entries()) {
      const q = mix(k.over, k.up, t), v = mix(k.at, k.mouth, t);
      head(q); arms(t < .6 ? grab : carry, q); hold(who, v[0], v[1], [-6, 0, 5, -4][i], k.held);
      await show(1);
    }
    const [x, y, l] = k.up;
    if (k.sniff) {
      look("smell", .3); await show(1);
      for (const dy of [13, 2, 13, 2]) { head([x, y + dy, l]); look("smell", .44); await show(1); }
      head(k.up); look("smell", 1); await show(1);
      look("reader"); await show(4);
    } else {
      look("reader"); await show(3);
    }
    // a dip, and up it goes
    look("prey", .34); head([x, y + 12, l - 1]); arms(carry, [x, y + 26]); hold(who, k.mouth[0], k.mouth[1] + 26, 6, k.held);
    await show(2);
    const [cx, cy] = CLOUD[who], start = [k.mouth[0] - 20, k.mouth[1] - 110], end = [cx + 4, cy - 86];
    hold(null); stage.dataset.fly = who;
    for (let i = 0; i < 6; i++) {
      const t = (i + 1) / 7, v = mix(start, end, t), q = mix([x + 4, y - 12, l + 2], REST, ease(Math.min(1, t * 1.2)));
      head(q); lean(i < 4 ? 1 - Math.min(1, t * 1.5) : 0); look(i < 3 ? "aside" : "left", .26);
      if (i < 2) arms("throw", q); else onFrame(i < 4 ? q : REST);
      const f = $(`.fly-at.${who}`, stage);
      f.style.transform = `translate(calc(${v[0]} * var(--u)), calc(${v[1] - Math.sin(Math.PI * t) * 70} * var(--u))) rotate(${-lerp(20, k.spin, ease(t))}deg)`;
      await show(1);
    }
    delete stage.dataset.fly;
    put(who, "cloud");
    rest("left");
    for (const [q, s] of [[26, .13], [-9, -.05], [5, 0], [0, 0]]) { hoist[who] = q; cloud(who, { squash: s }); await show(1); }
    await show(2);
  };

  /* The man with the backpack has seen it all: he turns to paper and hides behind a tree too thin for him. */
  const hide = async () => {
    put("man", "puppet");
    for (const [x, y, angle, face, n] of [[612, 284, 0, 1, 3], [612, 270, 0, 1, 1], [612, 284, 0, .35, 1], [612, 284, 0, -1, 2],
      [598, 270, -7, -1, 1], [590, 286, 0, -1, 1], [580, 272, -7, -1, 1], [566, 298, 0, -1, 2]]) {
      $(".puppet-at", stage).style.transform =
        `translate(calc(${x} * var(--u)), calc(${y} * var(--u))) scale(.946) rotate(${-angle}deg) scaleX(${face})`;
      await show(n);
    }
    buttons.man.style.setProperty("--x", 566 - 45);
    look("down"); head([566, -154.2, 0]);
  };

  const ribbon = (t) => {
    stage.classList.toggle("says", t > 0);
    stage.dataset.band = t > .35 ? 1 : 0;
    vars({ tail: Math.min(1, t / .35), band: Math.max(0, (t - .35) / .65) });
  };
  const deny = async () => {
    const face = [560, -160.2, 1];
    head(face); look("reader", 1); await show(1);
    look("bored", .4); await show(5);
    for (const [open, t] of [[.9, 0], [.5, .2], [1, .42], [.45, .6], [1, .8], [.5, .92], [.9, 1], [.45, 1]]) { talk(open); ribbon(t); await show(1); }
    talk(.6);
  };

  /* Everything back: the clouds go up with their visitors and come down without. */
  const putBack = async () => {
    for (const t of [.7, .35, 0]) { talk(.6); ribbon(t); await show(1); }
    talk(0); await show(2);
    stage.classList.add("ducks"); stage.dataset.pose = "none";
    for (const y of [-60, 60, 200]) { head([560, y, 0]); await show(1); }
    for (const q of [10, -60, -190, -420]) { hoist.couple = q; hoist.man = q * .9; await show(1); }
    home();
    await show(2);
    for (const q of [-330, -120, 14, -7]) { hoist.couple = q; hoist.man = q * 1.15; await show(1); }
    hoist.couple = hoist.man = 0;
    look("reader", .2);
    for (const y of [100, 84]) { head([560, y, 0]); await show(2); }
    look("left", .26); head([560, 34, 0]); await show(1); head([560, 30, 0]); await show(3);
    look("right", .26); await show(3);
    look("reader", .26); head([560, -182.2, 0]); await show(1);
    stage.classList.remove("ducks");
    head([556, -166.2, 3]); arms("rest-l", REST); vars({ jolt: 7 }); await show(1); vars({ jolt: 0 }); await show(2);
    onFrame(); head([560, -154.2, 2]); vars({ jolt: 7 }); await show(1); vars({ jolt: 0 });
    head([560, -160.2, 2]); await show(3);
    rest();
  };

  /* Both in the photo, both buttons there. */
  const home = () => {
    for (const who in buttons) { put(who, "photo"); buttons[who].hidden = false; }
    buttons.man.style.removeProperty("--x");
    back.hidden = true;
    hint.hidden = false;
  };

  /* One thing after the other: a click while it is busy waits its turn. */
  const play = async (what) => {
    queue.push(what);
    if (busy) return;
    busy = true;
    stage.classList.add("busy");
    ready = ready || wake(stage);
    await ready;
    while (queue.length) await queue.shift()();
    busy = false;
    stage.classList.remove("busy");
    sway();
  };

  const choose = (who) => {
    const other = who === "couple" ? "man" : "couple", button = buttons[who], focused = document.activeElement === button;
    const last = buttons[other].hidden;
    button.hidden = true;
    red(null);
    said.textContent = said.dataset[who];
    if (last) { hint.hidden = true; back.hidden = false; }
    if (focused) (last ? back : buttons[other]).focus({ preventScroll: true });
    if (calm.matches) {
      (ready = ready || wake(stage)).then(() => { put(who, "cloud"); if (last) ribbon(1); });
      return;
    }
    play(async () => {
      await take(who);
      if (last) await deny();
      else if (who === "couple" && where.man === "photo" && !queue.length) await hide();
      else rest();
    });
  };

  const undo = () => {
    const focused = document.activeElement === back;
    back.hidden = true;
    said.textContent = said.dataset.back;
    const finish = () => { if (focused) buttons.couple.focus({ preventScroll: true }); };
    if (calm.matches) { ribbon(0); home(); finish(); return; }
    play(async () => { await putBack(); finish(); });
  };

  for (const who in buttons) {
    const b = buttons[who];
    b.addEventListener("click", () => choose(who));
    // what you point at turns red, as in the program
    for (const e of ["pointerenter", "focus"]) b.addEventListener(e, () => { if (!busy && where[who] === "photo") red(who); });
    for (const e of ["pointerleave", "blur"]) b.addEventListener(e, () => { if (!busy) red(null); });
  }
  back.addEventListener("click", undo);
  const soften = () => stage.classList.toggle("calm", calm.matches);
  calm.addEventListener("change", soften);
  soften();
  rest();
  home();
  // the sun's rays turn (site.css) while there is somebody to see them
  new IntersectionObserver((seen) => $(".hero").classList.toggle("away", !seen.at(-1).isIntersecting)).observe($(".hero"));
  // the other poses, as soon as somebody comes near the picture
  for (const e of ["pointerenter", "focusin", "touchstart"]) {
    stage.addEventListener(e, () => { ready = ready || wake(stage); }, { once: true, passive: true });
  }
};

/* ---- the glass: the file's own pixels, one of them on each of the screen's ---- */
const magnifier = () => {
  const FILE = [5184, 3456], TILE = 576;
  const wall = $("#wall"), glass = $("#glass"), place = wall.parentElement, whole = $(".whole", wall), file = $(".file", glass);
  const tiles = new Map();
  let at = [.383, .545], shown = false, settle = 0, drag = null;

  /* The part of the photo on show: object-fit: cover, object-position: 50% 62%. */
  const view = () => {
    const w = wall.clientWidth, h = wall.clientHeight, full = w * FILE[1] / FILE[0], k = Math.max(1, h / full);
    return { w, h, x: -(w * k - w) / 2, y: -(full * k - h) * .62, fw: w * k, fh: full * k };
  };
  /* The glass's centre stays on the photo, and the glass within the file. */
  const within = ([x, y]) => {
    const v = view(), r = glass.offsetWidth / 2 * devicePixelRatio, keep = (n, least, most) => Math.min(most, Math.max(least, n));
    return [keep(x, r / FILE[0], 1 - r / FILE[0]),
      keep(y, Math.max(r / FILE[1], -v.y / v.fh), 1 - Math.max(r / FILE[1], (v.y + v.fh - v.h) / v.fh))];
  };
  const load = () => {
    const r = glass.offsetWidth / 2 * devicePixelRatio, c = within(at).map((v, i) => v * FILE[i]);
    const from = c.map((v) => Math.max(0, Math.floor((v - r) / TILE)));
    const to = c.map((v, i) => Math.min(FILE[i] / TILE - 1, Math.floor((v + r) / TILE)));
    for (let y = from[1]; y <= to[1]; y++) for (let x = from[0]; x <= to[0]; x++) {
      const name = `${x}-${y}`;
      if (tiles.has(name)) continue;
      const img = new Image(TILE, TILE);
      img.alt = "";
      img.style.left = x * TILE + "px";
      img.style.top = y * TILE + "px";
      img.src = `${wall.dataset.tiles}/${name}.webp`;
      tiles.set(name, img);
      file.append(img);
    }
  };
  const draw = () => {
    const v = view(), px = 1 / devicePixelRatio, r = glass.offsetWidth / 2, border = wall.clientLeft;
    const [x, y] = within(at);  // at itself stays: a window made small and large again finds the glass where it was
    place.style.setProperty("--gx", border + v.x + x * v.fw + "px");
    place.style.setProperty("--gy", border + v.y + y * v.fh + "px");
    const snap = (n) => Math.round(n / px) * px;
    file.style.transform = `translate(${snap(r - x * FILE[0] * px)}px, ${snap(r - y * FILE[1] * px)}px) scale(${px})`;
    if (!shown) return;
    clearTimeout(settle);  // full-size pieces only where the glass stops: the whole photo, enlarged, stands in for them
    settle = setTimeout(load, 90);
  };
  const move = (clientX, clientY) => {
    const b = wall.getBoundingClientRect(), v = view();
    at = within([(clientX - b.left - wall.clientLeft - v.x) / v.fw, (clientY - b.top - wall.clientTop - v.y) / v.fh]);
    draw();
  };
  const under = () => { file.style.backgroundImage = `url("${whole.currentSrc || whole.src}")`; };

  // a mouse: the glass goes with it, and the button held down shows who was there
  place.addEventListener("pointermove", (e) => {
    if (e.pointerType === "mouse") move(e.clientX, e.clientY);
    else if (drag && e.pointerId === drag.id) {
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) > 6) drag.moved = true;
      if (drag.moved) move(e.clientX - drag.dx, e.clientY - drag.dy);
    }
  });
  place.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse") { if (e.button === 0) { glass.classList.add("down"); e.preventDefault(); } return; }
    if (!glass.contains(e.target)) return;  // a finger beside the glass scrolls the page
    const b = glass.getBoundingClientRect();
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY, dx: e.clientX - b.left - b.width / 2, dy: e.clientY - b.top - b.height / 2 };
    glass.setPointerCapture(e.pointerId);
  });
  const toggle = () => glass.setAttribute("aria-pressed", glass.getAttribute("aria-pressed") !== "true");
  const up = (e) => {
    glass.classList.remove("down");
    if (drag && e.pointerId === drag.id) { if (e.type === "pointerup" && !drag.moved) toggle(); drag = null; }
  };
  addEventListener("pointerup", up);
  addEventListener("pointercancel", up);
  glass.addEventListener("contextmenu", (e) => { if (drag) e.preventDefault(); });
  glass.addEventListener("click", (e) => { if (e.detail === 0) toggle(); });  // Enter or Space
  glass.addEventListener("blur", () => glass.setAttribute("aria-pressed", "false"));
  glass.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!step) return;
    e.preventDefault();
    const far = (e.shiftKey ? 5 : 1) * 24, v = view();
    at = within([at[0] + step[0] * far / v.fw, at[1] + step[1] * far / v.fh]);
    draw();
  });
  whole.addEventListener("load", under);
  if (whole.complete && whole.currentSrc) under();
  new ResizeObserver(draw).observe(wall);
  new IntersectionObserver((seen, watch) => {
    if (!seen.some((s) => s.isIntersecting)) return;
    watch.disconnect();
    shown = true;
    place.classList.add("ready");
    wake(place);
    draw();
  }, { rootMargin: "300px" }).observe(wall);
  glass.hidden = false;
  draw();
};

/* ---- the systems, and the paw on the download button ---- */
const NAMES = { windows: "Windows", macos: "macOS", linux: "Linux" };
const guess = () => {
  const p = (navigator.userAgentData && navigator.userAgentData.platform || navigator.platform || "") + " " + navigator.userAgent;
  if (/android|iphone|ipad/i.test(p)) return "windows";
  return /mac/i.test(p) ? "macos" : /linux|x11/i.test(p) && !/win/i.test(p) ? "linux" : "windows";
};
const systems = () => {
  const list = $("#systems"), tabs = $$("a", list);
  const pick = (system, focus) => {
    for (const t of tabs) {
      const on = t.dataset.system === system;
      t.setAttribute("aria-selected", on);
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.dataset.system).hidden = !on;
      if (on && focus) t.focus();
    }
    $$("[data-system-name]").forEach((n) => { n.textContent = NAMES[system]; });
    $$("[data-for]").forEach((n) => { n.hidden = n.dataset.for !== system; });
  };
  list.setAttribute("role", "tablist");
  for (const t of tabs) {
    const panel = document.getElementById(t.dataset.system);
    t.setAttribute("role", "tab");
    t.setAttribute("aria-controls", panel.id);
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", t.id);
    panel.tabIndex = 0;
    t.addEventListener("click", (e) => { e.preventDefault(); pick(t.dataset.system); });
  }
  list.addEventListener("keydown", (e) => {
    const i = tabs.indexOf(document.activeElement), n = tabs.length;
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: n - 1 }[e.key];
    if (e.key === " " && i >= 0) { e.preventDefault(); pick(tabs[i].dataset.system); }
    if (to === undefined || i < 0) return;
    e.preventDefault();
    pick(tabs[(to + n) % n].dataset.system, true);
  });
  pick(guess());
};

/* ---- what it likes to take: a click, and the paw drags the photo as it was over the other, or away ---- */
const photos = () => {
  const [rope, head, car] = hang($(".hangers img"), [[0, .325, .183], [.325, .635, .479], [.635, 1, .801]]);
  const loot = { "photo-rope": rope, "photo-head": head, "photo-cars": car };  // back in the photo, off its string
  const OUT = -8, OVER = 104;  // where the sheet's edge is, in % of the photo: away on the left, all over
  // how far the sheet is, how far down the paw, how pressed: a drawing each, and never smoothly
  const DRAG = [[0, -42, 1], [0, -10, 1.06], [0, 6, .86], [.05, 0, 1], [.21, 2, .97], [.26, 0, 1], [.52, 2, .97], [.58, 0, 1], [.87, 2, .97],
    [1, 0, 1], [1, -60, 1.05]];
  const loads = [];
  for (const figure of $$(".photos figure")) {
    const frame = $(".moulding", figure), after = $("img", frame), name = figure.className;
    frame.append($("#switch").content.cloneNode(true));
    const sheet = $(".earlier", frame), photo = $(".sheet-of", sheet), button = $("button", frame), was = $(".plaque span", button), is = $("figcaption", figure);
    was.id = name + "-was";
    is.id = name + "-is";
    button.setAttribute("aria-labelledby", `${was.id} ${is.id}`);  // "Before. A whole queue. Pompeii.", pressed or not
    let at = OUT, over = false, want = false, busy = false, loading = null;
    const load = () => loading = loading || (async () => {
      photo.sizes = after.sizes;
      photo.srcset = after.dataset.beforeSet;
      photo.src = after.dataset.before;
      await Promise.all([photo.decode().catch(() => {}), wake(sheet)]);
      if (!photo.naturalWidth) loading = null;  // no network: the next click tries again
      return photo.naturalWidth > 0;
    })();
    loads.push(load);
    const cut = (v) => {
      at = v;
      sheet.style.setProperty("--cut", v + "%");
      sheet.classList.toggle("out", v !== OUT);
    };
    const turn = async () => {
      if (busy) return;
      busy = true;
      if (!await load()) button.setAttribute("aria-pressed", want = over);
      while (over !== want) {
        const from = at, to = want ? OVER : OUT, thing = loot[name];
        over = want;
        if (over && thing) thing.pull(true);
        if (!calm.matches) {
          sheet.classList.add("dragged");
          for (const [far, down, press] of DRAG) {
            cut(lerp(from, to, far));
            sheet.classList.add("out");
            sheet.style.setProperty("--paw", down + "%");
            sheet.style.setProperty("--press", press);
            frame.style.translate = press < .9 ? "0 5px" : "";  // the frame feels it
            await wait(1);
          }
          sheet.classList.remove("dragged");
        }
        cut(to);
        if (!over && thing) thing.pull(false);
      }
      busy = false;
    };
    button.addEventListener("click", () => {
      want = !want;
      button.setAttribute("aria-pressed", want);
      turn();
      loads.forEach((l) => l());
    });
    for (const e of ["pointerenter", "focus", "touchstart"]) button.addEventListener(e, load, { passive: true });
    // a mouse over the photo: the edge of the other one shows
    let near = false;
    button.addEventListener("pointerenter", async (e) => {
      near = e.pointerType === "mouse" && !calm.matches;
      if (near && await load() && near && !busy) cut(over ? 97 : 3);
    });
    button.addEventListener("pointerleave", () => { near = false; if (!busy) cut(over ? OVER : OUT); });
  }
};

/* ---- the night: the raccoon blinks now and then ---- */
const night = () => {
  const place = $(".night-theatre"), lids = $(".lids", place);
  hang($(".sky img", place), [[.108, .328, .229], [0, .108, .0645], [.328, .474, .403], [.474, .7, .556], [.7, .893, .839], [.893, 1, .952]]);
  let next = 0, seen = false;
  const blink = async (times) => {
    for (; times && !calm.matches; times--) {
      lids.classList.add("closed");
      await wait(2);
      lids.classList.remove("closed");
      await wait(2);
    }
  };
  const later = () => {
    clearTimeout(next);
    if (seen) next = setTimeout(async () => { await blink(Math.random() < .3 ? 2 : 1); later(); }, 1600 + Math.random() * 3200);
  };
  new IntersectionObserver((s) => { seen = s.at(-1).isIntersecting; later(); }, { threshold: .4 }).observe(place);
  $(".sitting", place).addEventListener("pointerenter", () => blink(2));
};

const paw = () => {
  const place = $(".paw-place"), big = $("#big");
  const set = (lift, press, dust) => {
    place.style.setProperty("--lift", lift + "px");
    place.style.setProperty("--press", press);
    place.style.setProperty("--dust", dust);
  };
  const reset = () => { for (const k of ["--lift", "--press", "--dust"]) place.style.removeProperty(k); };
  let slamming = false;
  big.addEventListener("click", async () => {  // the link opens meanwhile: the paw never makes anybody wait
    if (slamming || calm.matches) return;
    slamming = true;
    for (const [lift, press, dust, n] of [[-60, 1.05, 0, 1], [-300, 1.22, 0, 1], [-330, 1.22, 0, 1], [24, .55, .7, 1], [18, .45, 1, 1],
      [20, .62, 1.15, 2], [8, .8, 1.1, 1], [0, 1, 1, 1]]) {
      set(lift, press, dust);
      await wait(n);
    }
    reset();
    slamming = false;
  });
  addEventListener("pageshow", reset);
};

theatre();
magnifier();
systems();
photos();
night();
paw();
})();
