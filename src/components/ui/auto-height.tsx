import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

/** Takes the height of its content, and changes it smoothly when the content does. */
export function AutoHeight({ children }: { children: ReactNode }) {
  const content = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState<number>();

  useLayoutEffect(() => {
    const element = content.current;
    if (!element) return;
    const observer = new ResizeObserver(() => setHeight(element.offsetHeight));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      className="overflow-hidden transition-[height] duration-300 ease-out motion-reduce:transition-none"
      style={{ height }}
    >
      {/* Keeps margins of the content inside, so that they are measured. */}
      <div ref={content} className="flow-root">
        {children}
      </div>
    </div>
  );
}
