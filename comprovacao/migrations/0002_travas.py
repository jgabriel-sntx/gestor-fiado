from django.db import migrations

TABELAS = ["comprovacao_comprovante", "comprovacao_resposta", "comprovacao_replica",
           "cobranca_promessa"]


class Migration(migrations.Migration):
    dependencies = [("comprovacao", "0001_initial"), ("cobranca", "0001_initial"),
                    ("auditoria", "0003_travas")]

    operations = [migrations.RunSQL(
        "".join(f"CREATE TRIGGER so_inclusao BEFORE UPDATE OR DELETE ON {t} "
                "FOR EACH ROW EXECUTE FUNCTION fiado_so_inclusao();" for t in TABELAS),
        "".join(f"DROP TRIGGER so_inclusao ON {t};" for t in TABELAS))]
