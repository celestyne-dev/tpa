const MENU_WIDTH = 208; // w-52
const MENU_HEIGHT = 200; // four items at most
const EDGE = 8;

/**
 * Where to open the share menu beside ``button`` so it fits the viewport: centred when
 * there is room, otherwise aligned to the side that keeps it on screen; above the button
 * unless that would run under the top of the window.
 */
export function menuPlacement(button, viewport) {
  const width = viewport?.width ?? (typeof window === "undefined" ? 1024 : window.innerWidth);
  const r = button?.getBoundingClientRect?.();
  if (!r) return { x: "center", y: "above" };
  const middle = r.left + r.width / 2;
  let x = "center";
  if (middle - MENU_WIDTH / 2 < EDGE) x = "start";
  else if (middle + MENU_WIDTH / 2 > width - EDGE) x = "end";
  if (x === "start" && r.left + MENU_WIDTH > width - EDGE) x = "end";
  const y = r.top - MENU_HEIGHT - EDGE < 80 ? "below" : "above"; // 80: the site header
  return { x, y };
}
