// Ponte entre o Django e o WhatsApp, com uma sessão por loja.
// Só aceita chamadas deste computador, com senha.
//   GET    /lojas/{id}          estado, número e QR code
//   POST   /lojas/{id}/conectar
//   POST   /lojas/{id}/enviar   {telefone, texto}
//   DELETE /lojas/{id}          desconecta e apaga a sessão
//   POST   /encerrar            salva tudo e desliga
// A sessão de cada loja fica no banco, guardada pelo Django: o disco do Render é apagado
// a cada reinício.
import http from "node:http";
import { createHash, timingSafeEqual } from "node:crypto";
import makeWASocket, {
  BufferJSON,
  DisconnectReason,
  initAuthCreds,
  proto,
} from "baileys";
import pino from "pino";

const { WHATSAPP_TOKEN, DJANGO_URL, WHATSAPP_PORTA = "3010" } = process.env;
if (!WHATSAPP_TOKEN || !DJANGO_URL) {
  console.error("Ligue pelo comando: python scripts/ligar.py");
  process.exit(1);
}

const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const lojas = new Map();

// O WhatsApp recusa (405) versões antigas do protocolo, e a embutida no pacote envelhece.
// O projeto Baileys publica a atual; se a consulta falhar, usa a última que testamos.
const VERSAO_TESTADA = [2, 3000, 1058448691];
const VERSAO_URL =
  "https://raw.githubusercontent.com/WhiskeySockets/Baileys/master/src/Defaults/baileys-version.json";

async function versaoAtual() {
  try {
    const r = await fetch(VERSAO_URL, { signal: AbortSignal.timeout(10_000) });
    const { version } = await r.json();
    if (version.length === 3 && version.every(Number.isInteger)) return version;
    throw new Error("formato inesperado");
  } catch (erro) {
    console.error(`Versão do WhatsApp não consultada (${erro.message}). Usando a testada.`);
    return VERSAO_TESTADA;
  }
}
const pausa = (ms) => new Promise((ok) => setTimeout(ok, ms));

async function django(caminho, opcoes = {}) {
  const r = await fetch(`${DJANGO_URL}/interno/whatsapp/${caminho}`, {
    ...opcoes,
    // Chamada local, que não passa pelo proxy que cuida do HTTPS.
    headers: { Authorization: `Bearer ${WHATSAPP_TOKEN}`, "X-Forwarded-Proto": "https" },
    signal: AbortSignal.timeout(30_000),
    redirect: "error",
  });
  if (!r.ok && r.status !== 404) throw new Error(`Django respondeu ${r.status}`);
  return r;
}

// Credenciais e chaves na memória, com cópia inteira no banco. As mudanças são juntadas
// para não escrever (nem acordar o banco) a cada mensagem.
class Sessao {
  timer = null;
  ultima = 0;
  fila = Promise.resolve();
  morta = false;

  static async abrir(id) {
    const r = await django(`${id}/`);
    const dados = r.status === 404 ? {} : JSON.parse(await r.text(), BufferJSON.reviver);
    return new Sessao(id, dados);
  }

  constructor(id, { creds, chaves }) {
    this.id = id;
    this.creds = creds ?? initAuthCreds();
    this.chaves = new Map(Object.entries(chaves ?? {}));
  }

  get estado() {
    return {
      creds: this.creds,
      keys: {
        get: async (tipo, ids) => {
          const achadas = {};
          for (const id of ids) {
            let v = this.chaves.get(`${tipo}:${id}`);
            if (v && tipo === "app-state-sync-key") v = proto.Message.AppStateSyncKeyData.fromObject(v);
            if (v) achadas[id] = v;
          }
          return achadas;
        },
        set: async (mudancas) => {
          for (const [tipo, itens] of Object.entries(mudancas))
            for (const [id, v] of Object.entries(itens))
              v ? this.chaves.set(`${tipo}:${id}`, v) : this.chaves.delete(`${tipo}:${id}`);
          this.agendar();
        },
      },
    };
  }

  agendar() {
    if (this.timer || this.morta) return;
    const desdeUltima = Date.now() - this.ultima;
    this.timer = setTimeout(() => this.salvar(), Math.max(5_000, 60_000 - desdeUltima));
  }

  // `abriu` avisa o Django que a loja conectou e as mensagens paradas podem sair.
  salvar(abriu = false) {
    clearTimeout(this.timer);
    this.timer = null;
    if (this.morta || !this.creds.me) return this.fila; // QR code que ninguém leu
    this.fila = this.fila.then(async () => {
      if (this.morta) return;
      this.ultima = Date.now();
      const corpo = JSON.stringify(
        { creds: this.creds, chaves: Object.fromEntries(this.chaves) }, BufferJSON.replacer);
      try {
        await django(`${this.id}/${abriu ? "?abriu=1" : ""}`, { method: "PUT", body: corpo });
      } catch (erro) {
        console.error(`[${this.id.slice(-6)}] Sessão não salva: ${erro.message}`);
        this.agendar();
      }
    });
    return this.fila;
  }

  async apagar() {
    this.morta = true;
    clearTimeout(this.timer);
    await this.fila;
    await django(`${this.id}/`, { method: "DELETE" });
  }
}

class Loja {
  estado = "desconectado"; // desconectado | conectando | aguardando_qr | conectado | bloqueado
  qr = "";
  erro = ""; // código da última recusa, para a tela
  numero = "";
  sock = null;
  espera = 1000;
  removida = false;
  sessao = null;
  enviadas = new Map(); // o WhatsApp pode pedir a mesma mensagem de novo

  constructor(id) {
    this.id = id;
  }

  avisar(texto) {
    console.log(`[${this.id.slice(-6)}] ${texto}`);
  }

  iniciar() {
    if (this.removida) return;
    this.estado = "conectando";
    this.abrir().catch((erro) => {
      this.avisar(`Falha ao conectar: ${erro.message}`);
      this.repetir();
    });
  }

  repetir() {
    this.estado = "conectando";
    setTimeout(() => this.iniciar(), this.espera);
    this.espera = Math.min(this.espera * 2, 60_000);
  }

  async abrir() {
    this.sessao ??= await Sessao.abrir(this.id);
    const sessao = this.sessao;
    const version = await versaoAtual();
    if (this.removida) return;
    const sock = (this.sock = makeWASocket({
      version,
      auth: sessao.estado,
      logger: pino({ level: "silent" }),
      markOnlineOnConnect: false,
      syncFullHistory: false,
      shouldSyncHistoryMessage: () => false,
      getMessage: async (chave) => this.enviadas.get(chave.id),
    }));
    sock.ev.on("creds.update", (novas) => {
      Object.assign(sessao.creds, novas);
      sessao.agendar();
    });
    sock.ev.on("connection.update", async ({ connection, lastDisconnect, qr }) => {
      if (sock !== this.sock || this.removida) return;
      if (qr) {
        this.qr = qr;
        this.erro = "";
        this.estado = "aguardando_qr";
      }
      if (connection === "open") {
        this.qr = "";
        this.erro = "";
        this.espera = 1000;
        this.numero = (sock.user?.id ?? "").split(/[:@]/)[0];
        this.estado = "conectado";
        this.avisar("Conectado.");
        sessao.salvar(true);
      }
      if (connection === "close") {
        this.qr = "";
        const motivo = lastDisconnect?.error?.output?.statusCode;
        this.avisar(`Conexão fechada (${motivo ?? "sem motivo"}).`);
        // 515 é o reinício normal logo depois de ler o QR code.
        this.erro = motivo === DisconnectReason.restartRequired ? "" : String(motivo ?? "");
        if (motivo === DisconnectReason.loggedOut) {
          this.sessao = null;
          this.estado = "desconectado";
          await sessao.apagar().catch((e) => this.avisar(`Sessão não apagada: ${e.message}`));
        } else if (motivo === DisconnectReason.forbidden) {
          this.estado = "bloqueado";
        } else if (sessao.creds.me || motivo === 405) {
          this.repetir();
        } else {
          this.sessao = null;
          this.estado = "desconectado"; // ninguém leu o QR code a tempo
        }
      }
    });
  }

  async remover() {
    this.removida = true;
    lojas.delete(this.id);
    if (this.estado === "conectado") await this.sock.logout().catch(() => {});
    this.sock?.end?.(undefined);
    await (this.sessao ?? new Sessao(this.id, {})).apagar();
  }

  async enviar({ telefone, texto }) {
    if (this.estado !== "conectado") return [503, { erro: this.estado }];
    let destino;
    try {
      // Também resolve números que o WhatsApp guarda sem o nono dígito.
      [destino] = (await this.sock.onWhatsApp(telefone)) ?? [];
    } catch {
      return [503, { erro: "consulta falhou" }];
    }
    if (!destino?.exists) return [422, { erro: "este número não tem WhatsApp" }];
    try {
      const msg = await this.sock.sendMessage(destino.jid, { text: texto });
      this.enviadas.set(msg.key.id, msg.message);
      if (this.enviadas.size > 500) this.enviadas.delete(this.enviadas.keys().next().value);
      return [200, { id: msg.key.id }];
    } catch {
      return [500, { erro: "envio incerto" }];
    }
  }
}

const resumo = (t) => createHash("sha256").update(t).digest();
const autorizado = (req) =>
  timingSafeEqual(resumo(req.headers.authorization ?? ""), resumo(`Bearer ${WHATSAPP_TOKEN}`));

async function corpo(req) {
  let texto = "";
  for await (const parte of req) {
    texto += parte;
    if (texto.length > 20_000) throw new Error("grande demais");
  }
  return JSON.parse(texto);
}

async function encerrar() {
  for (const loja of lojas.values()) {
    loja.removida = true; // para de reconectar
    loja.sock?.end?.(undefined);
  }
  await Promise.all([...lojas.values()].map((l) => l.sessao?.salvar()));
}

async function atender(req) {
  if (!autorizado(req)) return [401, { erro: "não autorizado" }];
  if (req.method === "POST" && req.url === "/encerrar") {
    await encerrar();
    setTimeout(() => process.exit(0), 100);
    return [200, {}];
  }
  const [, raiz, id, acao, sobra] = req.url.split("/");
  if (raiz !== "lojas" || !ID.test(id ?? "") || sobra !== undefined) return [404, { erro: "?" }];
  let loja = lojas.get(id);
  const rota = `${req.method} ${acao ?? ""}`;

  if (rota === "POST conectar") {
    if (!loja) lojas.set(id, (loja = new Loja(id)));
    if (["desconectado", "bloqueado"].includes(loja.estado)) {
      loja.espera = 1000;
      loja.iniciar();
    }
  } else if (rota === "DELETE ") {
    await loja?.remover();
    loja = null;
  } else if (rota === "POST enviar") {
    const pedido = await corpo(req).catch(() => null);
    const { telefone, texto } = pedido ?? {};
    if (!/^55\d{10,11}$/.test(telefone) || typeof texto !== "string" || !texto || texto.length > 4000)
      return [400, { erro: "telefone ou texto inválido" }];
    return loja ? loja.enviar({ telefone, texto }) : [503, { erro: "desconectado" }];
  } else if (rota !== "GET ") {
    return [404, { erro: "?" }];
  }
  return [200, {
    estado: loja?.estado ?? "desconectado", qr: loja?.qr ?? "", numero: loja?.numero ?? "",
    erro: loja?.erro ?? "",
  }];
}

const servidor = http.createServer(async (req, res) => {
  const [codigo, dados] = await atender(req).catch((erro) => {
    console.error("Erro:", erro.message);
    return [500, { erro: "falha interna" }];
  });
  res.writeHead(codigo, { "Content-Type": "application/json" });
  res.end(JSON.stringify(dados));
});
servidor.on("error", (erro) => {
  console.error(erro.code === "EADDRINUSE" ? "A ponte do WhatsApp já está ligada." : erro.message);
  process.exit(1);
});
// As sessões só abrem se a porta for nossa: duas pontes brigariam pela mesma conta.
servidor.listen(Number(WHATSAPP_PORTA), "127.0.0.1", async () => {
  console.log(`Ponte do WhatsApp na porta ${WHATSAPP_PORTA}, só neste computador.`);
  let ids;
  while (!ids) {
    try {
      ids = (await (await django("")).json()).lojas;
    } catch {
      await pausa(2000); // o Django ainda está ligando
    }
  }
  for (const id of ids) {
    if (lojas.has(id)) continue;
    const loja = new Loja(id);
    lojas.set(id, loja);
    loja.iniciar();
  }
});
