/* Sayfa çizilmeden önce çalışır (renk sıçraması olmasın): okurun seçimi, yoksa cihazın ayarı */
(function () {
  var t = null;
  try { t = localStorage.getItem("tema"); } catch (e) {}
  if (t !== "light" && t !== "dark") t = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", t);
  var m = document.querySelector('meta[name="theme-color"]');
  if (m) m.content = t === "dark" ? "#0F0F12" : "#FFFFFF";
})();
