import { useEffect, useState, type ReactNode } from "react";
import { Button, Tooltip } from "antd";
import { DoubleLeftOutlined } from "@ant-design/icons";

const storageKey = (key: string) => `signaltower.side-collapsed.${key}`;

/** Collapsed state of a left column, remembered per key in this browser; `fallback`
 * applies until the user toggles it. */
export function useSideCollapsed(key: string, fallback = false): [boolean, () => void, (v: boolean) => void] {
  const read = () => {
    try {
      const v = localStorage.getItem(storageKey(key));
      return v === null ? fallback : v === "1";
    } catch {
      return fallback;
    }
  };
  const [collapsed, setCollapsed] = useState(read);
  useEffect(() => setCollapsed(read()), [key]);
  const set = (v: boolean) => setCollapsed(v); // for this view only, not remembered
  const toggle = () =>
    setCollapsed((c) => {
      try {
        localStorage.setItem(storageKey(key), c ? "0" : "1");
      } catch {
        /* private mode */
      }
      return !c;
    });
  return [collapsed, toggle, set];
}

/** Hide button for the head of a left column, like the Assistant's. */
export function SideHideButton({ onHide }: { onHide: () => void }) {
  return (
    <Tooltip title="Hide">
      <Button type="text" size="small" aria-label="Hide list" icon={<DoubleLeftOutlined />} onClick={onHide} />
    </Tooltip>
  );
}

/** A hidden left column: a narrow rail with its icon and a vertical label, like the Assistant's. */
export function SideRail({ label, icon, onShow }: { label: string; icon: ReactNode; onShow: () => void }) {
  return (
    <div className="side-rail">
      <Tooltip title={label} placement="right">
        <Button type="text" aria-label={`Show ${label}`} icon={icon} onClick={onShow} />
      </Tooltip>
      <span className="side-rail-label" onClick={onShow}>{label}</span>
    </div>
  );
}
