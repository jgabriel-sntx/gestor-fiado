# Modelagem do Gestor de Fiado

Este documento detalha o sistema antes do código. A etapa 1 está completa, com campos, regras e telas. As etapas 2 e 3 estão detalhadas até o ponto em que influenciam a etapa 1.

O significado exato de cada termo (Fiado, Baixa, Autorizado, Selo) está em [CONTEXT.md](../CONTEXT.md).

**Conteúdo**

1. [As decisões principais](#1-as-decisões-principais)
2. [A ideia que liga as três etapas](#2-a-ideia-que-liga-as-três-etapas)
3. [Produtos: quanto controle é suficiente](#3-produtos-quanto-controle-é-suficiente)
4. [Etapa 1: fluxo comercial](#4-etapa-1-fluxo-comercial)
5. [Etapa 2: comprovação e cobrança](#5-etapa-2-comprovação-e-cobrança)
6. [Etapa 3: validade jurídica](#6-etapa-3-validade-jurídica)
7. [O que a etapa 1 já deixa pronto](#7-o-que-a-etapa-1-já-deixa-pronto)
8. [Como isso vira Django](#8-como-isso-vira-django)
9. [Ordem de construção](#9-ordem-de-construção)
10. [Fora do MVP](#10-fora-do-mvp)
11. [Decisões em aberto](#11-decisões-em-aberto)
12. [Anexo: campos de cada tabela](#12-anexo-campos-de-cada-tabela)
13. [Fontes legais](#13-fontes-legais)
14. [Visual](#14-visual)

---

## 1. As decisões principais

| Tema | Decisão |
|---|---|
| Produtos | Item descrito no Fiado, com um catálogo leve que se monta sozinho pelo uso. Sem estoque. |
| Dívida | Cada Fiado tem uma ou mais Parcelas com vencimento. O Saldo devedor é sempre calculado, nunca digitado. |
| Pagamento | O valor recebido é distribuído entre as Parcelas, da mais antiga para a mais nova. O sistema guarda quanto foi para cada uma. |
| Correção | Nada é editado nem apagado. Erro se corrige com Cancelamento ou Estorno, que também ficam registrados. |
| Histórico | Toda ação gera um Evento com autor, hora do servidor e origem. Os Eventos são encadeados, então alterar ou remover um deles fica visível. |
| Separação entre empresas | Um banco só, com toda tabela ligada à Empresa e toda consulta filtrada por ela. |
| Juros e multa | Ficam fora da etapa 1. Dependem de o Cliente ter sido informado antes, o que só acontece com o Termo de adesão. |

---

## 2. A ideia que liga as três etapas

O art. 226 do Código Civil diz que os livros e fichas do empresário provam **contra** ele. Só provam **a favor** quando foram escritos sem vício e são confirmados por outros elementos.

É o problema do caderno de fiado: foi o próprio comerciante quem escreveu. As três etapas respondem a isso em ordem:

| Etapa | O que resolve |
|---|---|
| 1. Fluxo comercial | Registro **sem vício**: hora do servidor, itens descritos, nada apagado, autor identificado. |
| 2. Comprovação e cobrança | **Confirmação externa**: o Cliente recebe, aceita ou contesta. |
| 3. Validade jurídica | **Força para cobrar**: termo assinado, dossiê e confissão de dívida. |

### O que entra na etapa 1 pensando na 3

Para não encher o MVP de coisa que ninguém usa ainda, o critério é um só:

> Entra agora o que **não dá para recuperar depois**. O que pode virar uma tabela ou coluna nova no futuro fica para o futuro.

- **Entra agora:** hora do servidor, autor, IP, itens como eram no dia, Parcelas com vencimento, Alocação de cada pagamento, encadeamento dos Eventos, se o consumo foi no local.
- **Fica para depois:** juros, aceite, assinatura, mensagens, renegociação, PDF do dossiê.

---

## 3. Produtos: quanto controle é suficiente

### Por que controlar estoque não vale a pena aqui

O sistema só enxerga o fiado. Se a loja vende 10 refrigerantes à vista e 2 fiado, ele dá baixa em 2. O estoque fica errado no primeiro dia.

Para ficar certo, a loja teria que registrar também toda venda à vista, toda compra de fornecedor, toda perda e fazer inventário. Isso é um sistema de caixa completo, outro produto, com concorrentes prontos.

### O que o fiado realmente precisa

O produto tem três utilidades possíveis, com custos muito diferentes:

| Utilidade | Precisa? | Custo |
|---|---|---|
| Provar **o que** foi levado | Sim. "R$ 61,97" se contesta fácil; "arroz, feijão e 350 g de mussarela" não. | Baixo |
| Digitar rápido no balcão | Sim. Se demorar, o atendente volta para o caderno. | Baixo |
| Saber quanto resta na prateleira | Não para o fiado. | Alto |

### Os quatro níveis e a escolha

| Nível | Como funciona | Situação |
|---|---|---|
| 0. Só valor | "R$ 45,00", com uma observação obrigatória | Permitido só se o Dono ligar. O Fiado fica marcado como prova fraca. |
| 1. Item descrito | Descrição, quantidade, unidade e preço digitados | **Base do sistema** |
| 2. Catálogo leve | O nível 1 com sugestão automática | **Incluído, e se monta sozinho** |
| 3. Estoque | Entradas, saídas, perdas e inventário | Fora |

### Como o catálogo se monta sozinho

Ninguém vai cadastrar 800 produtos antes de usar o sistema. Então o cadastro acontece durante a venda:

1. O atendente digita `arr`. Aparecem os produtos já usados, com o último preço de catálogo.
2. Se o produto não existe, ele digita "arroz 5kg" e o preço, e segue a venda.
3. Ao salvar, o sistema cria o Produto e marca como **novo**.
4. Quando tiver tempo, o Dono abre a lista de novos e pode confirmar, corrigir o preço ou **juntar repetidos** ("arroz 5 kg" e "Arroz 5kg").

Para reduzir repetidos, a comparação ignora maiúsculas, acentos e espaços sobrando.

Dois atalhos importam mais que qualquer cadastro:

- **Repetir a última compra** do Cliente, para quem leva sempre a mesma coisa.
- **Sugestões na ordem de uso**, primeiro o que aquele Cliente costuma levar.

### O Item é uma fotografia

O Item copia descrição, unidade e preço para dentro do Fiado. A ligação com o Produto é opcional e serve só para relatório.

Se o arroz subir de R$ 28,90 para R$ 32,00, ou se o Produto for arquivado, o Fiado antigo continua mostrando R$ 28,90.

O Item guarda também o preço que estava no catálogo naquele momento. Se o atendente vendeu por menos, o Dono vê a diferença num relatório. O sistema não bloqueia a venda.

### O mínimo exigido

Um Fiado com itens só é aceito se:

- tiver pelo menos um Item;
- cada Item tiver descrição com 3 letras ou mais, quantidade maior que zero e preço maior que zero;
- o total for calculado pelo servidor, nunca aceito da tela.

### Leitor de código de barras

O Produto já tem o campo. Leitores USB e Bluetooth funcionam como teclado: na tela de novo Fiado, passar o leitor no campo do produto preenche nome, unidade e preço. Ler pela câmera do celular fica para depois.

### E se um dia quiser estoque?

Nada precisa ser refeito. Como o Item já aponta para o Produto, um módulo futuro de movimentação lê as saídas dali e acrescenta as próprias tabelas.

---

## 4. Etapa 1: fluxo comercial

### 4.1 Visão geral

```mermaid
erDiagram
    USUARIO ||--o{ MEMBRO : "participa como"
    EMPRESA ||--o{ MEMBRO : tem
    EMPRESA ||--|| CONFIGURACAO : tem
    EMPRESA ||--o{ CLIENTE : cadastra
    EMPRESA ||--o{ PRODUTO : usa
    EMPRESA ||--o{ EVENTO : registra
    CLIENTE ||--o{ AUTORIZADO : permite
    CLIENTE ||--o{ FIADO : deve
    AUTORIZADO |o--o{ FIADO : retira
    FIADO ||--o{ ITEM : contem
    FIADO ||--|{ PARCELA : divide
    FIADO ||--o| CANCELAMENTO : "pode ter"
    PRODUTO |o--o{ ITEM : sugere
    CLIENTE ||--o{ BAIXA : paga
    BAIXA ||--|{ ALOCACAO : distribui
    PARCELA ||--o{ ALOCACAO : recebe
    BAIXA ||--o| ESTORNO : "pode ter"
```

### 4.2 Empresa e equipe

O Usuário é a pessoa que faz login. O Membro liga esse Usuário a uma Empresa com um papel. Assim, quem tem duas lojas usa um login só, e um atendente pode trabalhar em duas.

**Dados da Empresa:** nome fantasia, razão social, CPF ou CNPJ, endereço, telefone, segmento e fuso horário.

- O documento é texto, não número: desde julho de 2026 os CNPJs novos podem ter letras.
- Nome, endereço e documento viram obrigatórios antes da etapa 2. O CDC (art. 42-A) exige os três em todo documento de cobrança.

**Configurações que mudam o comportamento:**

| Configuração | Padrão sugerido |
|---|---|
| Exigir itens no Fiado | Sim |
| Limite padrão por Cliente | R$ 300,00 |
| Só vender a Cliente com WhatsApp confirmado | Sim |
| Vencimento padrão | Próximo dia 10. Se faltarem menos de 5 dias, vai para o mês seguinte. |
| Bloquear novo Fiado com atraso acima de | 30 dias |
| Dias que o Atendente pode retroagir | 1 |
| Minutos para desfazer o próprio lançamento | 10 |
| Consumo no local | Conforme o segmento (bar e lanchonete: sim) |

**Permissões:**

| Ação | Atendente | Gerente | Dono |
|---|:-:|:-:|:-:|
| Cadastrar Cliente | ✓ | ✓ | ✓ |
| Registrar Fiado dentro do Limite | ✓ | ✓ | ✓ |
| Registrar Recebimento | ✓ | ✓ | ✓ |
| Desfazer o próprio lançamento em até 10 min | ✓ | ✓ | ✓ |
| Liberar Fiado acima do Limite ou com atraso | | ✓ | ✓ |
| Mudar Limite, bloquear Cliente | | ✓ | ✓ |
| Cancelar Fiado, estornar Baixa | | ✓ | ✓ |
| Dar Abatimento | | ✓ | ✓ |
| Corrigir catálogo e preços | | ✓ | ✓ |
| Ver o total a receber da Empresa | | ✓ | ✓ |
| Equipe, configurações, exportação, auditoria completa | | | ✓ |

O Atendente não dá Abatimento por um motivo concreto: seria o jeito fácil de embolsar dinheiro recebido e zerar a dívida do Cliente como "desconto".

### 4.3 Clientes

**Cadastro completo é obrigatório:** nome e sobrenome, CPF, data de nascimento, WhatsApp, rua, número, bairro, cidade e estado. CEP, complemento e apelido são opcionais. O apelido existe porque no balcão ninguém procura por "José Carlos da Silva", procura por "Zé da moto".

Com isso, os dados que uma ação judicial pede (CPC, art. 319) já nascem com o Cliente.

**Confirmação do WhatsApp:** ao salvar, o sistema envia um código de 6 números, e o Cliente informa ao atendente. Sem isso, só um Gerente libera um Fiado, com motivo.

- O código vale 10 minutos, aceita 5 tentativas e pode ser reenviado até 5 vezes por dia.
- O banco guarda só um resumo do código, nunca o código.
- Trocar o número exige confirmar de novo.

**Regras:**

- O CPF não se repete dentro da mesma Empresa. Em Empresas diferentes pode, e uma não sabe da outra.
- O Cliente precisa ter 18 anos ou mais. Um menor pode ser Autorizado, nunca Cliente.
- Um Cliente com movimentação não é apagado, é arquivado. Um Cliente com Saldo devedor não pode ser arquivado.
- O campo de observações avisa: *"o Cliente tem direito de ver o que está escrito aqui"* (CDC, art. 43).

**Autorizados:** o filho que busca o pão, o pedreiro que retira material. Têm nome, parentesco e um limite por compra opcional. O Fiado registra quem retirou, mas a dívida é sempre do Cliente. Sem isso, aparece a contestação mais comum: *"não fui eu que peguei"*.

### 4.4 Registrar um Fiado

**O fluxo no balcão, com meta de menos de 20 segundos.** Este é o Fiado 101 do exemplo da seção 4.5, feito em 03/11:

```text
┌──────────────────────────────┐
│ Novo fiado            Maria  │
│ Deve R$ 0,00 · Livre 400,00  │
├──────────────────────────────┤
│ [ Repetir última compra ]    │
│                              │
│ Arroz 5kg      1 un    28,90 │
│ Feijão 1kg     2 un    17,00 │
│ Mussarela  0,350 kg    16,07 │
│ + adicionar item             │
├──────────────────────────────┤
│ Quem retirou: a própria  ▾   │
│ Vence: 10/11             ▾   │
│ Total               R$ 61,97 │
│ [      REGISTRAR FIADO     ] │
└──────────────────────────────┘
```

**O que o sistema verifica, nesta ordem:**

1. O Membro tem permissão e a Empresa está ativa.
2. Este envio já foi registrado? Se sim, devolve o Fiado existente. Isso resolve o toque duplo e a internet que caiu.
3. O Cliente está ativo.
4. A data informada não é futura nem mais antiga do que o papel permite.
5. O WhatsApp do Cliente está confirmado.
6. O Cliente não tem atraso acima do permitido.
7. O Saldo devedor mais este Fiado cabe no Limite, e no limite de quem retirou.

Se falhar do 5 em diante, um Gerente ou Dono pode liberar, com motivo. A liberação fica gravada no Fiado.

**Duas datas, sempre:**

- **Ocorrido em:** quando a venda aconteceu, informado por quem registra. Permite lançar hoje a venda de ontem.
- **Registrado em:** hora do servidor, que ninguém altera.

Quando a diferença passa de 1 hora, o Fiado mostra as duas. Esconder a diferença enfraqueceria a prova.

**Parcelas:** o MVP mostra um vencimento só, mas o banco já aceita várias. Quando a divisão não é exata, os centavos que sobram vão para a primeira: R$ 100,00 em 3 vira 33,34 + 33,33 + 33,33.

**Itens por peso:** a quantidade aceita 3 casas decimais. 0,350 kg × R$ 45,90 = 16,065, gravado como R$ 16,07. O arredondamento acontece em cada Item, e o total é a soma dos Itens já arredondados.

**Saldo inicial:** quem já tem caderno precisa trazer as dívidas. É um Fiado sem Itens, com valor, data aproximada e observação. Só Gerente e Dono lançam. Vale foto da página do caderno na etapa 2.

### 4.5 Registrar uma Baixa

A Baixa tem dois tipos, e separá-los mantém o caixa correto:

| Tipo | Quando | Entra no caixa? |
|---|---|:-:|
| Recebimento | Dinheiro, Pix, cartão ou transferência | Sim |
| Abatimento | Desconto, devolução, correção ou perdão, com motivo obrigatório | Não |

**Para qual Parcela vai o dinheiro:** primeiro a que vence antes. No empate, a compra mais antiga. É o que a lei faz quando ninguém indica a dívida (Código Civil, art. 355). O Cliente pode escolher outra, e a tela permite mudar.

**Exemplo com a Maria (Limite de R$ 400,00):**

| Data | O que aconteceu | Fiado 101 (vence 10/11) | Fiado 102 (vence 10/12) | Fiado 103 (vence 10/12) | Deve |
|---|---|--:|--:|--:|--:|
| 03/11 | Comprou R$ 61,97 | 61,97 | | | 61,97 |
| 12/11 | Comprou R$ 120,00 | 61,97 | 120,00 | | 181,97 |
| 20/11 | Comprou R$ 80,00 | 61,97 | 120,00 | 80,00 | 261,97 |
| 25/11 | Pagou R$ 100,00 no Pix | **0,00** | **81,97** | 80,00 | 161,97 |
| 28/11 | Devolveu R$ 15,00 em produto do 103 | 0,00 | 81,97 | **65,00** | 146,97 |

No dia 28/11 ela pode comprar mais R$ 253,03. O caixa registra R$ 100,00, não R$ 115,00.

**Valor acima da dívida:** o sistema recusa e mostra o valor exato do troco. Guardar crédito para compras futuras fica fora do MVP.

### 4.6 Situação de um Fiado

A situação é calculada na hora, a partir das Parcelas e Baixas. Nada fica gravado para depois desatualizar.

| Situação | Condição |
|---|---|
| Cancelado | Tem Cancelamento |
| Quitado | Todas as Parcelas zeradas |
| Vencido | Alguma Parcela em aberto com vencimento anterior a hoje |
| Parcial | Recebeu alguma Baixa e nada está vencido |
| Em aberto | Nenhuma das anteriores |

"Hoje" é calculado no fuso da Empresa. Uma Parcela que vence hoje ainda não está vencida.

### 4.7 Quando alguém erra

| Situação | O que fazer |
|---|---|
| Acabou de registrar errado | **Desfazer**, pela própria pessoa, em até 10 min e se não houver Baixa |
| Percebeu o erro depois | Gerente cancela com motivo e registra de novo. O novo aponta para o que substituiu. |
| Cobrou a mais, e parte já foi paga | Abatimento por correção, no valor da diferença |
| Cobrou a menos | Novo Fiado com a diferença |
| Cliente devolveu um produto | Abatimento por devolução, naquele Fiado |
| Lançou o mesmo pagamento duas vezes | Estorno de um deles |
| Precisa cancelar um Fiado que já recebeu Baixa | Primeiro o Estorno, depois o Cancelamento |

### 4.8 Travas de segurança

| Trava | O que impede |
|---|---|
| **Hora do servidor** | Mudar o relógio do celular para alterar a data do registro |
| **Tabelas que só aceitam inclusão**, com bloqueio no próprio banco | Editar ou apagar Fiado, Item, Parcela ou Baixa, até por quem mexe direto no sistema |
| **Código único por envio** | Fiado ou pagamento duplicado por toque duplo |
| **Um registro por vez para cada Cliente** | Dois atendentes passarem juntos do Limite, ou a mesma dívida ser paga duas vezes |
| **Numeração sequencial por Empresa** | Sumir um Fiado sem deixar buraco na sequência |
| **Eventos encadeados** | Alterar o histórico sem que apareça |
| **Papéis e motivo obrigatório** | Cancelamento ou desconto sem responsável |
| **Filtro por Empresa em toda consulta** | Uma loja ver dados de outra trocando o endereço da página |
| **Códigos aleatórios nos endereços** | Adivinhar a página de outro Cliente |
| **Exportação registrada** | Levar a lista de Clientes sem deixar rastro |

### 4.9 Histórico

Há duas visões do mesmo passado:

- **Extrato do Cliente**, para o dia a dia: compras, pagamentos, cancelamentos e o saldo depois de cada um. É a página do caderno.
- **Auditoria**, para o Dono: todos os Eventos, inclusive mudança de Limite, de preço e de permissão, com antes e depois.

**Como funciona o encadeamento:** cada Evento guarda um Selo, que é um código calculado a partir do conteúdo do registro (SHA-256). Guarda também o código do Evento anterior. Mudar ou tirar um registro do meio faz todos os seguintes deixarem de bater.

**O limite disso:** quem controla o servidor poderia recalcular a sequência inteira. O Selo só vira prova forte quando sai do sistema. Por isso a etapa 2 envia o Selo ao Cliente junto com o Comprovante.

**E se o Cliente pedir para apagar os dados?** A dívida em aberto e o prazo para cobrá-la justificam manter (LGPD, art. 7º, VI e X). Encerrado o prazo, uma rotina apaga o conteúdo pessoal dos Eventos e preserva os códigos, então a sequência continua conferindo. É a única exceção ao "nada se apaga".

### 4.10 Telas

Pensadas primeiro para celular.

| Tela | Para quê |
|---|---|
| **Painel** | Total a receber, vencido, a vencer em 7 dias, recebido no mês, maiores devedores |
| **Clientes** | Busca por nome, apelido, telefone ou CPF, com saldo e sinal de atraso |
| **Ficha do Cliente** | Saldo, Limite, extrato e os botões *Novo fiado* e *Receber* |
| **Novo fiado** | A tela da seção 4.4 |
| **Receber** | Valor, forma e distribuição sugerida |
| **Detalhe do Fiado** | Itens, Parcelas, Baixas e histórico |
| **Produtos** | Lista, novos a revisar e juntar repetidos |
| **Equipe, Configurações e Auditoria** | Só para o Dono |

A Ficha do Cliente é a tela principal:

```text
┌──────────────────────────────┐
│ Maria Souza (Dona Maria)     │
│ Deve            R$ 146,97    │
│ Vencido           R$ 0,00    │
│ Livre           R$ 253,03    │
│ [ NOVO FIADO ]  [ RECEBER ]  │
├──────────────────────────────┤
│ 28/11 Devolução     − 15,00  │
│ 25/11 Pix          − 100,00  │
│ 20/11 Fiado 103    +  80,00  │
│ 12/11 Fiado 102    + 120,00  │
│ 03/11 Fiado 101    +  61,97  │
│       3 itens · quitado      │
└──────────────────────────────┘
```

### 4.11 Regras que nunca podem quebrar

Cada linha vira pelo menos um teste automatizado.

1. A soma dos Itens é igual ao total do Fiado.
2. A soma das Parcelas é igual ao total do Fiado.
3. A soma das Alocações é igual ao valor da Baixa.
4. Uma Parcela nunca recebe mais do que vale.
5. Uma Baixa só se aloca em Parcelas do mesmo Cliente.
6. Um Fiado com Baixa ativa não pode ser cancelado.
7. O mesmo envio, repetido, gera um registro só.
8. Nenhuma consulta devolve dado de outra Empresa.
9. Nenhuma ação financeira acontece sem gerar Evento.
10. Alterar ou apagar uma linha financeira dá erro no banco.

---

## 5. Etapa 2: comprovação e cobrança

**O que já está construído:** WhatsApp com Baileys e fila, comprovante por link, aceite, contestação com resposta da loja, avisos de baixa e de correção, régua de cobrança, promessa e acesso confirmado por e-mail.

**O que falta:** aceite do saldo mensal, código e assinatura como formas de aceite, Pix, prorrogação, renegociação, juros e multa.

### 5.1 WhatsApp

O caminho do Cliente é sempre o mesmo canal:

1. **Código** para confirmar o cadastro. Já existe na etapa 1.
2. **Comprovante** de cada Fiado, com o que ele levou.
3. **Aceite** ou Contestação.
4. **Cobrança**, com lembretes.

O sistema só conhece a operação `enviar(empresa, telefone, conteúdo)`. O fornecedor é trocado na configuração:

| Fornecedor | Uso | Observação |
|---|---|---|
| Teste | Desenvolvimento | Mostra a mensagem na tela, sem enviar |
| Baileys | **Em uso**, para validar o sistema | Cada Empresa conecta o próprio número por QR code. Não é oficial. O WhatsApp pode bloquear o número, então use um chip separado, nunca o da loja. |
| API oficial da Meta | Pronta, para quando trocar | Cada Empresa usa o próprio número. Cobra por mensagem e exige modelos aprovados. Ver [whatsapp-oficial.md](whatsapp-oficial.md). |

O Baileys roda em Node.js, então será um serviço pequeno ao lado do Django, acessível só por ele. O envio passa por uma fila, para o WhatsApp fora do ar não travar o balcão.

**Regras da fila:**

- A mensagem é gravada na mesma transação do lançamento. Se o lançamento falha, ela não existe.
- WhatsApp desconectado: tenta de novo por até 1 dia.
- Resultado incerto: marca como falha e não repete, para não mandar duas vezes.
- A cobrança é conferida na hora do envio. Se o Cliente pagou enquanto ela esperava, é cancelada.
- Cada mensagem sai do número da própria Empresa e traz o nome da loja.
- A Meta avisa quando foi entregue, lida ou falhou. Esses avisos podem chegar repetidos e fora de ordem, então a situação só avança.

### 5.2 Comprovação

```mermaid
flowchart LR
    A[Fiado registrado] --> B[Comprovante enviado<br/>por WhatsApp]
    B --> C{Cliente}
    C -->|confirma| D[Aceito]
    C -->|discorda| E[Contestado<br/>cobrança suspensa]
    C -->|não responde| F[Avisado]
    E --> G[Dono corrige<br/>ou mantém com resposta]
    G --> B
```

**Comprovante:** uma página com link secreto, sem login, com itens, total, vencimento, dados da Empresa e Selo. A mensagem sai pelo fornecedor da seção 5.1.

**Formas de Aceite**, da mais simples à mais forte:

| Forma | O que guarda |
|---|---|
| Confirmar no link | Hora, IP, aparelho e Selo aceito |
| Código enviado ao telefone cadastrado | O anterior, mais a ligação com o telefone |
| Assinatura desenhada na tela do balcão | Imagem, hora e Selo |

Selfie e biometria ficam de fora de início. Biometria é dado sensível pela LGPD e traz obrigações que o fiado de balcão não justifica.

**Aceite do saldo:** muita gente não vai confirmar cada compra. Então, uma vez por mês, o Cliente confirma o extrato: *"reconheço que devo R$ 146,97, referentes aos fiados 102 e 103"*. Um toque cobre várias compras. Além disso, reconhecer a dívida de forma inequívoca reinicia o prazo de prescrição, o que a lei permite uma única vez (Código Civil, art. 202, VI).

**O Cliente também fiscaliza:** como recebe aviso de cada pagamento, ele percebe se pagou R$ 50,00 e o atendente lançou R$ 30,00. É a trava antifraude mais eficiente do sistema.

### 5.3 Cobrança

Os lembretes automáticos vêm desligados. O Dono liga nas configurações quando se sentir seguro.

| Parte | Como funciona |
|---|---|
| **Régua de cobrança** | Lembretes automáticos: 3 dias antes, no dia, 3 e 10 dias depois. O Dono ajusta. |
| **Pix** | Cobrança com código próprio. O pagamento dá Baixa sozinho. |
| **Promessa** | "Pago sexta." A régua espera até a data. |
| **Prorrogação** | Muda o vencimento sem mudar o valor. O original fica guardado. |
| **Renegociação** | As Parcelas em aberto são encerradas por Abatimento com motivo "renegociação", e nasce um novo Fiado com as novas condições. |
| **Juros e multa** | Só para quem assinou o Termo de adesão. Ficam em tabela própria, com o cálculo detalhado, sem alterar o valor da Parcela. Um pagamento quita primeiro os juros e depois a dívida, salvo acordo diferente (Código Civil, art. 354). |

**Limites que o sistema aplica sozinho:**

- A mensagem vai só para o Cliente, nunca para Autorizado, parente ou grupo. A lei proíbe constranger quem deve (CDC, art. 42).
- De segunda a sábado, das 8h às 18h, e no máximo uma cobrança por dia. É regra nossa, por prudência.
- Toda cobrança mostra nome, endereço e CPF ou CNPJ da Empresa (CDC, art. 42-A).
- Fiado contestado não é cobrado. O consumidor que pagar valor cobrado indevidamente pode receber o dobro do excesso (CDC, art. 42, parágrafo único).
- A multa por atraso vai até 2% (CDC, art. 52, § 1º).

### 5.4 Acesso do Dono

O e-mail é a segunda prova de identidade e o caminho de volta quando a senha se perde:

- **Código por e-mail** quando o Dono entra em aparelho novo. O primeiro código também confirma que o e-mail é dele.
- **Aparelho lembrado** por 30 dias, se ele quiser. Trocar a senha esquece todos.
- **Aviso por e-mail** a cada entrada confirmada por código.
- **Recuperação de senha** por link de 1 hora. Depois dela, o código ainda é pedido.
- **Limite de tentativas:** 10 senhas erradas bloqueiam a conta naquele IP por 15 minutos.

Gerente e Atendente entram só com senha.

---

## 6. Etapa 3: validade jurídica

Esta etapa é um bônus, sem prioridade. O que ela exige da base já está garantido na etapa 1.

> Esta seção orienta o desenho do sistema e foi conferida no texto das leis. Antes de vender a etapa 3 como recurso, um advogado precisa revisar os textos e os fluxos.

### 6.1 A peça central: o Termo de adesão

Assinatura eletrônica sem certificado ICP-Brasil vale quando **as partes a admitem como válida** (MP 2.200-2/2001, art. 10, § 2º).

Então o Cliente assina um documento uma vez, ao abrir o fiado. Nele, concorda que confirmar pelo link ou pelo código vale como aceite. Depois disso, cada compra precisa só de um toque.

O Termo também informa prazo, multa e juros, que o CDC (art. 52) manda informar antes, e quem são os Autorizados.

### 6.2 A escala de força da prova

Cada Fiado recebe uma classificação calculada pelo que existe de prova:

| Nível | O que existe | O que permite |
|---|---|---|
| 1. Registro interno | Só o lançamento da Empresa | Prova fraca sozinha. Precisa de confirmação (CC, art. 226). |
| 2. Avisado | Comprovante enviado, sem contestação | Um indício a mais |
| 3. Aceito | Termo assinado e Aceite do Fiado ou do saldo | Prova escrita para ação monitória (CPC, art. 700) ou cobrança comum |
| 4. Título executivo | Confissão de dívida assinada pelo Cliente em um provedor de assinatura eletrônica | Execução direta, sem testemunhas (CPC, art. 784, III e § 4º) |

Mostrar isso ao Dono é o diferencial: *"R$ 3.200,00 a receber, dos quais R$ 2.100,00 com prova forte"*. O nível 4 faz sentido na Renegociação de dívidas maiores, não em toda compra.

Microempreendedor, microempresa e empresa de pequeno porte podem usar o Juizado Especial (Lei 9.099, art. 8º). Ele aceita causas de até 40 salários mínimos, e até 20 o advogado é opcional. É o caminho realista para dívida de fiado.

### 6.3 O prazo para cobrar muda conforme a venda

| Caso | Prazo | Base |
|---|---|---|
| Alimento **consumido no próprio local** (bar, lanchonete) | **1 ano** | CC, art. 206, § 1º, I |
| Dívida líquida registrada em documento particular | 5 anos | CC, art. 206, § 5º, I |

É por isso que a etapa 1 já guarda se o consumo foi no local: cinco anos depois ninguém lembra. O sistema avisa antes de o prazo vencer. Para Fiado sem nenhum documento assinado, o prazo é discutível, e o aviso usa o mais curto.

### 6.4 O que a etapa entrega

- **Dossiê em PDF:** identificação, Termo, Fiados com itens, Aceites, pagamentos, cobranças feitas, cálculo da dívida e conferência dos Selos.
- **Confissão de dívida** enviada para assinatura eletrônica.
- **Notificação formal** de cobrança, com modelo revisado por advogado.
- **Alertas de prescrição.**

Juros entre loja e consumidor continuam sujeitos à Lei da Usura. A Lei 14.905/2024 (art. 3º) dispensou dela, entre outros casos, os contratos entre empresas e com instituições financeiras, não o fiado comum.

---

## 7. O que a etapa 1 já deixa pronto

| O que a etapa 1 guarda | Uso na etapa 2 | Uso na etapa 3 |
|---|---|---|
| Itens como eram no dia | Comprovante detalhado | Descrição da dívida |
| Hora do servidor e data informada | Contestação com fatos | Credibilidade do registro |
| Selo e encadeamento | Selo enviado ao Cliente | Mostra que nada mudou |
| Parcela com vencimento | Régua de cobrança | Início do atraso e da prescrição |
| Alocação de cada Baixa | Saldo certo na mensagem | Cálculo da dívida |
| Quem retirou | Resposta ao "não fui eu" | Identifica a retirada |
| Consumo no local | | Prazo de 1 ou 5 anos |
| CPF, endereço e nascimento | Dados da cobrança | Qualificação do réu e capacidade |
| Cancelamento e Estorno visíveis | Contestação resolvida | Registro sem vício |

As etapas 2 e 3 acrescentam tabelas que apontam para as da etapa 1. Nas tabelas financeiras já existentes, a única mudança prevista é uma opção nova em duas listas: o tipo de Fiado e o motivo de Abatimento ganham "renegociação". Com a chegada dos juros, a regra 3 da seção 4.11 passa a somar também a parte do pagamento que foi para eles.

---

## 8. Como isso vira Django

### 8.1 Apps

| App | Conteúdo | Etapa |
|---|---|:-:|
| `contas` | Usuário com login por e-mail | 1 |
| `empresas` | Empresa, Membro, Configuração, Contador | 1 |
| `clientes` | Cliente, Autorizado | 1 |
| `catalogo` | Produto | 1 |
| `fiados` | Fiado, Item, Parcela, Cancelamento, Baixa, Alocação, Estorno | 1 |
| `auditoria` | Evento | 1 |
| `mensageria` | Mensagem, fila e fornecedores de WhatsApp | 2 |
| `comprovacao`, `cobranca` | Comprovante, Resposta, Réplica, Promessa, Régua | 2 |
| `juridico` | Termo, Dossiê, Confissão | 3 |

Os apps das etapas 2 e 3 conhecem os da etapa 1. O contrário nunca acontece, e é isso que protege a base de mudanças.

### 8.2 Escolhas técnicas

- **Django 5.2 LTS**, que aceita o Python 3.14 já instalado (a partir da versão 5.2.8) e tem suporte até abril de 2028.
- **PostgreSQL desde o início, inclusive no desenvolvimento.** As travas dependem de bloqueio de linha e de gatilhos no banco. O SQLite ignora o bloqueio de linha, então o teste passaria e a produção falharia.
- **Usuário próprio na primeira migração.** Trocar depois é trabalhoso.
- **Telas com templates do Django e um pouco de JavaScript puro.** Só o autocomplete e a soma de itens são dinâmicos, então não há biblioteca de front-end para manter.
- **Dinheiro em `DecimalField`**, nunca `float`.
- **Chaves UUIDv7** (`uuid.uuid7`, do próprio Python 3.14): não dá para adivinhar e mantêm a ordem de criação.

### 8.3 Uma porta de entrada só

Toda escrita financeira passa por quatro funções. Telas, admin e uma futura API chamam as mesmas:

`registrar_fiado` · `cancelar_fiado` · `registrar_baixa` · `estornar_baixa`

```python
@transaction.atomic
def registrar_fiado(*, membro, cliente_id, itens, vencimentos, chave_envio,
                    ocorrido_em, retirado_por=None, liberacao=None, origem):
    empresa = membro.empresa

    # 1. Trava o cliente: só um lançamento por vez para ele.
    #    O filtro por empresa faz um id de outra loja dar 404.
    cliente = Cliente.objects.select_for_update().get(pk=cliente_id, empresa=empresa)

    # 2. Mesmo envio repetido devolve o que já existe.
    existente = Fiado.objects.filter(empresa=empresa, chave_envio=chave_envio).first()
    if existente:
        return existente

    # 3. Total calculado aqui, nunca recebido da tela.
    linhas = [calcular_item(i) for i in itens]
    total = sum(linha.total for linha in linhas)

    # 4. Regras: situação do cliente, atraso, limite e data retroativa.
    validar_fiado(membro, cliente, total, ocorrido_em, liberacao)

    # 5. Grava tudo ou nada.
    contador = Contador.objects.select_for_update().get(empresa=empresa)
    fiado = Fiado.objects.create(
        empresa=empresa, cliente=cliente, numero=contador.proximo_fiado(),
        total=total, ocorrido_em=ocorrido_em, registrado_por=membro,
        retirado_por=retirado_por, chave_envio=chave_envio,
    )
    criar_itens(fiado, linhas)
    criar_parcelas(fiado, vencimentos)
    registrar_evento(contador, "FIADO_REGISTRADO", fiado, membro, origem)
    return fiado
```

A ordem das travas é sempre Cliente e depois Contador. Com a mesma ordem em todo lugar, duas operações nunca ficam esperando uma pela outra.

### 8.4 O que fica garantido no banco

Validação em Python protege a tela. Estas protegem o dado:

- Único por Empresa: número do Fiado, número da Baixa, código de envio, CPF do Cliente, nome normalizado do Produto ativo.
- Verificação: valores maiores que zero; Recebimento com forma; Abatimento com motivo.
- Um Cancelamento por Fiado e um Estorno por Baixa (relação um para um).
- Gatilho que recusa `UPDATE` e `DELETE` em Fiado, Item, Parcela, Baixa, Alocação, Cancelamento e Estorno.
- Mesmo gatilho em Evento, com exceção da rotina de privacidade da seção 4.9.

Cancelamento e Estorno são tabelas próprias justamente para isso: cancelar é **incluir** uma linha, não alterar o Fiado. A regra do banco fica sem exceções.

---

## 9. Ordem de construção

| Bloco | Entrega | Pronto quando |
|---|---|---|
| 1. Base | Projeto, login, Empresa, Membro, papéis, Evento | Usuário da Empresa A recebe 404 ao abrir dado da B |
| 2. Clientes | Cadastro, Autorizados, Limite, busca | Mudança de Limite aparece na auditoria com antes e depois |
| 3. Fiado | Itens, Parcela, travas, Cancelamento | Dois envios ao mesmo tempo não passam do Limite |
| 4. Baixa | Recebimento, Abatimento, Alocação, Estorno | O exemplo da Maria bate até o centavo |
| 5. Catálogo | Autocomplete, criação automática, revisão | Um Fiado de 3 itens conhecidos leva menos de 20 s |
| 6. Painel | Resumo, extrato, exportação | O total do painel é igual à soma dos extratos |
| 7. Piloto | Uma loja real por duas semanas | 80% dos Fiados com itens descritos e o caderno aposentado |

O bloco 7 é o mais importante. Se o atendente voltar para o caderno, nenhuma prova da etapa 3 existe.

---

## 10. Fora do MVP

- Estoque, fornecedores e venda à vista.
- Emissão de nota fiscal. O Fiado não substitui o documento fiscal da venda.
- Consulta de um Cliente entre Empresas, como um "SPC do fiado". Parece útil, mas criaria um banco de dados de crédito, com obrigações próprias.
- Crédito do Cliente para compras futuras.
- Cobrança da assinatura do SaaS. No começo, o plano de cada Empresa é ajustado à mão. Empresa com pagamento atrasado fica só com leitura e exportação, sem perder acesso aos dados.
- Funcionamento sem internet. O código de envio já prepara para isso.

---

## 11. Decisões em aberto

O documento segue com a escolha da segunda coluna até você decidir diferente.

| Pergunta | Adotado | O que muda se for outro |
|---|---|---|
| Qual o primeiro tipo de loja? | Mercadinho de bairro | Loja de roupa precisa de várias Parcelas na tela. Bar precisa do prazo de 1 ano desde já. |
| Aceitar Fiado só com valor? | Não, e o Dono pode ligar | Se vier ligado, o registro fica mais rápido e a prova, mais fraca |

---

## 12. Anexo: campos de cada tabela

Todas têm `id` (UUIDv7) e, exceto Usuário, pertencem a uma Empresa. 🔒 marca tabela que só aceita inclusão.

**Empresa:** nome_fantasia, razao_social, tipo_documento (CPF, CNPJ), documento (texto), telefone, endereço, segmento, fuso_horario, situacao (teste, ativa, somente leitura), criada_em

**Configuração** (uma por Empresa): exigir_itens, exigir_telefone_confirmado, limite_padrao, dia_vencimento, dias_minimos_vencimento, dias_atraso_bloqueio, dias_retroativos_atendente, minutos_desfazer, consumo_no_local_padrao

**Contador** (um por Empresa): ultimo_fiado, ultima_baixa, ultimo_evento, ultimo_codigo

**Usuário:** email (único), nome, telefone, senha (padrão do Django), ativo

**Membro:** usuario, papel (Dono, Gerente, Atendente), ativo. Único por usuário e Empresa. A Empresa sempre tem ao menos um Dono ativo.

**Cliente:** nome, apelido, telefone, telefone_confirmado_em, cpf, nascimento, endereço, limite (vazio usa o padrão), dia_vencimento (vazio usa o padrão), situacao (ativo, bloqueado, arquivado), motivo_bloqueio, observacoes, criado_por, criado_em

**Código de confirmação:** cliente, telefone, resumo, criado_em, expira_em, tentativas, usado_em

**Autorizado:** cliente, nome, parentesco, documento, limite_por_compra, ativo

**Produto:** nome, nome_normalizado, unidade (un, kg, g, l, ml, m, cx, pct), preco, codigo_barras, origem (manual, automático), revisado_em, juntado_em (o Produto que ficou), ativo

**Fiado 🔒**

| Campo | Observação |
|---|---|
| numero | Sequencial por Empresa |
| cliente, retirado_por | `retirado_por` vazio significa o próprio Cliente |
| tipo | venda ou saldo inicial. A etapa 2 acrescenta renegociação. |
| detalhamento | com itens ou só valor |
| total | Calculado no servidor |
| ocorrido_em, registrado_em | Informada e do servidor |
| registrado_por | Membro |
| consumo_no_local | Define o prazo de prescrição |
| liberado_por, motivo_liberacao | Quando passou do Limite ou do atraso |
| substitui | Fiado cancelado que este corrige |
| observacao | Obrigatória quando não há itens |
| chave_envio | Evita duplicidade |

**Item 🔒:** fiado, produto (opcional), descricao, unidade, quantidade (3 casas), preco_unitario, preco_catalogo (no momento), total

**Parcela 🔒:** fiado, numero, vencimento (só data), valor

**Cancelamento 🔒:** fiado (um para um), motivo, registrado_por, registrado_em

**Baixa 🔒:** numero, cliente, tipo (recebimento, abatimento), valor, forma (dinheiro, Pix, débito, crédito, transferência, outra), motivo (desconto, devolução, correção, perdão), observacao, ocorrido_em, registrado_em, registrado_por, chave_envio

**Alocação 🔒:** baixa, parcela, valor. Única por Baixa e Parcela.

**Estorno 🔒:** baixa (um para um), motivo, registrado_por, registrado_em

**Evento 🔒**

| Campo | Observação |
|---|---|
| sequencia | Sem buracos, por Empresa |
| acao | Ex.: `FIADO_REGISTRADO`, `LIMITE_ALTERADO`, `DADOS_EXPORTADOS` |
| objeto_tipo, objeto_id | A que se refere |
| membro, ip, aparelho, registrado_em | Quem, de onde e quando |
| dados | Cópia completa do registro financeiro, com os dados da Empresa e do Cliente no dia. Em mudança de cadastro, antes e depois. |
| selo | Código calculado só sobre `dados`. É o que vai no Comprovante. |
| codigo_anterior, codigo | O encadeamento. Usa o `selo`, não os `dados`, e por isso resiste à remoção de dados pessoais. |

---

## 13. Fontes legais

Textos consultados em dezembro de 2026, no site da Câmara dos Deputados:

- [Código Civil](https://www2.camara.leg.br/legin/fed/lei/2002/lei-10406-10-janeiro-2002-432893-normaatualizada-pl.html): arts. 202, 206, 226, 354 e 355
- [Código de Defesa do Consumidor](https://www2.camara.leg.br/legin/fed/lei/1990/lei-8078-11-setembro-1990-365086-normaatualizada-pl.html): arts. 42, 42-A, 43 e 52
- [Código de Processo Civil](https://www2.camara.leg.br/legin/fed/lei/2015/lei-13105-16-marco-2015-780273-normaatualizada-pl.html): arts. 319, 700 e 784
- [MP 2.200-2/2001](https://www2.camara.leg.br/legin/fed/medpro/2001/medidaprovisoria-2200-2-24-agosto-2001-391394-normaatualizada-pe.html): art. 10, § 2º
- [Lei 9.099/1995, Juizados Especiais](https://www2.camara.leg.br/legin/fed/lei/1995/lei-9099-26-setembro-1995-348608-normaatualizada-pl.html): arts. 3º, 8º e 9º
- [Lei 14.905/2024, juros](https://www2.camara.leg.br/legin/fed/lei/2024/lei-14905-28-junho-2024-795872-publicacaooriginal-172245-pl.html): art. 3º
- [LGPD](https://www2.camara.leg.br/legin/fed/lei/2018/lei-13709-14-agosto-2018-787077-normaatualizada-pl.html): arts. 5º, 7º e 16
- [CNPJ com letras, perguntas e respostas da Receita Federal](https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/perguntas-e-respostas/cnpj/cnpj-alfanumerico.pdf)

---

## 14. Visual

| Cor | Uso |
|---|---|
| `#B8F52B` verde-limão | Três papéis fixos: **ação principal**, **item selecionado** e **total em destaque**. Em fundo claro entra só como preenchimento, com texto grafite. Como texto, só sobre grafite. No máximo um bloco grande por tela. |
| `#172018` grafite | Texto, menu e blocos de destaque |
| `#F4F5EF` branco quente | Fundo das páginas |
| `#278348` verde institucional | Botão Receber e campo em foco. Em texto pequeno usa-se `#1E6A39`, mais escuro, para dar contraste. |
| `#DCE2D6` cinza neutro | Divisões e etiquetas |

As cores de situação são vermelho-tijolo (vencido, erro), amarelo (atenção), verde (confirmado, pago) e azul-petróleo (informação). A fonte é Figtree e os ícones são Phosphor, ambos guardados no projeto. Tudo fica em `static/app.css`; a apresentação usa também `static/landing.css`.
