import {
  createElement,
  Files,
  Folder,
  FolderOpen,
  Search,
  Play,
  PanelRight,
  Settings,
  FilePlus2,
  RefreshCw,
  GitBranch,
  FlaskConical,
  Undo2,
  CircleHelp,
  ChevronDown,
  ChevronRight,
  Save,
  Terminal,
  OctagonX,
  X,
  Sparkles,
  Plus,
  BookOpen,
  ArrowUpRight,
  Bug,
  ArrowUp,
  ShieldCheck,
  FileCode2,
  FileText,
  Braces,
  Hash,
  Box,
  File,
  Check,
  Square,
  Paperclip,
  Copy,
  FileDiff,
  ExternalLink,
  ArrowRight,
  Download,
  Package,
  FileType2,
} from "lucide";
export const $ = (q) => document.querySelector(q);
export const $$ = (q) => [...document.querySelectorAll(q)];
export const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const icons = {
  files: Files,
  folder: Folder,
  opened: FolderOpen,
  search: Search,
  play: Play,
  panel: PanelRight,
  settings: Settings,
  create: FilePlus2,
  refresh: RefreshCw,
  branch: GitBranch,
  test: FlaskConical,
  undo: Undo2,
  help: CircleHelp,
  down: ChevronDown,
  next: ChevronRight,
  save: Save,
  terminal: Terminal,
  problems: OctagonX,
  x: X,
  sparkles: Sparkles,
  plus: Plus,
  book: BookOpen,
  diagonal: ArrowUpRight,
  bug: Bug,
  up: ArrowUp,
  shield: ShieldCheck,
  code: FileCode2,
  text: FileText,
  json: Braces,
  hash: Hash,
  box: Box,
  file: File,
  check: Check,
  stop: Square,
  clip: Paperclip,
  copy: Copy,
  diff: FileDiff,
  external: ExternalLink,
  right: ArrowRight,
  download: Download,
  package: Package,
  type: FileType2,
};
export const icon = (k) => createElement(icons[k]).outerHTML;
export const basename = (name) => name.split("/").pop();
export function fileIcon(name) {
  const ext = name.split(".").pop().toLowerCase();
  if (ext === "py")
    return '<svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path fill="#66b2f6" d="M5 6V3Q5 1 10 1T15 4V8Q15 10 13 10H7Q4 10 4 14H3Q1 14 1 10T3 7H10V6ZM8 3H6V5H8Z" fill-rule="evenodd"/><path fill="#f3ce61" transform="rotate(180 10 10)" d="M5 6V3Q5 1 10 1T15 4V8Q15 10 13 10H7Q4 10 4 14H3Q1 14 1 10T3 7H10V6ZM8 3H6V5H8Z" fill-rule="evenodd"/></svg>';
  const key = { js: "JS", ts: "TS", jsx: "JS", tsx: "TS" }[ext];
  if (key) return '<span class="lang ' + key + '">' + key + "</span>";
  return (
    '<i class="type type-' +
    (ext === "md" ? "md" : ext === "toml" ? "toml" : "base") +
    '">' +
    icon(
      { md: "book", toml: "settings", json: "json", css: "hash", txt: "text", html: "code" }[ext] ||
        "file",
    ) +
    "</i>"
  );
}
export function button(act, html, id = "", cls = "", title = "") {
  return (
    '<button data-act="' +
    act +
    '" data-id="' +
    esc(id) +
    '" class="' +
    cls +
    '" title="' +
    esc(title) +
    '">' +
    html +
    "</button>"
  );
}
export function diffHTML(text) {
  return (
    '<pre class="patch">' +
    text
      .split("\n")
      .map(
        (line) =>
          '<span class="' +
          (line.startsWith("@@")
            ? "hunk"
            : line.startsWith("+")
              ? "plus"
              : line.startsWith("-")
                ? "minus"
                : "") +
          '">' +
          esc(line) +
          "</span>",
      )
      .join("\n") +
    "</pre>"
  );
}
export function formatted(text) {
  return text
    .split(/^\x60{3}/gm)
    .map((part, i) => {
      if (i % 2) {
        const n = part.indexOf("\n");
        return (
          '<div class="snippet">' +
          button("copy", icon("copy"), "", "ic", "Copy") +
          '<pre dir="ltr">' +
          esc(part.slice(n + 1).trimEnd()) +
          "</pre></div>"
        );
      }
      return esc(part)
        .replace(/\x60([^\n\x60]+)\x60/g, "<code>$1</code>")
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    })
    .join("");
}
