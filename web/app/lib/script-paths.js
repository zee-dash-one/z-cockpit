export function scriptEndpoints(script) {
  const ref = script.path.startsWith(`${script.project}/`) ? script.path : `${script.project}/${script.path}`;
  const path = encodeURIComponent(ref);
  return { source: `scripts/source?path=${path}`, proposal: `scripts/propose?path=${path}` };
}
