import { test } from "node:test";
import assert from "node:assert/strict";
import { linePrefix, wrapSelection } from "../lib/md-edit-ops.js";

test("headings replace any prefix and toggle back to text", () => {
  assert.equal(linePrefix("um\ndois", 0, 0, "h1").text, "# um\ndois");
  assert.equal(linePrefix("# um", 0, 0, "h2").text, "## um");
  assert.equal(linePrefix("## um", 2, 2, "h2").text, "um");
  assert.equal(linePrefix("- item", 0, 0, "h3").text, "### item");
});
test("lists and quotes work on every selected line, skipping blanks, and toggle off", () => {
  const t = "a\nb\n\nc";
  assert.equal(linePrefix(t, 0, 3, "ul").text, "- a\n- b\n\nc");
  assert.equal(linePrefix(t, 0, 6, "ol").text, "1. a\n2. b\n\n1. c");
  assert.equal(linePrefix("- a\n- b", 0, 7, "ul").text, "a\nb");
  assert.equal(linePrefix("> a", 0, 0, "quote").text, "a");
  assert.equal(linePrefix("1. a\n2. b", 0, 9, "p").text, "a\nb");
});
test("a selection ending right after a newline does not touch the next line", () => {
  assert.equal(linePrefix("a\nb", 0, 2, "ul").text, "- a\nb");
});
test("wrap adds, removes and inserts a placeholder", () => {
  assert.deepEqual(wrapSelection("um dois", 3, 7, "**"), { text: "um **dois**", start: 5, end: 9 });
  assert.deepEqual(wrapSelection("um **dois**", 5, 9, "**"), { text: "um dois", start: 3, end: 7 });
  assert.deepEqual(wrapSelection("ab", 1, 1, "`"), { text: "a`texto`b", start: 2, end: 7 });
  assert.equal(wrapSelection("**dois**", 2, 6, "*").text, "***dois***", "italic inside bold adds, does not strip the bold");
});
