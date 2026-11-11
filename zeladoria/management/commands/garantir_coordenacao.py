"""
Cria a primeira conta da coordenação a partir de variáveis de ambiente.

Usado no deploy (Render), onde o plano gratuito não tem terminal para
rodar o createsuperuser. Se a conta já existir, não faz nada: a senha
não é sobrescrita a cada deploy.

Variáveis: ZELAH8_ADMIN_EMAIL, ZELAH8_ADMIN_SENHA e ZELAH8_ADMIN_NOME (opcional).
"""
import os

from django.core.management.base import BaseCommand, CommandError

from zeladoria.models import Usuario


class Command(BaseCommand):
    help = "Cria a conta inicial da coordenação a partir de variáveis de ambiente."

    def handle(self, *args, **options):
        email = os.environ.get("ZELAH8_ADMIN_EMAIL", "").strip().lower()
        senha = os.environ.get("ZELAH8_ADMIN_SENHA", "")
        nome = os.environ.get("ZELAH8_ADMIN_NOME", "").strip() or "Coordenação"

        if not email:
            self.stdout.write("ZELAH8_ADMIN_EMAIL não definido; nenhuma conta criada.")
            return
        if Usuario.objects.filter(email__iexact=email).exists():
            self.stdout.write(f"Conta {email} já existe; nada a fazer.")
            return
        if len(senha) < 8:
            raise CommandError("Defina ZELAH8_ADMIN_SENHA com pelo menos 8 caracteres.")

        Usuario.objects.create_superuser(email, senha, nome=nome)
        self.stdout.write(self.style.SUCCESS(f"Conta da coordenação {email} criada."))
