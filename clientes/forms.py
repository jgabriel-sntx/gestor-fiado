from django import forms

from clientes.models import Autorizado, Cliente
from config.base import limpar_cpf
from empresas.forms import CAMPOS_ENDERECO, EnderecoMixin

SO_GERENTE = ["limite", "dia_vencimento", "situacao", "motivo_bloqueio"]


class ClienteForm(EnderecoMixin, forms.ModelForm):
    GRUPOS = [
        ("Quem é", ["nome", "apelido", "cpf", "nascimento", "telefone"]),
        ("Endereço", CAMPOS_ENDERECO),
        ("Condições", SO_GERENTE),
        ("Anotações", ["observacoes"]),
    ]

    class Meta:
        model = Cliente
        fields = ["nome", "apelido", "cpf", "nascimento", "telefone", *CAMPOS_ENDERECO,
                  "observacoes", *SO_GERENTE]
        localized_fields = ["limite"]
        widgets = {
            "nascimento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "observacoes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, membro, **kwargs):
        super().__init__(*args, **kwargs)
        self.membro = membro
        if not membro.e_gerente:
            for campo in SO_GERENTE:
                del self.fields[campo]

    def clean_nome(self):
        nome = " ".join(self.cleaned_data["nome"].split())
        if " " not in nome:
            raise forms.ValidationError("Informe nome e sobrenome.")
        return nome

    def clean_cpf(self):
        cpf = limpar_cpf(self.cleaned_data["cpf"])
        if (Cliente.objects.filter(empresa=self.membro.empresa, cpf=cpf)
                .exclude(pk=self.instance.pk).exists()):
            raise forms.ValidationError("Já existe um cliente com este CPF.")
        return cpf

    def clean_nascimento(self):
        data, hoje = self.cleaned_data["nascimento"], self.membro.empresa.hoje()
        idade = hoje.year - data.year - ((hoje.month, hoje.day) < (data.month, data.day))
        if idade < 18:
            raise forms.ValidationError(
                "O cliente precisa ter 18 anos. Um menor pode ser cadastrado como autorizado.")
        if idade > 120:
            raise forms.ValidationError("Confira a data de nascimento.")
        return data

    def clean(self):
        from fiados.servicos import saldo_devedor

        dados = super().clean()
        situacao = dados.get("situacao")
        if situacao == Cliente.Situacao.BLOQUEADO and not dados.get("motivo_bloqueio"):
            self.add_error("motivo_bloqueio", "Explique o motivo do bloqueio.")
        if (situacao == Cliente.Situacao.ARQUIVADO and not self.instance._state.adding
                and saldo_devedor(self.instance) > 0):
            self.add_error("situacao", "Um cliente que ainda deve não pode ser arquivado.")
        return dados


class AutorizadoForm(forms.ModelForm):
    class Meta:
        model = Autorizado
        fields = ["nome", "parentesco", "documento", "limite_por_compra"]
        localized_fields = ["limite_por_compra"]
