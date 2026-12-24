import { useState } from "react";
import { Tooltip } from "antd";
import { LeftOutlined, RightOutlined } from "@ant-design/icons";

const storageKey = (key: string) => `signaltower.side-collapsed.${key}`;

/** Collapsed state of a left column, remembered per key in this browser. */
export function useSideCollapsed(key: string): [boolean, () => void] {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(storageKey(key)) === "1";
    } catch {
      return false;
    }
  });
  const toggle = () =>
    setCollapsed((c) => {
      try {
        localStorage.setItem(storageKey(key), c ? "0" : "1");
      } catch {
        /* private mode */
      }
      return !c;
    });
  return [collapsed, toggle];
}

/** Thin bar between the left column and the content; click collapses or expands the column. */
export default function SideHandle({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const label = collapsed ? "Show list" : "Hide list";
  return (
    <Tooltip title={label} placement="right">
      <button type="button" className={`fb-side-handle ${collapsed ? "collapsed" : ""}`} aria-label={label} aria-expanded={!collapsed} onClick={onToggle}>
        {collapsed ? <RightOutlined /> : <LeftOutlined />}
      </button>
    </Tooltip>
  );
}
