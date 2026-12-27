'use strict';
function increment(value) {
  if (!Number.isInteger(value) || value < 0 || value > 9) throw new TypeError('0–9 expected');
  return Math.min(value + 1, 9);
}
if (typeof document === 'object') {
  const output = document.querySelector('#value');
  document.querySelector('#inc').addEventListener('click', () => {
    output.textContent = String(increment(Number(output.textContent)));
  });
} else {
  module.exports = increment;
}
