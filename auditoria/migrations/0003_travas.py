"""Gatilhos que recusam alterar ou apagar linhas financeiras e Eventos."""
from django.db import migrations

TABELAS = ["fiado", "item", "parcela", "cancelamento", "baixa", "alocacao", "estorno"]

FUNCOES = """
CREATE FUNCTION fiado_so_inclusao() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'A tabela % só aceita inclusão.', TG_TABLE_NAME;
END $$ LANGUAGE plpgsql;

-- Única exceção: a rotina de privacidade pode esvaziar `dados`, e só isso.
CREATE FUNCTION evento_so_inclusao() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.dados IS NULL
       AND to_jsonb(NEW) - 'dados' = to_jsonb(OLD) - 'dados' THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'A tabela % só aceita inclusão.', TG_TABLE_NAME;
END $$ LANGUAGE plpgsql;
"""


def gatilho(tabela, funcao):
    return (f"CREATE TRIGGER so_inclusao BEFORE UPDATE OR DELETE ON {tabela} "
            f"FOR EACH ROW EXECUTE FUNCTION {funcao}();")


class Migration(migrations.Migration):
    dependencies = [("auditoria", "0002_initial"), ("fiados", "0001_initial")]

    operations = [
        migrations.RunSQL(
            FUNCOES
            + "\n".join(gatilho(f"fiados_{t}", "fiado_so_inclusao") for t in TABELAS)
            + gatilho("auditoria_evento", "evento_so_inclusao"),
            "DROP FUNCTION fiado_so_inclusao CASCADE; DROP FUNCTION evento_so_inclusao CASCADE;",
        ),
    ]
