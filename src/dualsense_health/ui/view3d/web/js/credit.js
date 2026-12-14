// The model's CC BY 4.0 attribution, shown inside the viewer (src/dualsense_health/ui/assets/model/CREDITS.md; the
// same text is MODEL_CREDIT in view3d/__init__.py, tests check all three match).
// Modes: "button" (default: a quiet "i" in the bottom-right corner opens the full credit), "line" (the short credit
// always visible), "hidden". Links never navigate the viewer: inside the app they open in the system browser.
export const CREDIT = {
  short: { pre: "3D model: ", title: "“Playstation 5 Dualsense”", by: " by ", author: "AHarmlessPotato", sep: ", ", license: "CC BY 4.0" },
  links: {
    model: "https://sketchfab.com/3d-models/playstation-5-dualsense-878c1f882808477ab81c2fe86d5a3936",
    author: "https://sketchfab.com/AHarmlessPotato",
    license: "http://creativecommons.org/licenses/by/4.0/",
  },
  modified: "Modified: split into moving parts, rigged pivots, new materials, emissive lights, back label.",
};

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else e.setAttribute(k, v);
  }
  for (const c of kids) e.append(c);
  return e;
}

export function initCredit({ openUrl }) {
  const root = document.getElementById("credit");
  if (!root) return { setMode() {}, open() {} };
  const L = CREDIT.links;
  const link = (key, text) => {
    const a = el("a", { href: L[key], text, rel: "noopener", target: "_blank", "data-key": key });
    a.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); openUrl(L[key]); });
    return a;
  };
  const s = CREDIT.short;
  const line = el("span", { class: "credit-line" }, s.pre, link("model", s.title), s.by, link("author", s.author), s.sep,
                  link("license", s.license));
  // the exact credit line of CREDITS.md, its URLs as links
  const full = el("p", { class: "credit-full" },
    "This work is based on \"Playstation 5 Dualsense\" (", link("model", L.model), ") by AHarmlessPotato (",
    link("author", L.author), ") licensed under CC-BY-4.0 (", link("license", L.license), ")");
  const pop = el("div", { class: "credit-pop", role: "dialog", "aria-label": "3D model credit" },
                 el("p", { class: "credit-head" }, line.cloneNode(false)), full,
                 el("p", { class: "credit-mod", text: CREDIT.modified }),
                 el("p", { class: "credit-mod", text: "Viewer: three.js r170 (MIT)." }));
  // the head line needs live links too (cloneNode drops listeners)
  pop.firstChild.replaceChildren(s.pre, link("model", s.title), s.by, link("author", s.author), s.sep, link("license", s.license));
  const btn = el("button", { class: "credit-btn", type: "button", "aria-label": "3D model credit", text: "i" }); // no `title`: Chromium would draw its own tooltip
  root.append(pop, line, btn);
  let isOpen = false;
  const open = (on) => { isOpen = on; root.classList.toggle("open", on); };
  btn.addEventListener("click", (e) => { e.stopPropagation(); open(!isOpen); });
  document.addEventListener("pointerdown", (e) => { if (isOpen && !root.contains(e.target)) open(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") open(false); });
  const setMode = (m) => {
    root.dataset.mode = ["button", "line", "hidden"].includes(m) ? m : "button";
    if (root.dataset.mode !== "button") open(false);
  };
  setMode(new URLSearchParams(location.search).get("credit") || "button");
  return { setMode, open };
}
