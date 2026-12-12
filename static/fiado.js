// Tela de novo fiado: linhas, soma e sugestões. O total que vale é o do servidor.
(() => {
  const form = document.getElementById("fiado");
  const itens = document.getElementById("itens");
  if (!form || !itens) return;
  const total = document.getElementById("total");
  const campo = (linha, nome) => linha.querySelector(`[name=item_${nome}]`);
  const br = (centavos) =>
    (centavos / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2 });

  const numero = (texto, dinheiro) => {
    let t = texto.trim().replace("R$", "").trim();
    if (t.includes(",")) t = t.replaceAll(".", "").replace(",", ".");
    else if (dinheiro && /^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replaceAll(".", "");
    return Number(t) || 0;
  };

  const somar = () => {
    let soma = 0;
    itens.querySelectorAll(".item").forEach((l) => {
      const milesimos = Math.round(numero(campo(l, "quantidade").value) * 1000);
      const centavos = Math.round(numero(campo(l, "preco").value, true) * 100);
      const parcial = Math.round((milesimos * centavos) / 1000);
      l.querySelector("output").value = br(parcial);
      soma += parcial;
    });
    total.textContent = "R$ " + br(soma);
  };

  const adicionar = (dados) => {
    const linha = document.getElementById("linha-vazia").content.firstElementChild.cloneNode(true);
    itens.append(linha);
    if (dados) for (const [k, v] of Object.entries(dados)) campo(linha, k).value = v;
    return linha;
  };

  document.getElementById("adicionar").addEventListener("click", () =>
    campo(adicionar(), "descricao").focus());
  document.getElementById("repetir")?.addEventListener("click", () => {
    itens.querySelectorAll(".item").forEach((l) => campo(l, "descricao").value.trim() || l.remove());
    JSON.parse(document.getElementById("ultima-compra").textContent).forEach((d) => adicionar(d));
    somar();
  });
  itens.addEventListener("click", (e) => {
    if (!e.target.closest(".tirar")) return;
    e.target.closest(".item").remove();
    if (!itens.children.length) adicionar();
    somar();
  });

  let espera, pedido = 0;
  const fechar = (linha) => {
    linha.querySelector(".sugestoes").hidden = true;
    campo(linha, "descricao").setAttribute("aria-expanded", "false");
  };
  const escolher = (linha, p) => {
    campo(linha, "descricao").value = p.nome;
    campo(linha, "unidade").value = p.unidade;
    campo(linha, "preco").value = p.preco;
    fechar(linha);
    somar();
    campo(linha, "quantidade").focus();
    campo(linha, "quantidade").select();
  };
  const buscar = async (linha) => {
    const q = campo(linha, "descricao").value.trim();
    const meu = ++pedido;
    if (q.length < 2) return fechar(linha);
    const r = await fetch(`${form.dataset.sugestoes}&q=${encodeURIComponent(q)}`).catch(() => null);
    if (!r?.ok) return;
    const { produtos, exato } = await r.json();
    if (meu !== pedido) return; // resposta de uma busca antiga
    if (exato) return escolher(linha, produtos[0]); // leitor de código de barras
    const lista = linha.querySelector(".sugestoes");
    lista.replaceChildren(...produtos.map((p) => {
      const li = document.createElement("li");
      li.setAttribute("role", "option");
      const nome = document.createElement("span"), preco = document.createElement("span");
      nome.textContent = p.nome;
      preco.textContent = `${p.preco}/${p.unidade}`;
      li.append(nome, preco);
      li.escolher = () => escolher(linha, p);
      li.addEventListener("mousedown", (e) => e.preventDefault()); // não tira o foco do campo
      li.addEventListener("click", li.escolher);
      return li;
    }));
    lista.hidden = !produtos.length;
    campo(linha, "descricao").setAttribute("aria-expanded", String(!lista.hidden));
  };
  itens.addEventListener("input", (e) => {
    somar();
    if (e.target.name !== "item_descricao") return;
    clearTimeout(espera);
    espera = setTimeout(buscar, 150, e.target.closest(".item"));
  });
  itens.addEventListener("focusout", (e) => {
    if (e.target.name !== "item_descricao") return;
    clearTimeout(espera);
    pedido++;
    fechar(e.target.closest(".item"));
  });
  itens.addEventListener("keydown", (e) => {
    if (!e.target.matches("input")) return;
    const linha = e.target.closest(".item");
    if (e.key === "Enter") {
      e.preventDefault(); // Enter não registra o fiado sem querer
      const marcada = linha.querySelector(".sugestoes:not([hidden]) [aria-selected=true]");
      if (marcada) marcada.escolher();
      else if (e.target.name === "item_descricao") {
        clearTimeout(espera);
        buscar(linha);
      } else campo(adicionar(), "descricao").focus();
      return;
    }
    if (e.target.name !== "item_descricao") return;
    if (e.key === "Escape") fechar(linha);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      const opcoes = [...linha.querySelectorAll(".sugestoes:not([hidden]) li")];
      if (!opcoes.length) return;
      e.preventDefault();
      const atual = opcoes.findIndex((o) => o.getAttribute("aria-selected") === "true");
      const proxima = e.key === "ArrowDown" ? atual + 1 : Math.max(atual, 0) - 1 + opcoes.length;
      opcoes.forEach((o, i) =>
        o.setAttribute("aria-selected", String(i === proxima % opcoes.length)));
    }
  });
  somar();
})();
