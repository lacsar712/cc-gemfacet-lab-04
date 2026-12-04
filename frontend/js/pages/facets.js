/* 宝石切磨鉴证台 · facets */
(function () {
  GF.bindPage({
    active: 'facets',
    apiBase: '/api/facets',
    preferredKeys: ['id', 'facet_no', 'stone_no', 'face_count', 'status', 'note'],
    formMap: {
      face_count: (v) => Number(v),
    },
  });
})();
