from django.db import models

class Apartamento(models.Model):
    bloco = models.CharField(max_length=10)
    numero = models.CharField(max_length=10)
    restricao_financeira = models.BooleanField(default=False)
    restricao_atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'apartamento'
        unique_together = ('bloco', 'numero') # Exigência: UNIQUE (bloco, numero)

    def __str__(self):
        return f"{self.bloco}-{self.numero}"

class Usuario(models.Model):
    # Enumerações (CHECK) fixadas no documento de requisitos
    PERFIL_CHOICES = (
        ('MORADOR', 'Morador'),
        ('ZELADOR', 'Zelador'),
        ('COORDENACAO', 'Coordenação'),
    )

    nome = models.CharField(max_length=120)
    email = models.EmailField(max_length=150, unique=True) # Exigência: UNIQUE (UQ)
    senha_hash = models.CharField(max_length=255)
    perfil = models.CharField(max_length=12, choices=PERFIL_CHOICES)
    
    # Especialização do morador: apenas ele tem apartamento vinculado. 
    # Aceita null para Zeladores e Coordenação.
    apartamento = models.ForeignKey(Apartamento, on_delete=models.SET_NULL, null=True, blank=True)
    ativo = models.BooleanField(default=True)

    class Meta:
        db_table = 'usuario'

    def __str__(self):
        return f"{self.nome} ({self.perfil})"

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