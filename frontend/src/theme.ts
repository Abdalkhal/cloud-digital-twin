import { useEffect, useState } from "react";

const TOKENS = ["ink", "ink-2", "muted", "line", "grid", "panel", "panel-2", "accent", "series-1", "series-2",
  "good", "warning", "serious", "critical", "housing"] as const;
export type Theme = Record<(typeof TOKENS)[number], string>;

function read(): Theme {
  const css = getComputedStyle(document.documentElement);
  return Object.fromEntries(TOKENS.map((t) => [t, css.getPropertyValue(`--${t}`).trim()])) as Theme;
}

/** CSS colour tokens as plain values (SVG attributes and WebGL can't use var()). */
export function useTheme(): Theme {
  const [theme, setTheme] = useState(read);
  useEffect(() => {
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const update = () => setTheme(read());
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);
  return theme;
}
