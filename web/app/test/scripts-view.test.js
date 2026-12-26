import test from "node:test";
import assert from "node:assert/strict";
import { scriptEndpoints, scriptSections, scriptTerms } from "../lib/script-paths.js";

test("script editor addresses discovered and curated files by registered project path", () => {
  assert.deepEqual(scriptEndpoints({ project: "alpha", path: "alpha/scripts/run.sh" }), {
    source: "scripts/source?path=alpha%2Fscripts%2Frun.sh",
    proposal: "scripts/propose?path=alpha%2Fscripts%2Frun.sh",
  });
  assert.deepEqual(scriptEndpoints({ project: "custo-zero", path: "automacao/pipeline-noticias/esteira/rodar_coleta.sh" }), {
    source: "scripts/source?path=custo-zero%2Fautomacao%2Fpipeline-noticias%2Festeira%2Frodar_coleta.sh",
    proposal: "scripts/propose?path=custo-zero%2Fautomacao%2Fpipeline-noticias%2Festeira%2Frodar_coleta.sh",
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
    name: "rodar_coleta.sh", path: "automacao/esteira/rodar_coleta.sh", project: "custo-zero",
    project_label: "Preparo Urbano", called_by: ["rotina_semanal.sh"], calls: [], after: [],
  };
  assert.deepEqual(scriptSections(curated).map((section) => section.label), ["Quem chama"]);
});
