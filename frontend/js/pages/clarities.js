/* 宝石切磨鉴证台 · clarities */
(function () {
  GF.bindPage({
    active: 'clarities',
    apiBase: '/api/clarities',
    preferredKeys: ['id', 'clarity_no', 'stone_no', 'grade', 'rank', 'status', 'note'],
    formMap: {
      grade: (v) => Number(v),
    },
  });
})();
