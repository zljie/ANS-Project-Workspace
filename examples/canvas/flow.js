'use strict';

function draft(nodes) {
  if (!Array.isArray(nodes) || nodes.length !== 2 ||
      nodes.some(value => typeof value !== 'string' || !/^[\u4e00-\u9fa5]{1,8}$/.test(value))) {
    throw new TypeError('需要两个中文步骤');
  }
  return {version: 1, nodes: [...nodes], link: [0, 1]};
}

if (typeof module !== 'undefined') module.exports = draft;
