import { useLayoutEffect, useRef, useState } from "react";

interface Props<T extends string | number> {
  label: string;
  className: string;
  options: readonly T[];
  value: T | undefined;
  onPick: (option: T) => void;
}

/** A row of choices with one highlight that slides to whichever is selected. */
export function Segmented<T extends string | number>(props: Props<T>) {
  const { label, className, options, value, onPick } = props;
  const row = useRef<HTMLDivElement>(null);
  const [pill, setPill] = useState<{ left: number; width: number } | null>(null);

  useLayoutEffect(() => {
    const el = row.current;
    if (!el) return;
    const measure = () => {
      const on = el.querySelector<HTMLElement>('[aria-pressed="true"]');
      setPill(on?.offsetWidth ? { left: on.offsetLeft, width: on.offsetWidth } : null);
    };
    measure();
    // Widths change once when the font arrives
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [value]);

  return (
    <div
      className={`segmented ${className}`}
      role="group"
      aria-label={label}

      ref={row}
    >
      {pill && <i className="pill" style={{ width: pill.width, translate: `${pill.left}px 0` }} />}
      {options.map((option) => (
        <button
          type="button"
          key={option}
          aria-pressed={option === value}
          onClick={() => option !== value && onPick(option)}
        >
          {option}
        </button>
      ))}
    </div>
  );
}
