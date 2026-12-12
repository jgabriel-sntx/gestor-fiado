# Configurar o WhatsApp oficial

> Guardado para depois. Hoje o sistema usa o Baileys (ver [README](../README.md)). Esta integração está pronta, mas ainda não foi testada com a Meta.

Cada loja usa o próprio número. A chave de acesso à Meta é uma só, a sua, e fica no `.env`.

Os nomes dos menus da Meta mudam de vez em quando. Se algo estiver diferente, procure pelo nome mais parecido.

## Parte 1: receber a primeira mensagem (grátis)

### 1. Criar o aplicativo

1. Entre em [developers.facebook.com/apps](https://developers.facebook.com/apps) com a sua conta do Facebook.
2. Clique em **Criar aplicativo** e escolha o caso de uso de **conectar com clientes pelo WhatsApp**.
3. Escolha ou crie um portfólio empresarial.

A Meta cria um número de teste e uma conta de WhatsApp de teste.

### 2. Anotar as duas identificações

Na tela **Configuração da API**:

- **Identificação do número de telefone** (Phone number ID)
- **Identificação da conta do WhatsApp Business** (WABA ID)

Na mesma tela, adicione **o seu celular** como destinatário. A Meta envia um código para confirmar. O número de teste aceita até 5 celulares.

### 3. Criar a chave permanente

A chave da tela de configuração vence rápido. Crie a definitiva:

1. Abra [business.facebook.com/latest/settings](https://business.facebook.com/latest/settings), em **Usuários do sistema**, e clique em **Adicionar**.
2. Em **Atribuir ativos**, dê controle total do **aplicativo** e da **conta do WhatsApp**.
3. Clique em **Gerar token** e marque `business_management`, `whatsapp_business_messaging` e `whatsapp_business_management`.
4. Copie a chave. Ela dá acesso ao WhatsApp de todas as lojas: não mande por chat nem e-mail.

### 4. Preencher o `.env`

```
MENSAGERIA_BACKEND=mensageria.oficial.MensageiroOficial
META_TOKEN=a chave do passo 3
WHATSAPP_SO_PARA=5588999998888
```

`WHATSAPP_SO_PARA` são os únicos celulares que recebem mensagem durante o desenvolvimento. Coloque o seu, com 55 e DDD.

### 5. Ligar a loja e testar

```powershell
python manage.py conectar_whatsapp teste@loja.test --telefone-id NUMERO_ID --conta-id CONTA_ID --testar 5588999998888
```

Você deve receber a mensagem padrão da Meta, em inglês. Se chegou, a conexão está certa.

## Parte 2: enviar as mensagens do sistema

### 6. Criar um endereço público

O cliente abre o comprovante pelo botão, e a Meta avisa quando a mensagem foi entregue. Os dois precisam de um endereço `https`. O [ngrok](https://ngrok.com) dá um endereço fixo no plano grátis.

1. Crie a conta, instale e rode `ngrok http 8010`.
2. Copie o endereço, parecido com `https://seu-nome.ngrok-free.app`.
3. No `.env`:

```
SITE_URL=https://seu-nome.ngrok-free.app
ALLOWED_HOSTS=localhost,127.0.0.1,seu-nome.ngrok-free.app
META_SEGREDO_APP=em Configurações do app > Básico > Chave secreta do app
META_SENHA_WEBHOOK=invente uma senha longa
```

4. Reinicie o Django.

Cuidados:

- Deixe o ngrok ligado **só durante o teste**, e com dados falsos. Ele abre o seu computador para a internet, com o modo de desenvolvimento ligado.
- No plano grátis, o cliente vê uma página de aviso do ngrok antes do comprovante.

### 7. Ligar os avisos de entrega

No aplicativo da Meta, em **WhatsApp > Configuração**:

- **URL de retorno:** `https://seu-nome.ngrok-free.app/whatsapp/webhook/`
- **Token de verificação:** o valor de `META_SENHA_WEBHOOK`
- **Campos:** assine `messages` e `message_template_status_update`

O Django e o ngrok precisam estar ligados quando você clicar em salvar. Segundo a Meta, alguns avisos só chegam com o aplicativo no modo **Ativo** (Live). Se as mensagens não mudarem para "Entregue", verifique isso.

### 8. Enviar os modelos para aprovação

```powershell
python manage.py conectar_whatsapp teste@loja.test
```

O comando cria os 5 modelos e mostra a situação de cada um. Rode de novo para ver se foram aprovados: `PENDING` é em análise, `APPROVED` é pronto. Se o `SITE_URL` mudar, rode outra vez para corrigir o link.

| Modelo | Uso |
|---|---|
| `fiado_codigo` | Código de confirmação |
| `fiado_comprovante` | Novo fiado, com botão |
| `fiado_resposta` | Resposta a uma contestação, com botão |
| `fiado_aviso` | Recebimento, abatimento, estorno e cancelamento |
| `fiado_lembrete` | Cobrança |

### 9. Usar

Em outro terminal, deixe ligado:

```powershell
python manage.py mensageiro
```

Cadastre um cliente **com o seu celular**, confirme o código e registre um fiado. A tela **Mais > Mensagens** mostra cada envio e o motivo quando falha.

## Parte 3: a primeira loja real

1. **Número:** use um que não esteja no WhatsApp. Um número já em uso precisa ser apagado do WhatsApp antes. A Meta tem um caminho para usar o mesmo número no aplicativo WhatsApp Business e na API, que este sistema ainda não oferece.
2. No **Gerenciador do WhatsApp**, adicione o número, confirme por SMS e cadastre a forma de pagamento.
3. Ligue a loja. O PIN é criado na hora e precisa ser guardado:

```powershell
python manage.py conectar_whatsapp dono@daloja.com --telefone-id NUMERO_ID --conta-id CONTA_ID --registrar
```

Se a conta de WhatsApp for da loja e não sua, ela precisa dar acesso ao seu portfólio empresarial.

## Se der errado

| Mensagem | O que fazer |
|---|---|
| A chave de acesso expirou | Gere outra no passo 3 |
| Modelo ainda não aprovado | Espere. O sistema tenta de novo por 1 dia. |
| Celular não está na lista de teste | Adicione o número no passo 2 |
| Problema com a forma de pagamento | Confira o cartão no Gerenciador do WhatsApp |
| Só envia aos números de `WHATSAPP_SO_PARA` | Inclua o celular no `.env` e reinicie o Django e o mensageiro |

## O que não consegui confirmar na documentação

- Se o número de teste aceita os nossos modelos ou só a mensagem padrão. O passo 8 responde isso.
- Se a Meta exige verificar a empresa antes de aprovar o modelo de código. Se recusar, um gerente pode liberar a venda com motivo enquanto isso.
