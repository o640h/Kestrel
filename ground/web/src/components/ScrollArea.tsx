import { type ReactNode, type RefObject, useEffect, useRef } from "react";

const LINGER_MS = 900;
const MIN_THUMB = 24;

interface Props {
  className: string;
  view: RefObject<HTMLDivElement | null>;
  children: ReactNode;
}

/**
 * A list that scrolls, with a hairline thumb in place of the browser's scrollbar. The newest row is
 * always at offset zero. The thumb shows while scrolling, and stays for as long as the list is away
 * from the newest row.
 */
export function ScrollArea({ className, view, children }: Props) {
  const thumb = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const box = view.current!;
    const bar = thumb.current!;
    let timer = 0;
    const place = () => {
      const { clientHeight: h, scrollHeight: full, scrollTop } = box;
      const spare = full - h;
      const size = Math.max(MIN_THUMB, (h * h) / full);
      // A reversed column counts up from its end in negative numbers
      const reversed = getComputedStyle(box).flexDirection === "column-reverse";
      const from = spare > 0 ? (reversed ? 1 + scrollTop / spare : scrollTop / spare) : 0;
      bar.style.height = `${size}px`;
      bar.style.transform = `translateY(${from * (h - size)}px)`;
      bar.classList.toggle("away", spare > 1 && Math.abs(scrollTop) > 1);
    };
    const onScroll = () => {
      place();
      bar.classList.add("moving");
      clearTimeout(timer);
      timer = window.setTimeout(() => bar.classList.remove("moving"), LINGER_MS);
    };
    const sizes = new ResizeObserver(place);
    sizes.observe(box);
    sizes.observe(box.firstElementChild!);
    box.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      sizes.disconnect();
      clearTimeout(timer);
      box.removeEventListener("scroll", onScroll);
    };
  }, [view]);

  return (
    <div className="scroll-area">
      <div className={`scroll-view ${className}`} ref={view}>
        {children}
      </div>
      <div className="scroll-thumb" ref={thumb} aria-hidden="true" />
    </div>
  );
}
