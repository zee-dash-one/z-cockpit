// Lógica pura da tela de entrada (testada em test/lib.test.js). Sem DOM.

// ?next= só aceita caminho interno do cockpit: nada de //host, esquema, "..", barra invertida
// ou caractere de controle/espaço. Qualquer outra coisa vira null (volta ao cockpit padrão).
export function nextPath(search) {
  const n = new URLSearchParams(search).get('next') || '';
  return /^\/cockpit\/[^\\\s\x00-\x1f\x7f]*$/.test(n) && !n.startsWith('//') && !n.includes('://') && !n.includes('..')
    ? n
    : null;
}

// Mensagem de erro para o usuário. status: número HTTP ou 'network' (falha de conexão).
export function errorText(status) {
  if (status === 'network') return 'Sem conexão com o servidor.';
  if (status === 401) return 'Usuário ou senha incorretos.';
  if (status === 429) return 'Muitas tentativas. Espere 15 minutos.';
  return 'Não foi possível entrar. Tente de novo.';
}
