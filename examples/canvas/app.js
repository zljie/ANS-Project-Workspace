'use strict';

const path = document.querySelector('#path');
const feedback = document.querySelector('#status');
const storageKey = 'awp.synthetic.flow';
let current = null;

function render(data, message) {
  current = data;
  path.replaceChildren();
  if (data) {
    for (const title of data.nodes) {
      if (path.childNodes.length) path.append('→');
      const node = document.createElement('span');
      node.textContent = title;
      path.append(node);
    }
  } else path.textContent = '空白画布';
  feedback.textContent = message;
}

document.querySelector('#configure').addEventListener('click', () => {
  render(draft(['登记', '复核']), '已配置，尚未保存');
});
document.querySelector('#save').addEventListener('click', () => {
  if (!current) return render(null, '请先添加流程');
  localStorage.setItem(storageKey, JSON.stringify(current));
  feedback.textContent = '草稿已保存';
});
function openDraft() {
  const saved = localStorage.getItem(storageKey);
  if (!saved) return render(null, '尚未配置');
  try {
    const data = JSON.parse(saved);
    if (data.version !== 1 || JSON.stringify(data.link) !== '[0,1]') throw Error();
    const restored = draft(data.nodes);
    render(restored, '已读取 v1 · ' + restored.nodes.join(' → '));
  } catch {
    render(null, '草稿损坏，请重新配置');
  }
}

document.querySelector('#open').addEventListener('click', openDraft);
openDraft();
