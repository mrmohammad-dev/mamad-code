import { basicSetup } from "codemirror";
import { EditorView, keymap } from "@codemirror/view";
import { EditorState, Prec } from "@codemirror/state";
import { indentWithTab } from "@codemirror/commands";
import { HighlightStyle, syntaxHighlighting, indentUnit } from "@codemirror/language";
import { setDiagnostics } from "@codemirror/lint";
import { tags as t } from "@lezer/highlight";
import { python } from "@codemirror/lang-python";
import { javascript } from "@codemirror/lang-javascript";
import { json } from "@codemirror/lang-json";
import { markdown } from "@codemirror/lang-markdown";
import { html } from "@codemirror/lang-html";
import { css } from "@codemirror/lang-css";

const colors = HighlightStyle.define([
  { tag: [t.keyword, t.controlKeyword, t.modifier, t.operatorKeyword], color: "#c8a4fa" },
  { tag: [t.string, t.special(t.string), t.regexp], color: "#b9db91" },
  { tag: [t.function(t.variableName), t.function(t.propertyName), t.labelName], color: "#83bafa" },
  { tag: [t.typeName, t.className, t.namespace, t.standard(t.variableName)], color: "#f5d399" },
  { tag: [t.number, t.bool, t.null, t.atom], color: "#ffab85" },
  { tag: [t.self, t.special(t.variableName), t.attributeName], color: "#ef9d88" },
  { tag: [t.operator, t.punctuation, t.bracket], color: "#a7b3c5" },
  { tag: [t.comment, t.lineComment], color: "#87919e", fontStyle: "italic" },
  { tag: [t.heading, t.tagName], color: "#99d5d9" },
  { tag: t.meta, color: "#ebbb77" },
]);
const theme = EditorView.theme(
  {
    "&": { height: "100%", color: "#d5dbe6", backgroundColor: "#141619", fontSize: "var(--size)" },
    ".cm-scroller": { fontFamily: "var(--mono)", lineHeight: "1.73", overflow: "auto" },
    ".cm-content": { padding: "13px 0 100px", caretColor: "#bef68a" },
    ".cm-line": { padding: "0 16px 0 10px" },
    ".cm-gutters": { background: "transparent", border: "0", color: "#666d7a", paddingLeft: "10px" },
    ".cm-lineNumbers .cm-gutterElement": { minWidth: "32px", paddingRight: "6px" },
    ".cm-foldGutter": { width: "14px" },
    ".cm-activeLineGutter": { color: "#c9d4e4", background: "#1e2228" },
    ".cm-activeLine": { background: "#1e2228" },
    ".cm-cursor": { borderLeftColor: "#b9f574" },
    "&.cm-focused .cm-selectionBackground,.cm-selectionBackground,::selection": {
      backgroundColor: "#34485e!important",
    },
    ".cm-tooltip,.cm-panels": {
      color: "#d6dbe2",
      backgroundColor: "#252a31",
      border: "1px solid #373b44",
    },
    ".cm-search label": { display: "inline-flex", alignItems: "center" },
    ".cm-search input": { width: "auto" },
    ".cm-search button": {
      color: "#eceef2",
      backgroundImage: "none",
      background: "#343842",
      display: "inline-block",
    },
  },
  { dark: true },
);

export function language(path) {
  const ext = path.split(".").pop().toLowerCase();
  return (
    {
      py: ["Python", python],
      pyi: ["Python", python],
      js: ["JavaScript", javascript],
      mjs: ["JavaScript", javascript],
      jsx: ["JSX", () => javascript({ jsx: true })],
      ts: ["TypeScript", () => javascript({ typescript: true })],
      tsx: ["TSX", () => javascript({ typescript: true, jsx: true })],
      json: ["JSON", json],
      md: ["Markdown", markdown],
      css: ["CSS", css],
      html: ["HTML", html],
    }[ext] || [ext.toUpperCase(), () => []]
  );
}
export function makeEditor(parent, onUpdate, save) {
  const current = new EditorView({ parent });
  function state(file) {
    return EditorState.create({
      doc: file.text,
      extensions: [
        basicSetup,
        Prec.high(
          keymap.of([
            {
              key: "Mod-s",
              run: () => {
                save();
                return true;
              },
            },
            indentWithTab,
          ]),
        ),
        language(file.path)[1](),
        indentUnit.of(file.path.endsWith(".py") ? "    " : "  "),
        theme,
        syntaxHighlighting(colors),
        EditorView.updateListener.of(onUpdate),
        EditorView.contentAttributes.of({ "aria-label": "Source code", spellcheck: "false" }),
      ],
    });
  }
  function jump(n) {
    const line = current.state.doc.line(Math.min(Math.max(1, n), current.state.doc.lines));
    current.dispatch({
      selection: { anchor: line.from },
      effects: EditorView.scrollIntoView(line.from, { y: "center" }),
    });
    current.focus();
  }
  function lint(errors) {
    const list = errors.map((err) => {
      const line = current.state.doc.line(Math.min(err.line, current.state.doc.lines));
      return { from: line.from, to: line.to, severity: "error", message: err.message };
    });
    current.dispatch(setDiagnostics(current.state, list));
  }
  return { current, state, jump, lint };
}
