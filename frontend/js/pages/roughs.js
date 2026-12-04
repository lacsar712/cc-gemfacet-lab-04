/* 宝石切磨鉴证台 · roughs */
(function () {
  GF.bindPage({
    active: 'roughs',
    apiBase: '/api/roughs',
    preferredKeys: ['id', 'rough_no', 'stone_no', 'plan_no', 'grit', 'status', 'note'],
    formMap: {
      grit: (v) => Number(v),
    },
  });
})();
