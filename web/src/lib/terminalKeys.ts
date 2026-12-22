/** Characters that keyboard layouts put on Option (macOS) and that the terminal must receive as
 *  typed: on a German Mac, Option+L is "@" and Option+5/6/7 are "[", "]", "|". The terminal treats
 *  Option as Meta (Claude Code shortcuts such as Option+P), which would turn these into Meta+key. */
const OPTION_CHARS = new Set(["@", "[", "]", "{", "}", "|", "\\", "~", "€"]);

export function handleTerminalKey(event: KeyboardEvent, send: (data: string) => void, multiline: boolean): boolean {
  if (event.altKey && !event.ctrlKey && !event.metaKey && !event.isComposing && OPTION_CHARS.has(event.key)) {
    event.preventDefault();
    if (event.type === "keydown") send(event.key);
    return false;
  }
  if (!multiline || event.key !== "Enter" || !event.shiftKey || event.ctrlKey || event.altKey || event.metaKey || event.isComposing) {
    return true;
  }
  event.preventDefault();
  if (event.type === "keydown") {
    // Both CLIs accept Ctrl+J for a newline without submitting.
    send("\n");
  }
  return false;
}
