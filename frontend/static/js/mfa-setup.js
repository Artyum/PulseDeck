(function () {
  "use strict";

  function renderQr(target) {
    if (target.dataset.totpRendered === "1") return;
    var uri = target.getAttribute("data-totp-uri");
    if (!uri || typeof qrcode !== "function") return;
    try {
      var qr = qrcode(0, "M");
      qr.addData(uri);
      qr.make();
      target.innerHTML = qr.createSvgTag(6, 2);
      target.dataset.totpRendered = "1";
    } catch (err) {
      console.error("TOTP QR render failed", err);
    }
  }

  function renderAll() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-totp-uri]"), renderQr);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", renderAll);
  } else {
    renderAll();
  }
})();
