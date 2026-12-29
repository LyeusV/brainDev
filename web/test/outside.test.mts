import { test } from "node:test";
import assert from "node:assert/strict";
import { EditorState, type TransactionSpec } from "@codemirror/state";
import { history, redo, undo, undoDepth } from "@codemirror/commands";
import { OUTSIDE } from "../src/lib/outside.ts";
import { diffEdit } from "../src/lib/editTools.ts";

test("Undo takes back what was typed here, never what came from outside", () => {
  let state = EditorState.create({ doc: "# a\n\nbase\n", extensions: [history()] });
  const target = () => ({ state, dispatch: (tr: any) => { state = tr.state; } });
  const does = (spec: TransactionSpec) => { state = state.update(spec).state; };
  const comes = (now: string) => does({ changes: diffEdit(state.doc.toString(), now, 0).changes, annotations: OUTSIDE });
  comes("# a\n\nbase\nagent\n");
  assert.equal(undoDepth(state), 0);
  does({ changes: { from: 9, insert: " typed" }, userEvent: "input.type" });
  assert.equal(state.doc.toString(), "# a\n\nbase typed\nagent\n");
  comes("# a\n\nbase typed\nagent\nmore\n");
  comes("top\n# a\n\nbase typed\nagent\nmore\n");
  undo(target());
  assert.equal(state.doc.toString(), "top\n# a\n\nbase\nagent\nmore\n");
  undo(target());
  assert.equal(state.doc.toString(), "top\n# a\n\nbase\nagent\nmore\n");
  redo(target());
  assert.equal(state.doc.toString(), "top\n# a\n\nbase typed\nagent\nmore\n");
});
