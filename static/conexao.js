// Acompanha a conexão. O QR code muda a cada poucos segundos.
(() => {
  const caixa = document.getElementById("conexao");
  if (!caixa || !["conectando", "aguardando_qr"].includes(caixa.dataset.estado)) return;
  const ver = async () => {
    const r = await fetch(caixa.dataset.url).catch(() => null);
    if (r?.redirected) return location.reload(); // a sessão do site acabou
    if (r?.ok) {
      const e = await r.json();
      if (!["conectando", "aguardando_qr"].includes(e.estado)) return location.reload();
      caixa.querySelector("[data-rotulo]").textContent = e.rotulo;
      const img = caixa.querySelector("[data-qr]");
      img.hidden = !e.qr;
      if (e.qr && img.src !== e.qr) img.src = e.qr;
    }
    setTimeout(ver, 2000);
  };
  setTimeout(ver, 1000);
})();
