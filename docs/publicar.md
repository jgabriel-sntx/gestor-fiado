# Publicar no Render e no Neon

Tudo no plano grátis: site, WhatsApp e entregador em um serviço do Render, e o banco no Neon.

## 1. Código no GitHub

1. No GitHub Desktop: **File > Add local repository** e escolha a pasta do projeto.
2. Clique em **Publish repository** e deixe marcado **Keep this code private**.

## 2. E-mail (Brevo)

O Render grátis bloqueia o envio comum de e-mail, então usamos a API do Brevo.

1. Crie a conta grátis em [brevo.com](https://www.brevo.com).
2. Em **Remetentes**, cadastre e confirme o e-mail que vai enviar os códigos.
3. Em **SMTP e API > Chaves de API**, crie uma chave.

## 3. Banco (Neon)

No projeto **gestor-fiado** (Virgínia), clique em **Connect**, **desligue** *Connection pooling* e copie o endereço que começa com `postgresql://`. Ele contém a senha do banco: não mande por chat.

## 4. Serviço (Render)

1. **New > Blueprint** e escolha o repositório. O Render lê o `render.yaml`.
2. Preencha:

| Campo | Valor |
|---|---|
| `DATABASE_URL` | O endereço do passo 3 |
| `BREVO_API_KEY` | A chave do passo 2 |
| `DEFAULT_FROM_EMAIL` | `Gestor de Fiado <o-email-confirmado@gmail.com>` |

As outras senhas o Render cria sozinho. **Não troque `SECRET_KEY` depois**: todas as lojas teriam que ler o QR code de novo.

## 5. Manter ligado

O Render grátis desliga após 15 minutos sem acesso. Em [cron-job.org](https://cron-job.org), crie uma tarefa **a cada 10 minutos, das 6h às 22h59** (fuso de Brasília), para:

```
https://SEU-SERVICO.onrender.com/saude/
```

Ela não consulta o banco, então não gasta a cota do Neon. As 750 horas grátis por mês valem para a conta inteira do Render, somando todos os serviços. Com esse horário o Gestor usa cerca de 530 e sobram umas 220 para os outros. Ligado o dia todo usaria 744, e qualquer outro serviço faria **todos** pararem até o mês seguinte. De madrugada ele dorme, e as mensagens esperam até de manhã.

## 6. Primeiro acesso

1. No Render, em **Environment**, copie o valor de `CODIGO_CONVITE`. Só cria conta quem tem esse código.
2. Abra o site, clique em **Criar conta** e confirme o código do e-mail.
3. Em **Mais > WhatsApp da loja**, leia o QR code com o chip separado.
4. Em **Mais > Auditoria**, abra o registro mais recente e confira se o **IP** é o seu (compare com [meuip.com.br](https://meuip.com.br)). Esse dado faz parte da prova de cada confirmação.

## 7. Backup diário

No GitHub, em **Settings > Secrets and variables > Actions**, crie:

| Segredo | Valor |
|---|---|
| `DATABASE_URL` | O mesmo do passo 3 |
| `BACKUP_SENHA` | Uma senha longa, guardada também **fora** do computador. Sem ela a cópia não abre. |

Depois, em **Actions > Backup do banco**, clique em **Run workflow** para testar. A cópia fica 30 dias em **Artifacts**. O GitHub desliga tarefas agendadas em repositórios sem alterações por 60 dias, então confira de vez em quando.

**Restaurar**, com a cópia baixada e um banco vazio:

```
gpg -d -o fiado.dump fiado.dump.gpg
pg_restore --no-owner --no-privileges --dbname "ENDERECO_DO_BANCO_VAZIO" fiado.dump
```

As sessões do WhatsApp só voltam se a `SECRET_KEY` for a mesma.

## Limites do plano grátis

- O serviço pode reiniciar a qualquer momento. O WhatsApp reconecta sozinho em cerca de 1 minuto.
- São 0,1 de processador e 512 MB. Se ficar lento, o plano pago do Render resolve sem mudar o código.
- O Neon permite 100 horas de processamento por mês. O sistema consulta o banco só quando há motivo, para caber nisso.
- Os dados ficam nos Estados Unidos. Antes de abrir para o público, a política de privacidade precisa informar isso.

## Administrador da plataforma

É você: vê todas as lojas e pode suspender uma (modo somente leitura). Não vê fiados, pagamentos, clientes nem o texto das mensagens.

1. No Render, em **Environment**, adicione `ADMIN_EMAIL` com o seu e-mail e salve. O sistema reinicia e cria o usuário.
2. No site, use **Esqueci a senha** com esse e-mail e crie a senha.
3. Copie o valor de `ADMIN_CAMINHO`, em **Environment**. O painel fica em:

```
https://SEU-SERVICO.onrender.com/VALOR_DE_ADMIN_CAMINHO/
```

Ao entrar, ele pede o código enviado por e-mail. Não compartilhe esse endereço. Se ele vazar, troque o valor de `ADMIN_CAMINHO`.
