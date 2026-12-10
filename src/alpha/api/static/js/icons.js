// ALPHA's own line icons (Phase 11): simple shapes drawn here, no icon
// library. 24 x 24, stroked with the text colour, so they follow light and
// dark mode and the state of the button they sit in.

const SHAPES = {
  tracks: [["path", "M4 18c3 0 4-4 7-5s5 2 8-2"], ["circle", 4, 18, 2], ["circle", 19, 11, 2]],
  trips: [["path", "M3 19l5-8 3 4 3-6 7 10z"], ["path", "M8 6v-2"], ["path", "M15 4v-1"]],
  compare: [["path", "M4 8h14l-3-3"], ["path", "M20 16H6l3 3"]],
  progress: [["path", "M3 20h18"], ["path", "M5 16l4-5 4 3 6-8"]],
  speeds: [["path", "M4.5 17a8.5 8.5 0 1 1 15 0"], ["path", "M12 14l4-5"], ["circle", 12, 14, 1.2]],
  import: [["path", "M12 15V4"], ["path", "M7 9l5-5 5 5"], ["path", "M4 15v5h16v-5"]],
  overview: [["path", "M4 4h7v7H4z"], ["path", "M13 4h7v7h-7z"], ["path", "M4 13h7v7H4z"], ["path", "M13 13h7v7h-7z"]],
  map: [["path", "M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z"], ["path", "M9 4v14"], ["path", "M15 6v14"]],
  paths: [["path", "M7 21c0-4 4-5 5-8s-3-5-2-9"], ["path", "M15 21c0-3 2-5 3-7"]],
  elevation: [["path", "M3 19l6-10 4 6 3-4 5 8z"]],
  scenarios: [["circle", 12, 12, 8.5], ["path", "M12 7.5V12l3 2"]],
  explain: [["path", "M4 5h16v10H10l-5 4v-4H4z"], ["path", "M8 9h8"], ["path", "M8 12h5"]],
  edit: [["path", "M4 20l4-1 11-11-3-3L5 16z"], ["path", "M14 7l3 3"]],
  check: [["path", "M5 12.5l4.5 4.5L19 7"]],
  swap: [["path", "M7 4L3 8l4 4"], ["path", "M3 8h14"], ["path", "M17 12l4 4-4 4"], ["path", "M21 16H7"]],
  info: [["circle", 12, 12, 8.5], ["path", "M12 11v5"], ["path", "M12 7.8v.4"]],
  sun: [["circle", 12, 12, 4], ["path", "M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"]],
  moon: [["path", "M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"]],
  auto: [["circle", 12, 12, 8.5], ["path", "M12 3.5v17a8.5 8.5 0 0 0 0-17z", "fill"]],
  reword: [["path", "M4 12a8 8 0 0 1 14-5l2 2"], ["path", "M20 4v5h-5"], ["path", "M20 12a8 8 0 0 1-14 5l-2-2"], ["path", "M4 20v-5h5"]],
  cloud: [["path", "M7 18h10a4 4 0 0 0 .5-8A6 6 0 0 0 6 10.5 3.8 3.8 0 0 0 7 18z"]],
};

const NS = "http://www.w3.org/2000/svg";

export function icon(name, size = 16) {
  const svg = document.createElementNS(NS, "svg");
  for (const [k, v] of Object.entries({
    viewBox: "0 0 24 24", width: size, height: size, fill: "none", stroke: "currentColor",
    "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round",
    "aria-hidden": "true", class: "icon",
  })) svg.setAttribute(k, v);
  for (const [tag, ...args] of SHAPES[name] || []) {
    const node = document.createElementNS(NS, tag);
    if (tag === "path") {
      node.setAttribute("d", args[0]);
      if (args[1] === "fill") node.setAttribute("fill", "currentColor"); // a filled part
    }
    else { node.setAttribute("cx", args[0]); node.setAttribute("cy", args[1]); node.setAttribute("r", args[2]); }
    svg.append(node);
  }
  return svg;
}

export const ICONS = Object.keys(SHAPES);
