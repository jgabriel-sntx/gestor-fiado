class MensageiroTeste:
    """Guarda a mensagem na memória e mostra no terminal, sem enviar."""

    enviadas = []

    def enviar(self, empresa, telefone, conteudo):
        texto = conteudo.texto
        self.enviadas.append((telefone, texto))
        print(f"[WhatsApp de teste] {telefone}: {texto}")
