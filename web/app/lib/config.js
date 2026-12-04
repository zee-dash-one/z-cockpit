// The only place with refresh numbers. Views pick one of these (export const refresh = { intervalMs: REFRESH.fastMs }).
export const REFRESH = Object.freeze({
  floorMs: 2000,                                  // nothing may poll faster than this, whatever a view asks for
  fastMs: 5000,                                   // Hoje, Infra, Agentes
  slowMs: 30000,                                  // Portfólio, Conhecimento, Configuração and the CRUD screens
  backoffMs: Object.freeze([5000, 10000, 20000, 40000, 60000]), // after consecutive failures; the last one is the cap
  jitter: 0.1,                                    // ±10% on the backoff delay
  bellMs: 60000,                                  // header bell: GET alerts (paused while the tab is hidden)
  tickMs: 1000,                                   // how often the header and age badges are redrawn (no network)
});
