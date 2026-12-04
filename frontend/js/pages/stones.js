/* 宝石切磨鉴证台 · stones */
(function () {
  GF.bindPage({
    active: 'stones',
    apiBase: '/api/stones',
    preferredKeys: ['id', 'stone_no', 'origin', 'carat_raw', 'status', 'note'],
    formMap: {
      carat_raw: (v) => Number(v),
    },
  });
})();
