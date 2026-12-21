const RELATIONS = [
  ["Gatilhos", "triggers"],
  ["Quem chama", "called_by"],
  ["Chamadas durante a execução", "calls"],
  ["O que acontece depois", "after"],
];

export function scriptSections(script) {
  return RELATIONS.flatMap(([label, key]) => {
    const items = script[key] || [];
    return items.length ? [{ label, items }] : [];
  });
}

export function scriptTerms(script) {
  return [script.name, script.description, script.path, script.project, script.project_label,
    ...(script.targets || []), ...scriptSections(script).flatMap((section) => section.items)];
}

export function scriptEndpoints(script) {
  const ref = script.path.startsWith(`${script.project}/`) ? script.path : `${script.project}/${script.path}`;
  const path = encodeURIComponent(ref);
  return { source: `scripts/source?path=${path}`, proposal: `scripts/propose?path=${path}` };
}
