interface ShellNode {
  kind: string;
  open_url?: string;
}

interface BrowserTab {
  opener: unknown;
  closed: boolean;
  location: Pick<Location, "replace">;
  close: () => void;
}

const LOOPBACK = ["localhost", "127.0.0.1", "[::1]", "0.0.0.0"];

/** An http(s) URL as this browser should open it. host: the name it reaches Signal Tower under.
 *  "localhost" means the machine Signal Tower runs on, so for a browser elsewhere it takes that name. */
export function localUrl(address: string, host: string | undefined = globalThis.location?.hostname): string | undefined {
  try {
    const url = new URL(address.trim());
    if (url.protocol !== "http:" && url.protocol !== "https:") return;
    if (host && !LOOPBACK.includes(host) && LOOPBACK.includes(url.hostname)) url.hostname = host;
    return url.href;
  } catch {
    return;
  }
}

export function shellUrl(node: ShellNode, host: string | undefined = globalThis.location?.hostname): string | undefined {
  if (node.kind !== "shell" || !node.open_url?.trim()) return;
  return localUrl(node.open_url, host);
}

export async function startWithShellUrl(
  node: ShellNode,
  start: () => Promise<unknown>,
  openTab: () => BrowserTab | null = () => window.open("about:blank", "_blank"),
): Promise<string | undefined> {
  const url = shellUrl(node);
  // Reserve the tab during the click, before awaiting the start request.
  const tab = url ? openTab() : null;
  if (tab) tab.opener = null;
  try {
    await start();
    if (tab && !tab.closed) tab.location.replace(url!);
    return url && !tab ? url : undefined;
  } catch (error) {
    tab?.close();
    throw error;
  }
}
