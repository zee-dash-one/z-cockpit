import { test } from 'node:test';
import assert from 'node:assert/strict';
import { nextPath, errorText } from '../lib.js';

test('next aceita só caminho interno do cockpit', () => {
  assert.equal(nextPath('?next=/cockpit/tarefas'), '/cockpit/tarefas');
  assert.equal(nextPath('?next=/cockpit/'), '/cockpit/');
  assert.equal(nextPath(''), null);
  assert.equal(nextPath('?next=/outro'), null);
});

test('next externo é ignorado', () => {
  for (const bad of ['https://evil', '//evil', '/\\evil', '/cockpit/../../x', '/cockpit/https://evil', '/cockpit/\nx', '/cockpit/a b']) {
    assert.equal(nextPath('?next=' + encodeURIComponent(bad)), null, bad);
  }
});

test('mensagens distintas para 401, 429 e rede', () => {
  assert.equal(errorText(401), 'Usuário ou senha incorretos.');
  assert.equal(errorText(429), 'Muitas tentativas. Espere 15 minutos.');
  assert.equal(errorText('network'), 'Sem conexão com o servidor.');
  assert.notEqual(errorText(500), errorText(401));
});
