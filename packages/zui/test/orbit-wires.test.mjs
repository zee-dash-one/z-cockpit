import { test } from 'node:test';
import assert from 'node:assert/strict';
import { wireToHeader, wireToItem } from '../src/js/_orbit-wires.js';

test('wireToHeader goes up to the line and along it', () => {
  assert.equal(wireToHeader({ x: 0, y: 100 }, { x: 40, y: 0 }, { x: 300, y: 0 }), 'M 0 100 L 40 0 L 300 0');
});

test('wireToItem has one elbow before the item', () => {
  assert.equal(wireToItem({ x: 0, y: 100 }, { x: 200, y: 60 }), 'M 0 100 L 176 60 L 200 60');
});

test('an item level with the point gives a straight wire', () => {
  assert.equal(wireToItem({ x: 0, y: 60 }, { x: 200, y: 60 }), 'M 0 60 L 176 60 L 200 60');
  assert.equal(wireToItem({ x: 0, y: 60 }, { x: 200, y: 60 }, 10), 'M 0 60 L 190 60 L 200 60');
});

test('coordinates are rounded to 2 decimals', () => {
  assert.equal(wireToItem({ x: 0.123456, y: 1 }, { x: 100.999, y: 2 }, 0), 'M 0.12 1 L 101 2 L 101 2');
});
