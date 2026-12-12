from django import forms
from django.conf import settings
from django.contrib.auth import password_validation
from django.utils.crypto import constant_time_compare

from config.base import limpar_cep, limpar_cnpj, limpar_cpf, limpar_telefone
from contas.models import Usuario
from empresas.models import Configuracao, Empresa, Membro


CAMPOS_ENDERECO = ["cep", "logradouro", "numero", "complemento", "bairro", "cidade", "uf"]


class GruposMixin:
    """Divide o formulário em blocos com título. Campo fora da lista não some: vai para o fim."""

    GRUPOS = []

    @property
    def grupos(self):
        usados = {c for _, campos in self.GRUPOS for c in campos}
        sobra = [c for c in self.fields if c not in usados]
        for titulo, campos in [*self.GRUPOS, *([("Outros", sobra)] if sobra else [])]:
            presentes = [self[c] for c in campos if c in self.fields]
            if presentes:
                yield titulo, presentes


class EnderecoMixin(GruposMixin):
    def clean_cep(self):
        return limpar_cep(self.cleaned_data["cep"])

    def clean_telefone(self):
        return limpar_telefone(self.cleaned_data["telefone"])


class EmpresaForm(EnderecoMixin, forms.ModelForm):
    GRUPOS = [
        ("Sua loja", ["nome_fantasia", "razao_social", "tipo_documento", "documento", "telefone",
                      "segmento", "fuso_horario"]),
        ("Endereço da loja", CAMPOS_ENDERECO),
    ]

    class Meta:
        model = Empresa
        fields = ["nome_fantasia", "razao_social", "tipo_documento", "documento", "telefone",
                  "segmento", "fuso_horario", *CAMPOS_ENDERECO]

    def clean(self):
        dados = super().clean()
        if dados.get("documento"):
            limpar = limpar_cpf if dados.get("tipo_documento") == "cpf" else limpar_cnpj
            try:
                dados["documento"] = limpar(dados["documento"])
            except forms.ValidationError as erro:
                self.add_error("documento", erro)
        return dados


class CriarContaForm(EmpresaForm):
    GRUPOS = [("Seu acesso", ["nome", "email", "senha", "convite"]), *EmpresaForm.GRUPOS]
    nome = forms.CharField(label="Seu nome", max_length=120)
    email = forms.EmailField(label="Seu e-mail")
    senha = forms.CharField(label="Crie uma senha", strip=False,
                            widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                            help_text="8 caracteres ou mais.")
    convite = forms.CharField(label="Código de convite", required=False)
    field_order = ["nome", "email", "senha"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if settings.CODIGO_CONVITE:
            self.fields["convite"].required = True
        else:
            del self.fields["convite"]

    def clean_convite(self):
        convite = self.cleaned_data["convite"].strip()
        if not constant_time_compare(convite, settings.CODIGO_CONVITE):
            raise forms.ValidationError("Código de convite inválido.")
        return convite

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if Usuario.objects.filter(email=email).exists():
            raise forms.ValidationError("Este e-mail já tem conta. Entre com ele.")
        return email

    def clean(self):
        dados = super().clean()
        self.usuario = Usuario(nome=dados.get("nome", ""), email=dados.get("email", ""))
        if dados.get("senha"):
            try:
                password_validation.validate_password(dados["senha"], self.usuario)
            except forms.ValidationError as erro:
                self.add_error("senha", erro)
            self.usuario.set_password(dados["senha"])
        return dados


class ConfiguracaoForm(GruposMixin, forms.ModelForm):
    GRUPOS = [
        ("Limite e vencimento", ["limite_padrao", "dia_vencimento", "dias_minimos_vencimento",
                                 "dias_atraso_bloqueio"]),
        ("Na hora da venda", ["exigir_itens", "exigir_telefone_confirmado",
                              "consumo_no_local_padrao"]),
        ("Equipe", ["dias_retroativos_atendente", "minutos_desfazer"]),
        ("Mensagens e cobrança", ["enviar_comprovantes", "cobranca_automatica", "dias_lembretes"]),
    ]

    class Meta:
        model = Configuracao
        exclude = ["empresa"]
        localized_fields = ["limite_padrao"]


class NovoMembroForm(forms.Form):
    nome = forms.CharField(max_length=120)
    email = forms.EmailField(label="E-mail")
    senha = forms.CharField(
        label="Senha provisória", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="A pessoa troca depois em Minha senha.")
    papel = forms.ChoiceField(choices=Membro.Papel)

    def clean(self):
        dados = super().clean()
        email = dados.get("email", "").lower()
        if Usuario.objects.filter(email=email).exists():
            self.add_error("email", "Este e-mail já tem conta no sistema. Use outro.")
        self.usuario = Usuario(nome=dados.get("nome", ""), email=email)
        if dados.get("senha"):
            try:
                password_validation.validate_password(dados["senha"], self.usuario)
            except forms.ValidationError as erro:
                self.add_error("senha", erro)
            self.usuario.set_password(dados["senha"])
        return dados
