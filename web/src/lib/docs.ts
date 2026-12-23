import type { FileEntry } from "./api";

const MARKDOWN = /\.(md|markdown|mdx)$/i;

/** The Docs tab lists folders and markdown files; hidden entries are left out. */
export function isDocEntry(e: Pick<FileEntry, "name" | "dir">): boolean {
  if (e.name.startsWith(".") || e.name === "node_modules") return false;
  return e.dir || MARKDOWN.test(e.name);
}

/** File name for a new document: adds .md unless it already has a markdown extension. */
export function mdName(name: string): string {
  return MARKDOWN.test(name) ? name : `${name}.md`;
}
