import test from "node:test";
import assert from "node:assert/strict";
import { scriptEndpoints } from "../lib/script-paths.js";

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
