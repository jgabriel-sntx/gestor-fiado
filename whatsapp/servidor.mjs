// Ponte entre o Django e o WhatsApp, com uma sessão por loja.
// Só aceita chamadas deste computador, com senha.
//   GET    /lojas/{id}          estado, número e QR code
//   POST   /lojas/{id}/conectar
//   POST   /lojas/{id}/enviar   {telefone, texto}
//   DELETE /lojas/{id}          desconecta e apaga a sessão
import http from "node:http";
import fs from "node:fs/promises";
import path from "node:path";
import { createHash, timingSafeEqual } from "node:crypto";
import makeWASocket, {
  DisconnectReason,
  fetchLatestWaWebVersion,
  useMultiFileAuthState,
} from "baileys";
import pino from "pino";

const { WHATSAPP_TOKEN, WHATSAPP_SESSOES, WHATSAPP_PORTA = "3010" } = process.env;
if (!WHATSAPP_TOKEN || !WHATSAPP_SESSOES) {
  console.error("Ligue pelo comando: python scripts/ligar.py");
  process.exit(1);
}

const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const lojas = new Map();

class Loja {
  estado = "desconectado"; // desconectado | conectando | aguardando_qr | conectado | bloqueado
  qr = "";
  numero = "";
  sock = null;
  espera = 1000;
  removida = false;
  enviadas = new Map(); // o WhatsApp pode pedir a mesma mensagem de novo

  constructor(id) {
    this.id = id;
    this.pasta = path.join(WHATSAPP_SESSOES, id);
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
    const { state, saveCreds } = await useMultiFileAuthState(this.pasta);
    // O WhatsApp recusa (405) versões antigas do protocolo. Pergunta a atual ao site dele.
    const { version } = await fetchLatestWaWebVersion();
    if (this.removida) return;
    const sock = (this.sock = makeWASocket({
      version,
      auth: state,
      logger: pino({ level: "silent" }),
      markOnlineOnConnect: false,
      syncFullHistory: false,
      shouldSyncHistoryMessage: () => false,
      getMessage: async (chave) => this.enviadas.get(chave.id),
    }));
    sock.ev.on("creds.update", () => !this.removida && saveCreds());
    sock.ev.on("connection.update", async ({ connection, lastDisconnect, qr }) => {
      if (sock !== this.sock || this.removida) return;
      if (qr) {
        this.qr = qr;
        this.estado = "aguardando_qr";
      }
      if (connection === "open") {
        this.qr = "";
        this.espera = 1000;
        this.numero = (sock.user?.id ?? "").split(/[:@]/)[0];
        this.estado = "conectado";
        this.avisar("Conectado.");
      }
      if (connection === "close") {
        this.qr = "";
        const motivo = lastDisconnect?.error?.output?.statusCode;
        this.avisar(`Conexão fechada (${motivo ?? "sem motivo"}).`);
        if (motivo === DisconnectReason.loggedOut) {
          await fs.rm(this.pasta, { recursive: true, force: true });
          this.estado = "desconectado";
        } else if (motivo === DisconnectReason.forbidden) {
          this.estado = "bloqueado";
        } else if (state.creds.me) {
          this.repetir();
        } else {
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
    await fs.rm(this.pasta, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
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

async function atender(req) {
  if (!autorizado(req)) return [401, { erro: "não autorizado" }];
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
  await fs.mkdir(WHATSAPP_SESSOES, { recursive: true });
  for (const id of await fs.readdir(WHATSAPP_SESSOES)) {
    if (!ID.test(id)) continue;
    const pasta = path.join(WHATSAPP_SESSOES, id);
    const credenciais = await fs.readFile(path.join(pasta, "creds.json"), "utf8").catch(() => "{}");
    let lida = {};
    try {
      lida = JSON.parse(credenciais);
    } catch {}
    if (!lida.me) continue; // QR code que ninguém leu
    const loja = new Loja(id);
    lojas.set(id, loja);
    loja.iniciar();
  }
});
