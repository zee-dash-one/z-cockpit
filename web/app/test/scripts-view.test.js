import test from "node:test";
import assert from "node:assert/strict";
import { scriptEndpoints, scriptSections, scriptTerms } from "../lib/script-paths.js";

test("script editor addresses discovered and curated files by registered project path", () => {
  assert.deepEqual(scriptEndpoints({ project: "alpha", path: "alpha/scripts/run.sh" }), {
    source: "scripts/source?path=alpha%2Fscripts%2Frun.sh",
    proposal: "scripts/propose?path=alpha%2Fscripts%2Frun.sh",
  });
  assert.deepEqual(scriptEndpoints({ project: "news-portal", path: "jobs/collect/collect.sh" }), {
    source: "scripts/source?path=news-portal%2Fjobs%2Fcollect%2Fcollect.sh",
    proposal: "scripts/propose?path=news-portal%2Fjobs%2Fcollect%2Fcollect.sh",
  });
});

test("script detail shows triggers, calls and next steps and search includes them", () => {
  const discovered = {
    name: "start.sh", description: "sobe", path: "alpha/scripts/start.sh", project: "alpha",
    project_label: "Alpha", targets: [], triggers: ["package.json"], called_by: [],
    calls: ["worker.py", "LLM/framework: OpenRouter"], after: ["Publica o portal"],
  };
  assert.deepEqual(scriptSections(discovered).map((section) => section.label), [
    "Gatilhos", "Chamadas durante a execução", "O que acontece depois",
  ]);
  assert.ok(scriptTerms(discovered).includes("package.json"));
  assert.ok(scriptTerms(discovered).some((term) => String(term).includes("OpenRouter")));

  const curated = {
    name: "collect.sh", path: "jobs/collect/collect.sh", project: "news-portal",
    project_label: "News Portal", called_by: ["weekly.sh"], calls: [], after: [],
  };
  assert.deepEqual(scriptSections(curated).map((section) => section.label), ["Quem chama"]);
});
