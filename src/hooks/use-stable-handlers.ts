import { useLayoutEffect, useRef, useState } from "react";

/**
 * Functions that stay the same between renders and call the latest version of the given ones,
 * so that a `memo` component does not render again only because its parent did.
 * For event handlers only: they must not be called while rendering.
 */
export function useStableHandlers<T extends Record<string, (...args: never[]) => unknown>>(
  handlers: T,
): T {
  const latest = useRef(handlers);
  useLayoutEffect(() => {
    latest.current = handlers;
  });
  const [stable] = useState(
    () =>
      Object.fromEntries(
        Object.keys(handlers).map((name) => [
          name,
          (...args: never[]) => latest.current[name](...args),
        ]),
      ) as T,
  );
  return stable;
}
