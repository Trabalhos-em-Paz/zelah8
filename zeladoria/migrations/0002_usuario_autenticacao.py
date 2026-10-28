# T04: o Usuario do DER passa a ser o modelo de autenticação do Django.
# A coluna senha_hash é mantida; acrescenta-se apenas last_login.

from django.db import migrations, models

import zeladoria.models


class Migration(migrations.Migration):

    dependencies = [
        ('zeladoria', '0001_initial'),
    ]

    operations = [
        migrations.AlterModelManagers(
            name='usuario',
            managers=[
                ('objects', zeladoria.models.UsuarioManager()),
            ],
        ),
        migrations.AddField(
            model_name='usuario',
            name='last_login',
            field=models.DateTimeField(blank=True, null=True, verbose_name='last login'),
        ),
        migrations.RenameField(
            model_name='usuario',
            old_name='senha_hash',
            new_name='password',
        ),
        migrations.AlterField(
            model_name='usuario',
            name='password',
            field=models.CharField(db_column='senha_hash', max_length=255, verbose_name='senha'),
        ),
    ]
