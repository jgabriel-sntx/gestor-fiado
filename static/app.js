// Evita o toque duplo. O servidor também protege, pela chave de envio.
document.querySelectorAll("form[data-uma-vez]").forEach((f) =>
  f.addEventListener("submit", () =>
    f.querySelectorAll("button:not([type=button])").forEach((b) => (b.disabled = true))));
// Voltar pelo navegador reabre a página com o botão ainda desligado.
addEventListener("pageshow", (e) => e.persisted && location.reload());
document.querySelectorAll("[data-preencher]").forEach((b) =>
  b.addEventListener("click", () => {
    b.parentElement.querySelector("input").value = b.dataset.preencher;
  }));
document.querySelectorAll("[data-copiar]").forEach((b) =>
  b.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(b.dataset.copiar);
    } catch {
      b.parentElement.querySelector("input").select(); // sem HTTPS, o navegador não deixa copiar
      document.execCommand("copy");
    }
    b.querySelector("span").textContent = "Copiado";
  }));

// Pontuação de CPF, telefone e CEP enquanto digita. O servidor aceita com ou sem.
const mascaras = {
  cpf: (d) => d.slice(0, 11).replace(/(\d{3})(?=\d)/, "$1.").replace(/(\d{3}\.\d{3})(?=\d)/, "$1.").replace(/(\.\d{3})(\d{1,2})$/, "$1-$2"),
  cep: (d) => d.slice(0, 8).replace(/(\d{5})(?=\d)/, "$1-"),
  telefone: (d) => {
    if (d.length > 11 && d.startsWith("55")) d = d.slice(2);
    d = d.slice(0, 11);
    if (d.length < 3) return d;
    const corte = d.length > 10 ? 7 : 6;
    return `(${d.slice(0, 2)}) ${d.slice(2, corte)}` + (d.length > corte ? `-${d.slice(corte)}` : "");
  },
};
document.querySelectorAll("input").forEach((campo) => {
  const mascara = mascaras[campo.name.replace(/^e-/, "")];
  if (!mascara) return;
  campo.inputMode = "numeric";
  const aplicar = () => (campo.value = mascara(campo.value.replace(/\D/g, "")));
  campo.addEventListener("input", () => campo.selectionStart === campo.value.length && aplicar());
  campo.addEventListener("change", aplicar);
  if (campo.value) aplicar();
});
// Depois de um erro, leva direto ao primeiro campo com problema.
document.querySelector("[aria-invalid=true]")?.focus();
