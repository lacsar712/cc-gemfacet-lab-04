/* 宝石切磨鉴证台 · carats */
(function () {
  GF.bindPage({
    active: 'carats',
    apiBase: '/api/carats',
    preferredKeys: ['id', 'weigh_no', 'stone_no', 'carat_final', 'status', 'note'],
    formMap: {
      carat_final: (v) => Number(v),
    },
  });
})();
