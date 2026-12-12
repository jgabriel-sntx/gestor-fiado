# Gestor de Fiado

Sistema em que pequenos comércios registram vendas a prazo feitas na confiança, controlam quem deve e quanto, e guardam prova do que foi vendido.

## Language

### Pessoas

**Empresa**:
O comércio que vende fiado e usa o sistema. Cada Empresa só enxerga os próprios dados.
_Avoid_: loja, tenant, cliente (no sentido de assinante)

**Membro**:
A participação de um Usuário em uma Empresa, com um papel: Dono, Gerente ou Atendente. Um Usuário pode ser Membro de várias Empresas.
_Avoid_: funcionário, operador

**Cliente**:
A pessoa que compra fiado em uma Empresa e responde pela dívida. A mesma pessoa em duas Empresas são dois Clientes, sem ligação entre si.
_Avoid_: devedor, freguês, consumidor

**Autorizado**:
Alguém que pode retirar mercadoria na conta de um Cliente. Nunca é quem deve.
_Avoid_: dependente, titular adicional

### Dívida

**Fiado**:
Uma venda a prazo, registrada de uma vez, com seus Itens e suas Parcelas. "O fiado da Maria" (tudo que ela deve) é Saldo devedor, não Fiado.
_Avoid_: venda, conta, nota, pedido

**Item**:
Uma linha do Fiado: o que foi levado, quanto e a que preço, como era naquele momento.

**Parcela**:
Uma parte do Fiado com vencimento próprio. Todo Fiado tem pelo menos uma.
_Avoid_: prestação, boleto

**Saldo inicial**:
Um Fiado sem Itens que traz para o sistema a dívida que já existia no caderno.
_Avoid_: dívida antiga, importação

**Saldo devedor**:
Tudo que o Cliente ainda deve à Empresa, somando as Parcelas em aberto.
_Avoid_: conta, total

**Limite**:
O máximo de Saldo devedor que a Empresa aceita para um Cliente.
_Avoid_: crédito

### Redução da dívida

**Baixa**:
Qualquer redução do Saldo devedor. É um Recebimento ou um Abatimento.
_Avoid_: pagamento (como termo geral)

**Recebimento**:
Baixa em que entrou dinheiro.
_Avoid_: pagamento, quitação

**Abatimento**:
Baixa em que não entrou dinheiro: desconto, devolução, correção ou perdão.
_Avoid_: ajuste, crédito

**Alocação**:
Quanto de uma Baixa foi para cada Parcela.

### Correção

**Cancelamento**:
A anulação de um Fiado registrado por engano. O Fiado continua visível, marcado como cancelado.
_Avoid_: exclusão

**Estorno**:
A anulação de uma Baixa registrada por engano. A dívida volta a ficar em aberto.
_Avoid_: exclusão, cancelamento de pagamento

### Catálogo

**Produto**:
Um nome com preço que acelera a digitação de Itens. Não representa quantidade em estoque.
_Avoid_: mercadoria, estoque, SKU

### Prova

**Evento**:
O registro permanente de uma ação feita no sistema: quem, quando, de onde e o quê.
_Avoid_: log

**Selo**:
O código que identifica o conteúdo exato de um registro. Se qualquer detalhe mudar, o Selo deixa de bater.
_Avoid_: assinatura (o Selo não prova quem concordou)

**Comprovante**:
A cópia do Fiado ou do Recebimento entregue ao Cliente.
_Avoid_: recibo, nota

**Aceite**:
A confirmação do Cliente de que reconhece um Fiado ou um Saldo devedor.
_Avoid_: assinatura, confirmação

**Contestação**:
A declaração do Cliente de que um Fiado está errado. Suspende a cobrança daquele Fiado.

**Termo de adesão**:
O acordo assinado uma vez pelo Cliente com as regras do fiado e a forma de Aceite que vale entre as partes.
_Avoid_: contrato, cadastro

**Dossiê**:
O conjunto de provas sobre a dívida de um Cliente, pronto para uma cobrança judicial.

### Cobrança

**Promessa**:
A data em que o Cliente disse que vai pagar.

**Prorrogação**:
A mudança do vencimento de uma Parcela, sem mudar o valor.

**Renegociação**:
A troca de Parcelas em aberto por um novo Fiado com novas condições.
_Avoid_: acordo, refinanciamento
