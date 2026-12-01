// Cliente da API. Caminhos relativos: a SPA roda em /cockpit/, a API em /cockpit/api/.

export const STAGES = ['ideia', 'prototipo', 'mvp', 'beta', 'producao', 'manutencao', 'arquivado'];

async function request(path, options = {}) {
  const res = await fetch(`api/${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = typeof body.detail === 'string' ? body.detail : `erro HTTP ${res.status}`;
    throw new Error(detail);
  }
  return res.json();
}

export const getToday = () => request('today');
export const getProjects = () => request('projects?include_archived=false');
export const getLayout = () => request('settings/today_layout');
export const putLayout = (layout) =>
  request('settings/today_layout', { method: 'PUT', body: JSON.stringify({ layout }) });
export const patchProject = (slug, fields) =>
  request(`projects/${encodeURIComponent(slug)}`, { method: 'PATCH', body: JSON.stringify(fields) });

// Fallback: se a API cair, a casca abre e lê o snapshot.json que o nginx serve ao lado.
// (O gerador do snapshot ainda não existe: entra nas tarefas 02/05.)
export async function getSnapshot() {
  const res = await fetch('snapshot.json', { cache: 'no-store' });
  if (!res.ok) throw new Error('snapshot indisponível');
  return res.json();
}
