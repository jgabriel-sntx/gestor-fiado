# Gestor de Fiado

Registro e controle de vendas fiado para pequenos comércios. Django 5.2 e PostgreSQL.

- [Modelagem do sistema](docs/modelagem.md)
- [Glossário](CONTEXT.md)
- [Publicar no Render e no Neon](docs/publicar.md)

## Rodar no computador

Precisa de Python 3.14 e PostgreSQL 18 instalados. O ambiente fica fora do OneDrive, em `~/.venvs/gestor-fiado`.

```powershell
py -3.14 -m venv $HOME\.venvs\gestor-fiado
& $HOME\.venvs\gestor-fiado\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/preparar_banco.py
python manage.py migrate
python manage.py demo
python scripts/ligar.py
```

Nas próximas vezes, basta o último comando. Ele liga o banco, a ponte do WhatsApp, o entregador de mensagens e o site, em http://localhost:8010.

`preparar_banco.py` cria um PostgreSQL só deste projeto, na porta 5433, e o arquivo `.env`. `demo` cria uma loja com dados falsos e mostra o acesso.

## Testes

```powershell
python manage.py test testes
```

## WhatsApp

O sistema usa o **Baileys**, que não é oficial, enquanto está em validação. Precisa de Node.js 20 ou mais novo e de `MENSAGERIA_BACKEND=mensageria.baileys.MensageiroBaileys` no `.env`.

Cada loja conecta o próprio número: o dono abre **Mais > WhatsApp da loja**, clica em conectar e lê o QR code com o celular. O WhatsApp pode bloquear o número, então use um chip separado.

Para o link do comprovante abrir no celular, ligue com `python scripts/ligar.py --celular` e use o mesmo Wi-Fi. O Windows pode pedir para liberar o acesso à rede.

- Clientes da demonstração têm números fictícios e nunca recebem mensagem. Para testar, cadastre um cliente com um celular seu.
- `WHATSAPP_SO_PARA=5588999998888` no `.env` limita o envio a esses números.
- `MENSAGERIA_BACKEND=mensageria.teste.MensageiroTeste` volta ao modo em que nada é enviado.
- A sessão de cada loja fica no banco, criptografada com a `SECRET_KEY`. Trocar essa chave obriga a ler o QR code de novo.

### Trocar para a API oficial

Está pronta, mas ainda não foi testada com a Meta: [passo a passo](docs/whatsapp-oficial.md). A troca é feita no `.env`.

## E-mail

Sem configuração, o código aparece na tela. Para enviar de verdade, preencha `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` e `DEFAULT_FROM_EMAIL` no `.env`. No Gmail, a senha é uma "senha de app", não a senha da conta.
