import { useEffect, useRef } from "react";
import { EditorState, RangeSetBuilder, type Extension } from "@codemirror/state";
import { Decoration, EditorView, GutterMarker, gutter, lineNumbers } from "@codemirror/view";
import { python } from "@codemirror/lang-python";
import { defaultHighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { clampLineRange, countLines, isPythonFile, type LineRange } from "./codeLines";

const lineDeco = Decoration.line({ class: "cm-hl-line" });

class MarkerGlyph extends GutterMarker {
  toDOM() {
    const el = document.createElement("span");
    el.textContent = "\u25B6";
    el.title = "cited line";
    return el;
  }
}
const glyph = new MarkerGlyph();

function extensions(file: string, range: LineRange | null): Extension[] {
  const ext: Extension[] = [
    lineNumbers(),
    syntaxHighlighting(defaultHighlightStyle, { fallback: true }),
    EditorState.readOnly.of(true),
    EditorView.contentAttributes.of({ "aria-label": `Source of ${file}, read only`, "aria-readonly": "true" }),
    EditorView.decorations.of((view) => {
      const b = new RangeSetBuilder<Decoration>();
      if (range) for (let n = range.first; n <= range.last && n <= view.state.doc.lines; n++) b.add(view.state.doc.line(n).from, view.state.doc.line(n).from, lineDeco);
      return b.finish();
    }),
    gutter({
      class: "cm-hl-gutter",
      lineMarker: (view, line) => {
        if (!range) return null;
        const n = view.state.doc.lineAt(line.from).number;
        return n >= range.first && n <= range.last ? glyph : null;
      },
      lineMarkerChange: () => false,
    }),
  ];
  if (isPythonFile(file)) ext.push(python());
  return ext;
}

/** Read-only CodeMirror view with the cited line range decorated (background, left border and a gutter arrow). */
export function CodeView({ file, text, lineStart, lineEnd }: { file: string; text: string; lineStart: number | null | undefined; lineEnd: number | null | undefined }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const range = clampLineRange(countLines(text), lineStart, lineEnd);
    const view = new EditorView({ parent: el, state: EditorState.create({ doc: text, extensions: extensions(file, range) }) });
    if (range) view.dispatch({ effects: EditorView.scrollIntoView(view.state.doc.line(range.first).from, { y: "center" }) });
    return () => view.destroy();
  }, [file, text, lineStart, lineEnd]);
  const range = clampLineRange(countLines(text), lineStart, lineEnd);
  return (
    <div>
      <p className="muted">
        {file}
        {range ? <> &mdash; cited lines {range.first}{range.last !== range.first ? `\u2013${range.last}` : ""} (marked {"\u25B6"})</> : " \u2014 no line range in this locator"}
      </p>
      <div className="code-host" ref={host} />
    </div>
  );
}
