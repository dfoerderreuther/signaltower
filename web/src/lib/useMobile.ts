import { useEffect, useState } from "react";

export const MOBILE_QUERY = "(max-width: 768px)";

const matches = () => typeof window !== "undefined" && !!window.matchMedia?.(MOBILE_QUERY).matches;

/** True on phone-sized screens; follows rotation and window resizes. */
export function useMobile(): boolean {
  const [mobile, setMobile] = useState(matches);
  useEffect(() => {
    const mq = window.matchMedia?.(MOBILE_QUERY);
    if (!mq) return;
    const on = () => setMobile(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return mobile;
}
