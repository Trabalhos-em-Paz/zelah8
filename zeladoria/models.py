"""
Camada de persistência (Model do MTV) — entidades do DER do Lab 03 (Figura 5).

As enumerações (perfil, categoria, prioridade, status e origem) ficam em
``dominio.py``; aqui elas são ligadas aos campos como ``choices``.
"""
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from .dominio import Categoria, Origem, Perfil, Prioridade, StatusOS


class Apartamento(models.Model):
    # Blocos do alojamento H8: A a I.
    BLOCO_CHOICES = tuple((letra, f"Bloco {letra}") for letra in "ABCDEFGHI")

    bloco = models.CharField(max_length=10, choices=BLOCO_CHOICES)
    numero = models.CharField(
        max_length=10,
        validators=[RegexValidator(r"^\d{1,4}$", "Use só números (até 4 dígitos), ex.: 101.")],
    )
    # RF13: unidade com pendência financeira (inadimplência), mantida à mão
    # pela coordenação (Lab 03, seção 3, suposição 3). Visível só para ela.
    restricao_financeira = models.BooleanField(default=False)
    # Quando a restrição foi marcada ou retirada pela última vez. Antes era
    # auto_now e mudava a cada gravação do apartamento; agora só muda junto
    # com a restrição (ver save()).
    restricao_atualizada_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'apartamento'
        verbose_name = 'apartamento'
        unique_together = ('bloco', 'numero') # Exigência: UNIQUE (bloco, numero)

    def __str__(self):
        return f"{self.bloco}-{self.numero}"

    def clean(self):
        # "0101" e "101" são o mesmo apartamento.
        if self.numero and self.numero.strip().isdigit():
            self.numero = str(int(self.numero.strip()))

    def save(self, *args, **kwargs):
        """Registra a data sempre que a restrição financeira muda (RF13), pelo Admin ou pelo serviço."""
        if self._state.adding:
            mudou = self.restricao_financeira
        else:
            anterior = type(self).objects.filter(pk=self.pk).values_list("restricao_financeira", flat=True).first()
            mudou = anterior is not None and anterior != self.restricao_financeira
        if mudou:
            self.restricao_atualizada_em = timezone.now()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"restricao_atualizada_em"}
        super().save(*args, **kwargs)

    def possui_restricao(self):
        """possuiRestricao() do modelo de domínio (Figura 2 do Lab 03)."""
        return self.restricao_financeira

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

    # Atalhos mantidos por compatibilidade: Usuario.MORADOR == "MORADOR".
    MORADOR = Perfil.MORADOR
    ZELADOR = Perfil.ZELADOR
    COORDENACAO = Perfil.COORDENACAO

    # Enumeração fixada no documento de requisitos (CHECK no banco, DEF-01).
    PERFIL_CHOICES = Perfil.choices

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
        verbose_name = 'usuário'
        constraints = [
            # DEF-01: o DER exige CHECK no banco. Os choices do Django só valem
            # em formulários e full_clean(); um save() direto gravaria qualquer valor.
            models.CheckConstraint(check=models.Q(perfil__in=Perfil.values), name='usuario_perfil_valido'),
        ]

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

    def abertas(self):
        """OS que ainda não chegaram a um estado final (CONCLUIDO ou RECUSADO)."""
        return self.exclude(status__in=[StatusOS.CONCLUIDO, StatusOS.RECUSADO])

    def em_execucao(self):
        """OS com zelador trabalhando nelas: em andamento ou aguardando material (T16)."""
        return self.filter(status__in=[StatusOS.EM_ANDAMENTO, StatusOS.AGUARDANDO_MATERIAL])

    def ordenadas_por_prioridade(self):
        """
        Da mais urgente para a menos urgente (RF06) e, na mesma prioridade, da
        mais antiga para a mais nova — a fila de trabalho do zelador.
        A prioridade é texto no banco; o peso numérico vem de um CASE no SQL.
        """
        peso = models.Case(
            *[models.When(prioridade=valor, then=models.Value(i)) for i, valor in enumerate(Prioridade.values)],
            default=models.Value(len(Prioridade.values)),
            output_field=models.IntegerField(),
        )
        return self.annotate(peso_prioridade=peso).order_by("peso_prioridade", "aberta_em", "id")


class OrdemServico(models.Model):
    # Enumerações do modelo de domínio (Lab 03). Os nomes *_CHOICES são
    # mantidos porque formulários, views e testes já os usavam.
    ORIGEM_CHOICES = Origem.choices
    CATEGORIA_CHOICES = Categoria.choices
    PRIORIDADE_CHOICES = Prioridade.choices
    STATUS_CHOICES = StatusOS.choices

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
        verbose_name = 'ordem de serviço'
        verbose_name_plural = 'ordens de serviço'
        # DEF-01: domínios das enumerações garantidos pelo próprio banco (CHECK).
        constraints = [
            models.CheckConstraint(check=models.Q(status__in=StatusOS.values), name='ordem_servico_status_valido'),
            models.CheckConstraint(check=models.Q(categoria__in=Categoria.values), name='ordem_servico_categoria_valida'),
            models.CheckConstraint(check=models.Q(prioridade__in=Prioridade.values), name='ordem_servico_prioridade_valida'),
            models.CheckConstraint(check=models.Q(origem__in=Origem.values), name='ordem_servico_origem_valida'),
        ]

    def __str__(self):
        return f"OS {self.protocolo} - {self.get_status_display()}"

    def clean(self):
        """
        Origem coerente com quem abriu (RF12), validada em formulários e no Admin:
        OS de terceiro precisa do nome de quem relatou; OS de morador, do morador.
        """
        super().clean()
        if self.origem == Origem.TERCEIRO and not (self.nome_terceiro or "").strip():
            raise ValidationError({"nome_terceiro": "Informe quem relatou o problema (ex.: Maria, faxineira)."})
        if self.origem == Origem.MORADOR and not self.solicitante_id:
            raise ValidationError({"solicitante": "OS aberta por morador precisa do morador solicitante."})

    # --- Ciclo de vida (RF07) -------------------------------------------
    # Pelo modelo de domínio, a OS conhece o próprio status e as transições
    # permitidas (transicaoValida da Figura 2). A regra fica na
    # MaquinaEstadosOS; a mudança em si é feita pelo OrdemServicoService.
    def transicao_valida(self, novo_status):
        from .maquina_estados import MaquinaEstadosOS
        return MaquinaEstadosOS.permitida(self.status, novo_status)

    @property
    def finalizada(self):
        """True para CONCLUIDO e RECUSADO, que não aceitam mais mudanças."""
        from .maquina_estados import MaquinaEstadosOS
        return MaquinaEstadosOS.eh_final(self.status)

class HistoricoStatus(models.Model):
    """
    Registro de cada transição de status (RF07): autor, origem, destino e data.
    Sustenta o acompanhamento do morador (RF02), o histórico por apartamento
    (RF14) e os relatórios (RF18).
    """

    # Composição: exclusão em cascata configurada
    ordem_servico = models.ForeignKey(OrdemServico, on_delete=models.CASCADE, related_name='historicos')
    # PROTECT: quem alterou um status não pode ser excluído (auditoria, CT-M19).
    alterado_por = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    status_anterior = models.CharField(max_length=22, choices=StatusOS.choices, null=True, blank=True)  # Null na primeira criação
    status_novo = models.CharField(max_length=22, choices=StatusOS.choices)
    alterado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'historico_status'
        verbose_name = 'histórico de status'
        verbose_name_plural = 'históricos de status'
        constraints = [
            # DEF-01: o histórico só aceita status do domínio (o anterior pode ser nulo).
            models.CheckConstraint(check=models.Q(status_novo__in=StatusOS.values), name='historico_status_novo_valido'),
            models.CheckConstraint(
                check=models.Q(status_anterior__isnull=True) | models.Q(status_anterior__in=StatusOS.values),
                name='historico_status_anterior_valido',
            ),
        ]

    def __str__(self):
        return f"{self.ordem_servico.protocolo}: {self.status_anterior or '—'} → {self.status_novo}"

class Observacao(models.Model):
    # Composição: exclusão em cascata configurada
    ordem_servico = models.ForeignKey(OrdemServico, on_delete=models.CASCADE, related_name='observacoes')
    autor = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    texto = models.TextField()
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'observacao'
        verbose_name = 'observação'
        verbose_name_plural = 'observações'

class Material(models.Model):
    nome = models.CharField(max_length=120, unique=True)
    unidade_medida = models.CharField(max_length=20)
    em_falta = models.BooleanField(default=False)

    class Meta:
        db_table = 'material'
        verbose_name = 'material'
        verbose_name_plural = 'materiais'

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
        verbose_name = 'consumo de material'
        verbose_name_plural = 'consumos de material'
        # Classe de Associação: Restrição de unicidade sobre o par (ordem de serviço, material)
        unique_together = ('ordem_servico', 'material')

class AlertaFaltaMaterial(models.Model):
    """
    Aviso de item em falta para a coordenação comprar (RF16). Aberto enquanto
    resolvido_em estiver vazio; resolvido quando o material é reposto ou
    quando o zelador retoma o serviço daquela OS.
    """

    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name='alertas_falta')
    ordem_servico = models.ForeignKey(OrdemServico, on_delete=models.CASCADE, related_name='alertas_falta')
    sinalizado_por = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    criado_em = models.DateTimeField(auto_now_add=True)
    resolvido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'alerta_falta_material'
        verbose_name = 'alerta de falta de material'
        verbose_name_plural = 'alertas de falta de material'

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


class EnvioIdempotente(models.Model):
    """
    Ações já processadas, identificadas pela chave que o celular gera para
    cada envio (RNF03, T17). Extensão do DER prevista no Lab 03 ("API
    idempotente, de modo que o reenvio de uma atualização não registre o
    mesmo check duas vezes").

    A fila offline do zelador reenvia a mesma ação até receber resposta; se a
    primeira tentativa chegou ao servidor e só a resposta se perdeu, o
    reenvio encontra a chave aqui e não aplica a ação de novo (CT-Z05).
    """

    chave = models.UUIDField(unique=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='+')
    ordem_servico = models.ForeignKey(OrdemServico, on_delete=models.CASCADE, related_name='envios')
    # Nome da ação (ex.: "concluir"), para recusar a mesma chave em outra ação.
    acao = models.CharField(max_length=30)
    recebido_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'envio_idempotente'
        verbose_name = 'envio idempotente'
        verbose_name_plural = 'envios idempotentes'

    def __str__(self):
        return f"{self.acao} {self.ordem_servico.protocolo} ({self.chave})"
