/* 宝石切磨鉴证台 · facets */
(function () {
  GF.bindPage({
    active: 'facets',
    apiBase: '/api/facets',
    preferredKeys: ['id', 'facet_no', 'stone_no', 'face_count', 'status', 'note'],
    formMap: {
      face_count: (v) => Number(v),
    },
    // f04：精琢页随列表渲染开琢闸轨道对账板（未完工拦截 / 已开琢单轨拆分）
    boardHost: 'facet-board',
  });
})();
