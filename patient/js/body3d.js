/* 胃安 v5.5 — 2D 分区人体图
 *
 * 原来的 model-viewer 3D 模型换成了 assets/body-chart.jpg：
 *   · 图片上已经画好 肩颈 / 上腹 / 脐周 / 下腹 的分区线与 肝/胃/肠 标注
 *   ·  hotspots 由 screens.js 的 bodyMap() 用绝对定位按钮铺在图上的百分比位置
 * 这里只做两件事：标记当前选中的部位、在整页重渲染后重新同步选中态。
 * 不再加载 956KB 的 model-viewer，也不再有 WebGL 依赖。
 */
(function () {
  'use strict';
  var WA = window.WA;

  function currentLocation() {
    try {
      return WA.state.mild.answers.location;
    } catch (e) { return null; }
  }

  function markActive(root) {
    var sel = currentLocation();
    var spots = root.querySelectorAll('.body3d-hotspot');
    Array.prototype.forEach.call(spots, function (b) {
      var on = b.getAttribute('data-id') === sel;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function sync() {
    var root = document.querySelector('.body-chart');
    if (root) markActive(root);
  }

  WA.body3d = { sync: sync, isFailed: function () { return false; } };

  /* 包一层渲染：innerHTML 重建后再把选中态同步回来 */
  var origAll = WA.renderAll;
  WA.renderAll = function () {
    var r = origAll.apply(this, arguments);
    try { sync(); } catch (e) { /* ignore */ }
    return r;
  };

  var origScreen = WA.renderScreen;
  WA.renderScreen = function () {
    var r = origScreen.apply(this, arguments);
    try { sync(); } catch (e) { /* ignore */ }
    return r;
  };
})();
