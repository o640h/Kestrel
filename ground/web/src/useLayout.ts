import { type RefObject, useLayoutEffect, useState, useSyncExternalStore } from "react";

/** One shared query per breakpoint, rather than a new one on every render. */
function mediaHook(query: string): () => boolean {
  const media = matchMedia(query);
  const subscribe = (changed: () => void) => {
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  };
  const matches = () => media.matches;
  return () => useSyncExternalStore(subscribe, matches);
}

/** The 2560 px desktop, where there is room for the extra chart rail. */
export const useWide = mediaHook("(min-width: 2200px)");

/** Short screens, such as a laptop at 1440 x 900. */
export const useShort = mediaHook("(max-height: 1100px)");

/** The shortest laptops, such as 1280 x 720. */
export const useTight = mediaHook("(max-height: 799px)");

/** Tracks the size of an element's content box in CSS pixels. */
export function useSize(ref: RefObject<HTMLElement | null>) {
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      const { width, height } = entry.contentRect;
      setSize({ width: Math.floor(width), height: Math.floor(height) });
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [ref]);
  return size;
}
