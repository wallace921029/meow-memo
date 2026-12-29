import { useCallback, useRef, useState } from "react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

interface TruncatedTextProps {
  text: string;
  className?: string;
  side?: "top" | "right" | "bottom" | "left";
  sideOffset?: number;
}

export function TruncatedText({
  text,
  className = "",
  side = "right",
  sideOffset = 8,
}: TruncatedTextProps) {
  const ref = useRef<HTMLSpanElement | null>(null);
  const [open, setOpen] = useState(false);

  const handleOpenChange = useCallback((nextOpen: boolean) => {
    if (!nextOpen) {
      setOpen(false);
      return;
    }
    const el = ref.current;
    if (el && el.scrollWidth > el.clientWidth + 1) {
      setOpen(true);
    } else {
      setOpen(false);
    }
  }, []);

  return (
    <Tooltip open={open} onOpenChange={handleOpenChange}>
      <TooltipTrigger
        render={
          <span ref={ref} className={`block truncate ${className}`}>
            {text}
          </span>
        }
      />
      <TooltipContent side={side} sideOffset={sideOffset} className="max-w-72 break-words">
        {text}
      </TooltipContent>
    </Tooltip>
  );
}
