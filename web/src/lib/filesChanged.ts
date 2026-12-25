import { useEffect, useRef } from "react";

const EVENT = "signaltower:files-changed";

/** Something other than the editor may have written project files (the chat next to Docs and Files). */
export const announceFilesChanged = () => window.dispatchEvent(new Event(EVENT));

export function useFilesChanged(onChange: () => void) {
  const latest = useRef(onChange);
  latest.current = onChange;
  useEffect(() => {
    const listener = () => latest.current();
    window.addEventListener(EVENT, listener);
    return () => window.removeEventListener(EVENT, listener);
  }, []);
}
