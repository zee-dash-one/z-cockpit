// What the databases screen says about each file. Pure: no DOM.
export function sinais(d) {
  const out = [];
  // Arquivo que não abre também mede 0 B: não é banco vazio, e sugerir limpeza aí apagaria a pista do caminho errado.
  if (d.stats && d.stats.error) out.push({ text: d.stats.error === "arquivo não existe" ? "o arquivo não está neste caminho" : d.stats.error, warn: true });
  else if (d.stats && d.stats.total_bytes === 0) out.push({ text: "vazio: candidato a limpeza", warn: true });
  if (/só metadados/.test(d.reason || "")) out.push({ text: "só metadados" });
  if (d.monitored === false) out.push({ text: "não monitorado" });
  return out;
}
