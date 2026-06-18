/* 最小化 Streamlit 自定义组件桥接（无需 npm / react）。
 * 实现 Streamlit 组件 <-> 父页面的 postMessage 协议：
 *   - 上报 componentReady / setFrameHeight / setComponentValue
 *   - 接收父页面下发的 RENDER_EVENT（args）
 * 暴露全局 window.Streamlit，API 与官方 streamlit-component-lib 子集一致。
 */
(function () {
  function buildMessage(type, data) {
    return Object.assign({ isStreamlitMessage: true, type: type }, data);
  }
  function send(type, data) {
    window.parent.postMessage(buildMessage(type, data || {}), "*");
  }

  var RENDER_EVENT = "streamlit:render";
  var listeners = {};

  var Streamlit = {
    RENDER_EVENT: RENDER_EVENT,
    events: {
      addEventListener: function (type, cb) {
        (listeners[type] = listeners[type] || []).push(cb);
      },
    },
    _emit: function (type, detail) {
      (listeners[type] || []).forEach(function (cb) {
        cb({ type: type, detail: detail });
      });
    },
    setComponentReady: function () {
      send("streamlit:componentReady", { apiVersion: 1 });
    },
    setFrameHeight: function (h) {
      if (h === undefined) h = document.body.scrollHeight;
      send("streamlit:setFrameHeight", { height: h });
    },
    setComponentValue: function (value) {
      send("streamlit:setComponentValue", { value: value, dataType: "json" });
    },
  };

  window.addEventListener("message", function (event) {
    var data = event.data;
    if (!data || data.type !== RENDER_EVENT) return;
    Streamlit._emit(RENDER_EVENT, {
      args: data.args || {},
      disabled: data.disabled,
      theme: data.theme,
    });
  });

  window.Streamlit = Streamlit;
})();
