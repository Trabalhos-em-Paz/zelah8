from django.contrib.auth.models import AbstractBaseUser, BaseUserManager
from django.core.validators import RegexValidator
from django.db import models

class Apartamento(models.Model):
    # Blocos do alojamento H8: A a I.
    BLOCO_CHOICES = tuple((letra, f"Bloco {letra}") for letra in "ABCDEFGHI")

    bloco = models.CharField(max_length=10, choices=BLOCO_CHOICES)
    numero = models.CharField(
        max_length=10,
        validators=[RegexValidator(r"^\d{1,4}$", "Use só números (até 4 dígitos), ex.: 101.")],
    )
    restricao_financeira = models.BooleanField(default=False)
    restricao_atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'apartamento'
        unique_together = ('bloco', 'numero') # Exigência: UNIQUE (bloco, numero)

    def __str__(self):
        return f"{self.bloco}-{self.numero}"

    def clean(self):
        # "0101" e "101" são o mesmo apartamento.
        if self.numero and self.numero.strip().isdigit():
            self.numero = str(int(self.numero.strip()))

class UsuarioManager(BaseUserManager):
    """Criação de usuários com senha em hash (RF17, RNF04)."""

    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("O e-mail é obrigatório.")
        email = self.normalize_email(email).lower()
        extra_fields.setdefault("perfil", Usuario.MORADOR)
        usuario = self.model(email=email, **extra_fields)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario

    def create_superuser(self, email, password=None, **extra_fields):
        # O "superusuário" do Django corresponde ao perfil de coordenação.
        extra_fields["perfil"] = Usuario.COORDENACAO
        return self.create_user(email, password, **extra_fields)


class Usuario(AbstractBaseUser):
    """
    Usuário do sistema (tabela única com a coluna perfil, conforme o DER).

    É também o modelo de autenticação do Django (AUTH_USER_MODEL), o que
    reaproveita login, sessão e hash de senha do framework (RNF04). A senha
    continua gravada na coluna senha_hash prevista no DER.
    """

    MORADOR = 'MORADOR'
    ZELADOR = 'ZELADOR'
    COORDENACAO = 'COORDENACAO'

    # Enumerações (CHECK) fixadas no documento de requisitos
    PERFIL_CHOICES = (
        (MORADOR, 'Morador'),
        (ZELADOR, 'Zelador'),
        (COORDENACAO, 'Coordenação'),
    )

    nome = models.CharField(max_length=120)
    email = models.EmailField(max_length=150, unique=True) # Exigência: UNIQUE (UQ)
    password = models.CharField('senha', max_length=255, db_column='senha_hash')
    perfil = models.CharField(max_length=12, choices=PERFIL_CHOICES)

    # Especialização do morador: apenas ele tem apartamento vinculado.
    # Aceita null para Zeladores e Coordenação.
    apartamento = models.ForeignKey(Apartamento, on_delete=models.SET_NULL, null=True, blank=True)
    # Celular no formato +55DDDNÚMERO, para a coordenação falar pelo WhatsApp.
    # Obrigatório no cadastro do morador; opcional para zelador e coordenação.
    celular = models.CharField(max_length=20, blank=True, default='')
    ativo = models.BooleanField(default=True)

    objects = UsuarioManager()

    USERNAME_FIELD = 'email'
    EMAIL_FIELD = 'email'
    REQUIRED_FIELDS = ['nome']

    class Meta:
        db_table = 'usuario'

    def __str__(self):
        return f"{self.nome} ({self.perfil})"

    # --- Integração com o sistema de autenticação do Django ---------------
    @property
    def is_active(self):
        return self.ativo

    @property
    def is_staff(self):
        # Apenas a coordenação acessa o Django Admin (cadastros base, RF17).
        return self.ativo and self.perfil == self.COORDENACAO

    @property
    def is_superuser(self):
        return self.is_staff

    def has_perm(self, perm, obj=None):
        return self.is_staff

    def has_perms(self, perm_list, obj=None):
        return self.is_staff

    def has_module_perms(self, app_label):
        return self.is_staff

    def get_full_name(self):
        return self.nome

    def get_short_name(self):
        return self.nome.split(" ")[0] if self.nome else self.email

    # --- Contato -------------------------------------------------------------
    @property
    def celular_formatado(self):
        from .validacoes import formatar_celular
        return formatar_celular(self.celular)

    @property
    def link_whatsapp(self):
        return f"https://wa.me/{self.celular.lstrip('+')}" if self.celular else ""

    # --- Perfis --------------------------------------------------------------
    @property
    def eh_morador(self):
        return self.perfil == self.MORADOR

    @property
    def eh_zelador(self):
        return self.perfil == self.ZELADOR

    @property
    def eh_coordenacao(self):
        return self.perfil == self.COORDENACAO

class OrdemServicoQuerySet(models.QuerySet):
    """
    OrdemServicoManager (Figura 4 do Lab 03): consultas mais usadas sobre as
    OS, encadeáveis entre si (ex.: .por_status("RECEBIDO").por_bloco("A")).
    """

    def por_status(self, status):
        return self.filter(status=status)

    def por_categoria(self, categoria):
        return self.filter(categoria=categoria)

    def por_bloco(self, bloco):
        return self.filter(apartamento__bloco=bloco)

    def por_apartamento(self, apartamento):
        return self.filter(apartamento=apartamento)

    def por_zelador(self, zelador):
        return self.filter(zelador=zelador)

    def sem_zelador(self):
        return self.filter(zelador__isnull=True)

    def buscar(self, termo):
        """Protocolo, trecho da descrição ou nome de quem abriu."""
        termo = (termo or "").strip()
        if not termo:
            return self
        return self.filter(
            models.Q(protocolo__icontains=termo)
            | models.Q(descricao__icontains=termo)
            | models.Q(solicitante__nome__icontains=termo)
            | models.Q(nome_terceiro__icontains=termo)
        )

    def contagem_por_status(self):
        """{status: quantidade} para todos os status, inclusive os zerados."""
        totais = dict(self.order_by().values_list("status").annotate(n=models.Count("id")))
        return {codigo: totais.get(codigo, 0) for codigo, _ in OrdemServico.STATUS_CHOICES}


class OrdemServico(models.Model):
    ORIGEM_CHOICES = (
        ('APP', 'Aplicativo'),
        ('WEB', 'Web'),
        ('PRESENCIAL', 'Presencial'),
        ('TELEFONE', 'Telefone')
    )
    CATEGORIA_CHOICES = (
        ('ELETRICA', 'Elétrica'),
        ('HIDRAULICA', 'Hidráulica'),
        ('ALVENARIA', 'Alvenaria'),
        ('PINTURA', 'Pintura'),
        ('OUTROS', 'Outros')
    )
    PRIORIDADE_CHOICES = (
        ('BAIXA', 'Baixa'),
        ('MEDIA', 'Média'),
        ('ALTA', 'Alta'),
        ('URGENTE', 'Urgente')
    )
    STATUS_CHOICES = (
        ('RECEBIDO', 'Recebido'),
        ('AGUARDANDO_ANALISE', 'Aguardando Análise'),
        ('AGUARDANDO_MATERIAL', 'Aguardando Material'),
        ('EM_ANDAMENTO', 'Em Andamento'),
        ('CONCLUIDO', 'Concluído'),
        ('RECUSADO', 'Recusado')
    )

    protocolo = models.CharField(max_length=20, unique=True) # Exigência: UNIQUE (UQ)
    apartamento = models.ForeignKey(Apartamento, on_delete=models.PROTECT)
    
    # Multiplicidade 0..1 (null=True): A OS pode ser aberta por terceiros (sem usuário solicitante)
    solicitante = models.ForeignKey(Usuario, related_name='os_solicitadas', on_delete=models.SET_NULL, null=True, blank=True)
    
    # Multiplicidade 0..1 (null=True): A OS nasce sem responsável
    zelador = models.ForeignKey(Usuario, related_name='os_atribuidas', on_delete=models.SET_NULL, null=True, blank=True)
    
    origem = models.CharField(max_length=10, choices=ORIGEM_CHOICES)
    nome_terceiro = models.CharField(max_length=120, null=True, blank=True) # Usado quando solicitante for null
    categoria = models.CharField(max_length=15, choices=CATEGORIA_CHOICES)
    prioridade = models.CharField(max_length=10, choices=PRIORIDADE_CHOICES)
    
    # db_index=True atende à exigência do PDF de ter índice no banco para pesquisas mais rápidas
    status = models.CharField(max_length=22, choices=STATUS_CHOICES, db_index=True)
    
    descricao = models.TextField()
    disponibilidade = models.CharField(max_length=120)
    aberta_em = models.DateTimeField(auto_now_add=True)
    concluida_em = models.DateTimeField(null=True, blank=True)
    motivo_recusa = models.TextField(null=True, blank=True)
    orientacao = models.TextField(null=True, blank=True)

    objects = OrdemServicoQuerySet.as_manager()

    class Meta:
        db_table = 'ordem_servico'

    def __str__(self):
        return f"OS {self.protocolo} - {self.get_status_display()}"

class HistoricoStatus(models.Model):
    # Composição: exclusão em cascata configurada
    ordem_servico = models.ForeignKey(OrdemServico, on_delete=models.CASCADE, related_name='historicos')
    alterado_por = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    status_anterior = models.CharField(max_length=22, null=True, blank=True) # Null na primeira criação
    status_novo = models.CharField(max_length=22)
    alterado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'historico_status'

class Observacao(models.Model):
    # Composição: exclusão em cascata configurada
    ordem_servico = models.ForeignKey(OrdemServico, on_delete=models.CASCADE, related_name='observacoes')
    autor = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    texto = models.TextField()
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'observacao'

class Material(models.Model):
    nome = models.CharField(max_length=120, unique=True)
    unidade_medida = models.CharField(max_length=20)
    em_falta = models.BooleanField(default=False)

    class Meta:
        db_table = 'material'

    def __str__(self):
        return self.nome

class ConsumoMaterial(models.Model):
    ordem_servico = models.ForeignKey(OrdemServico, on_delete=models.CASCADE, related_name='materiais_consumidos')
    material = models.ForeignKey(Material, on_delete=models.PROTECT)
    registrado_por = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    quantidade = models.DecimalField(max_digits=10, decimal_places=2)
    registrado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'consumo_material'
        # Classe de Associação: Restrição de unicidade sobre o par (ordem de serviço, material)
        unique_together = ('ordem_servico', 'material')

class AlertaFaltaMaterial(models.Model):
    material = models.ForeignKey(Material, on_delete=models.CASCADE)
    ordem_servico = models.ForeignKey(OrdemServico, on_delete=models.CASCADE)
    sinalizado_por = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    criado_em = models.DateTimeField(auto_now_add=True)
    resolvido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'alerta_falta_material'

class MudancaApartamento(models.Model):
    """
    Registro de cada troca de apartamento de um morador (de um ano para o
    outro é comum mudar). As OS antigas continuam ligadas ao apartamento em
    que foram abertas, o que preserva o histórico por apartamento (RF14).
    """

    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='mudancas_apartamento')
    apartamento_anterior = models.ForeignKey(
        Apartamento, on_delete=models.PROTECT, null=True, blank=True, related_name='+'
    )
    apartamento_novo = models.ForeignKey(Apartamento, on_delete=models.PROTECT, related_name='+')
    # Quem fez a troca: o próprio morador ou alguém da coordenação.
    alterado_por = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    alterado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'mudanca_apartamento'
        ordering = ('-alterado_em', '-id')
        verbose_name = 'mudança de apartamento'
        verbose_name_plural = 'mudanças de apartamento'

    def __str__(self):
        return f"{self.usuario.nome}: {self.apartamento_anterior or '—'} → {self.apartamento_novo}"
